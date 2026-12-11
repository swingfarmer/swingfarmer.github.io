#!/usr/bin/env python3
"""
대한항공 월간 자동 (143 — 대한항공 022 요청 ①②④)
=====================================================
두 가지 일을 한다. 결과는 sf-private/data/kal/ 에 VM 자동 파일로 두고(사람이 안 고침), 봇1 DM(사이트 링크 없음).

1) --fsc  (크론 화~토 21:50, export_kal_summary.py 21:40 뒤)
   · kal_cargo_fsc_auto.csv — 한국발 국제선 화물 유류할증료 계산값
       전달 싱가포르 항공유 월평균($/bbl) ÷ 42 = $/gal → kal_cargo_fsc_table.csv(대한항공 공지 구간표) 칸 금액
       = 당월 16일 ~ 다음 달 15일 적용. 기준월 2026-10부터(표가 2026.11 공지라 옛 달은 계산 안 함). 진행 중인 달은 「진행중」.
       크롤링 안 함(cargo.koreanair.com robots 차단) — 우리 요약 파일로 계산만.
   · 매월 1~7일 중 한 번 「대한항공 월간」 DM: 전달 월평균(항공유·두바이·스프레드·원달러, 직전 달 대비 🔺/🔽),
       여객 할증료 계산 단계(이번 달 발권 확정 + 다음 달 발권 진행 중), 다음 16일 적용 화물 할증료.
       보내는 때: 전달 마지막 싱가포르 영업일 값이 요약에 들어온 첫 실행(보통 1·2일 저녁), 늦어도 7일엔 그때 값으로.
2) --traffic  (크론 매일 10:20)
   · kal_traffic_auto.csv — 항공정보포털(airportal.go.kr) 상세조회(항공사) 월별 KAL·AAR
       공급(석)·운항(편)·여객(명)·화물(톤). 기준: 국내선 출발+국제선 출도착 · 유임+환승 · 정기+부정기 · 여객기+화물기 · 화물 전체.
       (022에서 2026-10 KAL 2,635,631석·12,783편·2,298,802명·153,156톤이 kal_monthly와 같음을 확인 — 143 같은 요청으로 재확인)
   · (158, 대한항공 023 요청) kal_traffic_group.csv — 같은 기준으로 국적사 6곳(KAL·AAR·JJA·JNA·ABL·ASV) × 전체/국제선
       형식: 월,구분(전체/국제),코드,공급(석),운항(편),여객(명),화물(톤),받은날. 2024-01~2026-11은 대한항공 채팅이 넣음(있는 줄은 안 고침).
       요청은 airline_gubun 'korean'(국적사 전체 한 번에) × di_gubun 'total'·'I' = 달마다 2건 — 응답 airline_name 「대한항공(KAL)」의 괄호 코드로 고름.
       kal_traffic_auto.csv의 KAL·AAR도 이 「전체」 응답에서 씀(158: 2024-01·2025-06·2026-11 36칸, auto 68줄이 개별 조회 값과 같음 확인)
       → 호출 수는 전과 같음(월 건수 1 + 달마다 2).
   · 새 달이 올라왔는지 하루 1번 「월 건수」 한 번만 묻고(호출 1건), 있으면 그 달 2건 → 두 파일 + DM(KAL·AAR만, 전과 같음).
     파일이 없으면 2024-01부터 한 번에 채움(달마다 2건, 1초 간격, DM은 마지막 달만).

공통: 바뀐 게 있을 때만 ~/sf-private 커밋·push (export_kal_summary.py 방식). 상태 ~/sf_live/.kal_monthly_state.json

사용법 (레포 루트에서, . ~/.env_secrets 먼저)
  python3 scripts/kal_monthly.py --fsc --dry        # 계산·DM 글을 화면에만
  python3 scripts/kal_monthly.py --traffic --probe  # 포털에 최근 달 1건 물어서 화면에만
  python3 scripts/kal_monthly.py --traffic --dry    # 받을 달 계산까지 하고 파일·push·DM 안 함
  python3 scripts/kal_monthly.py --fsc --force      # 이번 달 이미 보냈어도 DM 다시(시험용)
"""
import os as _os_pg, sys as _sys_pg
_sys_pg.path.insert(0, _os_pg.path.dirname(_os_pg.path.abspath(__file__)))
from priv_git import pull_rebase   # (160) FETCH_HEAD 겹침 방지
import os, sys, csv, io, json, time, argparse, subprocess, html
import urllib.request
from datetime import date, datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
PRIV = os.path.expanduser(os.environ.get('SF_PRIV', '~/sf-private'))
KAL_DIR = 'data/kal'
SUMMARY = f'{KAL_DIR}/kal_market_summary.csv'
TABLE = f'{KAL_DIR}/kal_cargo_fsc_table.csv'
FSC_OUT = f'{KAL_DIR}/kal_cargo_fsc_auto.csv'
TRAFFIC_OUT = f'{KAL_DIR}/kal_traffic_auto.csv'
GROUP_OUT = f'{KAL_DIR}/kal_traffic_group.csv'      # 158 대한항공 023
GROUP_CODES = ['KAL', 'AAR', 'JJA', 'JNA', 'ABL', 'ASV']
GROUP_DI = [('total', '전체'), ('I', '국제')]
STATE = os.path.join(os.path.expanduser(os.environ.get('SF_LIVE_DIR', '~/sf_live')), '.kal_monthly_state.json')
FSC_FROM = '2026-10'          # 이 기준월부터 계산 (구간표 = 2026.11 공지)
TRAFFIC_FROM = '2024-01'      # 처음 채울 때 시작 달
AIRLINES = [('KAL', '대한항공'), ('AAR', '아시아나')]
PORTAL = 'https://www.airportal.go.kr'
WD = '월화수목금토일'
BBL_GAL = 42.0
BOM = '﻿'

