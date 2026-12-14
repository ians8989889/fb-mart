#!/usr/bin/env python3
"""統一搜尋 API（無 Flask 依賴，用 http.server 內建）
搜尋時並行查四站，回 JSON。每筆結果統一帶 city（標準化縣市）、crawled_at（時間戳），
供前端排序/篩選。學術研究用途。

用法：python3 search_api.py        # 起在 8901
測試：curl "http://localhost:8901/search?q=DDR"
"""
import os, time
import json, re, sqlite3, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DB = os.environ.get("FB_MART_DB", "/root/fb-mart/items.db")
WEB_DIR = os.environ.get("FB_MART_WEB", "/root/fb-mart/web")
PTT_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/158.0"
# 單站 timeout（秒）：雲端機房 IP 下外部站常卡住，短超時快速跳過，不拖垮整體
EXT_TIMEOUT = 8


# —— 台灣縣市標準化：從自由文字抽縣市 ——
# 長名優先匹配（「新竹縣」要在「新竹」之前、「嘉義縣」在「嘉義」之前）
CITY_PATTERNS = [
    ("彰化", "彰化"), ("嘉義", "嘉義"), ("屏東", "屏東"), ("雲林", "雲林"),
    ("宜蘭", "宜蘭"), ("南投", "南投"), ("花蓮", "花蓮"), ("台東", "台東"),
    ("苗栗", "苗栗"), ("澎湖", "澎湖"), ("金門", "金門"), ("連江", "連江"),
    ("台北", "台北"), ("新北", "新北"), ("桃園", "桃園"), ("台中", "台中"),
    ("台南", "台南"), ("高雄", "高雄"), ("基隆", "基隆"), ("新竹", "新竹"),
    ("雙北", "台北"), ("全國", None), ("皆可", None),
]

CITY_ALIAS = {
    "台北市": "台北", "臺北市": "台北", "新北市": "新北", "桃園市": "桃園",
    "台中市": "台中", "臺中市": "台中", "台南市": "台南", "臺南市": "台南",
    "高雄市": "高雄", "基隆市": "基隆", "新竹市": "新竹", "新竹縣": "新竹",
    "苗栗縣": "苗栗", "彰化縣": "彰化", "南投縣": "南投", "雲林縣": "雲林",
    "嘉義市": "嘉義", "嘉義縣": "嘉義", "屏東縣": "屏東", "宜蘭縣": "宜蘭",
    "花蓮縣": "花蓮", "台東縣": "台東", "臺東縣": "台東", "澎湖縣": "澎湖",
    "金門縣": "金門", "連江縣": "連江",
}


def extract_city(location):
    """從任意地點文字抽標準化縣市，抽不到回 None。"""
    if not location:
        return None
    loc = str(location)
    for full, _ in CITY_ALIAS.items():
        if full in loc:
            return CITY_ALIAS[full]
    # 依序匹配短名（長名已在 CITY_ALIAS 優先處理過全稱）
    for s, city in CITY_PATTERNS:
        if s in loc:
            return city
    return None


def now_ms():
    return int(time.time() * 1000)


# 個資過濾正則（個資法：蒐集/儲存/展示他人手機、Line ID、Email、市話需當事人同意）
PHONE_RE = re.compile(r"09\d{2}[-. ]?\d{3}[-. ]?\d{3}")          # 手機 09xx-xxx-xxx
LANDLINE_RE = re.compile(r"0\d{1,2}[-. ]?\d{6,8}")               # 市話 0x-xxxxxxx
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
LINE_RE = re.compile(r"(?i)(line|賴)\s*(id|：|:)?\s*[:：]?\s*[A-Za-z0-9._\-@]{3,20}")

def sanitize_text(s):
    """把文字裡的個資（手機/市話/Email/Line ID）替換成 [已隱藏]，防個資法。"""
    if not s:
        return s
    s = PHONE_RE.sub("[已隱藏]", s)
    s = LANDLINE_RE.sub("[已隱藏]", s)
    s = EMAIL_RE.sub("[已隱藏]", s)
    s = LINE_RE.sub("[已隱藏]", s)
    return s


# —— 統一新舊 tag 判斷（所有來源撈回後，統一在此覆寫 condition）——
# 優先序：平台已有真實欄位(旋轉/飛比帶的) > 標題關鍵字判斷 > 未知
COND_NEW_KEYS = ("全新", "未拆", "未使用", "原裝", "新品", "開箱未用", "僅拆封", "未落地", "全新未")
COND_USED_KEYS = ("二手", "中古", "整新", "用過", "已使用", "舊品", "翻新",
                  "九成新", "八成新", "七成新", "六成新", "五成新", "幾成新",
                  "九成", "八成", "七成", "六成", "五成", "展示機", "福利品")


