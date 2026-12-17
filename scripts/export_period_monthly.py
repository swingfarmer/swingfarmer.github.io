#!/usr/bin/env python3
"""(168) 월봉 긴 기간(Oracle PERIOD_PRICES, fetch_period_prices가 상장부터 채움) → sf-private data/raw/period_m.csv

왜: 167 주도주 교체 분석은 수급 자료(2022.11~)라 교체를 한 번(24.7→25.4 조정 → 25·26 상승)밖에 못 봄.
월봉 종가·거래량은 상장부터 있어서 2008·2011·2018·2020·2022 조정까지 넓혀 「조정 때 많이 빠진 묶음이 다음 판 주도?」를
여러 번 잴 수 있음(수급은 없음 — 가격·거래량만). 계산은 sf-private handoff/src/168_leaders_long/.

종목: sf-private data/flow/_groups.csv 의 코드(44묶음) + 지수 IX0001(코스피)·IX1001(코스닥).
칸: 코드,월(YYYY-MM),종가,거래량 — 수정주가(KRX). 읽기만 하고 DB는 안 바꿈. KIS 호출 없음.

사용법 (VM, 한 번)
  . ~/.env_secrets
  cd ~/swingfarmer.github.io
  python3 scripts/export_period_monthly.py          # 파일 쓰고 sf-private push
  python3 scripts/export_period_monthly.py --dry    # 개수만 찍고 저장 안 함
"""
import os, sys, csv, io, argparse, subprocess
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from priv_git import pull_rebase

PRIV = os.path.expanduser(os.environ.get('SF_PRIVATE_DIR', '~/sf-private'))
OUT_REL = 'data/raw/period_m.csv'


def git(*a):
    return subprocess.run(['git', '-C', PRIV] + list(a), capture_output=True, text=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry', action='store_true')
    a = ap.parse_args()
    codes = []
    with open(os.path.join(PRIV, 'data/flow/_groups.csv'), encoding='utf-8-sig') as f:
        for r in csv.DictReader(f):
            if r['코드'] not in codes:
                codes.append(r['코드'])
    codes += ['IX0001', 'IX1001']
    import fetch_period_prices as fpp
    conn = fpp.connect(); cur = conn.cursor()
    rows, miss, first = [], [], {}
    for c in codes:
        cur.execute("""SELECT TO_CHAR(trade_date,'YYYY-MM'), close_price, volume FROM period_prices
                       WHERE period = 'M' AND stock_code = :c ORDER BY trade_date""", {'c': c})
        got = cur.fetchall()
        if not got:
            miss.append(c); continue
        first[c] = got[0][0]
        last = {}
        for ym, cl, vol in got:          # 같은 달 줄이 둘이면(봉 날짜가 다른 경우) 마지막 것
            last[ym] = (cl, vol)
        for ym in sorted(last):
            cl, vol = last[ym]
            if cl:
                rows.append((c, ym, int(cl) if float(cl).is_integer() else float(cl), int(vol or 0)))
    cur.close(); conn.close()
    yrs = sorted(v[:4] for v in first.values())
    print(f'📊 월봉 {len(codes) - len(miss)}/{len(codes)}종목 · {len(rows)}줄 · 시작 해 가운데 {yrs[len(yrs)//2] if yrs else "-"} · 2008년 전부터 있는 종목 {sum(1 for y in yrs if y < "2008")}')
    if miss:
        print(f'   ⚠ 월봉 없음 {len(miss)}: {", ".join(miss[:15])}')
    for ix in ('IX0001', 'IX1001'):
        print(f'   {ix} 시작 {first.get(ix, "없음")}')
    if a.dry:
        print('   --dry: 저장 안 함'); return
    buf = io.StringIO(); w = csv.writer(buf, lineterminator='\n')
    w.writerow(['코드', '월', '종가', '거래량']); w.writerows(rows)
    r = pull_rebase(git)
    if r.returncode:
        print('❌ sf-private 받기 실패: ' + r.stderr.strip()[-300:]); sys.exit(1)
    path = os.path.join(PRIV, OUT_REL)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8-sig', newline='') as f:
        f.write(buf.getvalue())
    print(f'   💾 {OUT_REL} {os.path.getsize(path) // 1024}KB')
    git('add', OUT_REL)
    r = git('-c', 'user.name=swingfarmer-vm', '-c', 'user.email=vm@swingfarmer.local', 'commit', '-q', '-m', '168: 월봉 긴 기간 원자료 period_m.csv')
    if r.returncode and 'nothing to commit' in (r.stdout + r.stderr):
        print('   바뀐 것 없음'); return
    r = git('push', '-q', 'origin', 'HEAD:main')
    if r.returncode:
        r2 = pull_rebase(git)
        r = git('push', '-q', 'origin', 'HEAD:main') if not r2.returncode else r2
    print('✅ sf-private push' if not r.returncode else '❌ push 실패: ' + r.stderr.strip()[-300:])


if __name__ == '__main__':
    main()
