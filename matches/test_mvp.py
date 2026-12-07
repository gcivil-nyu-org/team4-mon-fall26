"""Match MVP: players vote for the best opponent (#368)."""

import datetime

from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from teams.models import EventType, Roster, Season
from teams.season_rules import SeasonState

from .models import Match, MatchAppearance, MVPVote, PlayerStat
from .mvp import (
    MIN_VOTES,
    VOTE_WINDOW,
    can_vote_on,
    closes_at,
    mvp_context,
    valid_nominee,
)
from .stats import team_sheets
from .tests import MatchFixtures, make_user

HOUR = datetime.timedelta(hours=1)


class MVPFixtures(MatchFixtures):
    """A final Violets v Bobcats match that ended an hour ago.

    Violets: alex, sam, kim played. Bobcats: jo, lee, max played.
    bench is on the Violets roster but did not play.
    """

    def setUp(self):
        end = timezone.now() - HOUR
        self.match = self.build(
            starts_at=end - HOUR, ends_at=end, home_score=2, away_score=1
        )
        self.match.save()
        self.alex, self.sam, self.kim = self.squad(self.home, "alex", "sam", "kim")
        self.jo, self.lee, self.max = self.squad(self.away, "jo", "lee", "max")
        self.bench = make_user("bench")
        Roster.objects.create(team=self.home, player=self.bench)

    def load(self):
        return Match.objects.select_related(
            "season", "home_team__sport", "away_team__sport"
        ).get(pk=self.match.pk)

    def vote(self, voter, nominee):
        MVPVote.objects.update_or_create(
            match=self.match, voter=voter, defaults={"nominee": nominee}
        )

    def context(self, user, now=None, scoring=None):
        match = self.load()
        return mvp_context(match, user, team_sheets(match), scoring, now)

    def after_close(self):
        return closes_at(self.match) + HOUR

    def squad(self, team, *names):
        players = []
        for name in names:
            player = make_user(name)
            Roster.objects.create(team=team, player=player)
            MatchAppearance.objects.create(match=self.match, player=player, team=team)
            players.append(player)
        return players