def tag_condition(r):
    """統一回傳「全新/二手/未知」。

    優先序（依可信度）：
    1. 標題含「二手/中古/整新」等強信號 → 二手（賣家自述二手，最可信）
    2. DB 已 LLM 精判值（condition ∈ 全新/二手/未知）→ 採信（LLM 精判比關鍵字可信；「未知」也是結論，不再猜）
    3. 標題含「全新/未拆」等 → 全新
    4. 都抓不到 → 未知
    """
    name = (r.get("name") or "") + " " + (r.get("description") or "")
    existing = r.get("condition")
    # 1) 「二手」強信號最優先，避免平台誤標全新、或「全新電池」這種局部描述誤判整機全新
    if any(k in name for k in COND_USED_KEYS):
        return "二手"
    # 2) 已有經過精判的 tag（LLM 寫入 DB 的「全新/二手/未知」）→ 直接採信
    if existing in ("全新", "二手", "未知"):
        return existing
    # 3) 標題含「全新/未拆」等 → 全新
    if any(k in name for k in COND_NEW_KEYS):
        return "全新"
    # 4) 抓不到 → 未知
    return "未知"



def sanitize_results(results):
    """統一過濾所有結果的 name/location 欄位中的個資，並覆寫統一的新舊 tag。"""
    for r in results:
        if "name" in r:
            r["name"] = sanitize_text(r["name"])
        if "location" in r:
            r["location"] = sanitize_text(r["location"])
        # 統一新舊 tag：所有來源撈回後，在此統一判斷「全新/二手/未知」並覆寫 condition
        r["condition"] = tag_condition(r)
    return results


def carousell_search(keyword):
    """旋轉拍賣：走 SSH 反向 tunnel 呼叫本機住宅 IP worker。

    雲端 datacenter IP 會被 Cloudflare 擋（403），本機住宅 IP 才能爬。
    本機 worker 服務跑在 127.0.0.1:8902，透過 ssh -R tunnel 對映到雲端 127.0.0.1:8902。
    """
    results = []
    try:
        url = "http://127.0.0.1:8902/carousell?q=" + urllib.parse.quote(keyword)
        req = urllib.request.Request(url)
        resp = urllib.request.urlopen(req, timeout=30).read().decode("utf-8", errors="ignore")
        data = json.loads(resp)
        for r in data.get("results", []):
            r["city"] = extract_city(r.get("location"))
            r["crawled_at"] = now_ms()
            results.append(r)
    except Exception:
        pass
    return results


def feebee_search(keyword):
    """飛比價格（實驗用：全新品來源。比價聚合站，抓大型電商全新品，偶爾混二手）"""
    results = []
    try:
        url = "https://feebee.com.tw/s/" + urllib.parse.quote(keyword) + "/"
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/158.0 Safari/537.36",
            "Accept-Language": "zh-TW,zh;q=0.9",
        })
        html = urllib.request.urlopen(req, timeout=EXT_TIMEOUT).read().decode("utf-8", errors="ignore")
        # 名稱＋價格分開抓（飛比 DOM：item-name / item-price）
        name_pat = re.compile(r'data-qa-id="item-name"[^>]*>\s*([^<]+?)\s*<')
        price_pat = re.compile(r'aria-label="NT\$(?:NT\$\s*)?([\d,]+)"')
        names = name_pat.findall(html)
        prices = price_pat.findall(html)
        for i in range(min(len(names), len(prices))):
            name = names[i].strip()
            try:
                price = int(prices[i].replace(",", ""))
            except ValueError:
                price = None
            # 飛比無品相欄位，一律標「全新」（實驗定位；標題含「二手/中古」的例外標二手）
            cond = "二手" if any(k in name for k in ("二手", "中古", "整新", "開箱")) else "全新"
            results.append({
                "platform": "feebee", "source": "飛比價格",
                "name": name, "price": price, "price_tag": "NT$",
                "condition": cond, "location": None, "city": None,
                "url": "https://feebee.com.tw/s/" + urllib.parse.quote(name) + "/",
                "crawled_at": now_ms(),
            })
    except Exception:
        pass
    return results


