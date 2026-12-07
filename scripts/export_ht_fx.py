#!/usr/bin/env python3
"""
한타 환율 요약 → sf-private/data/hankook-tire/ht_fx_summary.csv (157, 한타 001 요청)
=================================================================================
- 원자료: Oracle EXCHANGE_RATES (수출입은행 매매기준율, fetch_exim.py 평일 13:00 · 백업 화~토 14:00)
- 왜: 한타 매출 ~45%가 유럽 → 원유로 「월평균」은 영업이익에, 「분기말」 값은 외화환산손익
      (1Q27부터 IFRS18로 영업이익)에 들어간다. ht_fx.csv의 원유로가 3자 사이트·ECB 값이라 공식값으로 바꾸려는 것.
- 내보내는 것 (한 파일, 「구분」 칸으로 나눔) — 통화: 원달러·원유로·원위안(CNH)·원엔(100엔), 유로달러 = 원유로 ÷ 원달러
  · 월평균    — 2024-01부터 달마다 평균 (이번 달은 비고 「진행중」)
  · 분기평균  — 2024 1Q부터
  · 분기말    — 그 분기 마지막 고시일 값. 2023 4Q부터(1Q24 변동폭 계산용). 진행 중인 분기는 안 냄
  · 최근      — 최근 5고시일
  ※ 위안은 수출입은행 목록이 CNH(역외)뿐이다. 헝가리 포린트는 수출입은행에 없어서 안 넣음(누적목록 3장).
- 텔레그램(봇1): 새 달 첫 고시가 DB에 들어온 첫 실행 때 한 번 — 전달 월평균(원유로·원달러·유로달러, 전전달 대비 🔺/🔽).
  전달이 분기 끝 달이면 분기말 값·분기 평균도 같이. 사이트 링크 없음(130). 상태 ~/sf_live/.ht_fx_state.json
- 바뀐 게 있을 때만 ~/sf-private 커밋·push (export_kal_summary.py 방식). 크론 평일 13:20 (수출입은행 13:00 뒤)

사용법 (레포 루트에서, . ~/.env_secrets 먼저)
  python3 scripts/export_ht_fx.py --dry   # 화면에만 (파일·push·DM 안 함)
  python3 scripts/export_ht_fx.py         # 파일 쓰고 바뀌었으면 sf-private push, 새 달이면 DM
"""
import os, sys, csv, io, json, subprocess, argparse
from datetime import date

WALLET_DIR = os.path.expanduser('~/wallet')
PRIV = os.path.expanduser(os.environ.get('SF_PRIV_DIR', '~/sf-private'))
STATE = os.path.join(os.path.expanduser(os.environ.get('SF_LIVE_DIR', '~/sf_live')), '.ht_fx_state.json')
OUT_REL = 'data/hankook-tire/ht_fx_summary.csv'
CUR = [('USD', '원달러(원)'), ('EUR', '원유로(원)'), ('CNH', '원위안CNH(원)'), ('JPY(100)', '원엔100엔(원)')]
HEAD = ['구분', '기간', '시작일', '끝일', '일수'] + [c[1] for c in CUR] + ['유로달러(계산)', '비고']
START = '2024-01'          # 월평균·분기평균 시작
QEND_START = '2023-4Q'     # 분기말 시작 (1Q24 변동폭용)


