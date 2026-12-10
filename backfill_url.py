#!/usr/bin/env python3
"""後處理：為既有資料補上「社團搜尋連結」url（導流回 FB 找賣家）"""
import sqlite3
from urllib.parse import quote

conn = sqlite3.connect("/home/aibot/fb-mart/items.db")
rows = conn.execute("SELECT id, group_id, title, seller FROM items WHERE url IS NULL OR url = ''").fetchall()

updated = 0
for id, gid, title, seller in rows:
    q = title or seller or ""
    if q and gid:
        url = f"https://www.facebook.com/groups/{gid}/search/?q={quote(q)}"
    elif gid:
        url = f"https://www.facebook.com/groups/{gid}/"
    else:
        url = None
    conn.execute("UPDATE items SET url = ? WHERE id = ?", (url, id))
    updated += 1

conn.commit()
total = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
has_url = conn.execute("SELECT COUNT(*) FROM items WHERE url IS NOT NULL AND url != ''").fetchone()[0]
print(f"已補 url：{updated} 筆")
print(f"總筆數：{total}，有 url：{has_url}")

# 印樣本
for r in conn.execute("SELECT title, url FROM items WHERE url LIKE '%search%' LIMIT 3"):
    print(f"  {r[0]} -> {r[1][:70]}")

conn.close()