# 싱가포르 휴장일 — fetch_opinet_oil.py와 같은 목록을 씀(못 읽으면 빈 목록)
try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import re as _re
    _src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fetch_opinet_oil.py'), encoding='utf-8').read()
    _m = _re.search(r'SG_HOLIDAYS\s*=\s*\{(.*?)\}', _src, _re.S)
    SG_HOLIDAYS = set(_re.findall(r"'(\d{4}-\d{2}-\d{2})'", _m.group(1))) if _m else set()
except Exception:
    SG_HOLIDAYS = set()


# ── 공통 ──────────────────────────────────────────────
def now_kst():
    if os.environ.get('SF_TODAY'):                     # 시험용: 날짜 바꿔 돌리기
        return datetime.fromisoformat(os.environ['SF_TODAY']).replace(tzinfo=KST)
    return datetime.now(KST)


def read_csv(rel):
    p = os.path.join(PRIV, rel)
    if not os.path.exists(p):
        return None
    with open(p, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def to_csv(head, rows):
    b = io.StringIO()
    w = csv.writer(b, lineterminator='\n')
    w.writerow(head); w.writerows(rows)
    return BOM + b.getvalue()


def git(*a):
    return subprocess.run(['git', '-C', PRIV] + list(a), capture_output=True, text=True)


def save_push(rel, text, msg, dry):
    """바뀐 게 있을 때만 파일 쓰고 sf-private push. 바뀌었으면 True."""
    path = os.path.join(PRIV, rel)
    old = open(path, encoding='utf-8').read() if os.path.exists(path) else None
    if old == text:
        print(f'  {rel}: 바뀐 것 없음')
        return False
    if dry:
        print(f'  {rel}: 바뀜 (dry — 안 씀)')
        return True
    r = pull_rebase(git)
    if r.returncode: print('  ⚠ pull 실패:', r.stderr.strip()[-300:])
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as fp: fp.write(text)
    git('add', rel)
    r = git('-c', 'user.name=swingfarmer-vm', '-c', 'user.email=vm@swingfarmer.local', 'commit', '-q', '-m', msg)
    if r.returncode: print('  ❌ commit 실패:', (r.stderr or r.stdout).strip()[-300:]); return True
    r = git('push', '-q', 'origin', 'HEAD:main')
    if r.returncode:                                   # 거부되면 한 번 더 받고 다시
        pull_rebase(git)
        r = git('push', '-q', 'origin', 'HEAD:main')
    print('  ✅ sf-private push:' if r.returncode == 0 else '  ❌ push 실패:',
          git('log', '--oneline', '-1').stdout.strip() if r.returncode == 0 else r.stderr.strip()[-300:])
    return True


def load_state():
    try:
        return json.load(open(STATE, encoding='utf-8'))
    except Exception:
        return {}


def save_state(s):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    tmp = STATE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f: json.dump(s, f, ensure_ascii=False)
    os.replace(tmp, STATE)


def send(msg, dry):
    print('── DM ──\n' + msg)
    if dry:
        print('(dry — 안 보냄)'); return True
    from telegram_helper import send_dm
    ok = send_dm(msg)
    print('  봇1 DM:', '성공' if ok else '실패')
    return ok


def ym_add(ym, k):
    y, m = int(ym[:4]), int(ym[5:7]) + k
    while m > 12: y, m = y + 1, m - 12
    while m < 1: y, m = y - 1, m + 12
    return f'{y}-{m:02d}'


def fnum(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def mark(a, b):
    if a is None or b is None: return '·'
    return '🔺' if a > b else ('🔽' if a < b else '·')


def pct(a, b):
    return f'{(a / b - 1) * 100:+.1f}%' if a is not None and b else '-'


def mdw(d):
    return f'{d.month}/{d.day}({WD[d.weekday()]})'


def last_sg_business_day(ym):
    """그 달 마지막 싱가포르 영업일(월~금, SG_HOLIDAYS 제외)."""
    d = date(int(ym[:4]), int(ym[5:7]), 1)
    d = (date(d.year + (d.month == 12), d.month % 12 + 1, 1)) - timedelta(days=1)
    while d.weekday() >= 5 or d.isoformat() in SG_HOLIDAYS:
        d -= timedelta(days=1)
    return d


# ── 1) 화물 할증료 + 월간 DM ───────────────────────────
FSC_HEAD = ['적용월', '적용시작', '적용끝', '기준월', '기준월_끝일', '기준월평균($/bbl)', '기준월평균($/gal)',
            '장거리(원/kg)', '중거리(원/kg)', '단거리(원/kg)', '비고']


def fsc_lookup(table, gal):
    for t in table:
        lo, hi = fnum(t['유가하한($/gal)']), fnum(t['유가상한($/gal)'])
        if lo is not None and hi is not None and lo <= gal <= hi + 1e-9:
            return t
    return None


def build_fsc(summary, table):
    months = {r['기간']: r for r in summary if r['구분'] == '월평균'}
    top = max(fnum(t['유가상한($/gal)']) or 0 for t in table)
    rows, calc = [], {}
    for ym in sorted(months):
        if ym < FSC_FROM: continue
        r = months[ym]
        bbl = fnum(r['항공유($/bbl)'])
        if bbl is None: continue
        gal = round(bbl / BBL_GAL, 4)
        t = fsc_lookup(table, gal)
        apply_ym = ym_add(ym, 1)
        s = date(int(apply_ym[:4]), int(apply_ym[5:7]), 16)
        e_ym = ym_add(apply_ym, 1)
        e = date(int(e_ym[:4]), int(e_ym[5:7]), 15)
        note = '진행중(기준월 덜 끝남)' if '진행중' in (r.get('비고') or '') else ''
        if t is None:
            note = (note + ' ' if note else '') + f'표 밖(${gal:.4f}/gal — 표 상한 {top})'
        val = [t['장거리(원/kg)'], t['중거리(원/kg)'], t['단거리(원/kg)']] if t else ['', '', '']
        rows.append([apply_ym, s.isoformat(), e.isoformat(), ym, r['끝일'], f'{bbl:.2f}', f'{gal:.4f}'] + val + [note])
        calc[ym] = {'apply': apply_ym, 's': s, 'e': e, 'gal': gal, 'v': [fnum(x) for x in val], 'note': note}
    return rows, calc


def build_monthly_msg(summary, calc, base, t):
    M = {r['기간']: r for r in summary if r['구분'] == '월평균'}
    F = {r['기간']: r for r in summary if r['구분'] == '할증료구간'}
    cur, prev = M.get(base), M.get(ym_add(base, -1))
    if not cur: return None
    bm = int(base[5:7]); pm = int(ym_add(base, -1)[5:7])
    sd, ed = date.fromisoformat(cur['시작일']), date.fromisoformat(cur['끝일'])
    L = [f'✈️ <b>대한항공 월간</b> ({t.month}/{t.day} {WD[t.weekday()]})', '',
         f'<b>{bm}월 평균</b> ({sd.month}/{sd.day}~{ed.month}/{ed.day}, {cur["일수"]}일) · {pm}월 대비']
    for key, name, unit in [('항공유($/bbl)', '싱가포르 항공유', '$/bbl'), ('두바이($/bbl)', '두바이', '$/bbl'),
                            ('스프레드($/bbl)', '스프레드(항공유−두바이)', '$/bbl'), ('원달러(원)', '원달러', '원')]:
        a, b = fnum(cur.get(key)), fnum(prev.get(key)) if prev else None
        v = f'{a:,.1f}원' if unit == '원' else f'${a:,.2f}'
        L.append(f'{mark(a, b)} {name} {v} ({pct(a, b)})' if a is not None else f'· {name} -')
    # 여객 할증료: 이번 달 발권(확정) + 다음 달 발권(진행 중)
    this_ym, next_ym = ym_add(base, 1), ym_add(base, 2)
    L += ['', '<b>여객 유류할증료 계산 단계</b> (항공유 평균으로 계산 — 항공사 발표와 다를 수 있음)']
    for ym in (this_ym, next_ym):
        r = F.get(ym)
        if not r: continue
        st = fnum(r.get('여객할증료_계산단계'))
        p = F.get(ym_add(ym, -1)); pst = fnum(p.get('여객할증료_계산단계')) if p else None
        s, e = date.fromisoformat(r['시작일']), date.fromisoformat(r['끝일'])
        ing = '진행중' in (r.get('비고') or '')
        diff = '' if st is None or pst is None else (f' · 전달 {int(pst)}단계보다 {mark(st, pst)}{abs(int(st - pst))}' if st != pst else ' · 전달과 같음')
        L.append(f'· {int(ym[5:7])}월 발권 {"(진행 중) " if ing else ""}{int(st) if st is not None else "-"}단계'
                 f' — {s.month}/{s.day}~{e.month}/{e.day} 평균 {r["항공유(¢/gal)"]}¢/gal'
                 f'{" " + r["비고"].replace("진행중", "").strip("()") + "까지" if ing else ""}{diff}')
    # 화물 할증료
    c, pc = calc.get(base), calc.get(ym_add(base, -1))
    if c:
        L += ['', f'<b>화물 유류할증료</b> {c["s"].month}/{c["s"].day}~{c["e"].month}/{c["e"].day} 적용 '
                  f'({bm}월 평균 ${c["gal"]:.4f}/gal)']
        for i, nm in enumerate(['장거리', '중거리', '단거리']):
            a = c['v'][i]; b = pc['v'][i] if pc else None
            if a is None:
                L.append(f'· {nm} 계산 안 됨 ({c["note"]})'); continue
            L.append(f'{mark(a, b)} {nm} {a:,.0f}원/kg' + (f' (지금 {b:,.0f}원)' if b is not None else ''))
        L.append('계산값 — 대한항공 화물 공지(매월 1~6일)와 같은지는 대한항공 채팅에서 확인')
    if ed < last_sg_business_day(base):
        L += ['', f'⚠ {bm}월 마지막 영업일({mdw(last_sg_business_day(base))}) 값이 아직 없음 — {mdw(ed)}까지로 계산']
    return '\n'.join(L)


def run_fsc(a):
    t = now_kst().date()
    summary, table = read_csv(SUMMARY), read_csv(TABLE)
    if not summary or not table:
        print('❌ kal_market_summary.csv 또는 kal_cargo_fsc_table.csv 없음 — ~/sf-private 확인'); return 1
    rows, calc = build_fsc(summary, table)
    print(f'── 화물 할증료 계산 {t} : {len(rows)}개월')
    for r in rows[-3:]: print('  ' + ' | '.join(r))
    save_push(FSC_OUT, to_csv(FSC_HEAD, rows), f'auto: 대한항공 화물 할증료 계산 {t}', a.dry)
    # 월간 DM: 1~7일, 이번 달 아직 안 보냈을 때
    base = ym_add(t.strftime('%Y-%m'), -1)
    st = load_state()
    if st.get('monthly_sent') == t.strftime('%Y-%m') and not a.force:
        print(f'  월간 DM: 이번 달 보냄({st.get("monthly_at", "")})'); return 0
    if t.day > 7 and not a.force:
        print('  월간 DM: 1~7일이 아님'); return 0
    M = {r['기간']: r for r in summary if r['구분'] == '월평균'}
    cur = M.get(base)
    if not cur:
        print(f'  월간 DM: {base} 월평균 없음'); return 0
    complete = date.fromisoformat(cur['끝일']) >= last_sg_business_day(base)
    if not complete and t.day < 7 and not a.force:
        print(f'  월간 DM: {base} 마지막 영업일 값 기다림(지금 끝일 {cur["끝일"]})'); return 0
    msg = build_monthly_msg(summary, calc, base, t)
    if msg and send(msg, a.dry) and not a.dry:
        st['monthly_sent'] = t.strftime('%Y-%m'); st['monthly_at'] = now_kst().isoformat(timespec='minutes')
        save_state(st)
    return 0


# ── 2) 운송량 ──────────────────────────────────────────
TR_HEAD = ['월', '항공사', '코드', '공급(석)', '운항(편)', '여객(명)', '화물(톤)', '받은날']
GR_HEAD = ['월', '구분', '코드', '공급(석)', '운항(편)', '여객(명)', '화물(톤)', '받은날']


def portal(path, body):
    req = urllib.request.Request(PORTAL + path, data=json.dumps(body).encode('utf-8'), method='POST', headers={
        'Content-Type': 'application/json;charset=UTF-8', 'request-call': 'web-rest',
        'User-Agent': 'Mozilla/5.0 (swingfarmer personal stats)', 'Referer': PORTAL + '/stats/transport/chartDetail.do'})
    with urllib.request.urlopen(req, timeout=30) as r:
        d = json.loads(r.read().decode('utf-8'))
    if str(d.get('resultCode')) != '200':
        raise RuntimeError(f'포털 응답 코드 {d.get("resultCode")} {d.get("resutType")}')
    return d.get('content')


def month_count(ym):
    return int(portal('/stats/transport/getAirTransportStatsYearMonthCount.do', {'yearmonth': ym.replace('-', '')}) or 0)


def group_month(ym):
    """국적사 전체 한 번에 × 전체/국제 = 2건. {(구분, 코드): [공급석, 운항, 여객, 화물]}. KAL 전체가 비면 None."""
    y = ym.replace('-', '')
    out = {}
    for di, lab in GROUP_DI:
        c = portal('/stats/transport/getDetailedAirTransportStats1.do', {
            'last_yearmonth': y, 'this_yearmonth': y, 'pass_gubun': '4', 'carge_gubun': 'total', 'sn_gubun': 'total',
            'airline_gubun': 'korean', 'di_gubun': di, 'pyn_gubun': 'total', 'arvl_type': 'IA_D'}) or []
        for x in c:
            nm = x.get('airline_name') or ''
            code = nm[nm.rfind('(') + 1:nm.rfind(')')] if nm.endswith(')') else ''
            if code in GROUP_CODES:
                vals = [int(float(x.get(k) or 0)) for k in ('flight_seat', 'flight_cnt', 'pass', 'cargo')]
                if any(vals): out[(lab, code)] = vals          # 전부 0이면 결측
        time.sleep(1)
    return out if out.get(('전체', 'KAL')) else None


def build_traffic_msg(rows, ym, t):
    by = {(r[0], r[2]): r for r in rows}
    L = [f'✈️ <b>대한항공 운송량</b> {int(ym[5:7])}월 ({t.month}/{t.day} 올라옴)',
         '항공정보포털 · 국내선 출발+국제선 출도착 · 유임+환승 · 정기+부정기', '']
    for code, nm in AIRLINES:
        r = by.get((ym, code))
        if not r: continue
        p, yy = by.get((ym_add(ym, -1), code)), by.get((ym_add(ym, -12), code))
        L.append(f'<b>{nm}</b>')
        for i, (k, unit) in enumerate([('여객', '명'), ('화물', '톤'), ('공급석', '석'), ('운항', '편')]):
            col = [5, 6, 3, 4][i]
            a = int(r[col]); b = int(p[col]) if p else None; c = int(yy[col]) if yy else None
            L.append(f'{mark(a, c)} {k} {a:,}{unit} (전년 {pct(a, c)} · 전달 {pct(a, b)})')
        if code == 'KAL':
            seat, pax = int(r[3]), int(r[5])
            if seat: L.append(f'  탑승률(여객÷공급석) {pax / seat * 100:.1f}%')
    L.append('🔺/🔽 = 전년 같은 달 대비')
    return '\n'.join(L)


def run_traffic(a):
    t = now_kst().date()
    names = dict(AIRLINES)
    rows = [[r[h] for h in TR_HEAD] for r in (read_csv(TRAFFIC_OUT) or [])]
    grows = [[r[h] for h in GR_HEAD] for r in (read_csv(GROUP_OUT) or [])]
    have = sorted({r[0] for r in rows})
    ghave = sorted({r[0] for r in grows})
    last_needed = ym_add(t.strftime('%Y-%m'), -1)
    nxt = ym_add(have[-1], 1) if have else TRAFFIC_FROM
    gnxt = ym_add(ghave[-1], 1) if ghave else TRAFFIC_FROM
    if a.probe:
        ym = have[-1] if have else ym_add(last_needed, -1)
        print(f'── 포털 시험: {ym} 월 건수', month_count(ym))
        g = group_month(ym) or {}
        for lab in ('전체', '국제'):
            for code in GROUP_CODES:
                print(f'  {lab} {code} {ym}: 공급석·운항·여객·화물 =', g.get((lab, code)))
        print(f'  {nxt} 월 건수(0이면 아직 안 올라옴):', month_count(nxt))
        return 0
    added, gadded = [], []
    ym = min(nxt, gnxt)
    while ym <= last_needed:
        if month_count(ym) <= 0:
            print(f'  {ym}: 아직 안 올라옴'); break
        g = group_month(ym)
        if not g:
            print(f'  {ym}: 월 건수는 있는데 대한항공 값이 비어 있음 — 다음에 다시'); break
        if ym >= nxt:
            for code, nm in AIRLINES:
                if g.get(('전체', code)):
                    rows.append([ym, nm, code] + [str(v) for v in g[('전체', code)]] + [t.isoformat()])
            added.append(ym)
        if ym >= gnxt:
            for _, lab in GROUP_DI:
                for code in GROUP_CODES:
                    if g.get((lab, code)):
                        grows.append([ym, lab, code] + [str(v) for v in g[(lab, code)]] + [t.isoformat()])
            gadded.append(ym)
        miss = [f'{l} {c}' for _, l in GROUP_DI for c in GROUP_CODES if (l, c) not in g]
        print(f'  ✅ {ym}: KAL {g.get(("전체", "KAL"))} · 6개사×2 중 {12 - len(miss)}칸' + (f' (빈 칸: {", ".join(miss)})' if miss else ''))
        ym = ym_add(ym, 1)
        time.sleep(1)
    if not added and not gadded:
        print(f'── 운송량 {t}: 새 달 없음 (auto 마지막 {have[-1] if have else "없음"} · group 마지막 {ghave[-1] if ghave else "없음"})')
        return 0
    if gadded:
        order = {(l, c): i for i, (l, c) in enumerate((l, c) for _, l in GROUP_DI for c in GROUP_CODES)}
        grows.sort(key=lambda r: (r[0], order.get((r[1], r[2]), 99)))
        save_push(GROUP_OUT, to_csv(GR_HEAD, grows), f'auto: 국적사 6곳 운송량 {gadded[-1]}', a.dry)
    if not added:
        return 0
    rows.sort(key=lambda r: (r[0], [c for c, _ in AIRLINES].index(r[2]) if r[2] in names else 9))
    save_push(TRAFFIC_OUT, to_csv(TR_HEAD, rows), f'auto: 대한항공 운송량 {added[-1]}', a.dry)
    msg = build_traffic_msg(rows, added[-1], t)
    if len(added) > 1:
        msg += f'\n(처음 채움: {added[0]}~{added[-1]} {len(added)}개월)'
    send(msg, a.dry)
    return 0


def main():
    ap = argparse.ArgumentParser(description='대한항공 월간 자동 (화물 할증료·월간 DM·운송량)')
    ap.add_argument('--fsc', action='store_true', help='화물 할증료 계산 + 월초 월간 DM')
    ap.add_argument('--traffic', action='store_true', help='항공정보포털 운송량')
    ap.add_argument('--dry', action='store_true', help='화면에만 (파일·push·DM 안 함)')
    ap.add_argument('--probe', action='store_true', help='(--traffic) 포털에 최근 달만 물어 화면에')
    ap.add_argument('--force', action='store_true', help='(--fsc) 날짜·보낸 기록 무시하고 DM')
    a = ap.parse_args()
    if not (a.fsc or a.traffic):
        ap.print_help(); return 1
    rc = 0
    if a.fsc: rc |= run_fsc(a)
    if a.traffic:
        try:
            rc |= run_traffic(a)
        except Exception as e:
            print(f'❌ 운송량 실패: {type(e).__name__}: {str(e)[:200]}'); rc |= 1
    return rc


if __name__ == '__main__':
    sys.exit(main())
