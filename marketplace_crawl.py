#!/usr/bin/env python3
"""
FB Marketplace 離線爬蟲 — 搜熱門關鍵字，抓價格/標題/地點/連結，存 items.db（同社團表）。
用法：
  .venv/bin/python marketplace_crawl.py [--keywords 顯卡,筆電,手機]
預設關鍵字清單見下方 DEFAULT_KEYWORDS。
"""
import os, re, sqlite3, sys, time, argparse
from playwright.sync_api import sync_playwright

_LIBDIR = "/home/aibot/litmedia-signin/libs/extracted/usr/lib/x86_64-linux-gnu"
if os.path.isdir(_LIBDIR):
    os.environ["LD_LIBRARY_PATH"] = _LIBDIR + ":" + os.environ.get("LD_LIBRARY_PATH", "")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
COOKIE_FILE = os.path.join(BASE_DIR, "cookies.txt")
DB_FILE = os.path.join(BASE_DIR, "items.db")

DEFAULT_KEYWORDS = [
    "顯卡", "筆電", "電腦", "手機", "腳踏車", "自行車",
    "電視", "冰箱", "洗衣機", "床", "桌子", "椅子",
    "相機", "耳機", "平板", "螢幕", "嬰兒車", "遊戲機",
    # 汽機車
    "二手車", "中古車", "機車", "重機", "電動車",
    # 工程機具
    "怪手", "挖土機", "堆高機", "發電機",
]

MARKETPLACE_SEARCH = "https://www.facebook.com/marketplace/taiwan/search/?query={}"


def load_cookies():
    cookies = []
    for line in open(COOKIE_FILE):
        line = line.strip()
        if line and "=" in line:
            k, v = line.split("=", 1)
            cookies.append({"name": k, "value": v, "domain": ".facebook.com", "path": "/"})
    return cookies