def load_env():
    f = os.path.expanduser('~/.env_secrets')
    if os.path.exists(f):
        for line in open(f):
            line = line.strip()
            if not line or line.startswith('#'): continue
            if line.startswith('export '): line = line[7:]
            if '=' in line:
                k, v = line.split('=', 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def today():
    t = os.environ.get('SF_TODAY')          # 시험용
    return date.fromisoformat(t) if t else date.today()


def read_db():
    """{날짜: {통화: 매매기준율}} — 2023-10-01부터, 0·빈 값 제외"""
    import oracledb
    conn = oracledb.connect(
        user='ADMIN', password=os.environ.get('ORACLE_DB_PASSWORD', ''),
        dsn='db1007_tp', config_dir=WALLET_DIR, wallet_location=WALLET_DIR,
        wallet_password=os.environ.get('ORACLE_WALLET_PASSWORD', ''))
    cur = conn.cursor()
    cur.execute("""SELECT rate_date, cur_unit, deal_bas_r FROM exchange_rates
                   WHERE cur_unit IN ('USD','EUR','CNH','JPY(100)') AND deal_bas_r > 0
                     AND rate_date >= DATE '2023-10-01' ORDER BY rate_date""")
    days = {}
    for d, cu, v in cur.fetchall():
        d = d.date() if hasattr(d, 'date') else d
        days.setdefault(d, {})[cu] = float(v)
    cur.close(); conn.close()
    return days


def avg(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def f(x, d=2):
    return '' if x is None else f'{x:.{d}f}'


def qkey(d):
    return f'{d.year}-{(d.month - 1) // 3 + 1}Q'


def group_row(kind, key, ds, days, note=''):
    vals = [avg(days[d].get(c) for d in ds) for c, _ in CUR]
    eu = vals[1] / vals[0] if vals[0] and vals[1] else None
    return [kind, key, ds[0].isoformat(), ds[-1].isoformat(), len(ds)] + [f(v) for v in vals] + [f(eu, 4), note]


def point_row(kind, key, d, days, note=''):
    v = days[d]
    vals = [v.get(c) for c, _ in CUR]
    eu = vals[1] / vals[0] if vals[0] and vals[1] else None
    return [kind, key, d.isoformat(), d.isoformat(), 1] + [f(x) for x in vals] + [f(eu, 4), note]


def build(days, t=None):
    t = t or today()
    ds = sorted(d for d in days if 'USD' in days[d] or 'EUR' in days[d])
    rows = []
    by_m, by_q = {}, {}
    for d in ds:
        by_m.setdefault(d.strftime('%Y-%m'), []).append(d)
        by_q.setdefault(qkey(d), []).append(d)
    cur_m, cur_q = t.strftime('%Y-%m'), qkey(t)
    for ym in sorted(by_m):
        if ym >= START:
            rows.append(group_row('월평균', ym, by_m[ym], days, '진행중' if ym == cur_m else ''))
    for q in sorted(by_q):
        if q >= START[:4] + '-1Q':
            rows.append(group_row('분기평균', q, by_q[q], days, '진행중' if q == cur_q else ''))
    for q in sorted(by_q):
        if q >= QEND_START and q != cur_q:
            rows.append(point_row('분기말', q, by_q[q][-1], days))
    for d in ds[-5:]:
        rows.append(point_row('최근', d.isoformat(), d, days))
    return rows


def to_csv(rows):
    b = io.StringIO()
    w = csv.writer(b, lineterminator='\n')
    w.writerow(HEAD); w.writerows(rows)
    return '﻿' + b.getvalue()       # 엑셀로 열 수 있게 BOM (data/ 다른 CSV와 같음)


# ── 텔레그램 ──
def mark(a, b):
    if a is None or b is None: return ''
    p = (a / b - 1) * 100
    return f' {"🔺" if a > b else ("🔽" if a < b else "·")}{p:+.1f}%'


def num(s):
    return float(s) if s not in ('', None) else None


def build_msg(rows, ym):
    """ym = 끝난 달(YYYY-MM). 그 달 월평균 줄이 없으면 None."""
    M = {r[1]: r for r in rows if r[0] == '월평균'}
    if ym not in M: return None
    y, m = int(ym[:4]), int(ym[5:])
    py, pm = (y, m - 1) if m > 1 else (y - 1, 12)
    p = M.get(f'{py}-{pm:02d}')
    r = M[ym]
    usd, eur, eu = num(r[5]), num(r[6]), num(r[9])
    pu = num(p[5]) if p else None; pe = num(p[6]) if p else None; peu = num(p[9]) if p else None
    L = [f'🛞 <b>한타 환율</b> {m}월 평균 (수출입은행 매매기준율, {r[4]}일)',
         f'원유로 {eur:,.2f}{mark(eur, pe)}' if eur else '원유로 -',
         f'원달러 {usd:,.2f}{mark(usd, pu)}' if usd else '원달러 -',
         f'유로달러 {eu:.4f}{mark(eu, peu)}' if eu else '']
    if m % 3 == 0:                                       # 분기 끝 달
        q = f'{y}-{m // 3}Q'
        pq = f'{y}-{m // 3 - 1}Q' if m > 3 else f'{y - 1}-4Q'
        Q = {(x[0], x[1]): x for x in rows}
        qe, pqe, qa = Q.get(('분기말', q)), Q.get(('분기말', pq)), Q.get(('분기평균', q))
        if qe:
            d = date.fromisoformat(qe[2])
            L.append('')
            L.append(f'<b>{m // 3}Q 분기말</b> {d.month}/{d.day} — 외화환산 기준')
            L.append(f'원유로 {num(qe[6]):,.2f}{mark(num(qe[6]), num(pqe[6]) if pqe else None)} (직전 분기말 대비)')
            L.append(f'원달러 {num(qe[5]):,.2f}{mark(num(qe[5]), num(pqe[5]) if pqe else None)}')
        if qa:
            L.append(f'{m // 3}Q 평균 원유로 {num(qa[6]):,.2f} · 원달러 {num(qa[5]):,.2f}')
    L.append('')
    L.append('🔺 오름 / 🔽 내림 — 원유로·원달러가 오르면 원화 약세')
    return '\n'.join(x for x in L if x is not None).replace('\n\n\n', '\n\n')


def load_state():
    try:
        return json.load(open(STATE, encoding='utf-8'))
    except Exception:
        return {}


def save_state(s):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    tmp = STATE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as fp: json.dump(s, fp, ensure_ascii=False)
    os.replace(tmp, STATE)


def maybe_dm(days, rows, dry):
    """DB에 이번 달 첫 고시가 들어와 있으면(= 전달이 다 찼음) 전달 DM을 한 번."""
    t = today()
    cur_m = t.strftime('%Y-%m')
    if not any(d.strftime('%Y-%m') == cur_m for d in days):
        print('  DM: 이번 달 고시 아직 없음 — 기다림'); return
    y, m = t.year, t.month
    prev = f'{y}-{m - 1:02d}' if m > 1 else f'{y - 1}-12'
    st = load_state()
    if st.get('dm_month') == prev:
        print(f'  DM: {prev} 이미 보냄'); return
    msg = build_msg(rows, prev)
    if not msg:
        print(f'  DM: {prev} 월평균 없음 — 안 보냄'); return
    print('── DM ──\n' + msg)
    if dry:
        print('(dry — 안 보냄)'); return
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from telegram_helper import send_dm
    ok = send_dm(msg)
    print('  봇1 DM:', '성공' if ok else '실패')
    if ok:
        st['dm_month'] = prev; save_state(st)


def git(*a):
    return subprocess.run(['git', '-C', PRIV] + list(a), capture_output=True, text=True)


def save_push(text):
    path = os.path.join(PRIV, OUT_REL)
    old = open(path, encoding='utf-8').read() if os.path.exists(path) else None
    if old == text:
        print('  바뀐 것 없음 — push 안 함'); return
    r = git('pull', '-q', '--rebase', '--autostash')
    if r.returncode: print('  ⚠ pull 실패:', r.stderr.strip()[-300:])
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as fp: fp.write(text)
    git('add', OUT_REL)
    r = git('-c', 'user.name=swingfarmer-vm', '-c', 'user.email=vm@swingfarmer.local',
            'commit', '-q', '-m', f'auto: 한타 환율 요약 {today()}')
    if r.returncode: print('  ❌ commit 실패:', (r.stderr or r.stdout).strip()[-300:]); sys.exit(1)
    r = git('push', '-q', 'origin', 'HEAD:main')
    if r.returncode:                                   # 거부되면 한 번 더 받고 다시
        git('pull', '-q', '--rebase', '--autostash')
        r = git('push', '-q', 'origin', 'HEAD:main')
    if r.returncode:
        print('  ❌ push 실패:', r.stderr.strip()[-300:]); sys.exit(1)
    print('  ✅ sf-private push:', git('log', '--oneline', '-1').stdout.strip())


def main():
    ap = argparse.ArgumentParser(description='한타 환율 요약 → sf-private')
    ap.add_argument('--dry', action='store_true', help='화면에만 (파일·push·DM 안 함)')
    a = ap.parse_args()
    load_env()
    days = read_db()
    if len(days) < 300:
        print(f'❌ DB 고시일이 {len(days)}개뿐 — 내보내지 않음'); sys.exit(1)
    rows = build(days)
    kinds = {}
    for r in rows: kinds[r[0]] = kinds.get(r[0], 0) + 1
    ds = sorted(days)
    print(f'── 한타 환율 요약 {today()} : DB {len(ds)}일 ({ds[0]} ~ {ds[-1]}) → ' +
          ' · '.join(f'{k} {v}줄' for k, v in kinds.items()))
    if a.dry:
        for r in rows:
            if r[0] in ('최근', '분기말') or r[1] >= '2026-09' or r[0] == '분기평균' and r[1] >= '2026':
                print('  ' + ' | '.join(str(x) for x in r))
        maybe_dm(days, rows, True)
        print('(dry — 파일·push 안 함)'); return
    save_push(to_csv(rows))
    maybe_dm(days, rows, False)


if __name__ == '__main__':
    main()
