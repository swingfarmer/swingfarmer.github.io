#!/usr/bin/env python3
"""
fetch_flow_est.py — (187) [봇1] 관심 종목 장중 외국인·기관 수급 「추정」 → DM, 저녁에 확정치와 비교
================================================================================================
소스: KIS 「종목별 외인기관 추정가집계」 [국내주식-046] HHPTJ04160200 (investor-trend-estimate)
      증권사 직원이 장중에 집계·입력한 추정치의 누계. 입력 시각(공식 안내, 사정에 따라 바뀜):
      1 = 09:30 외국인만 / 2 = 10:00 기관 / 3 = 11:20 / 4 = 13:20 / 5 = 14:30  (칸 bsop_hour_gb)
      수량은 1,000주 단위(187 원문 확인).
      ※ 응답에 날짜가 없음 → 그날 첫 입력 전에 부르면 어제 값일 수 있음. 아래 stale()로 거름.
겹침: 시장 전체 투자자·순매수 상위(장중)는 fetch_live_prices.py, 종목별 확정치는 fetch_flow_history.py(19:40, data/flow)가 이미 함
      → 여기선 종목별 장중 추정만 받고, 확정치는 data/flow/<코드>.csv를 읽기만 함(KRX·NXT·통합 기준별 값은 저녁 로그에만 찍음).
대상: sf-private data/live/watch.json 의 codes

쓰는 법(VM):
  python3 scripts/fetch_flow_est.py             # 장중: 받아서 DM. 그 시각 집계가 아직이면 최대 12분 기다림
  python3 scripts/fetch_flow_est.py --confirm   # 저녁(20:12): 마지막 추정 vs 확정 → DM + sf-private data/flow_est/ 저장·push
  python3 scripts/fetch_flow_est.py --probe     # 원문 + 글 모양을 화면에만(저장·DM 없음). --dm을 붙이면 견본을 봇1로 한 번 보냄
상태: ~/sf_state/flow_est.json {"date","rows":{코드:{회차:[외국인,기관]}},"at","prev":{…직전 거래일 rows}}
시험용: SF_NOW="2026-12-28 11:35" SF_PRIV_DIR SF_STATE_DIR
"""
import os, sys, csv, html, json, time, argparse, subprocess
from datetime import datetime, timedelta, timezone

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)
import fetch_live_prices as F
import krx_day
from priv_git import pull_rebase
from telegram_helper import send_dm

KST = timezone(timedelta(hours=9))
PRIV = os.path.expanduser(os.environ.get('SF_PRIV_DIR', '~/sf-private'))
STATE = os.path.join(os.path.expanduser(os.environ.get('SF_STATE_DIR', '~/sf_state')), 'flow_est.json')
REL_DIR = 'data/flow_est'
PATH = '/uapi/domestic-stock/v1/quotations/investor-trend-estimate'
TR = 'HHPTJ04160200'
SLOT_TIME = {1: '09:30', 2: '10:00', 3: '11:20', 4: '13:20', 5: '14:30'}
WAIT, TRIES = 180, 5            # 집계가 늦으면 3분마다, 모두 5번(12분)
EST_HEAD = ['일자', '코드', '종목명', '집계시각', '외국인추정', '기관추정']
CMP_HEAD = ['일자', '코드', '종목명', '추정집계시각', '외국인추정', '외국인확정', '기관추정', '기관확정', '거래량']


def now():
    s = os.environ.get('SF_NOW')
    return datetime.strptime(s, '%Y-%m-%d %H:%M').replace(tzinfo=KST) if s else datetime.now(KST)


def log(m):
    print(f'[{now():%H:%M:%S}] {m}', flush=True)


def num(v):
    try:
        return int(float(str(v).replace(',', '').strip()))
    except ValueError:
        return None


def read_json(p, default):
    try:
        with open(p, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return default


def write_text(p, t):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + '.tmp', 'w', encoding='utf-8') as f:
        f.write(t)
    os.replace(p + '.tmp', p)


