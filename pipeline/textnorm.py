"""Arabic/English text normalization (Python twin of norm_text() in schema.sql)."""
import re

_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_LETTERS = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ة": "ه", "ى": "ي"})
_DIACRITICS = re.compile(r"[\u064B-\u0652\u0640]")
_GENERIC = re.compile(r"\b(مطعم|مطاعم|ال?مطعم|restaurant|restaurants|resturant|ksa|sa|official)\b")


def norm_text(text: str | None) -> str:
    t = (text or "").lower().translate(_ARABIC_DIGITS).translate(_LETTERS)
    t = _DIACRITICS.sub("", t)
    return re.sub(r"\s+", " ", t).strip()


def name_key(name: str | None) -> str:
    """'مطعم البيك' / '@AlBaik' / 'Albaik Restaurant' → 'البيك' / 'albaik'. Used as a restaurant alias."""
    t = norm_text(name).replace("ڤ", "ف").lstrip("@")
    t = _GENERIC.sub(" ", t)
    return re.sub(r"[^0-9a-z\u0600-\u06FF]", "", t)


_SKEL_DROP = str.maketrans({"ا": None, "و": None, "ي": None, "ى": None, "ء": None, "ئ": None, "ؤ": None,
                            "ق": "ج", "غ": "ج", "گ": "ج", "ة": "ه"})


def skeleton(name: str | None) -> str:
    """Spelling-proof restaurant key: 'برجر كينج' = 'برجر كنج' = 'برقر كنج' → 'برجرجنج'-style consonants.
    Latin names keep their letters minus vowels: 'Burger King' → 'brgrkng'."""
    k = name_key(name).translate(_SKEL_DROP)
    return k if not k.isascii() else "".join(c for c in k if c not in "aeiouy")
