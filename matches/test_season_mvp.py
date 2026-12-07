"""Season MVP: the most Match MVP awards in a season (#376)."""

import datetime

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from profiles.models import PlayerProfile
from teams.models import EventType, Roster

from .models import Match, MatchAppearance, MVPVote, PlayerStat
from .mvp import VOTE_WINDOW, season_mvps
from .tests import MatchFixtures, make_user

HOUR = datetime.timedelta(hours=1)
DAY = datetime.timedelta(days=1)


class SeasonMVPTests(MatchFixtures):
    def setUp(self):
        self.violets = [self.player_on(self.home, n) for n in ("alex", "sam", "kim")]
        self.bobcats = [self.player_on(self.away, n) for n in ("jo", "lee", "max")]
        self.days = 0

    def player_on(self, team, name):
        user = make_user(name)
        Roster.objects.create(team=team, player=user)
        return user

    def closed_match(self, votes, closed=True):
        """A finished match with every player appearing and these votes.

        votes: [(voter, nominee)]. closed=False leaves its vote open.
        """
        self.days += 1
        end = timezone.now() - (VOTE_WINDOW + self.days * DAY if closed else HOUR)
        match = Match.objects.create(
            season=self.season,
            home_team=self.home,
            away_team=self.away,
            facility=self.field,
            starts_at=end - HOUR,
            ends_at=end,
            home_score=1,
            away_score=0,
        )
        for team, players in ((self.home, self.violets), (self.away, self.bobcats)):
            for player in players:
                MatchAppearance.objects.create(match=match, player=player, team=team)
        for voter, nominee in votes:
            MVPVote.objects.create(match=match, voter=voter, nominee=nominee)
        return match

    def sweep(self, nominee, closed=True):
        """All three opponents vote for nominee."""
        voters = self.bobcats if nominee in self.violets else self.violets
        return self.closed_match([(v, nominee) for v in voters], closed)

    def test_most_match_mvps_wins(self):
        alex, jo = self.violets[0], self.bobcats[0]
        self.sweep(alex)
        self.sweep(alex)
        self.sweep(jo)
        rows = season_mvps(self.season)
        self.assertEqual(
            [(r.player, r.team, r.awards) for r in rows], [(alex, self.home, 2)]
        )

    def test_ties_share_it(self):
        alex, jo = self.violets[0], self.bobcats[0]
        alex.first_name, jo.first_name = "Alex", "Jo"
        alex.save()
        jo.save()
        self.sweep(alex)
        self.sweep(jo)
        self.assertEqual([r.player for r in season_mvps(self.season)], [alex, jo])

    def test_open_votes_and_thin_votes_do_not_count(self):
        alex = self.violets[0]
        self.sweep(alex, closed=False)
        self.closed_match([(self.bobcats[0], alex), (self.bobcats[1], alex)])
        self.assertEqual(season_mvps(self.season), [])

    def test_match_ties_use_the_scoring_stat(self):
        goals = EventType.objects.create(
            sport=self.soccer, name="Goals", is_scoring=True
        )
        alex, sam = self.violets[:2]
        jo, lee = self.bobcats[:2]
        # alex 2, jo 2 in one match: jo scored.
        match = self.closed_match([(jo, alex), (lee, alex), (alex, jo), (sam, jo)])
        PlayerStat.objects.create(
            match=match, player=jo, team=self.away, event_type=goals, value=1
        )
        self.assertEqual([r.player for r in season_mvps(self.season)], [jo])

    def test_opted_out_players_are_left_out(self):
        alex, jo = self.violets[0], self.bobcats[0]
        self.sweep(alex)
        self.sweep(alex)
        self.sweep(jo)
        PlayerProfile.objects.update_or_create(
            user=alex, defaults={"show_on_leaderboards": False}
        )
        self.assertEqual([r.player for r in season_mvps(self.season)], [jo])

    def test_query_count_is_fixed(self):
        EventType.objects.create(sport=self.soccer, name="Goals", is_scoring=True)
        for _ in range(2):
            self.sweep(self.violets[0])
        with self.assertNumQueries(8):
            season_mvps(self.season)
        for _ in range(4):
            self.sweep(self.bobcats[1])
        with self.assertNumQueries(8):
            season_mvps(self.season)


class AwardsPageTests(SeasonMVPTests):
    def page(self):
        self.client.force_login(self.violets[1])
        return self.client.get(reverse("matches:season_awards", args=[self.season.pk]))

    def test_shows_the_season_mvp_with_their_award_count(self):
        alex = self.violets[0]
        alex.first_name, alex.last_name = "Alex", "Lee"
        alex.save()
        self.sweep(alex)
        self.sweep(alex)
        response = self.page()
        self.assertContains(response, 'id="season-mvp"')
        self.assertContains(response, "Alex Lee")
        self.assertContains(response, "Match MVPs")
        self.assertEqual(response.context["season_mvps"][0].awards, 2)

    def test_empty_state(self):
        self.assertContains(self.page(), "No Match MVP yet")

    def test_query_count_does_not_grow(self):
        EventType.objects.create(sport=self.soccer, name="Goals", is_scoring=True)
        # Past the iron-player minimum, so that award's lookups run both times.
        for _ in range(5):
            self.sweep(self.violets[0])
        self.client.force_login(self.violets[1])
        url = reverse("matches:season_awards", args=[self.season.pk])
        with CaptureQueriesContext(connection) as small:
            self.client.get(url)
        for _ in range(5):
            self.sweep(self.bobcats[2])
        with self.assertNumQueries(len(small)):
            self.client.get(url)
