#!/usr/bin/env python3
"""探查商品卡片的完整結構：賣家名、時間、連結、標題、價格、地點的 DOM 位置"""
import os, time, json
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
    ctx = b.new_context(viewport={"width": 1366, "height": 900},
                        user_agent="Mozilla/5.0 Windows Chrome/158.0")
    ctx.add_cookies(cookies)
    pg = ctx.new_page()
    pg.goto("https://www.facebook.com/groups/1631646100401047/", timeout=60000, wait_until="domcontentloaded")
    time.sleep(6)

    # 抓所有商品卡片的：價格節點 + 最靠近的 <a href>（貼文連結）+ 賣家名 + 時間
    result = pg.evaluate("""() => {
        const NT = String.fromCharCode(78,84,36);
        const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
        const out = [];
        const seen = new Set();
        let g = 0;
        while (walker.nextNode() && g < 20000) {
            g++;
            const node = walker.currentNode;
            const t = node.textContent;
            if (t.indexOf(NT) < 0) continue;
            const price = t.trim();
            let container = node.parentElement;
            for (let i = 0; i < 6 && container; i++) container = container.parentElement;
            if (!container) continue;
            // 找卡片內最近的 <a> 連結（貼文 permalink）
            let link = null, linkInner = '';
            const as = container.querySelectorAll('a[href]');
            for (const a of as) {
                const h = a.getAttribute('href');
                if (h && (h.indexOf('/groups/') >= 0 || h.indexOf('/posts/') >= 0 || h.indexOf('story_fbid') >= 0 && h.indexOf('utm') < 0)) {
                    // 挑最像商品貼文連結的（含 /posts/ 或 story_fbid）
                    if (h.indexOf('/posts/') >= 0 || h.indexOf('story_fbid') >= 0) {
                        if (!link) { link = h; linkInner = a.innerText.slice(0, 30); }
                    }
                }
            }
            // 圖片 alt 常有商品描述
            let imgAlt = '';
            const imgs = container.querySelectorAll('img[alt]');
            for (const im of imgs) {
                if (im.getAttribute('alt') && im.getAttribute('alt').trim().length > 2) {
                    imgAlt = im.getAttribute('alt').trim().slice(0, 60);
                    break;
                }
            }
            const key = price + (link || '');
            if (seen.has(key)) continue;
            seen.add(key);
            out.push({price, link: link || '', linkInner, imgAlt, cardText: container.innerText.slice(0, 180).replace(/\\n/g, ' | ')});
        }
        return out.slice(0, 12);
    }""")

    for i, r in enumerate(result):
        print(f"--- [{i}] 價格={r['price']}")
        print(f"   連結={r['link'][:80]}")
        print(f"   連結內文={r['linkInner']}")
        print(f"   圖片alt={r['imgAlt']}")
        print(f"   卡片={r['cardText'][:160]}")
        print()
    b.close()
