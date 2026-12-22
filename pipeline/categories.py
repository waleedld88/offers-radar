"""What an offer is for. One list, used by the AI reader, the search and the page (dashboard/app.js
CATS and migration 011 category_words() use the same ids and words).

Search words are stored normalized (أ→ا، ة→ه، ى→ي) so they match pipeline.textnorm.norm_text.
"""
from pipeline.textnorm import norm_text

# id → (Arabic label, emoji, words that mean this category in a search)
CATEGORIES: dict[str, tuple[str, str, list[str]]] = {
    "restaurants": ("مطاعم", "🍽️", ["مطعم", "مطاعم", "اكل", "وجبه", "وجبات"]),
    "cafes": ("كافيهات وحلا", "☕", ["كافيه", "كافيهات", "كوفي", "قهوه", "حلا", "حلويات", "مخبز", "مخابز", "كيك", "دونات"]),
    "delivery": ("تطبيقات التوصيل", "🛵", ["توصيل", "جاهز", "هنقرستيشن", "كيتا", "مرسول", "تويو", "ذا شفز"]),
    "groceries": ("سوبرماركت وأسواق", "🛒", ["سوبرماركت", "هايبر", "اسواق", "سوق", "بقاله", "مقاضي", "تموينات",
                                           "بنده", "العثيم", "الدانوب", "كارفور", "التميمي", "لولو", "نستو"]),
    "cinema": ("سينما وأفلام", "🎬", ["سينما", "سينمات", "فيلم", "افلام", "فلم", "موفي", "فوكس", "ڤوكس", "امباير",
                                       "تذاكر سينما", "cinema", "movie", "movies", "film"]),
    "streaming": ("مسلسلات واشتراكات", "📺", ["مسلسل", "مسلسلات", "اشتراك", "اشتراكات", "نتفلكس", "شاهد", "ستارزبلاي",
                                               "ديزني", "يوتيوب", "سبوتيفاي", "netflix", "shahid", "spotify"]),
    "events": ("فعاليات وترفيه", "🎟️", ["فعاليه", "فعاليات", "حفله", "حفلات", "مهرجان", "موسم الرياض", "ملاهي",
                                         "ترفيه", "تذاكر", "مسرحيه", "معرض", "بوليفارد", "events"]),
    "electronics": ("جوالات وإلكترونيات", "📱", ["جوال", "جوالات", "ايفون", "سامسونج", "لابتوب", "الكترونيات", "شاشه",
                                                  "سماعه", "سماعات", "بلايستيشن", "جرير", "اكسترا", "iphone", "laptop"]),
    "fashion": ("أزياء وعطور وتجميل", "👗", ["ملابس", "ازياء", "موضه", "عطر", "عطور", "تجميل", "مكياج", "احذيه",
                                              "ساعات", "شنط", "عبايات"]),
    "home": ("بيت وأثاث", "🛋️", ["اثاث", "مفروشات", "اواني", "اجهزه منزليه", "سجاد", "مطبخ", "ديكور"]),
    "travel": ("سفر وفنادق", "✈️", ["سفر", "طيران", "فندق", "فنادق", "منتجع", "رحلات", "تذاكر طيران", "حجز"]),
    "telecom": ("اتصالات وإنترنت", "📶", ["باقه", "باقات", "انترنت", "شريحه", "stc", "موبايلي", "زين", "سلام"]),
    "cars": ("سيارات وخدمات", "🚗", ["سياره", "سيارات", "كفرات", "صيانه سيارات", "زيت", "غسيل سيارات"]),
    "health": ("صحة ولياقة", "💪", ["نادي", "اندية", "جيم", "لياقه", "عياده", "عيادات", "بصريات", "اسنان", "صيدليه"]),
    "kids": ("أطفال وألعاب", "🧸", ["اطفال", "العاب اطفال", "العاب", "دمى", "قرطاسيه"]),
    "other": ("أخرى", "🏷️", []),
}
IDS = list(CATEGORIES)

# Names among those words: searching one means that thing, not its whole category (the page has the same list)
NAMES = {norm_text(w) for w in (
    "جاهز", "هنقرستيشن", "كيتا", "مرسول", "تويو", "ذا شفز", "بنده", "العثيم", "الدانوب", "كارفور", "التميمي", "لولو",
    "نستو", "موفي", "فوكس", "ڤوكس", "امباير", "نتفلكس", "شاهد", "ستارزبلاي", "ديزني", "يوتيوب", "سبوتيفاي", "netflix",
    "shahid", "spotify", "موسم الرياض", "بوليفارد", "ايفون", "سامسونج", "بلايستيشن", "جرير", "اكسترا", "iphone", "stc",
    "موبايلي", "زين", "سلام")}
_WORD = {norm_text(w): cid for cid, (_, _, words) in CATEGORIES.items() for w in words if norm_text(w) not in NAMES}
_LABEL = {norm_text(lbl): cid for cid, (lbl, _, _) in CATEGORIES.items() if cid != "other"}


def category_of_label(text: str | None) -> str | None:
    """The page's own chip label («سينما وأفلام») → its id."""
    return _LABEL.get(norm_text(text))


def category_of_words(text: str | None) -> str | None:
    """«افلام» → cinema, «عروض سوبرماركت» → groceries; None when the text names no category."""
    t = norm_text(text)
    if t in _WORD:
        return _WORD[t]
    words = t.split()
    for n in (2, 1):   # longest first: «موسم الرياض» before «الرياض»
        for i in range(len(words) - n + 1):
            hit = _WORD.get(" ".join(words[i:i + n]))
            if hit:
                return hit
    return None


def label(cid: str | None) -> str:
    return CATEGORIES.get(cid or "other", CATEGORIES["other"])[0]
