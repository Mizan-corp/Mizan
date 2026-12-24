"""Reviewed product value types. No provider reads, network fetches or publication effects."""
from decimal import Decimal, InvalidOperation
import re
from urllib.parse import urlsplit
from app.framework.storefront_runtime import ProjectionInvalid

MONEY_SCHEMA = 'mizan.money.experimental.v0'
MEDIA_SCHEMA = 'mizan.media.experimental.v0'
# Website currency must be chosen explicitly. Finite supported set is not FX support.
CURRENCIES = frozenset({'EGP', 'USD', 'EUR', 'GBP', 'SAR', 'AED'})


def money_value(amount, currency):
    if not isinstance(currency, str) or currency not in CURRENCIES or not isinstance(amount, (str, Decimal)):
        raise ProjectionInvalid('Explicit supported currency and exact decimal amount required.')
    try:
        value = Decimal(amount)
    except InvalidOperation:
        raise ProjectionInvalid('Invalid display amount.') from None
    if not value.is_finite() or value < 0 or value > Decimal('9999999999.99') or value.as_tuple().exponent < -2:
        raise ProjectionInvalid('Display amount is outside the reviewed bound.')
    return {'schema': MONEY_SCHEMA, 'amount': format(value.quantize(Decimal('0.01')), 'f'), 'currency': currency}


def check_money(value):
    if not isinstance(value, dict) or set(value) != {'schema', 'amount', 'currency'} or value['schema'] != MONEY_SCHEMA:
        raise ProjectionInvalid('Exact typed money required.')
    result = money_value(value['amount'], value['currency'])
    if result != value:
        raise ProjectionInvalid('Money must use canonical two-place decimal text.')
    return result


def money_text(value):
    value = check_money(value)
    # A display value, no tax, discount, exchange-rate or checkout calculation.
    return value['amount'] + ' ' + value['currency']


# How an amount reads on a page in each language. Arabic pages name the pound the way the
# merchant's own copy does (ج.م); English pages keep the ISO code.
_ARABIC_CURRENCY = {'EGP': 'ج.م', 'SAR': 'ر.س', 'AED': 'د.إ', 'KWD': 'د.ك', 'QAR': 'ر.ق',
                    'BHD': 'د.ب', 'OMR': 'ر.ع', 'JOD': 'د.أ', 'USD': 'دولار', 'EUR': 'يورو',
                    'GBP': 'جنيه إسترليني'}


def money_display(value, lang='en'):
    """The same amount, written the way the page writes money: thousands grouped and a whole
    amount without ".00", the currency after it, named in Arabic on an Arabic page ("43,200 ج.م")
    and by its code on an English one ("43,200 EGP").

    One formatter for every place a shop shows money (cards, the product page, the cart, the
    checkout and its confirmation). A listing that printed "37495.00 EGP" beside the home page's
    "37,495 ج.م" read as a different amount (sf2 trial: "43200.00 EGP" on English pages).
    Nothing here converts or rounds a price: it is the same amount, spelled the page's way.
    """
    value = check_money(value)
    amount = Decimal(value['amount'])
    text = f'{amount:,.2f}'
    if text.endswith('.00'):
        text = text[:-3]
    currency = value['currency']
    if str(lang or '').split('-')[0] != 'ar':
        return text + ' ' + currency
    return text + ' ' + _ARABIC_CURRENCY.get(currency, currency)


def checked_media_url(url, tenant_id):
    if not isinstance(url, str) or len(url) > 1024 or any(ord(c) < 33 or ord(c) == 127 for c in url) or '\\' in url:
        raise ProjectionInvalid('Invalid product media address.')
    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError:
        raise ProjectionInvalid('Invalid product media host.') from None
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ProjectionInvalid('Media credentials and parameters are refused.')
    # Ownership is checked separately against a tenant product_image file record.
    # URLs here are not fetched by the provider, so they cannot become server-side requests.
    prefix = '/t/' + str(tenant_id) + '/product_image/'
    if parsed.scheme == 'https' and parsed.hostname and parsed.hostname.endswith('.public.blob.vercel-storage.com'):
        if port is not None or not parsed.path.startswith(prefix):
            raise ProjectionInvalid('Product media must be tenant-scoped public storage.')
    elif not parsed.scheme and not parsed.netloc and parsed.path.startswith('/uploads' + prefix):
        pass
    else:
        raise ProjectionInvalid('Only reviewed tenant product-image storage is supported.')
    if '..' in parsed.path or '%' in parsed.path or not re.fullmatch(r'.+\.(?:png|jpg|jpeg|gif|webp)', parsed.path, re.IGNORECASE):
        raise ProjectionInvalid('Unsupported product image path.')
    return url


def media_value(url, alt, tenant_id):
    if not isinstance(alt, str) or len(alt) > 200:
        raise ProjectionInvalid('Bounded image description required.')
    return {'schema': MEDIA_SCHEMA, 'src': checked_media_url(url, tenant_id), 'alt': alt}


def check_media(value, tenant_id):
    if not isinstance(value, dict) or set(value) != {'schema', 'src', 'alt'} or value['schema'] != MEDIA_SCHEMA:
        raise ProjectionInvalid('Exact typed media required.')
    return media_value(value['src'], value['alt'], tenant_id)


def product_name_for_language(name, name_en, language):
    """The name a card prints, in the page's language.

    The record's own name is the Arabic one. The secondary name is used only when the
    page asks for that language and only when it has text, so a half-translated
    catalogue still reads instead of showing an empty heading.
    """
    if language == 'en' and isinstance(name_en, str) and name_en.strip():
        return name_en.strip()
    return name
