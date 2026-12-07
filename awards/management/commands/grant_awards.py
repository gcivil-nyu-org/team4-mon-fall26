import datetime

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from awards.grant import sync_awards


class Command(BaseCommand):
    help = (
        "Give players the badges their results earn and remove ones a score "
        "correction took away. Safe to run again: it changes only what differs."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run", action="store_true", help="List changes, save nothing."
        )
        parser.add_argument(
            "--today",
            help="The date to treat as today, YYYY-MM-DD (for notifications).",
        )
        parser.add_argument(
            "--no-notify",
            action="store_true",
            help="Save awards without notifications.",
        )

    def handle(self, *args, dry_run=False, today=None, no_notify=False, **options):
        if today:
            try:
                today = datetime.date.fromisoformat(today)
            except ValueError as error:
                raise CommandError("--today must be YYYY-MM-DD.") from error
        else:
            today = timezone.localdate()
        added, removed = sync_awards(today, dry_run=dry_run, notify=not no_notify)
        prefix = "Would add" if dry_run else "Added"
        self.stdout.write(f"{prefix} {len(added)} award(s).")
        for award in added:
            self.stdout.write(f"  + {award.code} for user {award.player_id}")
        prefix = "Would remove" if dry_run else "Removed"
        self.stdout.write(f"{prefix} {len(removed)} award(s).")
        for award in removed:
            self.stdout.write(f"  - {award.code} for user {award.player_id}")
