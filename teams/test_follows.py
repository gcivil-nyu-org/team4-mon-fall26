"""Follow a team and get its results (#372)."""

from django.db import IntegrityError, transaction

from matches.tests import MatchFixtures, make_user

from .models import TeamFollow


class FollowFixtures(MatchFixtures):
    def setUp(self):
        self.fan = make_user("fan")


class TeamFollowModelTests(FollowFixtures):
    def test_one_follow_per_user_per_team(self):
        TeamFollow.objects.create(team=self.home, user=self.fan)
        with self.assertRaises(IntegrityError), transaction.atomic():
            TeamFollow.objects.create(team=self.home, user=self.fan)

    def test_str(self):
        follow = TeamFollow.objects.create(team=self.home, user=self.fan)
        self.assertIn("follows Violets", str(follow))
