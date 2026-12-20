"""⑥ Offer seasons: extra search keywords switch on a few days before each season.

Hijri dates (Ramadan, Eids) move ~11 days earlier each year and depend on the moon sighting,
so their windows here are approximate and padded. Add next year's dates once they're announced.
"""
from datetime import date, timedelta

LEAD = timedelta(days=5)   # start searching a few days early: offers are announced ahead

# (name, start, end, keywords)
SEASONS = [
    ("رأس السنة", date(2026, 12, 28), date(2027, 1, 2), ["عروض رأس السنة مطاعم الرياض"]),
    ("يوم التأسيس", date(2027, 2, 20), date(2027, 2, 24), ["عروض يوم التأسيس مطاعم", "خصم يوم التأسيس مطعم"]),
    # Ramadan 1448: expected to start around 8 Feb 2027 (moon sighting decides)
    ("رمضان", date(2027, 2, 5), date(2027, 3, 10), ["عروض رمضان مطاعم الرياض", "عرض فطور رمضان مطعم",
                                                   "عروض سحور الرياض", "عروض رمضان مطاعم تبوك"]),
    # Eid al-Fitr ~9-10 Mar 2027, Eid al-Adha ~16-17 May 2027 (approximate)
    ("عيد الفطر", date(2027, 3, 7), date(2027, 3, 14), ["عروض العيد مطاعم الرياض", "عروض عيد الفطر مطاعم"]),
    ("عيد الأضحى", date(2027, 5, 13), date(2027, 5, 21), ["عروض عيد الأضحى مطاعم", "عروض العيد مطاعم تبوك"]),
    ("اليوم الوطني", date(2027, 9, 19), date(2027, 9, 25), ["عروض اليوم الوطني مطاعم", "عروض اليوم الوطني 97"]),
    ("الجمعة البيضاء", date(2027, 11, 22), date(2027, 11, 30), ["عروض الجمعة البيضاء مطاعم", "white friday مطاعم"]),
]


def active(today: date | None = None) -> list[tuple[str, list[str]]]:
    today = today or date.today()
    return [(name, kws) for name, start, end, kws in SEASONS if start - LEAD <= today <= end]


def active_keywords(today: date | None = None) -> list[str]:
    return [k for _, kws in active(today) for k in kws]
