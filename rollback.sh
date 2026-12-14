#!/bin/bash
# find2.tw 回滾腳本：回退到「上一版 commit」並重啟服務
# 用法：ssh root@<ip> 'bash /root/fb-mart/rollback.sh'
set -euo pipefail

cd /root/fb-mart

echo "=== 回退前版本 ==="
git log --oneline -1

# 確認有上一版可回退（至少要有 2 筆 commit）
total=$(git rev-list --count HEAD)
if [ "$total" -le 1 ]; then
  echo "[中止] 只有 1 筆 commit，沒有上一版可回退" >&2
  exit 1
fi

echo ""
echo "=== 回退到上一版 commit ==="
git reset --hard HEAD~1

echo ""
echo "=== 回退後版本 ==="
git log --oneline -1

echo ""
echo "=== 重啟 fb-mart 服務 ==="
systemctl restart fb-mart.service
sleep 2
if systemctl is-active --quiet fb-mart.service; then
  echo "✅ 服務已重啟 (active)"
else
  echo "❌ 服務啟動失敗，請檢查 systemctl status fb-mart" >&2
  exit 1
fi

echo ""
echo "回滾完成。若需再退一格，再次執行本腳本。"
echo "若想回到最新版，執行：cd /root/fb-mart && git pull origin main && systemctl restart fb-mart"
