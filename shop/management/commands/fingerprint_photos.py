from django.core.management.base import BaseCommand

from shop.models import Product, ProductImage
from shop.visual_search import fingerprint


class Command(BaseCommand):
    help = 'Prepare existing product photos for search by photo.'

    def add_arguments(self, parser):
        parser.add_argument('--all', action='store_true', help='Redo photos that already have a fingerprint.')

    def handle(self, *args, **options):
        done = failed = 0
        for model in (Product, ProductImage):
            rows = model.objects.exclude(image='').exclude(image__isnull=True)
            if not options['all']:
                rows = rows.filter(fingerprint='')
            for row in rows.iterator():
                try:
                    with row.image.open('rb') as handle:
                        value = fingerprint(handle)
                except OSError:
                    value = ''
                if value:
                    model.objects.filter(pk=row.pk).update(fingerprint=value)
                    done += 1
                else:
                    failed += 1
                    self.stderr.write(f'Could not read {row.image.name}')
        self.stdout.write(f'{done} photo(s) ready, {failed} could not be read.')
