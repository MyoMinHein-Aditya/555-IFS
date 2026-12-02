"""Myanmar localisation helpers: phone numbers, Burmese digits, township/city names.

Single source of truth for anything Myanmar-specific that both the API and the
storefront need (checkout phone validation, guest order lookup, Burmese place
names for delivery addresses and manager notifications).
"""

from __future__ import annotations

import re

from .exceptions import ValidationError

_BURMESE_DIGITS = str.maketrans('၀၁၂၃၄၅၆၇၈၉', '0123456789')
_PHONE_STRIP_RE = re.compile(r'[\s\-().]')
_VALID_LOCAL_PHONE_RE = re.compile(r'^0[1-9]\d{5,9}$')

PHONE_ERROR_MESSAGE = (
    'Please enter a valid Myanmar phone number, e.g. 09 123 456 789. '
    '· မှန်ကန်သော ဖုန်းနံပါတ် ထည့်ပါ (ဥပမာ - ၀၉ ၁၂၃ ၄၅၆ ၇၈၉)။'
)


def to_ascii_digits(value: str) -> str:
    """Convert Burmese numerals (၀-၉) to ASCII digits; other characters are kept."""
    return (value or '').translate(_BURMESE_DIGITS)


def _canonical_phone(raw: str) -> str:
    """Best-effort canonical local form (09xxxxxxxx) without validating it."""
    value = _PHONE_STRIP_RE.sub('', to_ascii_digits(raw or '').strip())
    if value.startswith('+95'):
        value = '0' + value[3:]
    elif value.startswith('0095'):
        value = '0' + value[4:]
    elif value.startswith('95') and len(value) >= 10:
        value = '0' + value[2:]
    elif value.startswith('9') and 8 <= len(value) <= 10:
        # Customer dropped the leading zero ("9 123 456 789").
        value = '0' + value
    return value


def normalize_mm_phone(raw: str, *, required: bool = True) -> str:
    """Return a validated Myanmar phone number in local form (09xxxxxxxxx).

    Accepts Burmese digits, spaces/dashes, and +95 / 95 / 0095 prefixes.
    Raises ValidationError with a bilingual message when the number is invalid.
    """
    value = _canonical_phone(raw)
    if not value:
        if required:
            raise ValidationError(PHONE_ERROR_MESSAGE, details={'field': 'phone'})
        return ''
    if not _VALID_LOCAL_PHONE_RE.match(value):
        raise ValidationError(PHONE_ERROR_MESSAGE, details={'field': 'phone'})
    return value


def phones_match(a: str, b: str) -> bool:
    """True when two phone numbers refer to the same line, regardless of format."""
    ca, cb = _canonical_phone(a), _canonical_phone(b)
    return bool(ca) and ca == cb


def delivery_eta(days_min: int, days_max: int) -> str:
    """Bilingual delivery estimate, e.g. '1-2 business days · ၁-၂ ရက်အတွင်း'."""
    en = f'{days_min}-{days_max}'
    my = en.translate(str.maketrans('0123456789', '၀၁၂၃၄၅၆၇၈၉'))
    return f'{en} business days · {my} ရက်အတွင်း'


# --- Place names -----------------------------------------------------------

CITY_MY = {
    'yangon': 'ရန်ကုန်',
    'mandalay': 'မန္တလေး',
    'naypyidaw': 'နေပြည်တော်',
    'naypyitaw': 'နေပြည်တော်',
    'bago': 'ပဲခူး',
    'taunggyi': 'တောင်ကြီး',
    'mawlamyine': 'မော်လမြိုင်',
    'pathein': 'ပုသိမ်',
    'monywa': 'မုံရွာ',
    'meiktila': 'မိတ္ထီလာ',
    'pyinoolwin': 'ပြင်ဦးလွင်',
    'myitkyina': 'မြစ်ကြီးနား',
    'sittwe': 'စစ်တွေ',
    'magway': 'မကွေး',
    'dawei': 'ထားဝယ်',
    'myeik': 'မြိတ်',
    'hpa-an': 'ဘားအံ',
    'hpaan': 'ဘားအံ',
    'lashio': 'လားရှိုး',
    'pyay': 'ပြည်',
}

TOWNSHIP_MY = {
    # Yangon
    'ahlone': 'အလုံ',
    'bahan': 'ဗဟန်း',
    'botahtaung': 'ဗိုလ်တထောင်',
    'dagon': 'ဒဂုံ',
    'dagonseikkan': 'ဒဂုံမြို့သစ်ဆိပ်ကမ်း',
    'dawbon': 'ဒေါပုံ',
    'eastdagon': 'အရှေ့ဒဂုံ',
    'hlaing': 'လှိုင်',
    'hlaingthaya': 'လှိုင်သာယာ',
    'insein': 'အင်းစိန်',
    'kamayut': 'ကမာရွတ်',
    'kyauktada': 'ကျောက်တံတား',
    'kyimyindaing': 'ကြည့်မြင်တိုင်',
    'lanmadaw': 'လမ်းမတော်',
    'latha': 'လသာ',
    'mayangone': 'မရမ်းကုန်း',
    'mingalataungnyunt': 'မင်္ဂလာတောင်ညွန့်',
    'mingaladon': 'မင်္ဂလာဒုံ',
    'northdagon': 'မြောက်ဒဂုံ',
    'northokkalapa': 'မြောက်ဥက္ကလာပ',
    'pabedan': 'ပန်းဘဲတန်း',
    'pazundaung': 'ပုဇွန်တောင်',
    'sanchaung': 'စမ်းချောင်း',
    'seikkan': 'ဆိပ်ကမ်း',
    'shwepyitha': 'ရွှေပြည်သာ',
    'southdagon': 'တောင်ဒဂုံ',
    'southokkalapa': 'တောင်ဥက္ကလာပ',
    'tamwe': 'တာမွေ',
    'thaketa': 'သာကေတ',
    'thanlyin': 'သန်လျင်',
    'thingangyun': 'သင်္ဃန်းကျွန်း',
    'yankin': 'ရန်ကင်း',
    # Mandalay
    'amarapura': 'အမရပူရ',
    'aungmyethazan': 'အောင်မြေသာစံ',
    'chanayethazan': 'ချမ်းအေးသာစံ',
    'chanmyathazi': 'ချမ်းမြသာစည်',
    'mahaaungmyay': 'မဟာအောင်မြေ',
    'patheingyi': 'ပုသိမ်ကြီး',
    'pyigyitagon': 'ပြည်ကြီးတံခွန်',
    # Naypyitaw
    'zabuthiri': 'ဇမ္ဗူသီရိ',
    'ottarathiri': 'ဥတ္တရသီရိ',
    'dekkhinathiri': 'ဒက္ခိဏသီရိ',
    'pobbathiri': 'ပုဗ္ဗသီရိ',
}


def _place_key(name: str) -> str:
    return re.sub(r'[\s_]', '', (name or '').strip().lower())


def township_my(name: str) -> str:
    """Burmese township name (without the မြို့နယ် suffix), or '' when unknown."""
    return TOWNSHIP_MY.get(_place_key(name), '')


def city_my(name: str) -> str:
    """Burmese city name (without the မြို့ suffix), or '' when unknown."""
    return CITY_MY.get(_place_key(name), '')
