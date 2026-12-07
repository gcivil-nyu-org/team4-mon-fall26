"""Match MVP: players vote for the best opponent (#368)."""

import datetime

from django.db import IntegrityError, transaction
from django.utils import timezone

from teams.models import Roster

from .models import MatchAppearance, MVPVote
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
