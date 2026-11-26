"""Management command to retry failed Viber manager notifications."""

from django.core.management.base import BaseCommand
from notifications.services import retry_failed_viber_notifications


class Command(BaseCommand):
    help = 'Retry failed Viber manager notifications.'

    def handle(self, *args, **options):
        res = retry_failed_viber_notifications()
        self.stdout.write(self.style.SUCCESS(f"Retried {res['retried']} notification(s); succeeded={res['succeeded']}."))
