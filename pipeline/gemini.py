"""Gemini calls: offer extraction (text + images) and "is this the same offer?" comparison."""
import json
from datetime import date

from google import genai
from google.genai import errors, types

from common import config, db
from common.retry import RateLimiter, safe_get
from pipeline.categories import CATEGORIES, IDS as CATEGORY_IDS

FOOD_TAGS = ["pizza", "burger", "shawarma", "broasted", "chicken", "coffee", "sushi", "pasta", "rice",
             "sandwich", "dessert", "breakfast", "juice", "grill", "seafood", "meat", "other"]
MAX_IMAGES = 3
MAX_IMAGE_BYTES = 5_000_000

_limiter = RateLimiter(config.GEMINI_RPM)
_client: genai.Client | None = None
calls = 0   # Gemini requests made in this process


class QuotaExhausted(Exception):
    """Gemini said 429: stop this run, leave the rest pending for the next one."""


class ServiceUnavailable(Exception):
    """Gemini is temporarily down or auth failed: keep items pending instead of burning retries."""


RETRYABLE_SERVICE_CODES = {401, 403, 500, 502, 503, 504}


def client() -> genai.Client:
    global _client
    if _client is None:
        _client = genai.Client(api_key=config.require("GEMINI_API_KEY"))
    return _client


def _n(desc: str) -> dict:
    return {"type": "NUMBER", "nullable": True, "description": desc}


def _s(desc: str, enum: list[str] | None = None, nullable: bool = True) -> dict:
    d = {"type": "STRING", "nullable": nullable, "description": desc}
    if enum:
        d["enum"] = enum
    return d


OFFER_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "category": _s("What the offer is for: " + ", ".join(f"{k} ({v[0]})" for k, v in CATEGORIES.items()),
                       CATEGORY_IDS, False),
        "restaurant_name_ar": _s("The business giving the offer, in Arabic, without words like مطعم/متجر "
                                 "(restaurant, shop, cinema, app, brand: مايسترو بيتزا، جرير، موفي سينما، نتفلكس)"),
        "restaurant_name_en": _s("The same business name in English/Latin letters if known"),
        "restaurant_handle": _s("Social media handle without @, if shown"),
        "city": _s("City where the offer applies", ["riyadh", "tabuk", "unknown", "other"], False),
        "description_ar": _s("Short offer description in Arabic, one sentence", nullable=False),
        "offer_type": _s("Kind of offer", ["fixed_price", "percent", "amount_off", "bogo", "combo",
                                            "opening", "free_item", "other"], False),
        "price_before": _n("Original price of the item/meal in SAR"),
        "price_after": _n("Price you pay for the item/meal after the offer, SAR"),
        "discount_percent": _n("Percent off the order total, e.g. 50"),
        "discount_amount": _n("Fixed SAR amount off the order total"),
        "max_discount": _n("Maximum discount cap in SAR"),
        "min_order": _n("Minimum order value in SAR to get the offer"),
        "promo_code": _s("Promo/discount code if any"),
        "channel": _s("Where it applies: in_store, restaurant_app, jahez, hungerstation, keeta, mrsool, "
                      "toyou, careem, or unknown"),
        "order_url": _s("Link in the post to order or get the offer (restaurant app download, menu, "
                        "delivery-app page); only a URL that appears in the text, never invented"),
        "new_users_only": {"type": "BOOLEAN", "description": "Only for a first order / new customers"},
        "app_only": {"type": "BOOLEAN", "description": "Only through the restaurant's own app"},
        "payment_method": _s("Card/wallet/bank required to get the offer, lowercase id: alrajhi, snb, "
                             "riyad_bank, sab, anb, alinma, albilad, stc_bank, urpay, mokafaa, qitaf, "
                             "tamara, tabby, mada, visa, mastercard, apple_pay; null if any payment works"),
        "birthday_reward": {"type": "BOOLEAN", "description": "A free item/discount on your birthday"},
        "starts_on": _s("Start date YYYY-MM-DD if stated"),
        "ends_on": _s("End date YYYY-MM-DD if stated or clearly implied"),
        "items": {"type": "ARRAY", "items": {"type": "STRING"},
                  "description": "Dishes, products, movies, shows, events or services named. A product or movie known "
                                 "in both languages: write both (\"آيفون 17 برو iPhone 17 Pro\", \"فيلم Avatar 3\", \"باقة سوا 50\")"},
        "food_tags": {"type": "ARRAY", "items": {"type": "STRING", "enum": FOOD_TAGS},
                      "description": "Food offers only (empty for anything else). All that apply. grill = kebab-style grills only (مشاوي، كباب، شيش، أوصال), never a flame-grilled burger. meat = any beef or lamb dish (برجر لحم، كبسة لحم، بخاري، مشاوي، ستيك), alongside its dish tag."},
        "confidence": {"type": "NUMBER", "description": "0-1, how sure the extraction is right"},
    },
    "required": ["category", "city", "description_ar", "offer_type", "items", "food_tags", "confidence"],
}

