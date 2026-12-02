"""Match availability (RSVP): who answers, who sees what, and when it closes."""

import datetime

from django.urls import reverse
from django.utils import timezone

from teams.models import Roster, Season
from teams.season_rules import SeasonState

from .availability import availability_context
from .models import Match, MatchAvailability
from .tests import MatchFixtures, make_user

DAY = datetime.timedelta(days=1)


class AvailabilityFixtures(MatchFixtures):
    def setUp(self):
        start = timezone.now() + DAY
        self.match = self.build(starts_at=start, ends_at=start + DAY / 12)
        self.match.save()
        self.alex = make_user("alex")
        self.sam = make_user("sam")
        self.jo = make_user("jo")
        Roster.objects.create(team=self.home, player=self.alex)
        Roster.objects.create(team=self.home, player=self.sam)
        Roster.objects.create(team=self.away, player=self.jo)

    def url(self, match=None):
        return reverse("matches:set_availability", args=[(match or self.match).pk])

    def answer(self, user, status, match=None):
        self.client.force_login(user)
        return self.client.post(self.url(match), {"status": status})

    def detail(self, user, match=None):
        self.client.force_login(user)
        return self.client.get(
            reverse("matches:detail", args=[(match or self.match).pk])
        )

    def load(self, match=None):
        return Match.objects.select_related(
            "season", "home_team__sport", "away_team__sport"
        ).get(pk=(match or self.match).pk)

    def context(self, user, match=None):
        return availability_context(self.load(match), user)

    def card(self, response):
        """The Availability card's HTML only."""
        html = response.content.decode()
        start = html.index('id="availability"')
        end = html.index("</dl>", start)
        return html[start:end]


class AnswerTests(AvailabilityFixtures):
    def test_roster_player_answers(self):
        response = self.answer(self.alex, "going")
        self.assertRedirects(
            response,
            reverse("matches:detail", args=[self.match.pk]) + "#availability",
            fetch_redirect_response=False,
        )
        answer = MatchAvailability.objects.get()
        self.assertEqual(
            (answer.player, answer.team, answer.status),
            (self.alex, self.home, "going"),
        )

    def test_a_new_answer_replaces_the_old_one(self):
        self.answer(self.alex, "going")
        self.answer(self.alex, "not_going")
        self.assertEqual(MatchAvailability.objects.get().status, "not_going")

    def test_away_players_answer_for_their_team(self):
        self.answer(self.jo, "maybe")
        self.assertEqual(MatchAvailability.objects.get().team, self.away)

    def test_players_off_both_rosters_cannot_answer(self):
        response = self.answer(make_user("stranger"), "going")
        self.assertEqual(response.status_code, 403)
        self.assertFalse(MatchAvailability.objects.exists())

    def test_unknown_status_is_rejected(self):
        response = self.answer(self.alex, "yes please")
        self.assertEqual(response.status_code, 302)
        self.assertFalse(MatchAvailability.objects.exists())

    def test_answers_close_when_the_match_starts(self):
        now = timezone.now()
        Match.objects.filter(pk=self.match.pk).update(
            starts_at=now - DAY / 24, ends_at=now + DAY / 24
        )
        self.answer(self.alex, "going")
        self.assertFalse(MatchAvailability.objects.exists())

    def test_cancelled_matches_take_no_answers(self):
        Match.objects.filter(pk=self.match.pk).update(status="cancelled")
        self.answer(self.alex, "going")
        self.assertFalse(MatchAvailability.objects.exists())

    def test_needs_post_and_login(self):
        self.assertEqual(
            self.client.post(self.url(), {"status": "going"}).status_code, 302
        )
        self.client.force_login(self.alex)
        self.assertEqual(self.client.get(self.url()).status_code, 405)

    def test_draft_season_matches_are_404_for_players(self):
        draft = Season.objects.create(
            name="Draft", start_date=datetime.date(2027, 3, 1), state=SeasonState.DRAFT
        )
        match = self.build(
            season=draft, starts_at=self.match.starts_at, ends_at=self.match.ends_at
        )
        match.save()
        self.assertEqual(self.answer(self.alex, "going", match).status_code, 404)


