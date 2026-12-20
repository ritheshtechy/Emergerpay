"""Writes site/terms.html and site/privacy.html from emergerpay/core/legal.py (same text as the app).

    python tools/make_legal_pages.py
"""
from __future__ import annotations

import html
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from emergerpay import config  # noqa: E402
from emergerpay.core import legal  # noqa: E402

SITE = "https://emergerapp.vercel.app"

PAGE = """<!DOCTYPE html>
<html lang="en-IN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} – EMerger UPI Expense Tracker</title>
<meta name="description" content="{description}">
<link rel="canonical" href="{site}/{slug}">
<meta name="robots" content="index, follow, max-image-preview:large">
<meta name="theme-color" content="#0e5a4d">
<link rel="icon" href="/favicon.ico" sizes="48x48">
<link rel="icon" href="/images/icon-192.png" type="image/png" sizes="192x192">
<link rel="apple-touch-icon" href="/images/apple-touch-icon.png">
<link rel="manifest" href="/site.webmanifest">
<meta property="og:type" content="website">
<meta property="og:site_name" content="EMerger">
<meta property="og:title" content="{title} – EMerger">
<meta property="og:description" content="{description}">
<meta property="og:url" content="{site}/{slug}">
<meta property="og:image" content="{site}/images/og-image.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="EMerger Android UPI expense tracker app preview showing monthly totals and spending chart">
<meta property="og:locale" content="en_IN">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{title} – EMerger">
<meta name="twitter:description" content="{description}">
<meta name="twitter:image" content="{site}/images/og-image.png">
<style>
:root{{--brand:#0e5a4d;--deep:#062b25;--ink:#14211e;--muted:#56645f;--line:#e8e3d8;--bg:#f8f5ef;--gold:#c9a25b}}
*{{box-sizing:border-box}}
body{{margin:0;font-family:system-ui,-apple-system,"Segoe UI",Roboto,"Noto Sans",Arial,sans-serif;color:var(--ink);
background:var(--bg);line-height:1.65;font-size:17px}}
a{{color:var(--brand)}}
header{{background:var(--deep);color:#fff}}
header .wrap{{display:flex;align-items:center;justify-content:space-between;height:64px}}
header a{{color:#fff;text-decoration:none;font-weight:800;font-size:20px;display:flex;align-items:center;gap:10px}}
header a img{{width:32px;height:32px;border-radius:8px}}
header nav a{{font-size:15px;font-weight:600;color:#e6d3a8;margin-left:18px}}
@media (max-width:520px){{header nav a{{margin-left:10px;font-size:13px}}}}
.wrap{{max-width:820px;margin:0 auto;padding:0 20px}}
h1{{font-size:clamp(30px,4.5vw,42px);line-height:1.15;margin:44px 0 6px}}
.updated{{color:var(--muted);margin:0 0 28px}}
section{{background:#fff;border:1px solid var(--line);border-radius:18px;padding:20px 24px;margin:0 0 14px}}
h2{{font-size:20px;margin:0 0 8px}}
p,li{{color:var(--muted)}}
p{{margin:0 0 10px}}
ul{{margin:0 0 10px;padding-left:22px}}
.other{{margin:26px 0 50px}}
footer{{background:var(--deep);color:#a9c2bb;padding:28px 0;font-size:15px}}
footer a{{color:#e6d3a8}}
</style>
</head>
<body>
<header><div class="wrap"><a href="/"><img src="/images/icon-192.png" alt="" width="32" height="32">EMerger</a>
<nav><a href="/">Home</a><a href="/features">Features</a><a href="/contact">Contact</a><a href="/download">Download</a></nav></div></header>
<main class="wrap">
<h1>{title}</h1>
<p class="updated">Last updated: {updated} · The same text is in the app (Settings › About).</p>
{body}
<p class="other">See also our <a href="/{other_slug}">{other_title}</a>. Contact: {contact_name},
<a href="mailto:{email}">{email}</a>.</p>
</main>
<footer><div class="wrap">© 2026 EMerger · <a href="/">Home</a> · <a href="/features">Features</a> · <a href="/download">Download</a> ·
<a href="/contact">Contact</a> · <a href="/terms">Terms</a> · <a href="/privacy">Privacy</a></div></footer>
</body>
</html>
"""


def body(doc) -> str:
    out = []
    for head, paras in doc:
        parts = [f"<section>\n<h2>{html.escape(head)}</h2>"]
        bullets: list[str] = []
        for para in paras:
            if para.startswith("• "):
                bullets.append(f"<li>{html.escape(para[2:])}</li>")
                continue
            if bullets:
                parts.append("<ul>" + "".join(bullets) + "</ul>")
                bullets = []
            parts.append(f"<p>{html.escape(para)}</p>")
        if bullets:
            parts.append("<ul>" + "".join(bullets) + "</ul>")
        parts.append("</section>")
        out.append("\n".join(parts))
    return "\n".join(out)


def main() -> None:
    pages = [
        ("terms", "Terms & Conditions", legal.terms(),
         "The terms for using EMerger, the free UPI expense tracker for Android.", "privacy", "Privacy Policy"),
        ("privacy", "Privacy Policy", legal.privacy(),
         "What EMerger collects (only your name, email and daily usage counts), why, and your rights.",
         "terms", "Terms & Conditions"),
    ]
    for slug, title, doc, desc, other_slug, other_title in pages:
        text = PAGE.format(title=html.escape(title), description=html.escape(desc), site=SITE, slug=slug,
                           other_slug=other_slug, other_title=html.escape(other_title), updated=legal.LAST_UPDATED,
                           body=body(doc), contact_name=html.escape(config.CONTACT_NAME),
                           email=html.escape(config.CONTACT_EMAIL))
        with open(os.path.join(ROOT, "site", f"{slug}.html"), "w", encoding="utf-8") as f:
            f.write(text)
        print("wrote", f"site/{slug}.html")


if __name__ == "__main__":
    main()
