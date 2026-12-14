#!/usr/bin/env python3
"""
FB 二手社團爬蟲 v2 — 商品拍賣型 + 討論串型，抓價格/標題/地點/賣家/時間/連結/物品類別，存 SQLite。
學術研究用途。

用法：
  .venv/bin/python crawl.py --group <ID> --name <名稱> [--type market|discuss]

--type market ：商品拍賣型（跳蚤市場、二手拍賣會），抓 NT$ 價格卡片
--type discuss：討論串型（剩食剩物），抓貼文（價格留空=贈送）
"""
import argparse, os, re, sqlite3, sys, time
from playwright.sync_api import sync_playwright

_LIBDIR = "/home/aibot/litmedia-signin/libs/extracted/usr/lib/x86_64-linux-gnu"
if os.path.isdir(_LIBDIR):
    os.environ["LD_LIBRARY_PATH"] = _LIBDIR + ":" + os.environ.get("LD_LIBRARY_PATH", "")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
COOKIE_FILE = os.path.join(BASE_DIR, "cookies.txt")
DB_FILE = os.path.join(BASE_DIR, "items.db")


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


def classify_region(loc):
    if not loc:
        return None
    north = ["臺北", "台北", "新北", "基隆", "桃園", "新竹", "宜蘭"]
    center = ["臺中", "台中", "苗栗", "彰化", "南投", "雲林"]
    south = ["臺南", "台南", "高雄", "屏東", "嘉義"]
    east = ["花蓮", "臺東", "台東"]
    for k in north:
        if k in loc:
            return "北"
    for k in center:
        if k in loc:
            return "中"
    for k in south:
        if k in loc:
            return "南"
    for k in east:
        if k in loc:
            return "東"
    return None


def classify_category(title):
    """從標題/alt 粗判物品類別"""
    if not title:
        return None
    cats = {
        "腳踏車": ["腳踏車", "單車", "自行車", "腳車"],
        "家具": ["家具", "傢俱", "床", "桌", "椅", "櫃", "架", "角鐵", "泡茶盤"],
        "家電": ["暖氣", "冰箱", "洗衣機", "電視", "冷氣", "電扇", "電鍋", "微波爐", "抽油煙機"],
        "3C": ["手機", "電腦", "筆電", "平板", "螢幕", "相機", "耳機", "充電"],
        "嬰幼": ["嬰兒", "小孩", "玩具", "推車", "童", "尿布"],
        "衣物": ["衣", "褲", "鞋", "包", "外套", "靴"],
        "運動": ["健身", "瑜珈", "球", "滑板", "登山", "釣"],
        "機車汽車": ["機車", "電動腳踏", "汽車", "車", "汽座"],
    }
    for cat, kws in cats.items():
        for kw in kws:
            if kw in title:
                return cat
    return "其他"


