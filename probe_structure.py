#!/usr/bin/env python3
"""探查 FB 商品拍賣社團的卡片結構"""
import time, json
from playwright.sync_api import sync_playwright

_LIBDIR = "/home/aibot/litmedia-signin/libs/extracted/usr/lib/x86_64-linux-gnu"
import os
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
    ctx = b.new_context(viewport={"width": 1366, "height": 900},
                        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/158.0 Safari/537.36")
    ctx.add_cookies(cookies)
    pg = ctx.new_page()
    pg.goto("https://www.facebook.com/groups/1631646100401047/", timeout=60000, wait_until="domcontentloaded")
    time.sleep(6)

    # 用 TextWalker 找含 NT$ / FREE / 台灣 的文字節點，往上找卡片
    result = pg.evaluate("""() => {
        const NT = String.fromCharCode(78,84,36);  // NT$
        const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
        const out = [];
        let guard = 0;
        while (walker.nextNode() && guard < 5000) {
            guard++;
            const t = walker.currentNode.textContent;
            if (t.indexOf(NT) >= 0 || t.indexOf('FREE') >= 0 || t.indexOf('台灣') >= 0 || t.indexOf('台中') >= 0) {
                let n = walker.currentNode.parentElement;
                for (let i = 0; i < 9 && n; i++) n = n.parentElement;
                const card = n ? (n.innerText || '').replace(/\\n/g, ' | ').slice(0, 220) : '';
                out.push({hit: t.trim().slice(0, 50), card: card});
            }
        }
        return out.slice(0, 20);
    }""")

    for r in result[:15]:
        print("命中:", r["hit"])
        print("  卡片:", r["card"])
        print()
    b.close()
