"""Cheap keyword check before spending Gemini quota. Rejected items are kept, never deleted."""
import re

from pipeline.textnorm import name_key, norm_text

OFFER = re.compile(
    r"عرض|عروض|خصم|تخفيض|تخفيضات|مجان|مجانا|مجاني|كوبون|كود|افتتاح|بمناسبه|اول طلب|للعملاء الجدد|"
    r"\bfirst order|\bnew users?\b|"
    r"\d\s*\+\s*\d|بـ?\s*\d+|\d+\s*(ريال|رس|ر\.س|sar|sr)|\d+\s*%|%\s*\d+|"
    r"\boffer|\bdiscount|\bdeal|\bpromo|\bcoupon|\bfree\b|\bopening|\bbogo|\b\d+\s*off\b")
FOOD = re.compile(
    r"مطعم|مطاعم|وجبه|وجبات|اكل|اكلات|بيتزا|برجر|برقر|شاورما|بروستد|دجاج|كافيه|كوفي|قهوه|"
    r"مندي|كبسه|مشويات|سوشي|حلا|حلويات|ساندويتش|فطور|عشاء|غداء|منيو|توصيل|"
    r"جاهز|هنقرستيشن|كيتا|مرسول|تويو|ذا شفز|كريم فود|نون فود|"
    r"restaurant|meal|food|pizza|burger|shawarma|chicken|coffee|cafe|sushi|menu|delivery|combo|"
    r"\bjahez\b|\bhungerstation\b|\bkeeta\b|\bmrsool\b|\btoyou\b|\bthechefz\b|\bchefz\b|\bnoon food\b")
OUR_CITIES = re.compile(r"الرياض|رياض|تبوك|riyadh|tabuk")
OTHER_CITIES = re.compile(
    r"جده|جدة|الدمام|الخبر|مكه|المدينه المنوره|الطائف|ابها|القصيم|بريده|حائل|جازان|نجران|الاحساء|"
    r"دبي|ابوظبي|الكويت|البحرين|قطر|القاهره|عمان|"
    r"jeddah|dammam|khobar|makkah|mecca|madinah|dubai|kuwait|bahrain|doha|cairo")

# Sources you chose yourself: every post is worth a Gemini look.
TRUSTED_COLLECTORS = {"telegram_bot", "snapchat", "coupons", "chain_sites", "apify_official", "manual_screenshot"}


def mentions_known_restaurant(t: str, known: set[str]) -> bool:
    """True if any 1-3 word run of the text is a known restaurant alias ("تطبيق كودو" → "كودو")."""
    if not known:
        return False
    words = t.split()
    for n in (1, 2, 3):
        for i in range(len(words) - n + 1):
            if name_key(" ".join(words[i:i + n])) in known:
                return True
    return False


def check(text: str | None, collector: str, has_media: bool, known_names: set[str] | None = None) -> str | None:
    """Return a reject reason, or None if the item should go to Gemini.
    known_names: restaurant aliases; naming a known restaurant counts as a food signal."""
    if collector in TRUSTED_COLLECTORS:
        return None
    t = norm_text(text)
    if not t:
        return None if has_media else "empty"
    if OTHER_CITIES.search(t) and not OUR_CITIES.search(t):
        return "other_city"
    if not OFFER.search(t):
        return "prefilter_no_offer_words"
    if not FOOD.search(t) and not has_media and not mentions_known_restaurant(t, known_names or set()):
        return "prefilter_no_food_words"
    return None