class MVPVoteModelTests(MVPFixtures):
    def test_one_vote_per_player_per_match(self):
        MVPVote.objects.create(match=self.match, voter=self.alex, nominee=self.jo)
        with self.assertRaises(IntegrityError), transaction.atomic():
            MVPVote.objects.create(match=self.match, voter=self.alex, nominee=self.lee)

    def test_no_self_votes(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            MVPVote.objects.create(match=self.match, voter=self.alex, nominee=self.alex)

    def test_str_names_both_players(self):
        vote = MVPVote.objects.create(
            match=self.match, voter=self.alex, nominee=self.jo
        )
        self.assertIn("voted", str(vote))


class WindowTests(MVPFixtures):
    def test_open_until_48_hours_after_the_end(self):
        self.assertEqual(VOTE_WINDOW, datetime.timedelta(hours=48))
        self.assertTrue(can_vote_on(self.match, closes_at(self.match)))
        self.assertFalse(
            can_vote_on(
                self.match, closes_at(self.match) + datetime.timedelta(seconds=1)
            )
        )

    def test_closed_without_a_result(self):
        self.match.home_score = self.match.away_score = None
        self.assertFalse(can_vote_on(self.match))

    def test_closed_for_a_cancelled_match(self):
        self.match.cancel()
        self.assertFalse(can_vote_on(self.match))


class BallotTests(MVPFixtures):
    def test_players_choose_from_the_opponents_who_played(self):
        context = self.context(self.alex)
        self.assertTrue(context["mvp_open"])
        self.assertEqual(context["mvp_team"], self.away)
        self.assertEqual(set(context["mvp_choices"]), {self.jo, self.lee, self.max})
        self.assertIsNone(context["mvp_mine"])

    def test_away_players_choose_home_players(self):
        context = self.context(self.jo)
        self.assertEqual(context["mvp_team"], self.home)
        self.assertEqual(set(context["mvp_choices"]), {self.alex, self.sam, self.kim})

    def test_shows_the_current_vote(self):
        self.vote(self.alex, self.lee)
        self.assertEqual(self.context(self.alex)["mvp_mine"], self.lee.pk)

    def test_no_ballot_for_players_who_did_not_play(self):
        self.assertEqual(self.context(self.bench), {})
        self.assertEqual(self.context(make_user("viewer")), {})

    def test_nothing_before_a_result(self):
        Match.objects.filter(pk=self.match.pk).update(home_score=None, away_score=None)
        self.assertEqual(self.context(self.alex), {})

    def test_nothing_without_appearances(self):
        MatchAppearance.objects.all().delete()
        self.assertEqual(self.context(self.alex), {})

    def test_no_ballot_when_no_opponent_played(self):
        MatchAppearance.objects.filter(team=self.away).delete()
        self.assertEqual(self.context(self.alex), {})

    def test_no_winner_while_voting_is_open(self):
        for voter in (self.alex, self.sam, self.kim):
            self.vote(voter, self.jo)
        self.assertNotIn("mvp_winner", self.context(self.lee))


class WinnerTests(MVPFixtures):
    def test_most_votes_wins_after_close(self):
        self.vote(self.alex, self.jo)
        self.vote(self.sam, self.jo)
        self.vote(self.kim, self.lee)
        winner = self.context(self.bench, self.after_close())["mvp_winner"]
        self.assertEqual((winner.player, winner.team), (self.jo, self.away))

    def test_needs_the_minimum_votes(self):
        self.assertEqual(MIN_VOTES, 3)
        self.vote(self.alex, self.jo)
        self.vote(self.sam, self.jo)
        self.assertEqual(self.context(self.bench, self.after_close()), {})

    def test_both_teams_vote(self):
        self.vote(self.alex, self.jo)
        self.vote(self.jo, self.kim)
        self.vote(self.lee, self.kim)
        winner = self.context(self.bench, self.after_close())["mvp_winner"]
        self.assertEqual((winner.player, winner.team), (self.kim, self.home))

    def test_a_tie_goes_to_the_higher_scoring_stat(self):
        goals = EventType.objects.create(
            sport=self.soccer, name="Goals", is_scoring=True
        )
        PlayerStat.objects.create(
            match=self.match,
            player=self.lee,
            team=self.away,
            event_type=goals,
            value=2,
        )
        self.vote(self.alex, self.jo)
        self.vote(self.sam, self.lee)
        self.vote(self.jo, self.kim)
        self.vote(self.lee, self.kim)
        self.vote(self.max, self.alex)
        self.vote(self.kim, self.lee)
        # lee 2, kim 2, jo 1, alex 1: lee scored and kim didn't.
        winner = self.context(self.bench, self.after_close(), goals)["mvp_winner"]
        self.assertEqual(winner.player, self.lee)

    def test_then_by_name(self):
        for first, last, user in (("Zed", "Z", self.jo), ("Amy", "A", self.lee)):
            user.first_name, user.last_name = first, last
            user.save()
        self.vote(self.alex, self.jo)
        self.vote(self.sam, self.lee)
        self.vote(self.kim, self.max)
        winner = self.context(self.bench, self.after_close())["mvp_winner"]
        self.assertEqual(winner.player, self.lee)

    def test_votes_drop_when_an_appearance_goes(self):
        self.vote(self.alex, self.jo)
        self.vote(self.sam, self.jo)
        self.vote(self.kim, self.jo)
        MatchAppearance.objects.filter(player=self.kim).delete()
        self.assertEqual(self.context(self.bench, self.after_close()), {})

    def test_votes_for_a_teammate_do_not_count(self):
        # A player moved to the other side on a corrected sheet.
        self.vote(self.alex, self.jo)
        self.vote(self.sam, self.jo)
        self.vote(self.kim, self.jo)
        MatchAppearance.objects.filter(player=self.jo).update(team=self.home)
        self.assertEqual(self.context(self.bench, self.after_close()), {})


class ValidNomineeTests(MVPFixtures):
    def test_an_opponent_who_played(self):
        self.assertEqual(valid_nominee(self.match, self.alex, self.jo.pk), self.jo)

    def test_not_a_teammate_or_self(self):
        self.assertIsNone(valid_nominee(self.match, self.alex, self.sam.pk))
        self.assertIsNone(valid_nominee(self.match, self.alex, self.alex.pk))

    def test_not_someone_who_did_not_play(self):
        self.assertIsNone(valid_nominee(self.match, self.jo, self.bench.pk))

    def test_not_for_a_voter_who_did_not_play(self):
        self.assertIsNone(valid_nominee(self.match, self.bench, self.jo.pk))


class VoteViewTests(MVPFixtures):
    def url(self):
        return reverse("matches:vote_mvp", args=[self.match.pk])

    def post(self, user, nominee):
        self.client.force_login(user)
        pk = nominee.pk if hasattr(nominee, "pk") else nominee
        return self.client.post(self.url(), {"nominee": pk})

    def back(self):
        return reverse("matches:detail", args=[self.match.pk]) + "#mvp"

    def test_player_votes_for_an_opponent(self):
        response = self.post(self.alex, self.jo)
        self.assertRedirects(response, self.back(), fetch_redirect_response=False)
        vote = MVPVote.objects.get()
        self.assertEqual((vote.voter, vote.nominee), (self.alex, self.jo))

    def test_a_new_vote_replaces_the_old_one(self):
        self.post(self.alex, self.jo)
        self.post(self.alex, self.lee)
        self.assertEqual(MVPVote.objects.get().nominee, self.lee)

    def test_teammates_self_and_benched_players_are_refused(self):
        for nominee in (self.sam, self.alex, self.bench, "x", ""):
            response = self.post(self.alex, nominee)
            self.assertRedirects(response, self.back(), fetch_redirect_response=False)
        self.assertFalse(MVPVote.objects.exists())

    def test_players_who_did_not_play_get_403(self):
        self.assertEqual(self.post(self.bench, self.jo).status_code, 403)
        self.assertEqual(self.post(make_user("viewer"), self.jo).status_code, 403)
        self.assertFalse(MVPVote.objects.exists())

    def test_closed_after_the_window(self):
        end = timezone.now() - VOTE_WINDOW - HOUR
        Match.objects.filter(pk=self.match.pk).update(starts_at=end - HOUR, ends_at=end)
        response = self.post(self.alex, self.jo)
        self.assertRedirects(response, self.back(), fetch_redirect_response=False)
        self.assertFalse(MVPVote.objects.exists())

    def test_closed_without_a_result(self):
        Match.objects.filter(pk=self.match.pk).update(home_score=None, away_score=None)
        self.post(self.alex, self.jo)
        self.assertFalse(MVPVote.objects.exists())

    def test_needs_post_and_sign_in(self):
        self.client.force_login(self.alex)
        self.assertEqual(self.client.get(self.url()).status_code, 405)
        self.client.logout()
        response = self.client.post(self.url(), {"nominee": self.jo.pk})
        self.assertEqual(response.status_code, 302)
        self.assertIn("login", response["Location"])

    def test_draft_season_matches_are_404(self):
        Season.objects.filter(pk=self.season.pk).update(state=SeasonState.DRAFT)
        self.assertEqual(self.post(self.alex, self.jo).status_code, 404)


class MatchPageTests(MVPFixtures):
    def page(self, user):
        self.client.force_login(user)
        return self.client.get(reverse("matches:detail", args=[self.match.pk]))

    def test_players_who_played_see_the_ballot(self):
        response = self.page(self.alex)
        self.assertContains(response, 'id="mvp"')
        self.assertContains(response, "Best player on Bobcats")
        self.assertContains(response, reverse("matches:vote_mvp", args=[self.match.pk]))
        # Only the MVP card: the Kudos card lists the teammates.
        html = response.content.decode()
        start = html.index('id="mvp"')
        end = html.index("</form>", start)
        card = html[start:end]
        self.assertIn(f'<option value="{self.jo.pk}">', card)
        self.assertNotIn(f'<option value="{self.sam.pk}"', card)

    def test_the_current_vote_is_selected(self):
        self.vote(self.alex, self.lee)
        response = self.page(self.alex)
        self.assertContains(response, f'<option value="{self.lee.pk}" selected>')
        self.assertContains(response, "Change vote")

    def test_others_see_nothing_while_voting_is_open(self):
        for voter in (self.alex, self.sam, self.kim):
            self.vote(voter, self.jo)
        self.assertNotContains(self.page(self.bench), 'id="mvp"')

    def test_everyone_sees_the_winner_after_close_and_no_counts(self):
        end = timezone.now() - VOTE_WINDOW - HOUR
        Match.objects.filter(pk=self.match.pk).update(starts_at=end - HOUR, ends_at=end)
        self.jo.first_name, self.jo.last_name = "Jordan", "Oak"
        self.jo.save()
        for voter in (self.alex, self.sam, self.kim):
            self.vote(voter, self.jo)
        response = self.page(make_user("viewer"))
        self.assertContains(response, 'id="mvp"')
        self.assertContains(response, "Jordan Oak")
        self.assertContains(response, reverse("profiles:detail", args=[self.jo.pk]))
        self.assertNotContains(response, "3 votes")
        self.assertNotContains(response, "matches/%d/mvp/" % self.match.pk)

    def test_no_card_after_close_without_enough_votes(self):
        end = timezone.now() - VOTE_WINDOW - HOUR
        Match.objects.filter(pk=self.match.pk).update(starts_at=end - HOUR, ends_at=end)
        self.vote(self.alex, self.jo)
        self.assertNotContains(self.page(self.alex), 'id="mvp"')