def ruten_search(keyword):
    """露天拍賣（純 urllib，rtapi 半公開 JSON 端點，免登入）"""
    results = []
    try:
        UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/158.0"}
        # 1. 搜尋端點拿商品 Id 清單（一次 30 筆）
        su = "https://rtapi.ruten.com.tw/api/search/v3/index.php/core/prod?q=" + urllib.parse.quote(keyword) + "&type=direct&sort=prc/ac"
        sreq = urllib.request.Request(su, headers=UA)
        sdata = json.load(urllib.request.urlopen(sreq, timeout=EXT_TIMEOUT))
        ids = [r["Id"] for r in sdata.get("Rows", [])[:30]]
        if not ids:
            return results
        # 2. 詳情端點批次查（一次拿多筆名稱/價格/時間）
        du = "https://rtapi.ruten.com.tw/api/prod/v2/index.php/prod?id=" + ",".join(ids)
        dreq = urllib.request.Request(du, headers=UA)
        ddata = json.load(urllib.request.urlopen(dreq, timeout=EXT_TIMEOUT))
        now = now_ms()
        for item in ddata:
            name = item.get("ProdName", "")
            pr = item.get("PriceRange") or []
            # 價格取區間上界（下界常是「1 元起標」，上界較貼近實際售價）
            price = pr[-1] if pr and pr[-1] else None
            prod_id = item.get("ProdId", "")
            # 刊登時間：PostTime "2026/12/10 14:39:08" → 毫秒時間戳
            post = item.get("PostTime") or ""
            try:
                ts = int(time.mktime(time.strptime(post, "%Y/%m/%d %H:%M:%S"))) * 1000
            except (ValueError, TypeError):
                ts = now
            results.append({
                "platform": "ruten", "source": "露天拍賣",
                "name": name, "price": price, "price_tag": "NT$" if price else "面議",
                "condition": "二手",
                "location": None, "city": None,
                "url": "https://www.ruten.com.tw/item/show?" + prod_id,
                "crawled_at": ts,
            })
    except Exception:
        pass
    return results


def ptt_fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": PTT_UA, "Cookie": "over18=1"})
    return urllib.request.urlopen(req, timeout=EXT_TIMEOUT).read().decode("utf-8", errors="ignore")


def parse_title(title):
    m = re.match(r"\[(賣|徵|估價)/([^\]]+)/([^\]]+)\]\s*(.+)", title)
    if m:
        kind, loc, method, name = m.groups()
        return {"condition": {"賣": "賣", "徵": "徵求", "估價": "估價"}.get(kind, kind),
                "location": loc, "method": method, "name": name.strip()}
    return {"condition": None, "location": None, "method": None, "name": title}


def ptt_search(keyword, pages=4):
    """PTT 七板並行抓：HardwareSale / mobilesales / nb-shopping / DC_SALE / forsale / CarShop / Bikershop"""
    kw = keyword.lower()
    BOARDS = [
        ("HardwareSale", "PTT HardwareSale"),
        ("mobilesales", "PTT 手機買賣"),
        ("nb-shopping", "PTT 筆電"),
        ("DC_SALE", "PTT 相機"),
        ("forsale", "PTT 綜合二手"),
        ("CarShop", "PTT 汽車買賣"),
        ("BikerShop", "PTT 機車買賣"),
    ]
    seen = set()
    results = []

    def crawl_board(board, board_label):
        out = []
        urls = [f"https://www.ptt.cc/bbs/{board}/index.html"]
        urls += [f"https://www.ptt.cc/bbs/{board}/index{i}.html" for i in range(1, pages)]
        pattern = re.compile(
            r'<a href="/bbs/' + board + r'/(M\.\d+\.A\.\w+)\.html">([^<]+)</a>')
        for u in urls:
            try:
                html = ptt_fetch(u)
            except Exception:
                continue
            for m in pattern.finditer(html):
                title = m.group(2).strip()
                if kw in title.lower():
                    url = f"https://www.ptt.cc/bbs/{board}/" + m.group(1) + ".html"
                    if url in seen:
                        continue
                    seen.add(url)
                    p = parse_title(title)
                    try:
                        ts = int(m.group(1).split(".")[1]) * 1000
                    except (IndexError, ValueError):
                        ts = now_ms()
                    out.append({
                        "platform": "ptt", "source": board_label,
                        "name": p["name"], "condition": p["condition"],
                        "location": p["location"], "price": None,
                        "price_tag": "面議", "url": url,
                        "city": extract_city(p["location"]), "crawled_at": ts,
                    })
        return out

    with ThreadPoolExecutor(max_workers=5) as ex:
        futs = [ex.submit(crawl_board, b, l) for b, l in BOARDS]
        for fut in as_completed(futs, timeout=20):
            try:
                results.extend(fut.result())
            except Exception:
                pass
    return results