def init_db():
    conn = sqlite3.connect(DB_FILE)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            group_id TEXT, group_name TEXT,
            seller TEXT, title TEXT,
            price INTEGER, price_tag TEXT,
            location TEXT, region TEXT,
            category TEXT,
            posted TEXT, url TEXT, crawled_at TEXT,
            condition TEXT,
            UNIQUE(group_id, title, price)
        )
    """)
    # 舊 DB 缺 condition 欄位 → 補加（LLM 精判新舊 tag 用）
    cols = [r[1] for r in conn.execute("PRAGMA table_info(items)").fetchall()]
    if "condition" not in cols:
        conn.execute("ALTER TABLE items ADD COLUMN condition TEXT")
        conn.commit()
    return conn


def parse_price(s):
    """把 '$18,000' / 'NT$6,655' 轉成整數。回 None 代表無法解析。"""
    if not s:
        return None
    m = re.search(r"[\d,]+", s)
    if not m:
        return None
    return int(m.group(0).replace(",", ""))


def parse_card(text, url):
    """
    Marketplace 卡片 innerText 格式（換行分段）：
      'NT$300\\nGT1030 D5 2G...\\n台中市'
      'NT$45,000\\nNT$49,000\\nB850+9800X3D\\nToufen'  (雙價：低價|原價)
      '剛剛上架\\nNT$34,500\\nMSI 微星...\\n台北市'      (時間前綴)
      '免費\\n貼換顯卡4060ti...\\n台中市'                 (免費)
    回 (price, title, location)，price 用整數，免費=0
    """
    parts = [p.strip() for p in text.split("\n") if p.strip()]
    # 去掉「剛剛上架」「已降價」「Sponsored」等非內容前綴
    SKIP_PREFIX = ("剛剛上架", "已降價", "Sponsored", "更多", "查看", "今天", "昨天")
    parts = [p for p in parts if p not in SKIP_PREFIX and not p.startswith(tuple(SKIP_PREFIX))]
    if not parts:
        return None, None, None

    price = None
    title = None
    location = None
    idx = 0
    # 前面連續的價格段（NT$ 或 $ 開頭，或「免費」）
    price_vals = []
    while idx < len(parts) and (
        parts[idx].startswith("NT$") or parts[idx].startswith("$")
        or parts[idx].startswith("免費")
    ):
        if parts[idx].startswith("免費"):
            price_vals.append(0)
        else:
            p = parse_price(parts[idx])
            if p is not None:
                price_vals.append(p)
        idx += 1
    if price_vals:
        price = min(price_vals)  # 雙價取較低的特價
    # 剩下的第一個是標題，最後一個若像地點（純中文縣市/區）則為地點
    rest = parts[idx:]
    if rest:
        title = rest[0]
        if len(rest) >= 2 and re.fullmatch(r"[\u4e00-\u9fff]{2,8}[市縣區]{0,2}", rest[-1]):
            location = rest[-1]
        # 標題若極短且最後是地點，用整個 rest 拼標題
    return price, title, location


def crawl_keyword(pg, keyword, conn, max_scrolls=5, max_items=50):
    """搜單一關鍵字，捲動抓商品，存 DB。回抓到筆數。"""
    url = MARKETPLACE_SEARCH.format(keyword)
    pg.goto(url, timeout=60000, wait_until="domcontentloaded")
    time.sleep(6)
    for _ in range(max_scrolls):
        pg.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        time.sleep(2)

    # 抓 a[href 含 marketplace/item]，去重（用 item id）
    hrefs = pg.eval_on_selector_all(
        'a[href*="marketplace/item"]', "els => els.map(e => e.href)")
    texts = pg.eval_on_selector_all(
        'a[href*="marketplace/item"]', "els => els.map(e => e.innerText)")

    seen = set()
    added = 0
    now = str(int(time.time() * 1000))
    for href, txt in zip(hrefs, texts):
        if added >= max_items:
            break
        # 用 item id 去重（/item/<id>/）
        m = re.search(r"/item/(\d+)", href)
        item_id = m.group(1) if m else href
        # 去掉 ref 參數，取乾淨商品連結
        clean_url = href.split("?ref=")[0].split("&ref")[0]
        if item_id in seen:
            continue
        seen.add(item_id)

        price, title, location = parse_card(txt, clean_url)
        if not title:
            continue  # 無標題卡片跳過
        try:
            conn.execute(
                "INSERT OR IGNORE INTO items (group_id, group_name, seller, title, price, price_tag, location, region, category, posted, url, crawled_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                ("marketplace", "FB Marketplace", None, title, price,
                 "NT$" if price is not None else "面議", location, None, None, None, clean_url, now),
            )
            added += 1
        except Exception:
            pass
    conn.commit()
    return added


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--keywords", type=str, default=None,
                    help="逗號分隔關鍵字，例如 顯卡,筆電")
    ap.add_argument("--max-scrolls", type=int, default=5)
    ap.add_argument("--max-items", type=int, default=50)
    args = ap.parse_args()

    keywords = args.keywords.split(",") if args.keywords else DEFAULT_KEYWORDS
    keywords = [k.strip() for k in keywords if k.strip()]

    conn = init_db()
    cookies = load_cookies()

    with sync_playwright() as p:
        b = p.chromium.launch(headless=True, args=["--no-sandbox"])
        ctx = b.new_context(user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/158.0 Safari/537.36")
        ctx.add_cookies(cookies)
        pg = ctx.new_page()

        total = 0
        for kw in keywords:
            try:
                n = crawl_keyword(pg, kw, conn, args.max_scrolls, args.max_items)
                total += n
                print(f"[{kw}] +{n} 筆")
            except Exception as e:
                print(f"[{kw}] 失敗: {str(e)[:80]}")
            time.sleep(3)  # 關鍵字間隔，避免 FB 風控

        b.close()

    # 統計
    cnt = conn.execute("SELECT COUNT(*) FROM items WHERE group_id='marketplace'").fetchone()[0]
    print(f"\n完成。FB Marketplace 累計 {cnt} 筆（本輪新增 {total}）。")
    conn.close()


if __name__ == "__main__":
    main()
