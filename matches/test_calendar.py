"""Calendar export: the .ics text and the download."""

import datetime

from django.urls import reverse
from django.utils import timezone

from teams.models import Roster

from .calendar import _escape, _fold, match_calendar
from .models import Match
from .tests import MatchFixtures, make_user

URL = reverse("matches:calendar")
DAY = datetime.timedelta(days=1)


class CalendarTextTests(MatchFixtures):
    def test_escape(self):
        self.assertEqual(_escape("a,b;c\\d\ne"), "a\\,b\\;c\\\\d\\ne")

    def test_fold_long_lines_at_75_octets(self):
        line = "SUMMARY:" + "é" * 60
        folded = _fold(line)
        parts = folded.split("\r\n ")
        self.assertGreater(len(parts), 1)
        self.assertTrue(all(len(p.encode("utf-8")) <= 75 for p in parts))
        self.assertEqual("".join(parts), line)
        self.assertEqual(_fold("SHORT:1"), "SHORT:1")

    def test_one_event_per_match_in_utc(self):
        self.field.address = "353 W 12th St, New York"
        self.field.save()
        match = self.build()
        match.save()
        text = match_calendar([match], "playnyu.test", now=match.starts_at)
        self.assertTrue(text.startswith("BEGIN:VCALENDAR\r\nVERSION:2.0\r\n"))
        self.assertTrue(text.endswith("END:VCALENDAR\r\n"))
        self.assertIn(f"UID:match-{match.pk}@playnyu.test", text)
        self.assertIn("DTSTART:20261110T230000Z", text)  # 18:00 New York.
        self.assertIn("DTEND:20261111T010000Z", text)
        self.assertIn("SUMMARY:Violets vs Bobcats", text)
        self.assertIn("LOCATION:Pier 40\\, 353 W 12th St\\, New York", text)
        self.assertIn("DESCRIPTION:Soccer · PlayNYU", text)

    def test_cancelled_matches_are_left_out(self):
        match = self.build(status=Match.Status.CANCELLED)
        match.save()
        self.assertNotIn("BEGIN:VEVENT", match_calendar([match], "x"))


class DownloadTests(MatchFixtures):
    def setUp(self):
        self.alex = make_user("alex")
        Roster.objects.create(team=self.home, player=self.alex)
        now = timezone.now()
        self.upcoming = self.build(starts_at=now + DAY, ends_at=now + DAY * 1.1)
        self.upcoming.save()
        self.past = self.build(starts_at=now - DAY * 2, ends_at=now - DAY * 1.9)
        self.past.save()

    def test_anonymous_redirects_to_login(self):
        response = self.client.get(URL)
        self.assertEqual(response.status_code, 302)

    def test_download_has_the_players_upcoming_matches(self):
        self.client.force_login(self.alex)
        response = self.client.get(URL)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/calendar; charset=utf-8")
        self.assertIn("playnyu-matches.ics", response["Content-Disposition"])
        text = response.content.decode()
        self.assertIn(f"UID:match-{self.upcoming.pk}@", text)
        self.assertNotIn(f"UID:match-{self.past.pk}@", text)

    def test_no_teams_means_an_empty_calendar(self):
        self.client.force_login(make_user("fan"))
        text = self.client.get(URL).content.decode()
        self.assertIn("BEGIN:VCALENDAR", text)
        self.assertNotIn("BEGIN:VEVENT", text)

    def test_schedule_page_links_here(self):
        self.client.force_login(self.alex)
        response = self.client.get(reverse("matches:schedule"))
        self.assertContains(response, URL)
        self.assertContains(response, "Add to calendar")
