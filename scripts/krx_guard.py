#!/usr/bin/env python3
"""
KRX 자료를 로그인 없이 받기 (184)
=====================================================================
- KRX가 2026-12-25부터 통계 조회의 로그인을 없애고 무료 회원 정보를 일괄 지움(로그인하면 CD005 「아이디 미존재」).
  그런데 pykrx는 KRX_ID·KRX_PW가 있으면 조회할 때마다 로그인을 다시 시도함 → 여기서 두 값을 빼서 로그인을 안 하게 함.
- 스크립트에서 pykrx를 쓰기 전에: import krx_guard; krx_guard.load()
- 받아지는지 보기(저장 안 함): python3 scripts/krx_guard.py --check
"""
import os, sys


def load():
    for k in ('KRX_ID', 'KRX_PW'): os.environ.pop(k, None)


def post(**data):
    """KRX 원본 조회(로그인 없음) → requests 응답"""
    import requests
    return requests.post('https://data.krx.co.kr/comm/bldAttendant/getJsonData.cmd', timeout=30, data=data,
                         headers={'User-Agent': 'Mozilla/5.0', 'X-Requested-With': 'XMLHttpRequest',
                                  'Referer': 'https://data.krx.co.kr/contents/MDC/MDI/outerLoader/index.cmd'})


def check():
    import krx_day
    d = krx_day.last_open().strftime('%Y%m%d'); bad = 0
    T = [('종목 시세', dict(bld='dbms/MDC/STAT/standard/MDCSTAT01501', mktId='STK', trdDd=d, share='1', money='1'), 'OutBlock_1'),
         ('선물 투자자별', dict(bld='dbms/MDC/STAT/standard/MDCSTAT13102', isuCd='KR___FUK2I', strtDd=d, endDd=d, inqTpCd='2', prtType='QTY', prtCheck='SUN', money='3'), 'output'),
         ('코스피 PER·PBR', dict(bld='dbms/MDC/STAT/standard/MDCSTAT00702', indTpCd='1', indTpCd2='001', strtDd=d, endDd=d), 'output'),
         ('ETF 구성종목', dict(bld='dbms/MDC/STAT/standard/MDCSTAT05001', trdDd=d, isuCd='KR7069500007', share='1', money='1'), 'output')]
    print(f'KRX 로그인 없이 받기 — {d}')
    for n, q, k in T:
        try:
            r = post(**q); c = len(r.json().get(k) or []); t = f'{c}건'
        except Exception as e: c, t = 0, f'{type(e).__name__} {str(e)[:80]}'
        bad += not c; print(' ', '✅' if c else '❌', n, t)
    return 1 if bad else 0


if __name__ == '__main__':
    if '--check' in sys.argv: sys.exit(check())
    print(__doc__)