# 商品拍賣型：抓 NT$ 卡片
JS_MARKET = r"""
() => {
    const NT = String.fromCharCode(78,84,36);
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    const out = [];
    const seen = new Set();
    let g = 0;
    while (walker.nextNode() && g < 30000) {
        g++;
        const node = walker.currentNode;
        if (node.parentElement && ['SCRIPT','STYLE','NOSCRIPT'].includes(node.parentElement.tagName)) continue;
        const t = node.textContent;
        if (t.indexOf(NT) < 0) continue;
        const price = t.trim();
        let container = node.parentElement;
        for (let i = 0; i < 20 && container; i++) container = container.parentElement;
        if (!container) continue;
        // 主貼文連結：商品拍賣型是 /photo/?fbid=... 或 fbid，討論串型是 /posts/
        let link = '';
        const as = container.querySelectorAll('a[href]');
        for (const a of as) {
            const h = a.getAttribute('href') || '';
            if (h.indexOf('/posts/') >= 0 && h.indexOf('comment_id') < 0) { link = h; break; }
        }
        if (!link) {
            for (const a of as) {
                const h = a.getAttribute('href') || '';
                if ((h.indexOf('/photo/') >= 0 || h.indexOf('fbid') >= 0) && h.indexOf('comment_id') < 0) { link = h; break; }
            }
        }
        // 圖片 alt = 物品類別
        let alt = '';
        const imgs = container.querySelectorAll('img[alt]');
        for (const im of imgs) {
            const a = im.getAttribute('alt') || '';
            if (a && a.trim().length > 2 && a.indexOf('可能是') >= 0) { alt = a.trim(); break; }
        }
        // 卡片內找賣家名（第一個較長的人名）+ 時間
        let seller = null, posted = null, title = null, loc = null;
        const texts = [];
        const tw = document.createTreeWalker(container, NodeFilter.SHOW_TEXT);
        let g2 = 0;
        while (tw.nextNode() && g2 < 600) {
            g2++;
            const ct = tw.currentNode.textContent.trim();
            if (!ct) continue;
            texts.push(ct);
            if (!loc && /^[\u4e00-\u9fff]{2,6}(市|縣|區|鄉|鎮)/.test(ct)) loc = ct;
            if (!posted && /\d+\s*(分鐘|小時|天|週)/.test(ct)) posted = ct;
        }
        // 賣家名：跟在「勤於回覆」前面的中文名，或在卡片最開頭
        const uiWords = ['精選','追蹤','分享','回覆','翻譯','留言','讚','相片','發訊息','熱門','新貼文','勤於回覆','查看更多','賣東西'];
        for (let i = 0; i < texts.length; i++) {
            const ct = texts[i];
            if (ct === '勤於回覆' && i > 0) {
                const prev = texts[i-1];
                if (/^[\u4e00-\u9fff]{2,4}$/.test(prev) && !uiWords.includes(prev)) {
                    seller = prev;
                }
            }
        }
        if (!seller) {
            for (const ct of texts.slice(0, 6)) {
                if (/^[\u4e00-\u9fff]{2,4}$/.test(ct) && !uiWords.includes(ct)) {
                    seller = ct; break;
                }
            }
        }
        // 標題：商品名在「地點（X市, 台灣）之後、發訊息之前」，且通常含英文/數字/符號
        // （如「Iphone17 pro max 256G 橘色」「騎記小米EF1電動輔助自行車16吋折疊」）
        // 賣家名是「純中文 2-4 字」，不能當標題。
        title = null;
        // 先抓：含英數符號、非純中文的長句（商品名特徵）
        for (const ct of texts) {
            if (ct === price || ct === loc || ct === seller) continue;
            if (uiWords.includes(ct)) continue;
            if (/^(發訊息|Facebook|賣東西|購買|查看|立即)$/.test(ct)) continue;
            if (/\.(com|tw|net|org)/.test(ct)) continue; // 網址詐騙連結
            if (ct.length >= 4 && /[A-Za-z0-9]/.test(ct) && /[\u4e00-\u9fff]/.test(ct)) {
                title = ct; break;
            }
        }
        // 後備：純中文但較長（>=5 字，排除賣家名 2-4 字），且在價格之後
        if (!title) {
            for (const ct of texts) {
                if (ct === price || ct === loc || ct === seller) continue;
                if (uiWords.includes(ct)) continue;
                if (/^(發訊息|Facebook|賣東西|購買|查看|立即)$/.test(ct)) continue;
                if (/\.(com|tw|net|org)/.test(ct)) continue;
                if (/^[\u4e00-\u9fff]{5,40}$/.test(ct) && ct.indexOf('台灣') < 0 && ct.indexOf('成員') < 0 && ct.indexOf('社團') < 0) {
                    title = ct; break;
                }
            }
        }
        // 還是沒有就用舊邏輯（排除賣家名）
        if (!title) {
            for (const ct of texts) {
                if (ct === price || ct === loc || ct === seller) continue;
                if (uiWords.includes(ct)) continue;
                if (/^(發訊息|Facebook|賣東西|購買|查看|立即)$/.test(ct)) continue;
                if (/^[\u4e00-\u9fff]{2,40}$/.test(ct) && ct.indexOf('台灣') < 0 && ct.indexOf('成員') < 0) {
                    if (!title) title = ct;
                }
            }
        }
        const key = price + '|' + (loc||'') + '|' + (title||'');
        if (seen.has(key)) continue;
        seen.add(key);
        out.push({price, priceRaw: price, location: loc||'', title: title||'', seller: seller||'', posted: posted||'', link, alt});
    }
    return out;
}
"""

