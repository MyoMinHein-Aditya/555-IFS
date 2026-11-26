"""Management command to seed RBAC roles/permissions, StoreSettings, TaxConfiguration, and Myanmar delivery zones."""

from decimal import Decimal
from django.core.management.base import BaseCommand

from accounts.rbac import seed_rbac
from branches.services import seed_official_branches
from core.models import StoreSettings, TaxConfiguration
from shipping.models import DeliveryZone


class Command(BaseCommand):
    help = 'Seed RBAC roles, permissions, official branches, StoreSettings, TaxConfiguration, and Myanmar delivery zones.'

    def handle(self, *args, **options):
        seed_rbac()
        seed_official_branches()
        StoreSettings.get_solo()
        TaxConfiguration.objects.get_or_create(
            code='MM_CT_0',
            defaults={'name': 'Standard Exempt / Inclusive (0%)', 'rate_percent': Decimal('0.00'), 'is_default': True, 'is_active': True},
        )
        TaxConfiguration.objects.get_or_create(
            code='MM_CT_5',
            defaults={'name': 'Myanmar Commercial Tax (5%)', 'rate_percent': Decimal('5.00'), 'is_default': False, 'is_active': True},
        )

        zones = [
            ('Pabedan', 'Yangon', 'Yangon Region', '11141', '2000.00', 1, 2, True),
            ('Latha', 'Yangon', 'Yangon Region', '11131', '2000.00', 1, 2, True),
            ('Kyauktada', 'Yangon', 'Yangon Region', '11182', '2000.00', 1, 2, True),
            ('Bahan', 'Yangon', 'Yangon Region', '11201', '2000.00', 1, 2, True),
            ('Sanchaung', 'Yangon', 'Yangon Region', '11111', '2000.00', 1, 2, True),
            ('Yankin', 'Yangon', 'Yangon Region', '11081', '2500.00', 1, 2, True),
            ('Hlaing', 'Yangon', 'Yangon Region', '11051', '2500.00', 1, 2, True),
            ('Thingangyun', 'Yangon', 'Yangon Region', '11071', '2500.00', 1, 2, True),
            ('Chanayethazan', 'Mandalay', 'Mandalay Region', '05021', '3500.00', 2, 4, True),
            ('Zabuthiri', 'Naypyidaw', 'Naypyidaw Union Territory', '15011', '3500.00', 2, 4, True),
        ]
        for township, city, region, postal, fee, dmin, dmax, cod in zones:
            DeliveryZone.objects.get_or_create(
                township=township,
                city=city,
                defaults={
                    'region': region,
                    'postal_code': postal,
                    'base_fee': Decimal(fee),
                    'estimated_days_min': dmin,
                    'estimated_days_max': dmax,
                    'cod_available': cod,
                    'is_serviceable': True,
                },
            )
        self.stdout.write(self.style.SUCCESS('Successfully seeded RBAC, StoreSettings, TaxConfiguration, and DeliveryZones.'))
