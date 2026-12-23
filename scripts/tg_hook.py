#!/usr/bin/env python3
"""
봇1에게 보낸 글을 api_server가 받게 연결 (181) — 「💸 돈의 흐름」 메모
  python3 scripts/tg_hook.py set    # 연결 (한 번만, 봇 토큰을 바꾸면 다시)
  python3 scripts/tg_hook.py info   # 지금 상태(밀린 글·마지막 오류)
  python3 scripts/tg_hook.py off    # 끊기 (알림 보내기는 그대로 됨)
주의: 연결된 동안 봇1은 getUpdates를 쓸 수 없음(지금 쓰는 스크립트 없음). 화면에 비밀값은 안 나옴.
"""
import os, sys, json, hmac, hashlib, urllib.request, urllib.error
from datetime import datetime
URL = 'https://swingfarmer.duckdns.org/api/tg/hook'
TOK = os.environ.get('TELEGRAM_BOT_TOKEN', '')


def call(m, **p):
    req = urllib.request.Request('https://api.telegram.org/bot%s/%s' % (TOK, m), data=json.dumps(p).encode(), headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=20) as r: return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return json.loads(e.read().decode() or '{}')


def ready(sec):
    """서버가 새 판인지 — 비밀값 없이 403, 맞는 값이면 200"""
    out = []
    for h in ({}, {'X-Telegram-Bot-Api-Secret-Token': sec}):
        req = urllib.request.Request(URL, data=b'{}', headers=dict({'Content-Type': 'application/json'}, **h))
        try:
            with urllib.request.urlopen(req, timeout=20) as r: out.append(r.status)
        except urllib.error.HTTPError as e: out.append(e.code)
        except Exception as e: out.append(type(e).__name__)
    return out


def main():
    act = sys.argv[1] if len(sys.argv) > 1 else 'info'
    if not TOK: print('❌ TELEGRAM_BOT_TOKEN 없음 — 먼저 . ~/.env_secrets'); sys.exit(1)
    if act == 'set':
        sec = hmac.new(TOK.encode(), b'sf-tg-hook-181', hashlib.sha256).hexdigest()
        r = ready(sec)
        if r != [403, 200]: print('❌ 서버가 아직 새 판이 아님(응답 %s, 정상은 403·200) — 연결 안 함. api_server 복사·재시작 먼저' % r); sys.exit(1)
        r = call('setWebhook', url=URL, secret_token=sec, allowed_updates=['message', 'edited_message', 'callback_query'], max_connections=2, drop_pending_updates=True)
        print('✅ 연결됨' if r.get('ok') else '❌ ' + str(r.get('description')))
        if not r.get('ok'): sys.exit(1)
    elif act == 'off':
        r = call('deleteWebhook'); print('✅ 끊음' if r.get('ok') else '❌ ' + str(r.get('description')))
    i = call('getWebhookInfo').get('result') or {}
    print('주소 %s · 밀린 글 %s · 마지막 오류 %s' % (i.get('url') or '(연결 안 됨)', i.get('pending_update_count'),
          '%s %s' % (datetime.fromtimestamp(i['last_error_date']).strftime('%m/%d %H:%M'), i.get('last_error_message')) if i.get('last_error_date') else '없음'))


if __name__ == '__main__':
    main()