# 討論串型：抓貼文 article
JS_DISCUSS = r"""
() => {
    const out = [];
    const seen = new Set();
    const articles = document.querySelectorAll('[role=article]');
    articles.forEach(a => {
        const t = (a.innerText || '').trim();
        if (!t || t.length < 20) return;
        const lines = t.split('\n').map(s => s.trim()).filter(Boolean);
        const seller = lines[0] || null;
        let posted = null;
        for (const l of lines) {
            if (/\d+\s*(分鐘|小時|天|週)/.test(l)) { posted = l; break; }
        }
        // 貼文內容：跳過賣家、日期（含「年」或「星期」）、相對時間、UI 文字
        const uiWords = ['追蹤','分享','回覆','翻譯','留言','讚','圖像','相片','Facebook','發訊息','查看','立即','更多'];
        const isDate = (s) => /星期|年|月/.test(s);
        const isTime = (s) => /\d+\s*(分鐘|小時|天|週)/.test(s);
        const isComment = (s) => /^(想|排|要|收|索取|請問|可以|還有|留|私|已|謝謝)/.test(s);
        let title = '';
        for (const l of lines.slice(1, 30)) {
            if (uiWords.includes(l)) continue;
            if (isDate(l) || isTime(l) || l === posted) continue;
            if (isComment(l)) continue;
            if (l.length >= 3 && l.length <= 80 && /[\u4e00-\u9fff]/.test(l)) {
                title = l; break;
            }
        }
        let link = '';
        const as = a.querySelectorAll('a[href]');
        for (const aa of as) {
            const h = aa.getAttribute('href') || '';
            if ((h.indexOf('/posts/') >= 0 || h.indexOf('story_fbid') >= 0) && h.indexOf('comment_id') < 0) { link = h; break; }
        }
        const key = (seller||'') + '|' + (title||'');
        if (seen.has(key)) return;
        seen.add(key);
        out.push({price: '', priceRaw: '', location: '', title: title||'', seller: seller||'', posted: posted||'', link, alt:''});
    });
    return out;
}
"""


def main(group_id, group_name, ctype, max_items, scrolls):
    cookies = load_cookies()
    conn = init_db()
    js = JS_MARKET if ctype == "market" else JS_DISCUSS

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--no-sandbox"])
        ctx = browser.new_context(
            viewport={"width": 1366, "height": 900},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0 Safari/537.36",
        )
        ctx.add_cookies(cookies)
        page = ctx.new_page()

        url = f"https://www.facebook.com/groups/{group_id}/"
        print(f"開社團 {group_name} (型態={ctype}): {url}")
        page.goto(url, timeout=60000, wait_until="domcontentloaded")
        time.sleep(6)

        if page.url.startswith("https://www.facebook.com/login"):
            print("!! cookie 失效")
            browser.close()
            return 1

        all_items = {}
        for i in range(scrolls):
            cards = page.evaluate(js)
            new = 0
            for c in cards:
                price_val = int(re.sub(r"[^0-9]", "", c["price"])) if c["price"] else (0 if ctype == "discuss" else None)
                key = (c["location"], c["title"], price_val, c["seller"])
                if key in all_items:
                    continue
                all_items[key] = c
                new += 1
            print(f"捲動 {i+1}/{scrolls}: 累計 {len(all_items)} (本輪 +{new})")
            if len(all_items) >= max_items:
                break
            page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            time.sleep(2.5)
        browser.close()

    now = time.strftime("%Y-%m-%d %H:%M:%S")
    for key, c in all_items.items():
        price_val = int(re.sub(r"[^0-9]", "", c["price"])) if c["price"] else (0 if ctype == "discuss" else None)
        if price_val and price_val > 0:
            price_tag = "NT$"
        elif ctype == "discuss":
            price_tag, price_val = "FREE", 0
        else:
            price_tag = None
        region = classify_region(c["location"])
        category = classify_category(c["title"] or c["alt"])
        # url：優先 FB 原生貼文連結，抓不到就用「社團搜尋連結」（導流回 FB 找賣家）
        if c["link"]:
            full_url = ("https://www.facebook.com" + c["link"]) if not c["link"].startswith("http") else c["link"]
        else:
            from urllib.parse import quote
            q = c["title"] or c["seller"] or ""
            if q:
                full_url = f"https://www.facebook.com/groups/{group_id}/search/?q={quote(q)}"
            else:
                full_url = f"https://www.facebook.com/groups/{group_id}/"
        try:
            conn.execute(
                "INSERT OR IGNORE INTO items (group_id,group_name,seller,title,price,price_tag,location,region,category,posted,url,crawled_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (group_id, group_name, c["seller"] or None, c["title"] or None, price_val, price_tag,
                 c["location"] or None, region, category, c["posted"] or None, full_url, now),
            )
        except Exception as e:
            print("寫入錯誤:", e)
    conn.commit()
    total = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
    print(f"\n完成：本次 {len(all_items)} 筆放入，DB 累計 {total} 筆")
    conn.close()
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--group", required=True)
    ap.add_argument("--name", default="")
    ap.add_argument("--type", default="market", choices=["market", "discuss"])
    ap.add_argument("--max", type=int, default=60)
    ap.add_argument("--scrolls", type=int, default=25)
    args = ap.parse_args()
    sys.exit(main(args.group, args.name, args.type, args.max, args.scrolls))
