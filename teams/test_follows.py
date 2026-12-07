"""Follow a team and get its results (#372)."""

from django.db import IntegrityError, transaction
from django.urls import reverse

from matches.models import Match
from matches.tests import MatchFixtures, make_user
from notifications.models import Notification
from notifications.signals import muted, score_recorded

from .models import Roster, Season, TeamFollow
from .season_rules import SeasonState


class FollowFixtures(MatchFixtures):
    def setUp(self):
        self.fan = make_user("fan")
        self.member = make_user("member")
        Roster.objects.create(team=self.home, player=self.member)

    def follow(self, user, team=None):
        self.client.force_login(user)
        return self.client.post(reverse("teams:follow", args=[(team or self.home).pk]))


class TeamFollowModelTests(FollowFixtures):
    def test_one_follow_per_user_per_team(self):
        TeamFollow.objects.create(team=self.home, user=self.fan)
        with self.assertRaises(IntegrityError), transaction.atomic():
            TeamFollow.objects.create(team=self.home, user=self.fan)

    def test_str(self):
        follow = TeamFollow.objects.create(team=self.home, user=self.fan)
        self.assertIn("follows Violets", str(follow))


class ToggleFollowTests(FollowFixtures):
    def test_follow_then_unfollow(self):
        response = self.follow(self.fan)
        self.assertRedirects(
            response,
            reverse("teams:detail", args=[self.home.pk]),
            fetch_redirect_response=False,
        )
        self.assertTrue(TeamFollow.objects.filter(team=self.home, user=self.fan))
        self.follow(self.fan)
        self.assertFalse(TeamFollow.objects.exists())

    def test_members_and_the_captain_do_not_follow(self):
        self.follow(self.member)
        self.follow(self.player)  # The captain of every fixture team.
        self.assertFalse(TeamFollow.objects.exists())

    def test_draft_season_teams_are_404(self):
        Season.objects.filter(pk=self.season.pk).update(state=SeasonState.DRAFT)
        self.assertEqual(self.follow(self.fan).status_code, 404)

    def test_needs_post_and_sign_in(self):
        url = reverse("teams:follow", args=[self.home.pk])
        self.client.force_login(self.fan)
        self.assertEqual(self.client.get(url).status_code, 405)
        self.client.logout()
        self.assertIn("login", self.client.post(url)["Location"])


class TeamPageTests(FollowFixtures):
    def page(self, user):
        self.client.force_login(user)
        return self.client.get(reverse("teams:detail", args=[self.home.pk]))

    def test_non_members_get_a_follow_button(self):
        response = self.page(self.fan)
        self.assertContains(response, reverse("teams:follow", args=[self.home.pk]))
        self.assertContains(response, 'aria-pressed="false"')
        self.assertContains(response, "Follow</button>")

    def test_followers_see_following(self):
        TeamFollow.objects.create(team=self.home, user=self.fan)
        response = self.page(self.fan)
        self.assertContains(response, "Following</button>")
        self.assertContains(response, 'aria-pressed="true"')

    def test_members_get_no_button(self):
        for user in (self.member, self.player):
            response = self.page(user)
            self.assertNotContains(
                response, reverse("teams:follow", args=[self.home.pk])
            )

    def test_shows_the_count_never_the_names(self):
        self.fan.first_name, self.fan.last_name = "Fiona", "Fanning"
        self.fan.save()
        TeamFollow.objects.create(team=self.home, user=self.fan)
        TeamFollow.objects.create(team=self.home, user=make_user("other"))
        response = self.page(self.member)
        self.assertContains(
            response,
            '<dt class="col-5 fw-normal text-secondary">Followers</dt>'
            '<dd class="col-7 pn-num">2</dd>',
            html=False,
        )
        self.assertNotContains(response, "Fiona")


class ResultNotificationTests(FollowFixtures):
    def setUp(self):
        super().setUp()
        self.match = self.build()
        self.match.save()
        Notification.objects.all().delete()

    def score(self, home=2, away=1):
        self.match.home_score, self.match.away_score = home, away
        self.match.save()

    def test_followers_get_the_final_score_and_the_match_page(self):
        TeamFollow.objects.create(team=self.away, user=self.fan)
        self.score()
        notice = Notification.objects.get(recipient=self.fan)
        self.assertEqual(notice.verb, "Final score: Violets 2 – 1 Bobcats")
        self.assertEqual(notice.link, reverse("matches:detail", args=[self.match.pk]))

    def test_members_who_follow_get_one_notice(self):
        TeamFollow.objects.create(team=self.away, user=self.member)
        self.score()
        self.assertEqual(Notification.objects.filter(recipient=self.member).count(), 1)

    def test_only_the_first_result_notifies(self):
        TeamFollow.objects.create(team=self.home, user=self.fan)
        self.score()
        self.score(3, 1)
        self.assertEqual(Notification.objects.filter(recipient=self.fan).count(), 1)

    def test_other_teams_followers_hear_nothing(self):
        TeamFollow.objects.create(team=self.hoops_team, user=self.fan)
        self.score()
        self.assertFalse(Notification.objects.filter(recipient=self.fan).exists())

    def test_seed_scripts_notify_nobody(self):
        TeamFollow.objects.create(team=self.home, user=self.fan)
        with muted():
            self.score()
        self.assertFalse(Notification.objects.exists())

    def test_the_score_signal_reaches_followers(self):
        TeamFollow.objects.create(team=self.home, user=self.fan)
        score_recorded.send(sender=Match, match=self.match, home_score=1, away_score=0)
        self.assertTrue(Notification.objects.filter(recipient=self.fan).exists())


class DirectoryFilterTests(FollowFixtures):
    def directory(self, **params):
        self.client.force_login(self.fan)
        return self.client.get(reverse("teams:directory"), params)

    def names(self, response):
        return [row["team"].name for row in response.context["rows"]]

    def test_following_shows_only_followed_teams(self):
        TeamFollow.objects.create(team=self.away, user=self.fan)
        response = self.directory(following="1")
        self.assertEqual(self.names(response), ["Bobcats"])
        self.assertContains(response, 'name="following" value="1" checked')
        self.assertEqual(response.context["querystring"], "following=1")

    def test_off_by_default(self):
        TeamFollow.objects.create(team=self.away, user=self.fan)
        self.assertIn("Violets", self.names(self.directory()))

    def test_empty_state_when_following_nothing(self):
        response = self.directory(following="1")
        self.assertContains(response, "You don't follow any teams yet")

    def test_combines_with_other_filters(self):
        TeamFollow.objects.create(team=self.away, user=self.fan)
        response = self.directory(following="1", q="Viol")
        self.assertEqual(self.names(response), [])
        self.assertContains(response, "No teams match these filters")
