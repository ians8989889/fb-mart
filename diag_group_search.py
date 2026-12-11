#!/usr/bin/env python3
"""探查 FB 社團搜尋頁的實際 DOM 結構（單一關鍵字，抓 body 文字 + 所有 group 相關 href）"""
import os, re, time, urllib.parse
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
                        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/158.0")
    ctx.add_cookies(cookies)
    page = ctx.new_page()
    page.goto("https://www.facebook.com/", timeout=60000, wait_until="domcontentloaded")
    time.sleep(3)
    print("登入後 url:", page.url, file=__import__("sys").stderr)

    # 用 groups 直接搜尋的網址格式改試
    for url in [
        "https://www.facebook.com/groups/search/groups/?q=二手車",
        "https://www.facebook.com/search/groups/?q=二手車",
    ]:
        print(f"\n=== 嘗試 {url} ===")
        try:
            page.goto(url, timeout=60000, wait_until="domcontentloaded")
            time.sleep(6)
            print("實際 url:", page.url)
            # 抓所有含 groups 的 href
            hrefs = page.eval_on_selector_all(
                'a',
                "els => els.map(e => e.getAttribute('href')||'').filter(h => h.includes('groups'))"
            )
            print(f"含 groups 的 <a> 數: {len(hrefs)}")
            for h in hrefs[:15]:
                print("   ", h[:80])
            # 抓 body 前 800 字看內容
            body = page.evaluate("document.body.innerText.slice(0,800)")
            print("--- body 前 800 字 ---")
            print(body)
        except Exception as e:
            print("失敗:", str(e)[:100])
        time.sleep(3)
    b.close()
