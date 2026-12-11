#!/usr/bin/env python3
"""批量爬取 groups.txt 裡的所有社團（一天一次，低頻）"""
import os, sys, subprocess, time

BASE = "/home/aibot/fb-mart"
VENV_PY = "/home/aibot/litmedia-signin/.venv/bin/python"

def main():
    groups = []
    with open(os.path.join(BASE, "groups.txt")) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split("|")
            if len(parts) >= 3:
                groups.append((parts[0], parts[1], parts[2]))

    print(f"共 {len(groups)} 個社團要爬")
    for gid, name, ctype in groups:
        print(f"\n===== {name} ({ctype}) =====")
        cmd = [VENV_PY, "crawl.py", "--group", gid, "--name", name, "--type", ctype, "--max", "60", "--scrolls", "25"]
        r = subprocess.run(cmd, cwd=BASE, capture_output=True, text=True)
        # 只印最後幾行結果
        tail = r.stdout.strip().split("\n")[-3:]
        for t in tail:
            print("  ", t)
        if r.returncode != 0:
            print("  ⚠️ 爬取失敗")
        # 社團間間隔，低頻（分鐘級，避免連續爬觸發 FB 風控登出）
        time.sleep(90)

    print("\n全部完成")

if __name__ == "__main__":
    main()
