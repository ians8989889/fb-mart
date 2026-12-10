#!/usr/bin/env python3
"""旋轉拍賣即時代爬 worker（本機住宅 IP，HTTP 服務）

雲端 search_api 透過 SSH 反向 tunnel 呼叫本服務：
  GET /carousell?q=<關鍵字>  → 回 JSON {results:[...]}

純 urllib 免登入，繞過 Cloudflare（住宅 IP 下有效）。
"""
import re, json, urllib.request, urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/158.0 Safari/537.36"
PORT = 8902


def carousell_search(keyword):
    url = "https://tw.carousell.com/search/" + urllib.parse.quote(keyword)
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept-Language": "zh-TW,zh;q=0.9",
        "Accept": "text/html,application/xhtml+xml",
    })
    html = urllib.request.urlopen(req, timeout=25).read().decode("utf-8", errors="ignore")
    title_pat = re.compile(r'<p[^>]*--max-line:2[^>]*>([^<]+)</p>')
    price_pat = re.compile(r'<p[^>]*title="NT\$\s?([\d,]+)"')
    link_pat = re.compile(r'href="(/p/[^"]+)"')
    titles = title_pat.findall(html)
    prices = price_pat.findall(html)
    links = link_pat.findall(html)
    out = []
    n = min(len(titles), len(prices))
    for i in range(n):
        title = titles[i].strip()
        try:
            price = int(prices[i].replace(",", ""))
        except ValueError:
            continue
        link = "https://tw.carousell.com" + links[i] if i < len(links) else None
        out.append({
            "platform": "carousell", "source": "旋轉拍賣",
            "name": title, "price": price, "price_tag": "NT$",
            "condition": "全新" if "全新" in title else "二手",
            "location": None, "url": link,
        })
    return out


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/carousell":
            q = urllib.parse.parse_qs(parsed.query).get("q", [""])[0].strip()
            try:
                results = carousell_search(q) if q else []
                body = json.dumps({"count": len(results), "results": results},
                                  ensure_ascii=False).encode("utf-8")
                code = 200
            except Exception as e:
                body = json.dumps({"error": str(e)}, ensure_ascii=False).encode("utf-8")
                code = 502
        else:
            body = json.dumps({"error": "not found"}, ensure_ascii=False).encode("utf-8")
            code = 404
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    print(f"旋轉 worker 起在 127.0.0.1:{PORT}/carousell?q=關鍵字")
    HTTPServer(("127.0.0.1", PORT), H).serve_forever()
