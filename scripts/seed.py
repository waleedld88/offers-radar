"""Load default keywords, hashtags and search queries into Supabase. Safe to run again.

  python scripts/seed.py
  python scripts/seed.py --add telegram_channel @riyadh_offers
  python scripts/seed.py --add snap_username albaik
  python scripts/seed.py --add alert_feed https://www.google.com/alerts/feeds/...
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from common import db  # noqa: E402

KEYWORDS_AR = ["عروض مطاعم الرياض", "عروض مطاعم تبوك", "خصم مطعم الرياض", "خصم مطعم تبوك",
               "افتتاح مطعم الرياض", "افتتاح مطعم تبوك", "عرض 1+1 مطعم", "وجبة بـ ريال الرياض",
               "عرض اليوم مطعم الرياض", "كود خصم مطعم",
               # restaurant-app and first-order offers
               "خصم أول طلب تطبيق مطعم", "حمل التطبيق خصم مطعم", "كود خصم تطبيق مطعم الرياض",
               "عرض العملاء الجدد مطعم", "كود خصم أول طلب مطاعم", "عروض تطبيقات المطاعم السعودية",
               "كود خصم كنتاكي", "عروض بيتزا رام",
               # delivery apps (indirect offers posted on news/social)
               "كود خصم جاهز", "عروض هنقرستيشن", "كود خصم كيتا", "عروض كيتا السعودية",
               "كود خصم مرسول", "عروض تويو مطاعم", "كود خصم كريم فود", "كود خصم ذا شفز",
               # bank/wallet offers and birthday rewards
               "خصم مطاعم بطاقة الراجحي", "عروض مطاعم stc bank", "خصم مطاعم مكافأة", "عروض مطاعم urpay",
               "هدية يوم الميلاد تطبيق مطعم"]
KEYWORDS_EN = ["restaurant offer Riyadh", "restaurant offer Tabuk", "restaurant discount Riyadh",
               "grand opening restaurant Riyadh", "first order discount restaurant app Saudi",
               "KFC Saudi Arabia promo code", "Jahez promo code", "HungerStation promo code", "Keeta Saudi discount"]
HASHTAGS = ["عروض_الرياض", "عروض_مطاعم", "مطاعم_الرياض", "مطاعم_تبوك", "عروض_تبوك", "افتتاح_مطعم",
            "اول_طلب", "كود_خصم_مطاعم", "عروض_جاهز", "عروض_هنقرستيشن", "عروض_كيتا", "اكواد_توصيل"]
TELEGRAM_CHANNELS = ["aroodnews", "almowafir", "offersksa", "hungerstation", "offers_saudi"]
APIFY_ACCOUNTS = [
    "from:HungerStation", "from:JahezApp", "from:KeetaKSA", "from:AppMrsool",
    "from:KFCKSA", "from:ALBAIK", "from:DominosKSA", "from:PizzaHut_Saudi", "from:shawarmersa",
    # official Instagram accounts, checked on Apify on 20 Dec 2026 (verified / large following)
    "ig:mcdonaldsksa", "ig:albaik", "ig:kuduksa", "ig:herfyfsc", "ig:dominosksa", "ig:shawarmersa",
    "ig:burgerkingksa", "ig:hardeesksa", "ig:pizzahutsaudi", "ig:kfcarabia", "ig:papajohnsksa",
]
SEARCH_QUERIES = [f"site:{site} {q}" for site in ("instagram.com", "tiktok.com", "x.com")
                  for q in ("عرض مطعم الرياض", "عرض مطعم تبوك", "خصم مطعم الرياض", "عروض مطاعم تبوك",
                            "خصم أول طلب تطبيق مطعم", "كود خصم كيتا", "كود خصم هنقرستيشن", "كود خصم جاهز")]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--add", nargs=2, metavar=("KIND", "VALUE"))
    args = p.parse_args()
    t = db.client()
    if args.add:
        kind, value = args.add
        t.table("watch_lists").upsert({"kind": kind, "value": value.strip()}, on_conflict="kind,value").execute()
        print(f"added {kind}: {value}")
        return
    rows = ([{"kind": "keyword", "value": k, "lang": "ar"} for k in KEYWORDS_AR]
            + [{"kind": "keyword", "value": k, "lang": "en"} for k in KEYWORDS_EN]
            + [{"kind": "hashtag", "value": h, "lang": "ar"} for h in HASHTAGS]
            + [{"kind": "telegram_channel", "value": ch, "lang": "ar"} for ch in TELEGRAM_CHANNELS]
            + [{"kind": "apify_query", "value": q, "lang": "ar"} for q in APIFY_ACCOUNTS])
    t.table("watch_lists").upsert(rows, on_conflict="kind,value", ignore_duplicates=True).execute()
    t.table("search_queries").upsert([{"query": q} for q in SEARCH_QUERIES], on_conflict="query",
                                     ignore_duplicates=True).execute()
    print(f"seeded {len(rows)} watch-list rows and {len(SEARCH_QUERIES)} search queries")


if __name__ == "__main__":
    main()
