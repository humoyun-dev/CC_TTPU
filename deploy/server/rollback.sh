#!/bin/bash
# Almashtirishni QAYTARISH: eski nginx sozlamasi + eski bot2; yangi bot/worker/beat to'xtaydi.
set -euo pipefail
S() { sudo "$@"; }
B=$(cat /home/giga/backups/LATEST_CUTOVER)
S supervisorctl stop ttpu-new:ttpu-new-bot ttpu-new:ttpu-new-beat ttpu-new:ttpu-new-worker || true
S cp $B/nginx-marketing.before /etc/nginx/sites-available/marketing
S nginx -t && S systemctl reload nginx
S supervisorctl start ttpu-bot2
S supervisorctl status | grep -E "ttpu"
echo "Qaytarildi: eski tizim ishlayapti. Yangi tizim ma'lumoti saqlanib qoldi (ttpu_placement)."
