"""Follow a team and get its results (#372)."""

from django.db import IntegrityError, transaction
from django.urls import reverse

from matches.tests import MatchFixtures, make_user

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
