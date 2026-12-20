"""Prepare the dashboard folder: config.js (public values only) and PNG app icons.

  python scripts/build_dashboard.py

config.js holds the Supabase URL, the *publishable* key and the push public key. They're meant to be
public (the page runs in the browser; Row Level Security protects the data). Never the secret key.
Netlify runs this as its build command with the same names set as environment variables.
"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from common import config  # noqa: E402  (loads .env)

DASH = ROOT / "dashboard"


def write_config():
    anon = config.env("SUPABASE_ANON_KEY") or ""
    if anon.startswith("sb_secret") or "service_role" in anon:
        raise SystemExit("SUPABASE_ANON_KEY looks like the SECRET key; it must be the publishable key.")
    cfg = {"supabaseUrl": config.env("SUPABASE_URL"), "supabaseAnonKey": anon,
           "vapidPublicKey": config.env("VAPID_PUBLIC_KEY") or ""}
    missing = [k for k, v in cfg.items() if not v and k != "vapidPublicKey"]
    if missing:
        raise SystemExit(f"missing in .env: {missing}")
    (DASH / "config.js").write_text(f"window.RADAR_CONFIG = {json.dumps(cfg)};\n", encoding="utf-8")
    print("wrote dashboard/config.js")


def write_icons():
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        print("Pillow not installed: skipping PNG icons (pip install pillow)")
        return
    for size in (192, 512):
        path = DASH / f"icon-{size}.png"
        if path.exists():
            continue
        s = size / 512
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([0, 0, size - 1, size - 1], radius=int(112 * s), fill="#14142b")
        c = size / 2
        for r, color, w in ((150, "#e0612b", 26), (90, "#9fb83f", 26)):
            d.ellipse([c - r * s, c - r * s, c + r * s, c + r * s], outline=color, width=max(2, int(w * s)))
        d.line([c, c, c + 114 * s, c - 106 * s], fill="#d3f35b", width=max(3, int(30 * s)))
        d.ellipse([c - 34 * s, c - 34 * s, c + 34 * s, c + 34 * s], fill="#d3f35b")
        img.save(path)
        print("wrote", path.name)


if __name__ == "__main__":
    os.chdir(ROOT)
    write_config()
    write_icons()