EXTRACT_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "is_restaurant_offer": {"type": "BOOLEAN", "description": "true if the post holds at least one real "
                                "consumer offer (any kind, not only food) that still runs"},
        "reject_reason": _s("If not an offer: not_offer, not_consumer, ad_for_app_only, expired, other"),
        "offers": {"type": "ARRAY", "items": OFFER_SCHEMA},
    },
    "required": ["is_restaurant_offer", "offers"],
}

EXTRACT_PROMPT = """You read social media posts and news about offers and discounts in Saudi Arabia, for
people in Riyadh and Tabuk. Offers on ANYTHING count: restaurants and cafes, delivery apps, supermarkets,
cinemas and movie tickets, streaming and app subscriptions (Netflix, Shahid…), events and entertainment
(Riyadh Season, concerts, theme parks), phones and electronics, fashion, perfume and beauty, furniture and
home, travel and hotels, telecom packages, cars and car services, gyms and clinics, kids and toys.
Today is {today} (Asia/Riyadh). The post was published on {posted}. Decide if it holds an offer or discount
that is STILL RUNNING today, and extract every distinct offer in it (a deals list can contain several, even
from different shops and categories: one offer each, each with its own category).
Set category for each offer. A restaurant or food-delivery deal → restaurants / cafes / delivery.
Dates: work out "بكرة", "اليوم", "الويكند", "هالأسبوع", "لمدة 3 أيام" from the PUBLISH date, not from today.
Put the end date in ends_on whenever it is stated or implied. An offer that clearly ended before today →
is_restaurant_offer false with reject_reason "expired".
Days: a deal for one day only ("اليوم فقط", "يوم الأحد فقط") → ends_on = that date. A deal on set weekdays ("كل
أحد", "من الأحد إلى الخميس") → write those days in description_ar. NEVER write a weekday or a date that the
post or its picture doesn't state: the publish day is not part of the offer.

Rules:
- Prices are in SAR unless stated otherwise. Read Arabic digits. Read text written on images.
- "وجبة بـ 15" → fixed_price, price_after 15. "خصم 50%" → percent, discount_percent 50.
  "خصم 30 ريال" → amount_off. "1+1" / "اشتر واحد واحصل على الثاني" → bogo (price_after = price you pay if shown).
  "بحد أقصى 40 ريال" → max_discount 40. "للطلبات فوق 60" / "الحد الأدنى 60" → min_order 60.
- "خصم على أول طلب" / "للعملاء الجدد" / "first order" → new_users_only true.
  "حمّل التطبيق" / "عبر تطبيقنا فقط" / "in-app only" → app_only true, channel restaurant_app.
  These are real offers: keep them even when they're a "welcome" discount.
- "خصم لعملاء الراجحي" / "ادفع بـ STC Bank" / "عبر مكافأة" / "بطاقات مدى" → payment_method. Bank and wallet
  offers at restaurants are real offers: keep them.
- "هدية يوم ميلادك" / "birthday reward" → birthday_reward true.
- "اطلب من جاهز" / "متوفر على هنقرستيشن" / "عبر كيتا" / "تويو" / "مرسول" / "ذا شفز" / "كريم" → channel
  jahez / hungerstation / keeta / toyou / mrsool / thechefz / careem (etc.).
  Promo codes, discounts, cashback, or free-delivery codes for FOOD DELIVERY APPS (Jahez, HungerStation,
  Keeta, ToYou, Mrsool, Careem Food, TheChefz, Noon Food) ARE real offers: ALWAYS keep them (use
  is_restaurant_offer true, restaurant_name_ar = the delivery app name like "تويو" or "كيتا", city = unknown
  if not limited to one city). For free-delivery codes, use offer_type free_item.
  If the post has a link to order, download the app or see the offer → order_url (copy it exactly).
- city: riyadh or tabuk only if the post says so or the branch is clearly there; another city → other;
  not stated → unknown. A chain's general offer with no city → unknown. Online shops, apps, subscriptions
  and anything delivered across Saudi Arabia (Amazon, Noon, Netflix, STC…) → unknown.
- Prices in another country's money (درهم، دينار، جنيه) → that's another country: city other.
  Saudi regions count as our cities: الوسطى / المنطقة الوسطى / منطقة الرياض → riyadh;
  الشمالية / المنطقة الشمالية / منطقة تبوك → tabuk. If the post lists several regions that include
  الوسطى or الشمالية (e.g. "الوسطى والشرقية والشمالية"), or says "جميع الفروع" / "كل المملكة" → unknown,
  never other. Use other ONLY when every place named is outside Riyadh and Tabuk.
- Leave a field null when it isn't stated. Never guess prices.
- Every offer must be a SPECIFIC deal: a named item, product, meal, ticket or package, a price, a
  percent, "1+1", a free item. A shop's product sold at a stated price below its usual price, or with a
  coupon, is an offer (price_before = old price, price_after = new price). A plain price list with no deal
  is not.
  Never make an offer out of vague text like "عروض متنوعة", "عروض خاصة", "حمّل التطبيق واستفد من العروض",
  a loyalty/points programme, or a plain menu item with no deal. If that's all there is → not an offer.
- A restaurant's OFFICIAL OFFERS PAGE (text starts with "الصفحة الرسمية لعروض") lists deals by name, often
  without prices: make one offer per named deal ("عرض بيج كنج إكس إل - بدل الواحد اثنين" → bogo;
  "عرض الكنج العائلي لـ ٤ أفراد" → combo), channel restaurant_app, city unknown, order_url = the page link,
  prices null. Skip plain menu items on that page that aren't called an offer/عرض.
  When the page shows prices (old price crossed out, new price), use them: price_before / price_after.
- On an offers page (and in its screenshot) EACH CARD/TILE IS ONE OFFER: its picture and the caption under
  it belong together. Never move one card's discount onto the next card's item. A card whose picture says
  e.g. "خصم حصري 50% على طلبك - الحد الأدنى للطلب 30 ريال" with a caption like "عرض خاص عشانك!" is ONE offer:
  percent, discount_percent 50, min_order 30, description "خصم 50% على طلبك (الحد الأدنى 30 ريال)".
  Read the numbers written on the card pictures.
- A page that GATHERS offers (text starts with "صفحة عروض"): make one offer for each listed deal, with the
  business named in it (the cinema, shop or app, never the site that lists it), its price, promo code
  (الرمز), end date (حتى / ينتهي / تاريخ الانتهاء) and its own link as order_url. A deal that needs a bank card
  → payment_method. "طلاب" → say so in description_ar. Follow the note (ملاحظة) about cities.
  Skip points programmes, vouchers you must already own, and deals without a clear benefit.
- MEMBERS-ONLY offers: cards with a lock 🔒, or a rewards/loyalty page ("rewards", "مكافآت", "سجّل وخذ أقوى
  العروض", "للأعضاء") → the deal needs a free account: set app_only true and end description_ar with
  " (للمسجلين في تطبيق المطعم)". These are real offers: keep them.
- "عرض" also means a show/screening ("عروض مسرحية", "العرض الأول للفيلم"): that alone is not an offer.
  Ticket discounts, free entry, "2 تذاكر بسعر 1" for a movie, play or event ARE offers (category cinema/events).
- Not an offer (news article, job ad, generic ad, review, business news, an offer for companies not
  people, a loan/financing ad, a scam warning) → is_restaurant_offer false.
- Write description_ar in Arabic.

Source platform: {platform}
Post text:
{text}
"""

