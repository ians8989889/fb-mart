#!/usr/bin/env python3
"""Feebee 飛比價格搜尋爬蟲（純 urllib，免登入）
用法：python feebee_search.py --kw "iphone 17 pro"
飛比本身是比價聚合站，商品頁列出「商品名 + 各平台價格 + 平台名」。
此爬蟲抓第一層：每個商品的「最低價 + 來源平台」。
"""
import argparse, re, urllib.request, urllib.parse


def fetch(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/158.0 Safari/537.36",
        "Accept-Language": "zh-TW,zh;q=0.9",
    })
    return urllib.request.urlopen(req, timeout=30).read().decode("utf-8", errors="ignore")


def parse(html):
    """抓商品名 + 最低價 + 平台名（data-qa-id 屬性）"""
    items = []
    # 商品名：<h2 ... data-qa-id="item-name">名稱</h2>
    # 價格：<span aria-label="NT$xx" data-qa-id="item-price-N">xx</span>
    # 平台：<img alt="平台名" ...>（賣場 logo 的 alt）
    # 用一個區塊 = 一個商品，抓 name + 第一個 price + 第一個 shop

    # 逐商品區塊：以 item-name 為錨點
    name_pat = re.compile(r'<h2[^>]*data-qa-id="item-name"[^>]*>([^<]+)</h2>')
    price_pat = re.compile(r'<span[^>]*aria-label="(NT\$\s?[\d,]+)"[^>]*data-qa-id="item-price-\d+"[^>]*>')
    shop_pat = re.compile(r'<img[^>]*alt="([^"]+)"[^>]*loading="lazy"')

    names = name_pat.findall(html)
    prices = price_pat.findall(html)
    shops = shop_pat.findall(html)

    n = min(len(names), len(prices))
    for i in range(n):
        name = names[i].strip()
        # 價格字串轉數字
        price_str = prices[i].replace("NT$", "").replace(",", "").strip()
        try:
            price = int(price_str)
        except ValueError:
            price = None
        # 平台名：shop 列表會包含很多非賣場的 alt（favicon 等），粗略取
        shop = None
        items.append({
            "platform": "feebee", "source": "飛比價格",
            "name": name, "price": price, "price_tag": "NT$",
            "condition": None, "location": None,
            "url": "https://feebee.com.tw/s/" + urllib.parse.quote(name) + "/",
            "shop": shop,
        })
    return items


def main(keyword):
    url = "https://feebee.com.tw/s/" + urllib.parse.quote(keyword) + "/"
    print(f"搜尋飛比價格「{keyword}」...")
    html = fetch(url)
    items = parse(html)
    print(f"找到 {len(items)} 筆商品（最低價）：")
    for it in items[:20]:
        p = f"NT${it['price']:,}" if it["price"] else "面議"
        print(f"  {p} | {it['name'][:55]}")
    return items


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--kw", required=True)
    args = ap.parse_args()
    main(args.kw)
