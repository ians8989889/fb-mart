#!/usr/bin/env python3
"""批量探查 FB 社團：確認登入可看性、型態（market/discuss）、商品數量"""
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

# 待測社團：ID, 名稱, 推測型態
GROUPS = [
    ("965853323839059", "台北新北桃園家具家電", "market"),
    ("1385965354791884", "屏東高雄全新二手拍賣", "market"),
    ("1674453666199238", "台灣最大全新二手買賣", "market"),
    ("1096262305511392", "台南拾荒趣", "discuss"),
    ("337297436780284", "MarketPlace臉書拍賣台灣", "market"),
]

with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": 1366, "height": 900}, user_agent="Mozilla/5.0 Chrome/158.0")
    ctx.add_cookies(cookies)
    page = ctx.new_page()

    for gid, name, guess in GROUPS:
        url = f"https://www.facebook.com/groups/{gid}/"
        try:
            page.goto(url, timeout=45000, wait_until="domcontentloaded")
            time.sleep(5)
            if page.url.startswith("https://www.facebook.com/login"):
                print(f"[{name}] ❌ 跳登入（私密或需加入）")
                continue
            # 抓商品數量 + 型態線索
            r = page.evaluate("""() => {
                const NT = String.fromCharCode(78,84,36);
                let prices = 0, articles = 0;
                const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
                let g = 0;
                while (walker.nextNode() && g < 20000) {
                    g++;
                    const n = walker.currentNode;
                    if (n.parentElement && ['SCRIPT','STYLE','NOSCRIPT'].includes(n.parentElement.tagName)) continue;
                    if (n.textContent.indexOf(NT) >= 0) prices++;
                }
                articles = document.querySelectorAll('[role=article]').length;
                const body = document.body.innerText || '';
                const hasMarket = body.indexOf('商品拍賣') >= 0 || body.indexOf('商品買賣') >= 0;
                const hasDiscuss = body.indexOf('討論區') >= 0;
                // 抓社團名與成員數
                const m = body.match(/[\\u4e00-\\u9fff]{2,20}[\\n\\s·]*(公開社團|私密社團)/);
                const member = body.match(/([\\d.]+[萬千]?)\\s*位成員/);
                return {prices, articles, hasMarket, hasDiscuss, member: member ? member[1] : '?'};
            }""")
            ptype = "market" if r["hasMarket"] else ("discuss" if r["hasDiscuss"] else "未知")
            print(f"[{name}] ✅ 成員={r['member']} | NT$價格數={r['prices']} | article={r['articles']} | 型態={ptype}")
        except Exception as e:
            print(f"[{name}] ⚠️ 錯誤: {str(e)[:60]}")
    b.close()
