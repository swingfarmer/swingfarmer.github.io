#!/usr/bin/env python3
"""
한국 증시 휴장일 (181) — 국장 스크립트·헬스체크가 같이 쓰는 달력 하나
=====================================================================
- CLOSED = 주말이 아닌 휴장일만. 근거: 2026 연말 = 한국거래소 12/17 발표(12/31 휴장, 다음 개장 2027-01-04),
  2027 = 우주항공청 월력요항의 공휴일·대체공휴일(노동절·제헌절 포함) + 연말 휴장. 임시공휴일·선거일이 정해지면 여기에 더함.
- 해마다 12월에 다음 해를 더함(update_list econ-calendar). 비어 있으면 「여는 날」로 봄 → 예전처럼 돎.
- LATE = 늦게 여는 날(첫 거래 시각). 새해 첫 거래일·수능일.

  파이썬:  import krx_day; krx_day.stop_if_closed('스크리너')   # 휴장일이면 한 줄 찍고 끝(종료 0)
  확인:    python3 scripts/krx_day.py 2026-12-25
"""
import sys
from datetime import date, datetime, timedelta, timezone

CLOSED = {
    '2026-08-17', '2026-09-24', '2026-09-25', '2026-10-05', '2026-10-09', '2026-12-25', '2026-12-31',
    '2027-01-01', '2027-02-08', '2027-02-09', '2027-03-01', '2027-05-03', '2027-05-05', '2027-05-13', '2027-07-19', '2027-08-16',
    '2027-09-14', '2027-09-15', '2027-09-16', '2027-10-04', '2027-10-11', '2027-12-27', '2027-12-31',
}
LATE = {'2027-01-04': (10, 0)}


def today():
    return datetime.now(timezone(timedelta(hours=9))).date()


def is_open(d=None):
    d = d or today()
    return d.weekday() < 5 and d.isoformat() not in CLOSED


def last_open(d=None):
    """그날 또는 그 전 마지막 거래일"""
    d = d or today()
    while not is_open(d): d -= timedelta(days=1)
    return d


def zero_from(d=None):
    """이 시각 뒤에도 거래량이 0이면 휴장으로 봄 = 여는 시각 + 10분"""
    h, m = LATE.get((d or today()).isoformat(), (9, 0))
    return (h, m + 10)


def stop_if_closed(name=''):
    """평일 휴장이면 끝냄. 주말은 막지 않음(주말에 일부러 돌리는 것이 있음). 날짜를 준 실행(--date)·--force도 그대로 돎"""
    d = today()
    if d.weekday() < 5 and d.isoformat() in CLOSED and not any(a.startswith(('--date', '--force')) for a in sys.argv[1:]):
        print(f'💤 {name} {d} 휴장일 — 안 돌림 (scripts/krx_day.py)'); sys.exit(0)


if __name__ == '__main__':
    x = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else today()
    print(x, '여는 날' if is_open(x) else '휴장', '· 마지막 거래일', last_open(x), '· 거래 시작', '%d:%02d' % LATE.get(x.isoformat(), (9, 0)))