SAME_PROMPT = """Two or more posts about the same business (restaurant, shop, cinema, app…). Decide whether the NEW offer is the same
real-world offer as one of the EXISTING ones (same deal, maybe worded differently or posted on another
platform), or a different offer. Answer "unsure" when you can't tell.

NEW:
{new}

EXISTING (id → offer):
{existing}
"""

SAME_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "decision": {"type": "STRING", "enum": ["same", "different", "unsure"]},
        "offer_id": {"type": "INTEGER", "nullable": True, "description": "Matching existing id"},
    },
    "required": ["decision"],
}


_spent: set[str] = set()   # models out of free quota in this run


def _generate(contents: list, schema: dict) -> dict:
    """Ask the first model that answers. Busy (503) → next model now; out of quota (429) → skip it for the
    rest of this run. Only when every model fails does the run stop and leave items for later."""
    busy = False
    for model in [m for m in config.GEMINI_MODELS if m not in _spent]:
        _limiter.wait()
        try:
            resp = client().models.generate_content(
                model=model, contents=contents,
                config=types.GenerateContentConfig(response_mime_type="application/json",
                                                   response_schema=schema, temperature=0.1))
        except errors.APIError as exc:
            if exc.code in (404, 429):   # out of free quota, or a retired model: skip it for this run
                _spent.add(model)
                continue
            if exc.code in RETRYABLE_SERVICE_CODES:
                if exc.code in (401, 403):   # bad key: no other model will work either
                    raise ServiceUnavailable(f"{exc.code}: {exc}") from exc
                busy = True
                continue
            raise
        global calls
        calls += 1
        db.bump_usage("gemini")
        return json.loads(resp.text)
    if busy:
        raise ServiceUnavailable("503: every Gemini model is busy")
    raise QuotaExhausted("429: every Gemini model is out of free quota")


