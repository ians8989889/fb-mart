#!/usr/bin/env python3
"""PTT HardwareSale 二手硬體搜尋爬蟲（免登入、純文字）
用法：python ptt_search.py --kw "4T 硬碟" --pages 3
"""
import argparse, re, sys, time, urllib.request, urllib.parse, json

PTT_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/158.0"


def fetch(url, referer=None):
    headers = {"User-Agent": PTT_UA, "Cookie": "over18=1"}
    if referer:
        headers["Referer"] = referer
    req = urllib.request.Request(url, headers=headers)
    return urllib.request.urlopen(req, timeout=25).read().decode("utf-8", errors="ignore")


def parse_ptt_index(html):
    """解析 ptt.cc 看板列表頁，回 [標題, 作者, 日期, 文章url]"""
    items = []
    # 每篇文章標題區塊
    pattern = re.compile(
        r'<a href="/bbs/HardwareSale/(M\.\d+\.A\.[A-Za-z0-9]+)\.html">([^<]+)</a>'
    )
    for m in pattern.finditer(html):
        url = "https://www.ptt.cc/bbs/HardwareSale/" + m.group(1) + ".html"
        title = m.group(2).strip()
        items.append({"title": title, "url": url})
    return items


def parse_title(title):
    """解析 [賣/徵/估價 + 地區 + 方式] 商品名"""
    m = re.match(r"\[(賣|徵|估價)/([^\]]+)/([^\]]+)\]\s*(.+)", title)
    if m:
        kind, loc, method, name = m.groups()
        return {"condition": {"賣": "賣", "徵": "徵求", "估價": "估價"}.get(kind, kind),
                "location": loc, "method": method, "name": name.strip()}
    return {"condition": None, "location": None, "method": None, "name": title}


def search_ptt(keyword, pages=3):
    """抓 HardwareSale 多頁列表，本地過濾關鍵字（不依賴 Google）"""
    results = []
    # PTT HardwareSale 首頁 index.html，往前翻 index1.html, index2.html ...
    page_urls = ["https://www.ptt.cc/bbs/HardwareSale/index.html"]
    for i in range(1, pages):
        page_urls.append(f"https://www.ptt.cc/bbs/HardwareSale/index{i}.html")

    kw = keyword.lower()
    for pu in page_urls:
        try:
            html = fetch(pu)
        except Exception as e:
            print(f"  抓取 {pu} 失敗: {str(e)[:80]}")
            continue
        items = parse_ptt_index(html)
        for it in items:
            if kw in it["title"].lower():
                if not any(r["url"] == it["url"] for r in results):
                    results.append(it)
        time.sleep(1.0)

    # 也嘗試抓文章內文找關鍵字（標題沒寫但內文有）——先標題就夠，內文抓取後續再加
    return results


def main(keyword, pages, browse=False):
    out = []
    if browse:
        # 直接逛最新文章列表（不看關鍵字）
        html = fetch("https://www.ptt.cc/bbs/HardwareSale/index.html")
        items = parse_ptt_index(html)
        for it in items:
            p = parse_title(it["title"])
            out.append({"platform": "ptt", "source": "PTT HardwareSale",
                        "name": p["name"], "condition": p["condition"],
                        "location": p["location"], "method": p["method"],
                        "price": None, "url": it["url"]})
    else:
        # 關鍵字搜尋
        items = search_ptt(keyword, pages)
        for it in items:
            p = parse_title(it["title"])
            out.append({"platform": "ptt", "source": "PTT HardwareSale",
                        "name": p["name"], "condition": p["condition"],
                        "location": p["location"], "method": p["method"],
                        "price": None, "url": it["url"],
                        "raw_title": it["title"]})

    print(f"=== PTT HardwareSale 搜尋「{keyword or '最新'}」結果：{len(out)} 筆 ===")
    for r in out[:20]:
        cond = r["condition"] or "?"
        loc = r["location"] or "?"
        print(f"  [{cond}/{loc}] {r['name']}")
        print(f"      {r['url'][:70]}")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--kw", default="")
    ap.add_argument("--pages", type=int, default=3)
    ap.add_argument("--browse", action="store_true", help="瀏覽最新列表而非關鍵字搜尋")
    args = ap.parse_args()
    sys.exit(main(args.kw, args.pages, args.browse))
