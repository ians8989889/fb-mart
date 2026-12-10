# 拍賣界 Google — 台灣二手平台串接藍圖

> 目標：把全台灣二手拍賣/交流平台串成一個搜尋引擎，一個搜尋框搜遍全台二手貨。
> 定位：搜尋 + 統計媒介（比價/找物入口），列出「商品名 + 金額 + 出處」，跳回原平台交易。

## 一、台灣二手平台地圖（完整清單）

### A. 大型電商平台（有結構化商品，優先串）
| 平台 | 網址 | 規模 | 串接方式 | 難度 |
|---|---|---|---|---|
| 蝦皮購物 | shopee.tw | 台灣第1大(1200萬) | search API(需簽名cookie) / 瀏覽器登入 | 🔴 |
| 露天市集 | ruten.com.tw | 老字號、二手3C強 | **rtapi JSON端點(免登入)** search/v3 | 🟡→🟢 |
| Yahoo奇摩拍賣 | tw.bid.yahoo.com | 老牌 | 搜尋頁解析 | 🟡 |
| 旋轉 Carousell | tw.carousell.com | C2C二手專精 | 搜尋頁/API | 🟡 |

### B. 社群/論壇平台
| 平台 | 網址 | 串接方式 | 難度 |
|---|---|---|---|
| FB Marketplace | facebook.com/marketplace | 登入cookie | 🟡 |
| FB 二手社團(已串7個) | facebook.com/groups | 登入cookie(已通) | 🟡 |
| **PTT HardwareSale** | ptt.cc/bbs/HardwareSale | 純文字HTML/鏡像nextptt.app | 🟢 |
| Dcard 二手板 | dcard.tw | 網頁解析 | 🟡 |

### C. 垂直/精品/其他
| 平台 | 特色 | 難度 |
|---|---|---|
| PopChill 拍拍圈 | 精品包包鑑定 | 🟡 |
| 厝邊 MyNeighbor | 鄰里面交、大型家具 | 🟡 |
| TAAZE 讀冊 | 二手書 | 🟢 |
| 好賣+ | 全家寄件 | 🟡 |
| 1857 二手拍賣 | 綜合 | 待查 |

## 二、串接規格（依難度排序，由易到難）

### 1️⃣ PTT HardwareSale（🟢 最易，先做 POC）
- **端點**：`https://www.ptt.cc/bbs/HardwareSale/index.html`（當日最新）、`nextptt.app/boards/HardwareSale`（鏡像，更好抓）
- **特點**：純文字 HTML，無反爬，不需登入
- **標題格式**：`[賣/地區/交易方式] 商品名`，如 `[賣/高雄/面交] 3.5吋 HDD 3T硬碟`、`[賣/全國/皆可] AMD 5900X`
- **抓取欄位**：標題、地區（賣/徵/估價）、賣家 ID、發文時間
- 適合找：電腦零件、3C 硬體（硬碟、顯卡、CPU、記憶體）

### 2️⃣ 露天市集 Ruten（🟡→🟢，走 rtapi JSON）
- **端點**：露天 rtapi 半公開 JSON（`search/v3`），關鍵字搜尋免登入、不開瀏覽器
- **證據**：Apify 有現成 `ruten-scraper` 走這條路，證明可行
- **抓取欄位**：title、price、price_range（區間）、item_id、賣家、銷量
- 特點：二手3C、老物、原文書最多

### 3️⃣ Yahoo奇摩拍賣（🟡）
- 搜尋頁 HTML 解析

### 4️⃣ 蝦皮（🔴 最難）
- **API**：`shopee.tw/api/v4/search/search_items` 需 af-ac-enc-dat cookie + 簽名，純 requests 403
- **網頁**：有 Cloudflare 驗證，headless 會進 verify/traffic/error
- **可行路線**：用蝦皮帳號 cookie + Playwright 真實瀏覽器（或反編譯 af-ac-enc-dat）
- 優先級放最後

### 5️⃣ FB（已通，擴充中）
- 已串 7 社團 438 筆，cookie 登入，會有踢登入風險
- 後續補：3C 社團（一元起標、電腦零件買賣 29.7萬、電腦硬體 25.1萬）

## 三、技術架構

```
用戶搜尋框（例如「4T 硬碟」）
   ↓
後端搜尋聚合器（並行打多平台）
   ├── PTT HardwareSale 爬蟲（純文字）
   ├── 露天 rtapi（JSON，免登入）
   ├── Yahoo 搜尋解析
   ├── 蝦皮（帳號cookie，最後做）
   ├── FB 社團資料庫（已爬）
   └── 其他平台...
   ↓
彙整 → 去重 → 統一格式「商品名 | 金額 | 出處 | 連結」
   ↓
前端顯示（區分「二手/徵求/全新」標籤）
```

### 統一資料格式
```
{
  "title":    商品名,
  "price":    金額（數字）,
  "price_range": [min, max],  # 若有區間
  "platform": "ptt"|"ruten"|"yahoo"|"shopee"|"facebook",
  "source":   "PTT HardwareSale"|"露天"|"蝦皮"|...,
  "url":      原始商品連結,
  "condition": "二手"|"徵求"|"全新"|null,
  "location":  地區（若可抓）,
  "seller":    賣家,
  "crawled_at": 抓取時間
}
```

## 四、法務與風控（重要）

1. **只搜二手/中古**（蝦老大確認），不碰全新商品
2. **優先用「免登入」的平台**（PTT、露天 rtapi）——零登入風險
3. **蝦皮/FB 需登入的**，用拋棄式小號 + 低頻（一天一次）
4. **每個商品保留「出處 + 原始連結」**，導流回原平台，不截流、不轉售
5. 呈現「摘要」（標題+金額），不複製全文/圖片（降低著作權風險）
6. 頁面標註「資料來源：各平台公開資訊，僅供比價參考」

## 五、開發順序（roadmap）

- [x] 階段0：FB 二手社團爬蟲（7社團438筆，已通）
- [ ] 階段1：PTT HardwareSale 爬蟲（最易，先驗證「搜尋→商品+金額+出處」）
- [ ] 階段2：露天 rtapi 串接（免登入 JSON）
- [ ] 階段3：前端統一搜尋框（多平台並列顯示）
- [ ] 階段4：Yahoo、蝦皮（蝦皮最難壓後）
- [ ] 階段5：部署上雲公開

## 六、下一步行動

**先做 PTT HardwareSale POC**——驗證「搜『4T 硬碟』→ 撈出 PTT 所有賣的硬碟 + 金額 + 出處」，跑通「搜尋→商品列表→出處」的完整流程。
