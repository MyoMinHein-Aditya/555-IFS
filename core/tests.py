from django.test import SimpleTestCase

from core.exceptions import ValidationError
from core.myanmar import city_my, normalize_mm_phone, phones_match, to_ascii_digits, township_my


class MyanmarPhoneTests(SimpleTestCase):
    def test_accepts_common_local_formats(self):
        for raw in ['09123456789', '09 123 456 789', '09-123-456-789', '+959123456789',
                    '959123456789', '00959123456789', '9123456789', '၀၉၁၂၃၄၅၆၇၈၉']:
            with self.subTest(raw=raw):
                self.assertEqual(normalize_mm_phone(raw), '09123456789')

    def test_rejects_invalid_numbers_with_bilingual_message(self):
        for raw in ['', 'abc', '12345', '0912345678901234']:
            with self.subTest(raw=raw), self.assertRaises(ValidationError) as ctx:
                normalize_mm_phone(raw)
            self.assertIn('ဖုန်းနံပါတ်', ctx.exception.message)

    def test_optional_blank_phone(self):
        self.assertEqual(normalize_mm_phone('  ', required=False), '')

    def test_phones_match_across_formats(self):
        self.assertTrue(phones_match('+95 9 123 456 789', '09123456789'))
        self.assertTrue(phones_match('၀၉၁၂၃၄၅၆၇၈၉', '+959123456789'))
        self.assertFalse(phones_match('09123456789', '09123456780'))
        self.assertFalse(phones_match('', ''))

    def test_burmese_digits(self):
        self.assertEqual(to_ascii_digits('၂၆,၀၀၀'), '26,000')


class MyanmarPlaceNameTests(SimpleTestCase):
    def test_township_and_city_lookup_is_forgiving(self):
        self.assertEqual(township_my('Sanchaung'), 'စမ်းချောင်း')
        self.assertEqual(township_my(' north okkalapa '), 'မြောက်ဥက္ကလာပ')
        self.assertEqual(city_my('Pyin Oo Lwin'), 'ပြင်ဦးလွင်')
        self.assertEqual(township_my('Atlantis'), '')