def fb_search(keyword):
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    kw = f"%{keyword}%"
    # 市場型含「未標價」貼文、討論型含「免費」貼文，都收（price 可為 NULL）
    rows = conn.execute(
        "SELECT * FROM items WHERE title LIKE ? OR location LIKE ? ORDER BY id DESC LIMIT 50",
        (kw, kw),
    ).fetchall()
    conn.close()
    out = []
    for r in rows:
        # 時間：優先 crawled_at（絕對時間戳），否則用 id 當相對時間戳
        ts = r["crawled_at"]
        if ts is None or ts == "":
            ts = r["id"]  # id 越大越新，當 fallback 排序鍵
        try:
            ts = int(ts)
        except (TypeError, ValueError):
            ts = r["id"]
        loc = r["location"]
        # platform 依 group_id 區分：Marketplace vs 社團（前端各自上色）
        plat = "marketplace" if r["group_id"] == "marketplace" else "facebook"
        # condition：優先讀 DB 的 LLM 精判值；沒有才留空，交給 sanitize 的 tag_condition 關鍵字判斷
        db_cond = r["condition"] if "condition" in r.keys() else None
        out.append({
            "platform": plat, "source": r["group_name"],
            "name": r["title"], "condition": db_cond,
            "location": loc, "price": r["price"],
            "price_tag": r["price_tag"] or ("面議" if r["price"] is None else "NT$"),
            "url": r["url"],
            "city": extract_city(loc), "crawled_at": ts,
        })
    return out


# ===== Gemini 翻譯（商品標題多語系，用 Gemini API 免費/Pro 額度）=====
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")
TRANSLATE_CACHE_FILE = os.environ.get("TRANSLATE_CACHE", "/root/fb-mart/translate_cache.json")
_translate_cache = None


def _load_translate_cache():
    global _translate_cache
    if _translate_cache is None:
        try:
            with open(TRANSLATE_CACHE_FILE, "r", encoding="utf-8") as f:
                _translate_cache = json.load(f)
        except Exception:
            _translate_cache = {}
    return _translate_cache


def _save_translate_cache():
    try:
        with open(TRANSLATE_CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(_translate_cache, f, ensure_ascii=False)
    except Exception:
        pass


# 目標語言對應 Gemini 語言代碼
LANG_MAP = {"vi": "Vietnamese", "id": "Indonesian", "th": "Thai"}


def translate_text(text, target_lang):
    """把中文商品標題翻成目標語言（vi/id）。有快取；失敗回原文。"""
    if not text or not GEMINI_API_KEY:
        return text
    lang_name = LANG_MAP.get(target_lang)
    if not lang_name:
        return text
    cache = _load_translate_cache()
    cache_key = f"{target_lang}:{text}"
    if cache_key in cache:
        return cache[cache_key]

    ok, out = _call_gemini(text, lang_name)
    if not ok:
        return text
    cache[cache_key] = out
    if len(cache) > 20000:  # 上限 2 萬筆，避免快取檔無限膨脹
        cache.pop(next(iter(cache)))
    _save_translate_cache()
    return out


# ===== 搜尋結果快取（爆流量止血：同關鍵字短時間內直接回快取，不重爬四站）=====
SEARCH_CACHE = {}          # key=query -> (timestamp, results)
SEARCH_CACHE_TTL = 60      # 秒


def get_search_cache(q):
    """命中快取回結果，未命中回 None。"""
    if q in SEARCH_CACHE:
        ts, results = SEARCH_CACHE[q]
        if time.time() - ts < SEARCH_CACHE_TTL:
            return results
        del SEARCH_CACHE[q]
    return None


def set_search_cache(q, results):
    SEARCH_CACHE[q] = (time.time(), results)
    # 避免字典無線膨脹：超過 500 個 key 清最舊的
    if len(SEARCH_CACHE) > 500:
        oldest = min(SEARCH_CACHE, key=lambda k: SEARCH_CACHE[k][0])
        del SEARCH_CACHE[oldest]


def _call_gemini(text, lang_name):
    """呼叫 Gemini API 翻譯單一標題。回 (成功, 譯文)。"""
    url = (f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}"
           f":generateContent?key={GEMINI_API_KEY}")
    prompt = (
        f"Translate the following Chinese second-hand product title into {lang_name}. "
        f"Return ONLY the translation, no explanation, no quotes. "
        f"If it's a brand/spec/model (like DDR4, RTX4080, iPhone), keep it untranslated.\n\n"
        f"Title: {text}"
    )
    payload = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0, "maxOutputTokens": 200},
    }).encode("utf-8")
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    try:
        resp = urllib.request.urlopen(req, timeout=10)
        data = json.loads(resp.read().decode("utf-8"))
        out = data["candidates"][0]["content"]["parts"][0]["text"].strip()
        out = out.strip('"').strip("'").strip()
        return (bool(out), out if out else text)
    except Exception:
        return (False, text)


