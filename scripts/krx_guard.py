#!/usr/bin/env python3
"""
KRX 로그인 지킴이 (184) — pykrx는 로그인이 거절되면 조회할 때마다 다시 로그인함(한 번 실행에 수십 번 → 계정이 잠길 수 있음)
=====================================================================
- 스크립트에서 pykrx를 쓰기 전에: import krx_guard; krx_guard.load()
  · 로그인은 실행마다 한 번만. 거절되면 그 실행은 로그인 없이 조회하고, 20시간 동안 다른 스크립트도 로그인을 시도하지 않음(~/.krx_login_fail)
  · 사이트가 멈춰 빈 응답이 온 것은 거절이 아니므로 20시간 막지 않음(그 실행만 다시 시도 안 함)
- 왜 거절됐는지 보기(로그인 딱 한 번, 비밀번호는 찍지 않음): python3 scripts/krx_guard.py --check   → 되면 막아 둔 것도 풀림
"""
import os, sys, time

MARK = os.path.expanduser('~/.krx_login_fail'); HOURS = 20


def blocked():
    return os.path.isfile(MARK) and time.time() - os.path.getmtime(MARK) < HOURS * 3600


def _off():
    for k in ('KRX_ID', 'KRX_PW'): os.environ.pop(k, None)


def _mark(msg):
    with open(MARK, 'w', encoding='utf-8') as f: f.write(time.strftime('%Y-%m-%d %H:%M ') + msg + '\n')


def load():
    if blocked():
        print(f'⚠ KRX 로그인 건너뜀 — {HOURS}시간 안에 거절된 적 있음(확인: python3 scripts/krx_guard.py --check)'); _off(); return False
    if not (os.environ.get('KRX_ID') and os.environ.get('KRX_PW')): return False
    try:
        import pykrx                                                  # 여기서 한 번 로그인함
        from pykrx.website.comm import auth
        if auth._auth_session is not None: return True
        _mark('거절'); _off(); print('⚠ KRX 로그인 거절 — 이번 실행은 로그인 없이 조회(다시 시도하지 않음)')
    except Exception as e:                                            # 빈 응답·시간 초과 = 사이트 쪽 문제
        print(f'⚠ KRX 로그인 못 함(사이트 응답 이상): {type(e).__name__} {str(e)[:80]} — 다시 시도하지 않음'); _off()
        for m in [m for m in sys.modules if m == 'pykrx' or m.startswith('pykrx.')]: del sys.modules[m]
    return False


def check():
    import requests
    i, p = os.environ.get('KRX_ID'), os.environ.get('KRX_PW')
    if not (i and p): print('❌ KRX_ID·KRX_PW가 없음 — . ~/.env_secrets 먼저'); return 1
    B = 'https://data.krx.co.kr/contents/MDC/COMS/client/'; H = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'}
    s = requests.Session()
    s.get(B + 'MDCCOMS001.cmd', headers=H, timeout=15); H['Referer'] = B + 'MDCCOMS001.cmd'
    s.get(B + 'view/login.jsp?site=mdc', headers=H, timeout=15)
    d = {'mbrNm': '', 'telNo': '', 'di': '', 'certType': '', 'mbrId': i, 'pw': p}
    for _ in range(2):
        r = s.post(B + 'MDCCOMS001D1.cmd', data=d, headers=H, timeout=15)
        try: j = r.json()
        except ValueError: print(f'❌ KRX가 로그인 답 대신 다른 것을 보냄(HTTP {r.status_code}, {len(r.content)}바이트) — 사이트 점검·장애로 보임'); return 1
        c = j.get('_error_code', '')
        if c != 'CD011' or 'skipDup' in d: break
        d['skipDup'] = 'Y'                                            # 다른 곳에 로그인돼 있음 → 이어서 로그인(pykrx와 같음)
    m = str(j.get('_error_message', '')).replace(p, '***')
    if c == 'CD001':
        if os.path.isfile(MARK): os.remove(MARK)
        print('✅ KRX 로그인 됨 (CD001)'); return 0
    _mark(f'거절 {c}'); print(f'❌ KRX 로그인 거절 — 코드 {c or "없음"} · 사유: {m or "없음"}'); return 1


if __name__ == '__main__':
    if '--check' in sys.argv: sys.exit(check())
    print(__doc__)
