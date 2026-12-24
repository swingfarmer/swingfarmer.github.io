#!/bin/bash
# (183) VM 문단속 적용 — 여러 번 돌려도 같음. 비밀값은 안 찍음.  사용: bash vm/sec_apply.sh   되돌리기: bash vm/sec_apply.sh --undo
SSHF=/etc/ssh/sshd_config.d/00-swingfarmer.conf
NGF=/etc/nginx/conf.d/00-swingfarmer.conf
reload_ssh() { sudo systemctl reload ssh 2>/dev/null || sudo systemctl reload sshd; }

if [ "$1" = "--undo" ]; then
  sudo rm -f "$SSHF" "$NGF"
  sudo sshd -t && reload_ssh && echo "✅ SSH 되돌림"
  sudo nginx -t 2>/dev/null && sudo systemctl reload nginx && echo "✅ nginx 되돌림"
  sudo systemctl enable --now rpcbind.socket rpcbind.service 2>/dev/null; echo "✅ rpcbind 되돌림 (지갑 폴더 권한은 그대로 둠)"
  exit
fi

echo "[1] SSH — root 접속 금지, 화면 전달 끔 (ubuntu 열쇠 접속은 그대로)"
if ! sudo grep -qE '^\s*Include\s+/etc/ssh/sshd_config\.d/' /etc/ssh/sshd_config; then
  echo "  ⚠ 건너뜀: 추가 설정 폴더를 안 읽는 SSH 설정"
elif [ "$(whoami)" = root ]; then
  echo "  ⚠ 건너뜀: root로 실행 중"
else
  printf '# (183) vm/sec_apply.sh\nPermitRootLogin no\nX11Forwarding no\nPasswordAuthentication no\n' | sudo tee "$SSHF" >/dev/null
  if sudo sshd -t && [ "$(sudo sshd -T 2>/dev/null | grep -c -E '^(permitrootlogin no|pubkeyauthentication yes)$')" = 2 ]; then
    reload_ssh && echo "  ✅ 적용"
  else
    sudo rm -f "$SSHF"; echo "  ❌ 설정 검사 실패 → 넣은 파일을 지워 원래대로"
  fi
fi

echo "[2] 안 쓰는 문 rpcbind(111) 끄기"
if mount | grep -qE ' type nfs'; then echo "  ⚠ 건너뜀: NFS를 쓰는 중"
else sudo systemctl disable --now rpcbind.socket rpcbind.service >/dev/null 2>&1; echo "  $(sudo ss -tlnH 'sport = :111' | grep -q . && echo '❌ 아직 열림' || echo '✅ 닫힘')"; fi

echo "[3] nginx 버전 숨기기"
if sudo nginx -T 2>/dev/null | grep -vE '^\s*#' | grep -q 'server_tokens'; then echo "  이미 있음"
else
  printf '# (183) vm/sec_apply.sh\nserver_tokens off;\n' | sudo tee "$NGF" >/dev/null
  if sudo nginx -t 2>/dev/null; then sudo systemctl reload nginx && echo "  ✅ 적용"; else sudo rm -f "$NGF"; echo "  ❌ 검사 실패 → 원래대로"; fi
fi

echo "[4] DB 지갑 폴더를 본인만"
if [ "$(systemctl show -p User --value swingfarmer-api)" = "$(whoami)" ]; then
  find ~/wallet -type d -exec chmod 700 {} + && find ~/wallet -type f -exec chmod 600 {} + && echo "  ✅ $(stat -c %a ~/wallet)"
else echo "  ⚠ 건너뜀: API 서버가 다른 계정으로 돎"; fi

echo "[5] 확인"
sudo sshd -T 2>/dev/null | grep -E '^(permitrootlogin|x11forwarding|passwordauthentication|pubkeyauthentication) ' | sed 's/^/  /'
echo "  사이트 API $(curl -s -o /dev/null -w '%{http_code}' https://swingfarmer.duckdns.org/api/health) · 업로드 폴더 파일 $(find ~/uploads -type f 2>/dev/null | wc -l)개"
echo "── 끝"
