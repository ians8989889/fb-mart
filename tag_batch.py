#!/usr/bin/env python3
"""離線批次：用 Gemini 精判 items.db 商品的新舊 tag（全新/二手/未知）。

- 只處理 condition 為 NULL 或「賣/徵/估價」這類未精判的筆
- 用非思考型 flash（gemini-3.5-flash-lite，實測 thoughts=0、每筆約 90 token）
- 標題已含「二手/中古」等強信號的，直接標二手（省 token，不呼叫 LLM）
- 結果寫回 items.db 的 condition 欄位

用法：python3 tag_batch.py [--limit N] [--dry-run]
"""
import os, sys, time, json, sqlite3, urllib.request, urllib.parse

DB = os.environ.get("FB_MART_DB", "/root/fb-mart/items.db")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
# 非思考型 flash，實測 thoughts=0、回覆乾淨、成本低
GEMINI_TAG_MODEL = os.environ.get("GEMINI_TAG_MODEL", "gemini-3.5-flash-lite")

# 強信號：標題含這些直接判二手，不呼叫 LLM
USED_KEYS = ("二手", "中古", "整新", "翻新", "九成新", "八成新", "七成新",
             "六成新", "五成新", "用過", "已使用", "展示機", "福利品", "幾成新")
NEW_KEYS = ("全新", "未拆", "未使用", "原裝", "新品", "僅拆封", "未落地")

PROMPT = ("你是二手商品分類器。判斷下面商品標題，回覆「全新」「二手」或「未知」三者之一。"
          "規則：全新未拆/未使用/新品＝全新；有使用痕跡/中古/整新/翻新/幾成新/展示機＝二手；"
          "像是「全新電池」這種只形容配件全新的，若整機本身是二手則判「二手」；"
          "無法判斷回「未知」。只回覆一個詞，不要解釋。\n\n商品標題：")


def kw_judge(title):
    if any(k in title for k in USED_KEYS):
        return "二手"
    if any(k in title for k in NEW_KEYS):
        return "全新"
    return None


def llm_judge(title):
    url = (f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_TAG_MODEL}"
           f":generateContent?key={GEMINI_API_KEY}")
    payload = json.dumps({"contents": [{"parts": [{"text": PROMPT + title}]}],
                          "generationConfig": {"temperature": 0, "maxOutputTokens": 16}}).encode()
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    try:
        resp = urllib.request.urlopen(req, timeout=15)
        d = json.loads(resp.read().decode())
        c = d["candidates"][0]
        parts = (c.get("content") or {}).get("parts", [])
        text = parts[0].get("text", "").strip() if parts else ""
        text = text.strip("。\"' ")
        if text in ("全新", "二手", "未知"):
            return text
        return "未知"
    except Exception as e:
        return None  # 失敗回 None，不寫回


def safe_update(conn, sql, params):
    """寫入遇鎖重試（最多 5 次、間隔遞增）。回 True 成功。"""
    for attempt in range(5):
        try:
            conn.execute(sql, params)
            return True
        except sqlite3.OperationalError as e:
            if "locked" in str(e).lower() or "busy" in str(e).lower():
                time.sleep(1 + attempt * 2)
                continue
            raise
    return False


def main():
    args = sys.argv[1:]
    dry_run = "--dry-run" in args
    limit = None
    if "--limit" in args:
        limit = int(args[args.index("--limit") + 1])

    if not GEMINI_API_KEY:
        print("[錯誤] 未設定 GEMINI_API_KEY 環境變數")
        sys.exit(1)

    conn = sqlite3.connect(DB, timeout=30)
    conn.row_factory = sqlite3.Row
    # 確保 condition 欄位存在
    cols = [r[1] for r in conn.execute("PRAGMA table_info(items)").fetchall()]
    if "condition" not in cols:
        conn.execute("ALTER TABLE items ADD COLUMN condition TEXT")
        conn.commit()

    # 撈出未精判的筆（condition 是 NULL 或「賣/徵/估價」等非新舊值）
    q = "SELECT id, title FROM items WHERE condition IS NULL OR condition NOT IN ('全新','二手','未知') ORDER BY id"
    if limit:
        q += f" LIMIT {limit}"
    rows = conn.execute(q).fetchall()
    print(f"待精判 {len(rows)} 筆（模型={GEMINI_TAG_MODEL}）")

    total_tok = 0
    llm_needed = 0   # 需要 LLM 判斷的筆數
    kw_done = 0      # 關鍵字直接判斷的筆數
    llm_ok = 0       # LLM 成功判斷的筆數
    for i, r in enumerate(rows):
        title = r["title"] or ""
        if not title:
            continue
        # 關鍵字強信號優先（省 LLM 呼叫）
        kw = kw_judge(title)
        if kw is not None:
            kw_done += 1
            if not dry_run:
                safe_update(conn, "UPDATE items SET condition=? WHERE id=?", (kw, r["id"]))
            continue
        # 關鍵字判不出 → 需要 LLM
        llm_needed += 1
        if dry_run:
            continue  # dry-run 不呼叫 LLM
        final = llm_judge(title)
        if final is None:
            print(f"  [{i}] LLM 失敗，跳過: {title[:30]}")
            time.sleep(0.3)
            continue
        llm_ok += 1
        safe_update(conn, "UPDATE items SET condition=? WHERE id=?", (final, r["id"]))
        if i % 50 == 0 and i > 0:
            print(f"  ... 已處理 {i}/{len(rows)}（LLM 成功 {llm_ok}）")
        # 每 20 筆 commit 一次，釋放寫鎖、降 database locked 風險
        if not dry_run and i % 20 == 0:
            for _ in range(5):
                try:
                    conn.commit()
                    break
                except sqlite3.OperationalError as e:
                    if "locked" in str(e).lower() or "busy" in str(e).lower():
                        time.sleep(2)
                        continue
                    raise

    if not dry_run:
        conn.commit()
    if dry_run:
        print(f"\n[dry-run] 待精判共 {len(rows)} 筆：關鍵字可直接判斷 {kw_done} 筆、需 LLM {llm_needed} 筆")
    else:
        print(f"\n完成：關鍵字直判 {kw_done} 筆、LLM 精判成功 {llm_ok} 筆（需 LLM 共 {llm_needed} 筆）")

    # 統計最終分布
    dist = conn.execute(
        "SELECT condition, COUNT(*) FROM items WHERE condition IN ('全新','二手','未知') GROUP BY condition").fetchall()
    print("目前 condition 分布:", {d["condition"]: d[1] for d in dist})
    conn.close()


if __name__ == "__main__":
    main()