def watch():
    with open(os.path.join(PRIV, 'data', 'live', 'watch.json'), encoding='utf-8') as f:
        w = json.load(f)
    return w['codes'], w.get('names', {})


# ───────── 받기 ─────────
class Kis:
    def __init__(self):
        self.tok = None

    def token(self, force=False):
        for _ in range(3):
            self.tok = F.get_token(force_new=force)
            if self.tok:
                return
            time.sleep(75)
        log('❌ 토큰 못 받음'); sys.exit(1)

    def raw(self, code):
        """원문 output2(없으면 output). 실패면 None."""
        if not self.tok:
            self.token()
        msg = ''
        for k in range(4):
            try:
                d = F.kis_get(PATH, TR, {'MKSC_SHRN_ISCD': code}, self.tok)
            except F.TokenExpired:
                self.token(force=True); continue
            time.sleep(0.12)
            if str(d.get('rt_cd')) == '0':
                out = d.get('output2') or d.get('output') or []
                return [out] if isinstance(out, dict) else out
            msg = f"{d.get('msg_cd')} {d.get('msg1')}"
            if 'EGW00201' in msg or 'NET' in msg:       # 초당 호출 초과·네트워크
                time.sleep(1.5 * (k + 1)); continue
            break
        log(f'  ⚠ {code}: {msg}')
        return None


def parse(raw):
    """원문 → {회차: [외국인, 기관]}. 입력된 회차만 줄로 옴(187 원문 확인: 12:48에 3·2·1만) → 0주도 실제 값(1,000주 단위 반올림)."""
    out = {}
    for r in raw or []:
        s, f, o = num(r.get('bsop_hour_gb')), num(r.get('frgn_fake_ntby_qty')), num(r.get('orgn_fake_ntby_qty'))
        if s in SLOT_TIME and f is not None:
            out[s] = [f, o or 0]
    return out


def expected(t):
    """이 시각이면 나와 있어야 할 회차"""
    hm = t.strftime('%H:%M')
    return max([s for s, x in SLOT_TIME.items() if x <= hm], default=0)


def top_slot(rows):
    """종목 절반 이상이 닿은 가장 늦은 회차"""
    n = len(rows)
    return max([s for s in SLOT_TIME if n and sum(1 for r in rows.values() if r and max(r) >= s) * 2 >= n], default=0)


def stale(rows, exp, prev):
    """어제 값인가: 아직 올 수 없는 회차가 있거나, 직전 거래일에 마지막으로 본 값과 전 종목이 같음"""
    if top_slot(rows) > exp:
        return True
    same = [c for c in rows if rows[c] and prev.get(c) and rows[c] == prev[c]]
    have = [c for c in rows if rows[c]]
    return bool(have) and len(same) == len(have)


def collect(api, codes):
    rows, fail = {}, []
    for c in codes:
        r = api.raw(c)
        if r is None:
            fail.append(c)
        else:
            rows[c] = parse(r)
    return rows, fail


# ───────── 글 ─────────
def qty(v):
    a = abs(v)
    s = f'{a / 10000:,.1f}만' if a >= 10000 else f'{a:,}'
    return ('+' if v > 0 else '−' if v < 0 else '') + s + '주'


def dot(v):
    return '🔴' if v > 0 else '🔵' if v < 0 else '⚪'


def won(v, price):
    if not price or not v:
        return ''
    e = v * price / 1e8
    return f"({'+' if e > 0 else '−' if e < 0 else ''}{abs(e):,.0f}억)" if abs(e) >= 1 else '(1억 미만)'


def live_prices(day):
    d = read_json(os.path.join(F.LIVE_DIR, 'prices_live.json'), {})
    return (d.get('stocks') or {}) if d.get('date') == day else {}


