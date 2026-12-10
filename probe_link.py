#!/usr/bin/env python3
"""探查：fbid 連結 vs NT$ 價格 的數量與順序對應"""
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
    pg.goto("https://www.facebook.com/groups/1631646100401047/", timeout=60000, wait_until="domcontentloaded")
    time.sleep(6)

    r = pg.evaluate("""() => {
        // 排除 script/style 的 walker
        const NT = String.fromCharCode(78,84,36);
        const links = [...document.querySelectorAll('a[href]')]
            .map(a => a.getAttribute('href') || '')
            .filter(h => h.indexOf('fbid') >= 0 && h.indexOf('comment_id') < 0 && h.indexOf('set=') >= 0);
        // 每個商品「卡片」：找含 fbid 連結的 <a>，它的圖片和同容器內有 NT$ 價格
        // 先看 fbid 連結數量 vs NT$ 數量
        const prices = [];
        const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
        while (walker.nextNode()) {
            const n = walker.currentNode;
            if (n.parentElement && ['SCRIPT','STYLE','NOSCRIPT'].includes(n.parentElement.tagName)) continue;
            const t = n.textContent;
            if (t.indexOf(NT) >= 0) prices.push(t.trim());
        }
        return {linkCount: links.length, priceCount: prices.length, links: links.slice(0,8), prices: prices.slice(0,8)};
    }""")
    print("fbid 連結數:", r["linkCount"], "| 價格數:", r["priceCount"])
    print("連結:", r["links"])
    print("價格:", r["prices"])
    b.close()
