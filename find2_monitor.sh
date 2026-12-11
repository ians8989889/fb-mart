#!/bin/bash
# find2.tw 流量監控 watchdog：每分鐘記錄請求速率 + 記憶體 + 服務狀態
# 超標寫入 /var/log/find2-alert.log（供告警/事後查）
# 放 crontab 每分鐘跑

LOG=/var/log/find2-monitor.log
ALERT=/var/log/find2-alert.log
ACCESS=/var/log/nginx/access.log

# 1. 過去 60 秒請求數（nginx access.log 行數增量）
#    記上次行數、這次行數，相減＝近 60 秒請求量
LAST=$(cat /var/log/find2-monitor.last 2>/dev/null || echo 0)
NOW=$(wc -l < "$ACCESS" 2>/dev/null || echo 0)
echo "$NOW" > /var/log/find2-monitor.last
if [ "$NOW" -ge "$LAST" ]; then
  REQS=$((NOW - LAST))
else
  REQS=0  # 日誌 rotate 重置
fi

# 2. 記憶體可用（MB）
AVAIL_MB=$(free -m | awk '/Mem:/{print $7}')

# 3. 服務 active 與否
SVC=$(systemctl is-active fb-mart.service 2>/dev/null || echo "unknown")
NGINX=$(systemctl is-active nginx 2>/dev/null || echo "unknown")

TS=$(date '+%F %T')
echo "$TS req60s=$REQS availMB=$AVAIL_MB fb-mart=$SVC nginx=$NGINX" >> "$LOG"

# 4. 告警判斷（門檻可調）
ALERT_MSG=""
if [ "$REQS" -gt 1800 ]; then   # 每分鐘 >1800 請求 ≈ 30 req/s，接近飽和
  ALERT_MSG="高流量：每分鐘 $REQS 請求"
fi
if [ "$AVAIL_MB" -lt 100 ]; then  # 可用記憶體 <100MB，快 OOM
  ALERT_MSG="$ALERT_MSG 記憶體告急：剩 ${AVAIL_MB}MB"
fi
if [ "$SVC" != "active" ]; then
  ALERT_MSG="$ALERT_MSG fb-mart 服務掛了（$SVC）"
fi

if [ -n "$ALERT_MSG" ]; then
  echo "$TS $ALERT_MSG" >> "$ALERT"
fi