def message(rows, names, px, t, slot, exp):
    L = [f'<b>👥 장중 수급 추정 {t:%H:%M}</b> · {SLOT_TIME[slot]} 집계']
    if slot < exp:
        L.append(f'※ {SLOT_TIME[exp]} 집계가 아직 안 들어옴')
    for c, r in rows.items():
        nm = html.escape(names.get(c, c), quote=False)
        s = px.get(c) or {}
        p, pct = s.get('p'), s.get('r')
        head = f'\n<b>{nm}</b>'
        if p:
            head += f' {p:,}원'
            if pct is not None:
                head += f" {'🔺' if pct > 0 else '🔽' if pct < 0 else ''}{abs(pct):.1f}%"
        if not r:
            L += [head, '추정치 없음']; continue
        k = max(r)
        f, o = r[k]
        L.append(head + (f' · {SLOT_TIME[k]} 값' if k != slot else ''))
        L.append(f'외국인 {dot(f)} {qty(f)}{won(f, p)}' if k == 1 else
                 f'외국인 {dot(f)} {qty(f)}{won(f, p)} · 기관 {dot(o)} {qty(o)}{won(o, p)}')
    L.append('\n증권사 추정 누계(확정 아님, 1,000주 단위), 금액은 지금 주가로 어림' + (' · 기관은 10시 집계부터' if slot == 1 else ''))
    return '\n'.join(L)


# ───────── 장중 ─────────
def intraday():
    krx_day.stop_if_closed('장중 수급 추정')
    t = now()
    day = t.date().isoformat()
    codes, names = watch()
    st = read_json(STATE, {})
    prev = st.get('rows', {}) if st.get('date') != day else st.get('prev', {})
    prev = {c: {int(k): v for k, v in r.items()} for c, r in prev.items()}
    exp = expected(t)
    if not exp:
        log('첫 집계(09:30) 전 — 끝'); return
    time.sleep(0 if os.environ.get('SF_NOW') else 20)          # 매분 0초 시세·30초 ETF 수집 사이에
    api, rows, slot, old = Kis(), {}, 0, True
    for k in range(TRIES):
        rows, fail = collect(api, codes)
        slot, old = top_slot(rows), stale(rows, exp, prev)
        log(f'{k + 1}번째 — {len(rows)}종목 · 실패 {len(fail)} · 집계 {SLOT_TIME.get(slot, "없음")} (기다리는 것 {SLOT_TIME[exp]}){" · 어제 값" if old else ""}')
        if slot == exp and not old:
            break
        if k < TRIES - 1:
            time.sleep(WAIT)
    if old or not slot:
        log('⚠ 오늘 집계가 아직 없음 — DM 안 보냄'); return
    ok = send_dm(message(rows, names, live_prices(day), now(), slot, exp))
    keep = st.get('rows', {}) if st.get('date') == day else {}
    keep.update({c: r for c, r in rows.items() if r})          # 이번에 실패한 종목은 앞 회차 값을 남김
    write_text(STATE, json.dumps({'date': day, 'at': f'{now():%H:%M}', 'rows': keep, 'prev': prev}, ensure_ascii=False))
    log('봇1 DM: ' + ('성공' if ok else '실패'))
    if not ok or fail:
        sys.exit(1)


