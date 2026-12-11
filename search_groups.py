#!/usr/bin/env python3
"""搜尋 FB 社團名 → 抓 group_id + 名稱，供新增到 groups.txt。
學術研究用途。
"""
import os, sys, re, time, urllib.parse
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

# 要搜尋的社團名 → 型態預判
TARGETS = [
    # A. 換物 / 贈物大社團
    ("歡樂提熊LDS", "market"),
    ("不要再買了", "market"),
    ("拾荒", "discuss"),
    ("Taiwan Give", "discuss"),
    ("Taiwan Barter", "market"),
    ("贈物網", "discuss"),
    # C. 汽機車 / 機具社團
    ("台灣二手車買賣", "market"),
    ("中古車買賣", "market"),
    ("機車買賣", "market"),
    ("重機買賣", "market"),
    ("中古重機械", "market"),
    ("怪手買賣", "market"),
    ("挖土機買賣", "market"),
    ("堆高機買賣", "market"),
    ("發電機買賣", "market"),
]


def main():
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True, args=["--no-sandbox"])
        ctx = b.new_context(viewport={"width": 1366, "height": 900},
                            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/158.0")
        ctx.add_cookies(cookies)
        page = ctx.new_page()
        page.goto("https://www.facebook.com/", timeout=60000, wait_until="domcontentloaded")
        time.sleep(3)
        print(f"[登入] url={page.url[:50]}", file=sys.stderr)

        for name, typ in TARGETS:
            try:
                url = f"https://www.facebook.com/search/groups/?q={urllib.parse.quote(name)}"
                page.goto(url, timeout=60000, wait_until="domcontentloaded")
                time.sleep(5)
                anchors = page.eval_on_selector_all(
                    'a[href*="/groups/"]',
                    "els => els.map(e => ({href: e.href, text: (e.innerText||'').trim()}))"
                )
                seen = set()
                print(f"\n### {name} (預判 {typ})")
                cnt = 0
                for a in anchors:
                    m = re.search(r"/groups/(\d+)", a["href"])
                    if not m:
                        continue
                    gid = m.group(1)
                    if gid in seen:
                        continue
                    seen.add(gid)
                    gname = a["text"].replace("\n", " ")[:45]
                    if len(gname) < 2:
                        continue
                    print(f"{gid}|{gname}|{typ}")
                    cnt += 1
                    if cnt >= 5:
                        break
                if cnt == 0:
                    print("  (無結果，可能需調整關鍵字或搜尋頁結構變了)")
            except Exception as e:
                print(f"\n### {name} 失敗: {str(e)[:100]}")
            time.sleep(6)  # 社團間冷卻，避風控

        b.close()


if __name__ == "__main__":
    main()
