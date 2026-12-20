"""Load well-known restaurant chains in Saudi Arabia so you can pick favorites from a list.

  python scripts/seed_restaurants.py

Safe to run again (existing restaurants are matched, not duplicated). Local restaurants that
aren't here get added automatically when one of their offers is found.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline import restaurants  # noqa: E402

CHAINS = [
    # burgers & fried chicken
    ("البيك", "Albaik"), ("هرفي", "Herfy"), ("كودو", "Kudu"), ("ماكدونالدز", "McDonald's"),
    ("كنتاكي", "KFC"), ("برجر كنج", "Burger King"), ("هارديز", "Hardee's"), ("بوبايز", "Popeyes"),
    ("تكساس تشيكن", "Texas Chicken"), ("وينج ستوب", "Wingstop"), ("همبرقيني", "Hamburgini"),
    ("برجرايززر", "Burgerizzr"), ("فايف قايز", "Five Guys"), ("شيك شاك", "Shake Shack"),
    ("فدركرز", "Fuddruckers"), ("سكشن بي", "Section B"), ("الطازج", "Al Tazaj"),
    # pizza
    ("دومينوز", "Domino's"), ("بيتزا هت", "Pizza Hut"), ("بابا جونز", "Papa John's"),
    ("ليتل سيزرز", "Little Caesars"), ("مايسترو بيتزا", "Maestro Pizza"),
    # shawarma, grills, Saudi & Arabic
    ("شاورمر", "Shawarmer"), ("ماما نورة", "Mama Noura"), ("بيت الشواية", "Shawaya House"),
    ("الرومانسية", "Al Romansiah"), ("قرية نجد", "Najd Village"), ("زعتر وزيت", "Zaatar w Zeit"),
    # casual dining
    ("ابل بيز", "Applebee's"), ("تشيليز", "Chili's"), ("تي جي آي فرايديز", "TGI Fridays"),
    ("تكساس رود هاوس", "Texas Roadhouse"), ("ناندوز", "Nando's"), ("صب واي", "Subway"),
    ("سوشي يوشي", "Sushi Yoshi"),
    # coffee & sweets
    ("ستاربكس", "Starbucks"), ("دانكن", "Dunkin'"), ("تيم هورتنز", "Tim Hortons"),
    ("بارنز", "Barn's"), ("د. كيف", "Dr.Cafe"), ("هاف مليون", "Half Million"),
    ("كرسبي كريم", "Krispy Kreme"), ("باسكن روبنز", "Baskin Robbins"), ("سينابون", "Cinnabon"),
]

if __name__ == "__main__":
    ids = {restaurants.resolve(ar, en, None) for ar, en in CHAINS}
    print(f"{len(ids)} restaurants in the list")
