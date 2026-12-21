"""What a free-text search means: a kind of food or a restaurant's name, and which city.

People type sentences, not names: «مطاعم لحم بالرياض» is the food "meat" in Riyadh, not a restaurant
called "مطاعم لحم بالرياض". And "meat" means any dish with meat in it (a beef burger, kabsa, bukhari,
grills), so the search fans out to those dishes. The SQL side (offer_matches, migration 009) uses
the same words to filter the list.
"""
import re

from pipeline.textnorm import norm_text

# Words that carry no subject: "مطاعم … بالرياض", "أبي عروض …".
FILLER = {"مطاعم", "مطعم", "عروض", "عرض", "خصم", "خصومات", "كود", "كوبون", "في", "من", "على", "عند",
          "ابي", "ابغي", "ابغا", "افضل", "ارخص", "اليوم", "الحين", "قريب", "مني", "وجبات", "وجبه", "اكل", "اكلات"}
CITY_WORDS = {"الرياض": "riyadh", "بالرياض": "riyadh", "رياض": "riyadh",
              "تبوك": "tabuk", "بتبوك": "tabuk"}

# A food group → the dishes to look for. "لحم" is any dish with meat, never raw meat.
DISHES = {
    "لحم": ["برجر لحم", "مندي لحم", "كبسة لحم", "بخاري لحم", "مشاوي", "كباب", "ستيك لحم", "مظبي", "حنيذ"],
    "دجاج": ["برجر دجاج", "مندي دجاج", "بروستد", "شواية دجاج", "شاورما دجاج"],
    "رز": ["مندي", "كبسة", "بخاري", "مضغوط", "مظبي"],
    "مشاوي": ["مشاوي", "كباب", "شيش طاووق", "مشويات", "اوصال", "تكه"],
    "بحري": ["سمك", "روبيان", "مأكولات بحرية"],
}
ALIASES = {"لحوم": "لحم", "لحمه": "لحم", "meat": "لحم", "beef": "لحم", "steak": "لحم", "ستيك": "لحم",
           "فراخ": "دجاج", "chicken": "دجاج", "ارز": "رز", "مشويات": "مشاوي", "مشوي": "مشاوي",
           "سمك": "بحري", "مأكولات بحريه": "بحري", "ماكولات بحريه": "بحري"}
# Single dishes the dashboard knows (chips and food_terms): a food, not a restaurant.
FOODS = {"بيتزا", "برقر", "برجر", "شاورما", "بروستد", "قهوه", "حلويات", "حلا", "سوشي", "مندي", "كبسه", "بخاري",
         "مضغوط", "فطور", "ايس كريم", "باستا", "ساندويتش", "عصير", "كيك", "دونات", "كباب", "ستيك", "فلافل"}


def understand(text: str | None) -> dict:
    """{"kind": "food" | "category" | "restaurant" | "", "subject": the food group, category word or name,
    "city": "riyadh"|"tabuk"|"", and for a category "category": its id}.
    "restaurant" means any named thing: a restaurant, shop, brand, product or movie («ايفون 17», «فيلم افاتار»)."""
    words, city = [], ""
    for w in norm_text(text).split():
        if w in CITY_WORDS:
            city = CITY_WORDS[w]
        elif w not in FILLER:
            words.append(w)
    subject = " ".join(words)
    group = ALIASES.get(subject, subject)
    if group in DISHES or subject in FOODS:
        return {"kind": "food", "subject": group, "city": city}
    # several foods: «رز ولحم», «مشاوي و رز» → the main one (meat first, then the first named)
    parts = [ALIASES.get(w[1:] if w.startswith("و") and w[1:] else w, w[1:] if w.startswith("و") and w[1:] else w)
             for w in words if w != "و"]
    if len(parts) > 1 and all(x in DISHES or x in FOODS for x in parts):
        main = "لحم" if "لحم" in parts else next((x for x in parts if x in DISHES), parts[0])
        return {"kind": "food", "subject": main, "city": city}
    # a whole category («افلام», «سوبرماركت», «جوالات وإلكترونيات»): every word is a category word
    from pipeline.categories import CATEGORIES, category_of_label, category_of_words
    by_label = category_of_label(subject)
    if by_label:   # the chip's own label: search its plainest word («سينما وأفلام» → سينما)
        return {"kind": "category", "subject": CATEGORIES[by_label][2][0], "city": city, "category": by_label}
    cats = {category_of_words(w) for w in parts}
    if subject and None not in cats and len(cats) == 1:
        return {"kind": "category", "subject": subject, "city": city, "category": cats.pop()}
    return {"kind": "restaurant" if subject else "", "subject": subject, "city": city}


def dishes(food: str) -> list[str]:
    """What to search for a food: its dishes, or the food itself."""
    group = ALIASES.get(norm_text(food), norm_text(food))
    return DISHES.get(group, [food])


def is_food_offer(offer: dict, food: str) -> bool:
    """Does an offer serve this food? Looks at the restaurant, description and dishes."""
    text = norm_text(" ".join(str(offer.get(k) or "") for k in ("restaurant_label", "description_ar"))
                     + " " + " ".join(offer.get("items") or []))
    group = ALIASES.get(norm_text(food), norm_text(food))
    words = {group, *(norm_text(d) for d in DISHES.get(group, []))}   # "برجر لحم", not every burger
    words |= {a for a, g in ALIASES.items() if g == group}
    # whole words (with ال/بال/و in front, ه/ات after), so "ستيك" never matches "ستيكرات"
    return any(w and re.search(rf"(?:^|\s)(?:و|ب|ال|بال|وال)?{re.escape(w)}(?:ه|ات)?(?=\s|$|[^\w])", text)
               for w in words)
