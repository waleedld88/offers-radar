"""Create the Web Push key pair once and add it to .env (never prints the private key).

  python scripts/make_vapid_keys.py

VAPID_PUBLIC_KEY goes into the dashboard as well (it's public). VAPID_PRIVATE_KEY stays secret:
.env locally and a GitHub secret in Actions. Making new keys means every phone has to allow
notifications again.
"""
import base64
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

ENV = Path(__file__).resolve().parent.parent / ".env"


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def main():
    text = ENV.read_text(encoding="utf-8-sig") if ENV.exists() else ""
    if "VAPID_PRIVATE_KEY=" in text and any(
            ln.startswith("VAPID_PRIVATE_KEY=") and len(ln) > 20 for ln in text.splitlines()):
        print("VAPID keys already in .env; not replacing them.")
        return
    key = ec.generate_private_key(ec.SECP256R1())
    private = b64url(key.private_numbers().private_value.to_bytes(32, "big"))
    public = b64url(key.public_key().public_bytes(serialization.Encoding.X962,
                                                  serialization.PublicFormat.UncompressedPoint))
    lines = [ln for ln in text.splitlines() if not ln.startswith(("VAPID_PRIVATE_KEY=", "VAPID_PUBLIC_KEY="))]
    lines += [f"VAPID_PRIVATE_KEY={private}", f"VAPID_PUBLIC_KEY={public}"]
    ENV.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("Added VAPID keys to .env. Public key (safe to share):", public)


if __name__ == "__main__":
    main()
