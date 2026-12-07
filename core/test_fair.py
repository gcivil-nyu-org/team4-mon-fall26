from base64 import b64decode
from datetime import date

from django.test import TestCase
from django.urls import reverse

from teams.models import Sport
from teams.season_rules import SeasonState
from teams.tests import make_season


class IntramuralFairTests(TestCase):
    def setUp(self):
        self.soccer = Sport.objects.create(name="Soccer")
        self.basketball = Sport.objects.create(name="Basketball")
        Sport.objects.create(name="Volleyball")
        self.open_season = make_season(name="Fall Soccer")
        self.open_season.sport = self.soccer
        self.open_season.registration_closes_on = date(2026, 8, 15)
        self.open_season.save()
        self.active_season = make_season(
            name="Spring Basketball", state=SeasonState.ACTIVE
        )
        self.active_season.sport = self.basketball
        self.active_season.save()
        self.draft_season = make_season(name="Draft", state=SeasonState.DRAFT)
        self.draft_season.sport = self.soccer
        self.draft_season.save()
        self.closed_season = make_season(name="Closed", state=SeasonState.CLOSED)
        self.closed_season.sport = self.soccer
        self.closed_season.save()
        self.url = reverse("core:fair")

    def test_anonymous_page_lists_only_seasons_accepting_requests(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Fall Soccer")
        self.assertContains(response, "Spring Basketball")
        self.assertContains(response, "Draft", count=0)
        self.assertNotContains(response, "Closed")
        self.assertContains(response, "No seasons are accepting requests right now.")
        self.assertContains(response, "Registration closes Aug 15, 2026.")
        self.assertContains(response, "Free-agent placement is open.")

    def test_season_links_use_the_existing_free_agent_flow(self):
        response = self.client.get(self.url)
        expected = f'{reverse("teams:free_agent_pool")}?season={self.open_season.pk}'
        self.assertContains(response, f'href="{expected}"')
        self.assertContains(response, "Join the free-agent pool")

    def test_all_sport_season_uses_its_own_section(self):
        all_sports = make_season(name="All-sport league")

        response = self.client.get(self.url)

        self.assertContains(response, "All-sport leagues")
        self.assertContains(response, "All-sport league")
        self.assertContains(
            response,
            f'href="{reverse("teams:free_agent_pool")}?season={all_sports.pk}"',
        )

    def test_anonymous_join_redirects_through_login_with_season_preserved(self):
        response = self.client.get(
            reverse("teams:free_agent_pool"), {"season": self.open_season.pk}
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(reverse("login")))
        self.assertIn(f"season%3D{self.open_season.pk}", response.url)

    def test_qr_code_and_visible_link_use_the_current_host(self):
        response = self.client.get(self.url, HTTP_HOST="testserver")

        fair_url = f"http://testserver{self.url}"
        self.assertEqual(response.context["fair_url"], fair_url)
        self.assertContains(response, fair_url)
        self.assertContains(
            response,
            'alt="QR code linking to the PlayNYU intramural fair"',
        )
        svg = b64decode(response.context["qr_data_uri"].split(",", 1)[1])
        self.assertIn(b"<svg", svg)

    def test_empty_state_when_no_season_accepts_requests(self):
        self.open_season.state = SeasonState.CLOSED
        self.open_season.save()
        self.active_season.state = SeasonState.CLOSED
        self.active_season.save()

        response = self.client.get(self.url)

        self.assertContains(response, "No free-agent seasons are open right now")
        self.assertNotContains(response, "Join the free-agent pool")
