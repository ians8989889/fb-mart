#!/usr/bin/env python3
"""Carousell 旋轉拍賣搜尋爬蟲（純 urllib，免登入，繞過 Cloudflare 驗證）
用法：python carousell_search.py --kw "硬碟"
"""
import argparse, re, sys, urllib.request, urllib.parse, json

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/158.0 Safari/537.36"


def fetch(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": UA, "Accept-Language": "zh-TW,zh;q=0.9",
        "Accept": "text/html,application/xhtml+xml",
    })
    return urllib.request.urlopen(req, timeout=30).read().decode("utf-8", errors="ignore")


def parse(html):
    """解析商品卡片：標題、價格、狀態"""
    items = []
    # 商品連結：/p/ 開頭（商品頁）格式 /p/<title>-<id>
    # 結構：<img title="標題"> ... <p title="NT$xx">NT$xx</p> ... <p>全新/二手</p>
    # 用標題 + 價格成對抓取
    # 抓所有商品 <p> 標題（style=--max-line:2 那個）+ 緊接的價格
    # 先抓 title（img title 屬性 or p 內容）
    card_pattern = re.compile(
        r'<a[^>]*href="(/p/[^"]+)"[^>]*>.*?'
        r'<p[^>]*title="(NT\$\s?[\d,]+)"[^>]*>.*?</p>',
        re.DOTALL,
    )
    # 更穩健：抓 <p title="NT$xx"> 價格 + 找前面最近的商品標題
    # 商品標題 pattern：<p ... style="--max-line:2">標題</p>
    title_pat = re.compile(r'<p[^>]*--max-line:2[^>]*>([^<]+)</p>')
    price_pat = re.compile(r'<p[^>]*title="NT\$\s?([\d,]+)"')
    link_pat = re.compile(r'href="(/p/[^"]+)"')

    titles = title_pat.findall(html)
    prices = price_pat.findall(html)
    links = link_pat.findall(html)

    # 一一對應（title 和 price 數量應接近）
    n = min(len(titles), len(prices))
    for i in range(n):
        title = titles[i].strip()
        price = int(prices[i].replace(",", ""))
        link = "https://tw.carousell.com" + links[i] if i < len(links) else None
        items.append({
            "platform": "carousell", "source": "旋轉拍賣",
            "name": title, "price": price, "price_tag": "NT$",
            "condition": "二手" if "全新" not in title else "不確定",
            "location": None, "url": link,
        })
    return items


def main(keyword):
    url = "https://tw.carousell.com/search/" + urllib.parse.quote(keyword)
    print(f"搜尋旋轉拍賣「{keyword}」...")
    html = fetch(url)
    items = parse(html)
    print(f"找到 {len(items)} 筆：")
    for it in items[:20]:
        print(f"  NT${it['price']:,} | {it['name'][:50]} | {it['url']}")
    return items


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--kw", required=True)
    args = ap.parse_args()
    sys.exit(main(args.kw))
