"""Management command to expire unpaid pending-payment orders and release reserved stock."""

from django.core.management.base import BaseCommand
from orders.services import expire_pending_reservations


class Command(BaseCommand):
    help = 'Release expired stock reservations for unpaid pending-payment orders.'

    def handle(self, *args, **options):
        count = expire_pending_reservations()
        self.stdout.write(self.style.SUCCESS(f'Expired {count} pending-payment order reservation(s).'))