class WhoSeesWhatTests(AvailabilityFixtures):
    def test_player_sees_only_their_own_team(self):
        MatchAvailability.objects.create(
            match=self.match, player=self.jo, team=self.away, status="going"
        )
        ctx = self.context(self.alex)
        self.assertEqual(ctx["availability_team"], self.home)
        self.assertEqual([s.team for s in ctx["availability_summaries"]], [self.home])

    def test_summary_groups_the_roster(self):
        MatchAvailability.objects.create(
            match=self.match, player=self.alex, team=self.home, status="going"
        )
        summary = self.context(self.sam)["availability_summaries"][0]
        self.assertEqual(summary.going, [self.alex])
        self.assertEqual(summary.no_answer, [self.sam])
        self.assertEqual(summary.roster_size, 2)

    def test_cant_go_is_a_count_only(self):
        self.alex.first_name, self.alex.last_name = "Alex", "Lee"
        self.alex.save()
        MatchAvailability.objects.create(
            match=self.match, player=self.alex, team=self.home, status="not_going"
        )
        summary = self.context(self.sam)["availability_summaries"][0]
        self.assertEqual(summary.not_going, 1)
        card = self.card(self.detail(self.sam))
        self.assertIn("0 of 2 going", card)
        self.assertNotIn("Alex Lee", card)

    def test_league_admins_see_both_teams_without_a_form(self):
        ctx = self.context(self.admin)
        self.assertIsNone(ctx["availability_team"])
        self.assertEqual(
            [s.team for s in ctx["availability_summaries"]], [self.home, self.away]
        )
        response = self.detail(self.admin)
        self.assertContains(response, 'id="availability"')
        self.assertNotContains(response, self.url())

    def test_others_see_nothing(self):
        self.assertEqual(self.context(make_user("stranger")), {})
        self.assertNotContains(self.detail(make_user("other")), 'id="availability"')

    def test_nothing_after_the_start_or_when_cancelled(self):
        Match.objects.filter(pk=self.match.pk).update(status="cancelled")
        self.assertEqual(self.context(self.alex), {})
        now = timezone.now()
        Match.objects.filter(pk=self.match.pk).update(
            status="scheduled", starts_at=now - DAY, ends_at=now - DAY / 2
        )
        self.assertEqual(self.context(self.alex), {})

    def test_answers_from_players_who_left_are_ignored(self):
        MatchAvailability.objects.create(
            match=self.match, player=self.sam, team=self.home, status="going"
        )
        Roster.objects.filter(player=self.sam).delete()
        summary = self.context(self.alex)["availability_summaries"][0]
        self.assertEqual(summary.going, [])
        self.assertEqual(summary.roster_size, 1)

    def test_page_shows_the_form_and_the_current_answer(self):
        MatchAvailability.objects.create(
            match=self.match, player=self.alex, team=self.home, status="maybe"
        )
        response = self.detail(self.alex)
        self.assertContains(response, "Are you playing for Violets?")
        self.assertContains(response, self.url())
        self.assertContains(response, 'value="maybe" aria-pressed="true"')
        self.assertContains(response, "Only your team and League Admins see answers.")

    def test_query_count_is_fixed(self):
        match = self.load()
        with self.assertNumQueries(3):
            availability_context(match, self.alex)
        for i in range(8):
            Roster.objects.create(team=self.home, player=make_user(f"fan{i}"))
        MatchAvailability.objects.create(
            match=self.match, player=self.alex, team=self.home, status="going"
        )
        match = self.load()
        with self.assertNumQueries(3):
            ctx = availability_context(match, self.alex)
            [p.username for s in ctx["availability_summaries"] for p in s.no_answer]
