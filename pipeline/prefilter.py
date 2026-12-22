"""Cheap keyword check before spending Gemini quota. Rejected items are kept, never deleted."""
import re

from pipeline.textnorm import name_key, norm_text

OFFER = re.compile(
    r"عرض|عروض|خصم|خصوم|تخفيض|تخفيضات|مجان|مجانا|مجاني|كوبون|كود|افتتاح|بمناسبه|اول طلب|للعملاء الجدد|"
    r"بسعر|بدل|كاش ?باك|اشتر|"
    r"\bfirst order|\bnew users?\b|"
    r"\d\s*\+\s*\d|بـ?\s*\d+|\d+\s*(ريال|رس|ر\.س|sar|sr)|\d+\s*%|%\s*\d+|"
    r"\boffer|\bdiscount|\bdeal|\bpromo|\bcoupon|\bfree\b|\bopening|\bbogo|\b\d+\s*off\b")
FOOD = re.compile(
    r"مطعم|مطاعم|وجبه|وجبات|اكل|اكلات|بيتزا|برجر|برقر|شاورما|بروستد|دجاج|كافيه|كوفي|قهوه|"
    r"مندي|كبسه|مشويات|سوشي|حلا|حلويات|ساندويتش|فطور|عشاء|غداء|منيو|توصيل|"
    r"جاهز|هنقرستيشن|كيتا|مرسول|تويو|ذا شفز|كريم فود|نون فود|"
    r"restaurant|meal|food|pizza|burger|shawarma|chicken|coffee|cafe|sushi|menu|delivery|combo|"
    r"\bjahez\b|\bhungerstation\b|\bkeeta\b|\bmrsool\b|\btoyou\b|\bthechefz\b|\bchefz\b|\bnoon food\b")
# Offers on anything (not only food) need a clear deal word or number: "عرض" alone is also a show/screening.
STRONG = re.compile(
    r"خصم|خصوم|تخفيض|مجان|كوبون|كود|كاش ?باك|اشتر|1\s*\+\s*1|\d\s*\+\s*\d|بدل|بسعر|"
    r"\d+\s*(ريال|رس|ر\.س|sar|sr)\b|\d+\s*%|%\s*\d+|"
    r"\bdiscount|\bpromo|\bcoupon|\bcashback|\bfree\b|\bbogo|\b\d+\s*off\b|\bsale\b")
# A title that is the offer itself: «عرض مطاعم ونديز», «عروض هايبر بنده» (offer-news sites).
OFFER_TITLE = re.compile(r"^(عرض|عروض)\s+(?!مسرحي|فني|فنيه|اول|الاول|خاص للفيلم|ترويجي للفيلم)")
NOT_FOR_PEOPLE = re.compile(r"مناقصه|تمويل عقاري|قرض|اكتتاب|سهم|اسهم|توظيف|وظيفه|وظائف")
OUR_CITIES = re.compile(r"الرياض|رياض|تبوك|riyadh|tabuk")
OTHER_CITIES = re.compile(
    r"جده|جدة|الدمام|الخبر|مكه|المدينه المنوره|الطائف|ابها|القصيم|بريده|حائل|جازان|نجران|الاحساء|"
    r"دبي|ابوظبي|الكويت|البحرين|قطر|القاهره|عمان|"
    r"jeddah|dammam|khobar|makkah|mecca|madinah|dubai|kuwait|bahrain|doha|cairo")

# Sources you chose yourself: every post is worth a Gemini look.
TRUSTED_COLLECTORS = {"telegram_bot", "snapchat", "coupons", "chain_sites", "deal_pages", "apify_official", "manual_screenshot"}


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
    if FOOD.search(t) or mentions_known_restaurant(t, known_names or set()):
        return None
    # anything else: a real deal signal, and not finance/jobs news
    if NOT_FOR_PEOPLE.search(t) and not STRONG.search(t):
        return "prefilter_not_consumer"
    if not STRONG.search(t) and not OFFER_TITLE.search(t) and not has_media:
        return "prefilter_weak_offer"
    return None
