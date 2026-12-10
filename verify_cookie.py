#!/usr/bin/env python3
"""FB cookie 驗證：載入 cookie → 看登入狀態 → 測試私密社團"""
import os, sys, time
from playwright.sync_api import sync_playwright

_LIBDIR = "/home/aibot/litmedia-signin/libs/extracted/usr/lib/x86_64-linux-gnu"
if os.path.isdir(_LIBDIR):
    os.environ["LD_LIBRARY_PATH"] = _LIBDIR + ":" + os.environ.get("LD_LIBRARY_PATH", "")

COOKIE_FILE = "/home/aibot/fb-mart/cookies.txt"

def load_cookies():
    cookies = []
    with open(COOKIE_FILE) as f:
        for line in f:
            line = line.strip()
            if not line or "=" not in line:
                continue
            k, v = line.split("=", 1)
            cookies.append({
                "name": k,
                "value": v,
                "domain": ".facebook.com",
                "path": "/",
            })
    return cookies

def main():
    cookies = load_cookies()
    print(f"載入 {len(cookies)} 個 cookie")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--no-sandbox"])
        ctx = browser.new_context(
            viewport={"width": 1366, "height": 900},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0 Safari/537.36",
        )
        ctx.add_cookies(cookies)
        page = ctx.new_page()

        # 1. 開 FB 首頁看登入狀態
        print("開 FB 首頁…")
        page.goto("https://www.facebook.com/", timeout=60000, wait_until="domcontentloaded")
        time.sleep(5)
        body = page.inner_text("body")
        logged_in = ("c_user" in [c["name"] for c in cookies]) and \
                    ("Log In" not in body[:200] if "Log In" in body else True)
        # 判斷登入：看有沒有「你要搜尋甚麼」「你的動態」或個人內容，或看是否仍停在登入頁
        is_login_page = page.url.startswith("https://www.facebook.com/login")
        print(f"URL: {page.url}")
        print(f"是否停在登入頁: {is_login_page}")
        print(f"body 前 200 字: {body[:200]}")

        # 2. 測試公開社團
        print("\n=== 開公開社團（大台中最便宜跳蚤市場）===")
        page.goto("https://www.facebook.com/groups/1631646100401047/", timeout=60000, wait_until="domcontentloaded")
        time.sleep(5)
        body = page.inner_text("body")
        articles = page.query_selector_all('[role=article]')
        print(f"貼文數(article): {len(articles)}")
        print(f"body 前 300 字: {body[:300]}")

        # 3. 測試私密社團（ID 526254427737409）
        print("\n=== 開私密社團（ID 526254427737409）===")
        page.goto("https://www.facebook.com/groups/526254427737409/", timeout=60000, wait_until="domcontentloaded")
        time.sleep(5)
        body3 = page.inner_text("body")
        articles3 = page.query_selector_all('[role=article]')
        print(f"URL: {page.url}")
        print(f"貼文數: {len(articles3)}")
        print(f"body 前 300 字: {body3[:300]}")

        browser.close()

if __name__ == "__main__":
    main()