# ───────── 저녁: 확정치와 비교 ─────────
def load_csv(p):
    if not os.path.exists(p):
        return []
    with open(p, encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def save_csv(p, head, rows):
    rows.sort(key=lambda r: (r['일자'], r['코드'], r.get('집계시각', '')))
    T = [','.join(head)] + [','.join(str(r.get(h, '')).replace(',', ' ') for h in head) for r in rows]
    write_text(p, '\ufeff' + '\n'.join(T) + '\n')


def same_dir(a, b):
    """추정이 0주(1,000주 단위라 방향을 모름)면 None — 맞고 틀림을 안 셈"""
    return None if not a else (a > 0) == (b > 0) and (a < 0) == (b < 0)


def score(cmp_rows, who):
    """who = 외국인·기관 → (방향 맞은 수, 센 수)"""
    v = [same_dir(int(r[who + '추정']), int(r[who + '확정'])) for r in cmp_rows]
    v = [x for x in v if x is not None]
    return sum(v), len(v)


def git(*a):
    return subprocess.run(['git', '-C', PRIV] + list(a), capture_output=True, text=True)


def push(day):
    git('add', REL_DIR)
    r = git('-c', 'user.name=swingfarmer-vm', '-c', 'user.email=vm@swingfarmer.local',
            'commit', '-q', '-m', f'auto: 장중 수급 추정과 확정 비교 {day}', '--', REL_DIR)
    if r.returncode:
        log('push 안 함: ' + (r.stderr or r.stdout).strip()[-200:]); return
    for _ in range(2):
        pull_rebase(git)
        r = git('push', '-q', 'origin', 'HEAD:main')
        if not r.returncode:
            log('✅ sf-private push'); return
    log('❌ push 실패: ' + r.stderr.strip()[-300:])


def confirm(no_push=False):
    krx_day.stop_if_closed('수급 추정 비교')
    day = now().date().isoformat()
    st = read_json(STATE, {})
    if st.get('date') != day:
        log(f'오늘 추정치 없음(상태 {st.get("date")}) — 비교 안 함'); return
    codes, names = watch()
    est, cmp_, L, miss = [], [], [], []
    for c, r in st['rows'].items():
        r = {int(k): v for k, v in r.items()}
        nm = names.get(c, c)
        for k in sorted(r):
            est.append(dict(zip(EST_HEAD, [day, c, nm, SLOT_TIME[k], r[k][0], '' if k == 1 else r[k][1]])))
        fin = next((x for x in reversed(load_csv(os.path.join(PRIV, 'data', 'flow', f'{c}.csv'))) if x['일자'] == day), None)
        k = max(r)
        if fin is None or k == 1:
            miss.append(nm); continue
        f, o, ff, oo = r[k][0], r[k][1], num(fin['외국인']), num(fin['기관계'])
        if ff is None or oo is None:
            miss.append(nm); continue
        cmp_.append(dict(zip(CMP_HEAD, [day, c, nm, SLOT_TIME[k], f, ff, o, oo, fin['거래량']])))
        L.append(f'\n<b>{html.escape(nm, quote=False)}</b>'
                 f'\n외국인 {qty(f)} → {dot(ff)} {qty(ff)}{" ❗방향 다름" if same_dir(f, ff) is False else ""}'
                 f'\n기관 {qty(o)} → {dot(oo)} {qty(oo)}{" ❗방향 다름" if same_dir(o, oo) is False else ""}')
    d = os.path.join(PRIV, REL_DIR)
    pe, pc = os.path.join(d, 'est.csv'), os.path.join(d, 'compare.csv')
    save_csv(pe, EST_HEAD, [x for x in load_csv(pe) if x['일자'] != day] + est)
    allc = [x for x in load_csv(pc) if x['일자'] != day] + cmp_
    save_csv(pc, CMP_HEAD, allc)
    if miss:
        log('⚠ 비교 못 함(확정치 없음): ' + ' '.join(miss))
    if not cmp_:
        log('❌ 확정치가 하나도 없음 — 19:40 수급 수집을 볼 것'); sys.exit(1)
    (f, fn), (o, on) = score(cmp_, '외국인'), score(cmp_, '기관')
    (f2, fn2), (o2, on2) = score(allc, '외국인'), score(allc, '기관')
    days = len({x['일자'] for x in allc})
    ok = send_dm(f'<b>👥 오늘 수급 — 장중 추정 → 확정(한국거래소만)</b>\n방향 맞음: 외국인 {f}/{fn} · 기관 {o}/{on}'
                 + (f'\n쌓인 {days}일: 외국인 {f2}/{fn2} · 기관 {o2}/{on2}' if days > 1 else '')
                 + '\n' + '\n'.join(L) + '\n\n추정은 14:30까지, 확정은 장 마감까지라 그 사이 거래만큼은 원래 다름'
                 + '\n확정은 한국거래소 거래만(넥스트레이드 빠짐) — 둘을 합친 토스 확정값과 다를 수 있음')
    log(f'비교 {len(cmp_)}종목 · 봇1 DM: ' + ('성공' if ok else '실패'))
    if not no_push:
        push(day)
    try:
        log_unified(list(st['rows']), names)
    except (Exception, SystemExit) as e:
        log(f'기준별 확정 못 받음: {e!r}')
    if not ok:
        sys.exit(1)


def log_unified(codes, names):
    """(187) KRX·NXT·통합 확정치를 로그에만 — 넥스트레이드까지 합친 확정값(토스 기준)을 한투가 주는지 보려고.
    (189) FHKST01010900은 12/28~30 사흘 모두 세 시장에 같은 값을 줘서 못 씀 → data/flow를 받는 FHPTJ04160001로 바꿔 봄.
    J=KRX · NX=NXT · UN=통합. 끝에 「기준별 판정」 한 줄. 실패해도 비교 DM·저장에는 영향 없음"""
    d8 = now().strftime('%Y%m%d')
    api = Kis(); api.token()
    diff = same = 0
    for c in codes:
        out, got = [], {}
        for div, nm in (('J', 'KRX'), ('NX', 'NXT'), ('UN', '통합')):
            d = F.kis_get('/uapi/domestic-stock/v1/quotations/investor-trade-by-stock-daily', 'FHPTJ04160001',
                          {'FID_COND_MRKT_DIV_CODE': div, 'FID_INPUT_ISCD': c, 'FID_INPUT_DATE_1': d8,
                           'FID_ORG_ADJ_PRC': '', 'FID_ETC_CLS_CODE': ''}, api.tok)
            time.sleep(0.12)
            x = next((x for x in d.get('output2') or [] if x.get('stck_bsop_date') == d8), None)
            if x:
                got[div] = (x.get('frgn_ntby_qty'), x.get('orgn_ntby_qty'))
            out.append(f"{nm} 외국인 {x.get('frgn_ntby_qty')} 기관 {x.get('orgn_ntby_qty')}" if x
                       else f"{nm} 없음({d.get('msg_cd')} {str(d.get('msg1')).strip()})")
        if 'J' in got and 'UN' in got:
            if got['J'] == got['UN']:
                same += 1
            else:
                diff += 1
        print(f'  기준별 확정 {names.get(c, c)}: ' + ' / '.join(out), flush=True)
    print(f'  기준별 판정: 통합이 KRX와 다른 종목 {diff} · 같은 종목 {same}', flush=True)


def probe(dm):
    t = now()
    codes, names = watch()
    api, rows = Kis(), {}
    for i, c in enumerate(codes):
        raw = api.raw(c)
        if i < 3:
            print(f'── 원문 {names.get(c, c)} {c}: {json.dumps(raw, ensure_ascii=False)[:1500]}')
        rows[c] = parse(raw)
        print(f'   {names.get(c, c)}: {rows[c]}')
    slot, exp = top_slot(rows), expected(t)
    print(f'── {t:%Y-%m-%d %H:%M} · 가장 늦은 집계 {slot} · 나와 있어야 할 집계 {exp}')
    if slot:
        m = message(rows, names, live_prices(t.date().isoformat()), t, slot, exp)
        print(m)
        if dm:
            print('견본 DM:', '성공' if send_dm('(견본)\n' + m) else '실패')


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--probe', action='store_true')
    ap.add_argument('--dm', action='store_true')
    ap.add_argument('--confirm', action='store_true')
    ap.add_argument('--no-push', action='store_true')
    a = ap.parse_args()
    if a.probe:
        probe(a.dm)
    else:
        print(f'── {now():%Y-%m-%d %H:%M} 수급 {"확정 비교" if a.confirm else "장중 추정"}', flush=True)
        confirm(a.no_push) if a.confirm else intraday()
