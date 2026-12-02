"""Fill Burmese names for the store's standard categories (only where still blank)."""

from django.db import migrations

CATEGORY_NAMES_MY = {
    'kurti': 'ကူတီ',
    'mhendi': 'မဟန္ဒီ (ဂျင်ပန်း)',
    'puja-essentials': 'ပူဇော်ပွဲ ပစ္စည်းများ',
    'sarees-traditional-wear': 'ဆာရီနှင့် ရိုးရာဝတ်စုံ',
    'traditional-jewelry': 'ရိုးရာ လက်ဝတ်ရတနာ',
}


def seed(apps, schema_editor):
    Category = apps.get_model('shop', 'Category')
    for cat in Category.objects.filter(name_my=''):
        name_my = CATEGORY_NAMES_MY.get((cat.slug or '').lower())
        if name_my:
            cat.name_my = name_my
            cat.save(update_fields=['name_my'])


class Migration(migrations.Migration):
    dependencies = [('shop', '0005_burmese_names')]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
