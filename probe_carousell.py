#!/usr/bin/env python3
"""探查 Carousell 商品卡片 DOM 結構"""
import os, time
from playwright.sync_api import sync_playwright

_LIBDIR = "/home/aibot/litmedia-signin/libs/extracted/usr/lib/x86_64-linux-gnu"
if os.path.isdir(_LIBDIR):
    os.environ["LD_LIBRARY_PATH"] = _LIBDIR + ":" + os.environ.get("LD_LIBRARY_PATH", "")

with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--no-sandbox"])
    pg = b.new_page(viewport={"width": 1200, "height": 800})
    pg.goto("https://tw.carousell.com/search/%E7%A1%AC%E7%A2%9F", timeout=45000)
    time.sleep(5)

    r = pg.evaluate("""() => {
        const cards = document.querySelectorAll('a[href*="/p/"]');
        const out = [];
        const seen = new Set();
        for (const c of cards) {
            const href = c.getAttribute('href') || '';
            const text = (c.innerText || '').trim();
            if (!text || seen.has(href)) continue;
            seen.add(href);
            if (text.length > 5 && text.length < 300) {
                out.push({href: href.slice(0, 70), text: text.replace(/\\n/g, ' | ').slice(0, 130)});
            }
        }
        return out.slice(0, 15);
    }""")

    print("商品卡片數:", len(r))
    for x in r:
        print(" ", x["href"])
        print("    ", x["text"])
    b.close()
