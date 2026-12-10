#!/usr/bin/env python3
"""探查剩食剩物（討論串型）社團的 article 完整結構"""
import os, time
from playwright.sync_api import sync_playwright

_LIBDIR = "/home/aibot/litmedia-signin/libs/extracted/usr/lib/x86_64-linux-gnu"
if os.path.isdir(_LIBDIR):
    os.environ["LD_LIBRARY_PATH"] = _LIBDIR + ":" + os.environ.get("LD_LIBRARY_PATH", "")

cookies = []
for line in open("/home/aibot/fb-mart/cookies.txt"):
    line = line.strip()
    if line and "=" in line:
        k, v = line.split("=", 1)
        cookies.append({"name": k, "value": v, "domain": ".facebook.com", "path": "/"})

with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": 1366, "height": 900}, user_agent="Mozilla/5.0 Chrome/158.0")
    ctx.add_cookies(cookies)
    pg = ctx.new_page()
    pg.goto("https://www.facebook.com/groups/526254427737409/", timeout=60000, wait_until="domcontentloaded")
    time.sleep(6)

    r = pg.evaluate("""() => {
        const articles = document.querySelectorAll('[role=article]');
        const out = [];
        articles.forEach((a, idx) => {
            if (idx > 8) return;
            const t = a.innerText || '';
            // 也抓內部 div 的結構：第一個有實質文字且含連結的 div
            let link = '';
            const as = a.querySelectorAll('a[href]');
            for (const x of as) {
                const h = x.getAttribute('href') || '';
                if (h.indexOf('/posts/') >= 0 || h.indexOf('story_fbid') >= 0 || h.indexOf('/groups/') >= 0 && h.indexOf('permalink') >= 0) {
                    if (h.indexOf('comment_id') < 0) { link = h; break; }
                }
            }
            out.push({
                idx,
                text: t.slice(0, 300).replace(/\\n/g, ' ⏎ '),
                link: link.slice(0, 90)
            });
        });
        return out;
    }""")

    for x in r:
        print(f"=== article[{x['idx']}] ===")
        print(f"  連結: {x['link']}")
        print(f"  文字: {x['text']}")
        print()
    b.close()
