#!/usr/bin/env python3
"""
봇3(관리 알림) 토큰 넣기 (184) — python3 scripts/tg_bot3_set.py
- 토큰은 화면에 안 보이게 받아 진짜 토큰인지 텔레그램에 물어보고, 시험 메시지까지 간 뒤에만 ~/.env_secrets에 저장(있으면 바꿈).
- 토큰·대화방 번호는 화면에 찍지 않음. 새 토큰으로 바꿀 때도 이 명령 그대로.
"""
import getpass, json, os, re, sys, urllib.error, urllib.request

F = os.path.expanduser('~/.env_secrets'); K = 'TELEGRAM_BOT3_TOKEN'


def api(tok, m, **p):
    r = urllib.request.Request(f'https://api.telegram.org/bot{tok}/{m}', data=json.dumps(p).encode(), headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(r, timeout=15) as x: return json.loads(x.read())
    except urllib.error.HTTPError as e:
        try: return json.loads(e.read())
        except ValueError: return {'ok': False, 'description': f'HTTP {e.code}'}
    except Exception as e:
        return {'ok': False, 'description': type(e).__name__}


def save(tok):
    s = open(F, encoding='utf-8').read()
    L = [l for l in s.split('\n') if not re.match(rf'\s*(export\s+)?{K}=', l)]
    while L and not L[-1].strip(): L.pop()
    t = F + '.new'
    fd = os.open(t, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as f: f.write('\n'.join(L + [f"export {K}='{tok}'"]) + '\n')
    os.replace(t, F)


def main():
    chat = os.environ.get('TELEGRAM_CHAT_ID', '')
    if not chat or not os.path.isfile(F): print('❌ 먼저 . ~/.env_secrets 를 치고 다시'); return 1
    tok = getpass.getpass('봇3 토큰 붙여넣고 엔터 (화면엔 아무것도 안 보임): ').strip()
    if not re.fullmatch(r'\d{6,}:[A-Za-z0-9_-]{30,}', tok): print(f'❌ 토큰 모양이 아님({len(tok)}글자) — 숫자:영문 전체를 복사했는지 확인. 저장 안 함'); return 1
    if tok in (os.environ.get('TELEGRAM_BOT_TOKEN'), os.environ.get('TELEGRAM_BOT2_TOKEN')): print('❌ 봇1·봇2 토큰임 — 새 봇의 토큰을 넣을 것. 저장 안 함'); return 1
    me = api(tok, 'getMe')
    if not me.get('ok'): print('❌ 텔레그램이 모르는 토큰:', me.get('description'), '— 저장 안 함'); return 1
    print('✅ 봇 확인: @' + me['result'].get('username', '?'))
    r = api(tok, 'sendMessage', chat_id=chat, text='✅ 봇3 연결됨 — 앞으로 헬스체크·점검·수집 실패 알림은 여기로 옵니다.')
    if not r.get('ok'): print('❌ 시험 메시지가 안 감:', r.get('description'), '— 봇3 대화창에서 「시작」을 누르고 다시. 저장 안 함'); return 1
    save(tok); print('✅ 시험 메시지 보냄 · 저장함 — 텔레그램 봇3 대화창을 볼 것'); return 0


if __name__ == '__main__':
    sys.exit(main())
