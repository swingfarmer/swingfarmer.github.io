#!/bin/bash
# (183) VM 문단속 점검 — 읽기만 함, 아무것도 안 바꿈. 비밀값·주소는 안 찍음.  사용: bash vm/sec_check.sh
echo "── 문단속 점검 $(TZ=Asia/Seoul date '+%F %H:%M')"
echo "[1] SSH 설정"
sudo sshd -T 2>/dev/null | grep -Ei '^(passwordauthentication|kbdinteractiveauthentication|pubkeyauthentication|permitrootlogin|permitemptypasswords|maxauthtries|x11forwarding|port) '
echo "  등록된 접속 열쇠: $(grep -cE '^(ssh|ecdsa|sk-)' ~/.ssh/authorized_keys 2>/dev/null)개"
echo "[2] 밖에서 닿을 수 있게 열린 문(127.0.0.1 제외)"
sudo ss -tlnpH | awk '$4 !~ /^(127\.|\[::1\])/ {n=split($4,a,":"); p=$6; gsub(/.*\(\("/,"",p); gsub(/".*/,"",p); print "  포트 " a[n] " " p}' | sort -u
echo "[3] 방화벽"
sudo iptables -S INPUT | sed -E 's/([0-9]{1,3}\.){3}[0-9]{1,3}(\/[0-9]+)?/(주소)/g; s/^/  /'
echo "  fail2ban: $(systemctl is-active fail2ban 2>/dev/null)"
echo "[4] 로그인 시도(최근 24시간)"
L=$(sudo journalctl -u ssh -u sshd --since '24 hours ago' --no-pager 2>/dev/null)
echo "  실패 $(grep -cE 'Failed|Invalid user|Connection closed by (authenticating|invalid)' <<<"$L")번 · 성공 $(grep -c 'Accepted' <<<"$L")번 · 성공 방식: $(grep -oE 'Accepted [a-z-]+' <<<"$L" | sort | uniq -c | tr -s ' ' | tr '\n' ' ')"
echo "[5] nginx"
sudo nginx -v 2>&1 | sed 's/^/  /'
sudo nginx -T 2>/dev/null | grep -vE '^\s*#' | grep -E '^\s*(listen|server_tokens|ssl_protocols|proxy_set_header|proxy_pass|location|root|alias|autoindex|limit_req|client_max_body_size|return|add_header)' | sed -E 's/^\s+/  /' | awk '!s[$0]++'
echo "[6] 비밀 파일 권한(600·700이면 좋음)"
stat -c '  %a %n' ~ ~/.env_secrets ~/.git-credentials ~/wallet ~/.ssh ~/.ssh/authorized_keys ~/api_server.py 2>/dev/null
echo "  남이 읽을 수 있는 비밀 모양 파일: $(find ~ -maxdepth 3 \( -name '*secret*' -o -name '*.pem' -o -name '*.key' -o -name '*.p12' -o -name '*credential*' -o -name '*serviceAccount*' -o -name '.env*' \) -type f -perm /044 -not -path '*/site-packages/*' 2>/dev/null | sed "s#$HOME#~#" | tr '\n' ' ')"
echo "[7] 보안 업데이트"
echo "  자동 업데이트: $(systemctl is-enabled unattended-upgrades 2>/dev/null) · 밀린 보안 패치 $(apt list --upgradable 2>/dev/null | grep -c security)개 · 재부팅 필요: $([ -f /var/run/reboot-required ] && echo 예 || echo 아니오)"
echo "[8] 잠금 확인"
for p in /api/health /api/prices/live /api/realestate/stats /api/zzz; do echo "  $(curl -s -o /dev/null -w '%{http_code}' https://swingfarmer.duckdns.org$p) $p"; done
echo "── 끝"