class Handler(BaseHTTPRequestHandler):
    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.send_header("Access-Control-Max-Age", "86400")
        self.end_headers()

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/search":
            q = urllib.parse.parse_qs(parsed.query).get("q", [""])[0].strip()
            # 實驗參數：new=1 才納入飛比（全新品來源）；正式搜尋維持純二手
            include_new = urllib.parse.parse_qs(parsed.query).get("new", ["0"])[0] == "1"
            results = []
            if q:
                # 先查快取：同關鍵字短時間內直接回，不重爬（爆流量止血）
                # 注意：new 參數要併入快取 key，避免全新/二手結果互相污染
                cache_key = q + ("|new" if include_new else "")
                cached = get_search_cache(cache_key)
                if cached is not None:
                    results = cached
                else:
                    # 並行爬四站；實驗模式（new=1）額外加飛比（全新品來源）
                    tasks = [fb_search, ptt_search, carousell_search, ruten_search]
                    if include_new:
                        tasks.append(feebee_search)
                    with ThreadPoolExecutor(max_workers=5 if include_new else 4) as ex:
                        futs = {ex.submit(fn, q): fn.__name__ for fn in tasks}
                        # 每個來源獨立 wait（各自 timeout），慢站不拖累快站、不丟掉已完成的結果
                        import concurrent.futures as _cf
                        for fut, name in list(futs.items()):
                            try:
                                results.extend(fut.result(timeout=25))
                            except _cf.TimeoutError:
                                pass
                            except Exception:
                                pass
                    results = sanitize_results(results)
                    set_search_cache(cache_key, results)
            body = json.dumps({"query": q, "count": len(results), "results": results},
                              ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if parsed.path == "/translate":
            params = urllib.parse.parse_qs(parsed.query)
            text = params.get("text", [""])[0].strip()
            lang = params.get("lang", ["vi"])[0]
            out = translate_text(text, lang) if text else ""
            body = json.dumps({"translated": out}, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        # 靜態檔服務：/ → index.html；其他 → 對應檔案
        path = parsed.path
        if path in ("/", "/index.html"):
            fpath = os.path.join(WEB_DIR, "index.html")
            ctype = "text/html; charset=utf-8"
        elif path in ("/tools", "/tools/"):
            fpath = os.path.join(WEB_DIR, "tools", "index.html")
            ctype = "text/html; charset=utf-8"
        elif path in ("/games", "/games/"):
            fpath = os.path.join(WEB_DIR, "games", "index.html")
            ctype = "text/html; charset=utf-8"
        else:
            fpath = os.path.join(WEB_DIR, path.lstrip("/"))
            if path.endswith(".html"):
                ctype = "text/html; charset=utf-8"
            elif path.endswith(".png"):
                ctype = "image/png"
            elif path.endswith(".svg"):
                ctype = "image/svg+xml"
            elif path.endswith(".css"):
                ctype = "text/css; charset=utf-8"
            elif path.endswith(".js"):
                ctype = "application/javascript; charset=utf-8"
            elif path.endswith(".xml") or path == "/sitemap.xml":
                ctype = "application/xml; charset=utf-8"
            elif path.endswith(".txt") or path == "/robots.txt":
                ctype = "text/plain; charset=utf-8"
            elif path.endswith(".ico"):
                ctype = "image/x-icon"
            else:
                ctype = "application/octet-stream"
        try:
            with open(fpath, "rb") as f:
                body = f.read()
        except (FileNotFoundError, IsADirectoryError):
            body = json.dumps({"error": "not found"}, ensure_ascii=False).encode("utf-8")
            self.send_response(404)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    print("搜尋 API 起在 http://localhost:8901/search?q=關鍵字（多執行緒）")
    ThreadingHTTPServer(("0.0.0.0", 8901), Handler).serve_forever()
