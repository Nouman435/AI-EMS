from django.core.management.base import BaseCommand

from apps.performance.services import send_review_reminders


class Command(BaseCommand):
    help = "Notify managers when a review cycle ends soon and reviews are outstanding (schedule daily via cron)."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=3)

    def handle(self, *args, **opts):
        n = send_review_reminders(opts["days"])
        self.stdout.write(self.style.SUCCESS(f"Sent {n} reminder(s)."))
