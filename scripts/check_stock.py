#!/usr/bin/env python3
"""Check whether a product page is in stock.

Designed to run inside GitHub Actions (where outbound internet is available).
Uses only the Python standard library so no `pip install` step is needed.

The script fetches the product page, runs a keyword heuristic to decide whether
the item looks in stock, and writes the result to $GITHUB_OUTPUT so a later
workflow step can decide whether to raise an alert.

Configuration (via environment variables):
  PRODUCT_URL   the page to check (required)
  PRODUCT_NAME  a human-friendly label for the product (optional)
"""

import gzip
import html
import os
import re
import sys
import time
import urllib.error
import urllib.request

# --- Stock heuristics -------------------------------------------------------
# Phrases that mean the item is NOT available. If any of these appear we treat
# the product as out of stock.
OUT_OF_STOCK_MARKERS = [
    "สินค้าหมด",
    "สินค้าหมดชั่วคราว",
    "ของหมด",
    "หมดแล้ว",
    "หมดสต๊อก",
    "หมดสต็อก",
    "สินค้าหมดสต็อก",
    "สินค้าหมดสต๊อก",
    "out of stock",
    "out-of-stock",
    "sold out",
    "soldout",
    "currently unavailable",
]

# Phrases that suggest the item CAN be bought. Used only as a positive signal
# that gets reported alongside the decision; not required for an alert.
IN_STOCK_MARKERS = [
    "หยิบใส่ตะกร้า",
    "เพิ่มลงตะกร้า",
    "ใส่ตะกร้า",
    "หยิบลงตะกร้า",
    "สั่งซื้อ",
    "สั่งซื้อสินค้า",
    "ซื้อเลย",
    "พร้อมส่ง",
    "มีสินค้า",
    "add to cart",
    "add to basket",
    "buy now",
    "in stock",
]


def fetch(url, attempts=4):
    """Fetch a URL with a browser-like User-Agent, retrying transient errors."""
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "th,en;q=0.8",
        "Accept-Encoding": "gzip",
    }
    last_err = None
    for i in range(attempts):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read()
                if resp.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                charset = resp.headers.get_content_charset() or "utf-8"
                return raw.decode(charset, errors="replace")
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError) as e:
            last_err = e
            if i < attempts - 1:
                time.sleep(2 ** i)  # 1s, 2s, 4s backoff
    raise SystemExit(f"Failed to fetch {url}: {last_err}")


def visible_text(page):
    """Strip scripts/styles/tags and collapse whitespace to plain text."""
    page = re.sub(r"(?is)<script.*?>.*?</script>", " ", page)
    page = re.sub(r"(?is)<style.*?>.*?</style>", " ", page)
    text = re.sub(r"(?is)<[^>]+>", " ", page)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def find_markers(text_lower, markers):
    return [m for m in markers if m.lower() in text_lower]


def snippet_around(text, markers, width=160):
    """Return a short excerpt around the first matched marker, for context."""
    low = text.lower()
    for m in markers:
        idx = low.find(m.lower())
        if idx != -1:
            start = max(0, idx - width // 2)
            return text[start : start + width].strip()
    return ""


def write_output(**kv):
    out = os.environ.get("GITHUB_OUTPUT")
    if not out:
        return
    with open(out, "a", encoding="utf-8") as fh:
        for key, value in kv.items():
            value = str(value)
            if "\n" in value:
                fh.write(f"{key}<<__EOF__\n{value}\n__EOF__\n")
            else:
                fh.write(f"{key}={value}\n")


def main():
    url = os.environ.get("PRODUCT_URL", "").strip()
    name = os.environ.get("PRODUCT_NAME", "").strip() or url
    if not url:
        raise SystemExit("PRODUCT_URL is not set")

    page = fetch(url)
    text = visible_text(page)
    low = text.lower()

    oos_hits = find_markers(low, OUT_OF_STOCK_MARKERS)
    in_hits = find_markers(low, IN_STOCK_MARKERS)

    # Decision: treat as in stock unless an out-of-stock marker is present.
    # A false "in stock" is annoying; a false "out of stock" would miss the
    # restock entirely — so we err toward alerting and include context for the
    # user to verify.
    in_stock = len(oos_hits) == 0

    if oos_hits:
        context = snippet_around(text, OUT_OF_STOCK_MARKERS)
    elif in_hits:
        context = snippet_around(text, IN_STOCK_MARKERS)
    else:
        context = text[:160].strip()

    status = "IN_STOCK" if in_stock else "OUT_OF_STOCK"
    print(f"Product : {name}")
    print(f"URL     : {url}")
    print(f"Status  : {status}")
    print(f"OOS hits: {oos_hits}")
    print(f"In hits : {in_hits}")
    print(f"Context : {context}")

    issue_title = f"🟢 Restock alert: {name}"
    issue_body = (
        f"🟢 **อาจมีของเข้าแล้ว!** / This product looks **in stock**.\n\n"
        f"- **สินค้า / Product:** {name}\n"
        f"- **ลิงก์ / Link:** {url}\n"
        f"- **สถานะที่ตรวจได้ / Detected status:** `{status}`\n"
        f"- **สัญญาณว่ามีของ / In-stock signals:** "
        f"{', '.join(in_hits) or '(none detected)'}\n"
        f"- **สัญญาณว่าหมด / Out-of-stock signals:** "
        f"{', '.join(oos_hits) or '(none detected)'}\n\n"
        f"> ข้อความบางส่วนจากหน้าเว็บ / Page excerpt:\n> {context}\n\n"
        f"---\n"
        f"การตรวจใช้ keyword heuristic — โปรดเปิดลิงก์ยืนยันก่อนสั่งซื้อ "
        f"(Detection is heuristic — please open the link to confirm before buying.)\n\n"
        f"ปิด issue นี้เมื่อจัดการแล้ว เพื่อให้ระบบกลับมาเตือนรอบถัดไป "
        f"(Close this issue once handled so future restocks alert again.)"
    )

    write_output(
        in_stock=str(in_stock).lower(),
        status=status,
        oos_hits=", ".join(oos_hits),
        in_hits=", ".join(in_hits),
        context=context,
        product_name=name,
        product_url=url,
        issue_title=issue_title,
        issue_body=issue_body,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