def _image_parts(urls: list[str]) -> list:
    parts = []
    for url in urls[:MAX_IMAGES]:
        try:
            r = safe_get(url, timeout=20)     # scraped link: public hosts only (no localhost/LAN/metadata)
        except Exception:  # noqa: BLE001 - a dead or refused image link shouldn't fail the item
            continue
        mime = r.headers.get("content-type", "image/jpeg").split(";")[0]
        if mime.startswith("image/") and len(r.content) <= MAX_IMAGE_BYTES:
            parts.append(types.Part.from_bytes(data=r.content, mime_type=mime))
    return parts


def extract(text: str, media_urls: list[str], platform: str, posted_on: str | None = None) -> dict:
    prompt = EXTRACT_PROMPT.format(today=date.today().isoformat(), platform=platform,
                                   posted=posted_on or "unknown (assume recent)",
                                   text=(text or "(no text, read the image)")[:6000])
    return _generate([prompt, *_image_parts(media_urls)], EXTRACT_SCHEMA)


CART_PROMPT = """This is a screenshot of a food order (cart or checkout) in a restaurant or delivery app in
Saudi Arabia. Read the restaurant name, the order total in SAR before any discount the user hasn't applied
yet (use the subtotal of the items, without delivery fee), the items, and which app it is."""

CART_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "is_order": {"type": "BOOLEAN", "description": "Is this really a food order/cart screen?"},
        "restaurant_name": _s("Restaurant name as shown"),
        "items_total": _n("Sum of item prices in SAR, without delivery fee"),
        "delivery_fee": _n("Delivery fee in SAR"),
        "app": _s("App: restaurant_app, jahez, hungerstation, keeta, mrsool, toyou, careem, unknown"),
        "items": {"type": "ARRAY", "items": {"type": "STRING"}},
        "food_tags": {"type": "ARRAY", "items": {"type": "STRING", "enum": FOOD_TAGS},
                      "description": "All that apply. meat = any beef or lamb dish (برجر لحم، كبسة لحم، بخاري، مشاوي، ستيك), alongside its dish tag."},
    },
    "required": ["is_order", "items", "food_tags"],
}


def read_cart(image: bytes, mime: str = "image/jpeg") -> dict:
    """Restaurant, total and food type from a cart screenshot (used by the bot before you order)."""
    return _generate([CART_PROMPT, types.Part.from_bytes(data=image, mime_type=mime)], CART_SCHEMA)


def compare(new_offer: dict, existing: dict[int, dict]) -> dict:
    prompt = SAME_PROMPT.format(new=json.dumps(new_offer, ensure_ascii=False, default=str),
                                existing=json.dumps(existing, ensure_ascii=False, default=str))
    return _generate([prompt], SAME_SCHEMA)
