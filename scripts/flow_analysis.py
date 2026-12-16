#!/usr/bin/env python3
"""
flow_analysis.py — (162) 종목별 투자자 일별(sf-private data/flow/<코드>.csv)로 「개인 수급 유형」 계산 → 🔒 /stock-tools/flow/

  python3 scripts/flow_analysis.py                 # ~/sf-private/data/flow 읽고 _analysis.json·_history.json 씀 (push는 안 함)
  python3 scripts/flow_analysis.py --priv ../sf-private --prices data/kr/prices   # 작업 공간
  fetch_flow_history.py가 받은 뒤 이걸 불러서 같이 push함.

기준 (사용자 162):
  - 기간: 1개월(20거래일)·3개월(60)·6개월(120)·12개월(240) + 보기용 18개월(360)·24개월(480, 자료가 그만큼 있는 종목만 — full 칸)
  - 강도 = 그 기간 개인 순매수(주) ÷ 그 기간 하루 평균 거래량 = 「거래량 며칠치」(− 매도 / + 매수).
    종목 크기·거래 활발함을 맞춘 값. 상장주식 대비 %도 같이 냄(지금 상장주식수 기준 — 증자·감자 있으면 옛 주는 어긋남).
  - 「강함」 문턱(162 전 종목 분포 하위·상위 약 15%): 1개월 1.5일 · 3개월 4일 · 6개월 7일 · 12개월 10일 · 18개월 12일 · 24개월 14일치
  - 꾸준함 = 그 기간 주(5거래일 묶음) 중 개인 순매도 주 비율
  - 쏠림 = 12개월 순매도 중 가장 많이 판 20거래일 묶음 몫 (몰아 팔기 vs 조금씩)
  - 유형(위에서부터 먼저 맞는 것 하나): 매도 전환 · 매도 가속 · 꾸준한 매도 · 몰아 팔고 멈춤 · 매수 전환(주의) · 꾸준한 매수 · 뚜렷하지 않음
  - 매주 마지막 거래일마다 같은 계산(그날까지 자료만)을 _history.json에 → 유형이 언제 바뀌었는지. 한 주 = [12개월 유형, 3개월, 12개월, 18개월 기준 유형, 24개월 기준 유형]
리츠·우선주는 뺌(사용자 162: 투자 생각 없음).

(163) 업종·테마 묶음 — sf-private data/flow/_groups.csv(묶음,코드,종목명 / 한 종목이 여러 묶음에 들어감: 현대건설 = 건설 + 원전)
  - 묶음 강도 = 묶음 종목들 개인 순매수 금액 합 ÷ 묶음 하루 평균 거래대금(거래량×종가) 합 = 「거래대금 며칠치」.
    주식 수는 종목마다 값이 달라 그대로 못 더함. 금액이라 큰 종목 몫이 큼(삼성전자가 들어가면 거의 삼성전자).
  - 유형은 종목과 같은 규칙(classify), 문턱만 GSTRONG — 묶음은 종목끼리 사고팔기가 상쇄돼 값이 작아서
    163 전 묶음 × 전 주 분포에서 양 끝 약 15%로 따로 정함. 출력 끝에 지금 분포로 다시 잰 값을 찍음(재검토용).
  - 받아 간 쪽 = 외국인·기관 금액 합 ÷ 개인 순매도 금액.
(163) 본업 — 공개 data/kr/20YY-qN.json·20YY-annual.json(fetch_dart, 억원, 분기 = 3개월치, 4분기 = 연간 − 1~3분기)에서
  가장 최근 분기 L을 스스로 찾아 162 「본업 좋음」 기준으로 판정 → 새 분기 파일이 들어오면 다음 실행부터 자동으로 바뀜.
(163) 신용 — sf-private data/credit/<코드>.csv(fetch_credit_history, 2~3영업일 늦음)에서 마지막 날 융자잔고율·
  1·3개월(20·60거래일) 융자잔고 주수 변화 %. 「신용 늘어남」 = 3개월 +42%↑, 「줄어듦」 = −27%↓ (163 전 종목 × 5일마다,
  잔고율 0.2%↑만 모은 분포 양 끝 15%). 잔고율 0.2% 밑은 잔고가 작아 %가 크게 튀므로 늘어남·줄어듦을 안 붙임.
  기준: L 영업이익 흑자 · 직전 분기도 흑자 · L 영업이익 전년 같은 분기 +15%↑ · 직전 분기 전년비 0 이상(작년 적자면 통과)
        · 그해 누적 영업이익 전년 누적 +15%↑ · L 매출 전년비 +5%↑. 재무 파일은 코스피200 위주라 일부 종목만.
  (163 추가) 🟡 최근 회복 = ✅는 아니지만 L만 봐서 좋음: L 영업이익 흑자 · 전년 같은 분기 +15%↑ · 매출 +5%↑
        (직전 분기·누적은 안 봄 — 대한항공처럼 한 분기 꺾였다 돌아오는 종목. 사용자 163)
"""
import argparse, csv, glob, json, os, datetime

WIN = [('1M', 20), ('3M', 60), ('6M', 120), ('12M', 240), ('18M', 360), ('24M', 480)]   # 18·24개월은 보기용(유형 판단엔 안 씀, 162)
STRONG = {'1M': 1.5, '3M': 4.0, '6M': 7.0, '12M': 10.0, '18M': 12.0, '24M': 14.0}
CREDIT_UP, CREDIT_DOWN, CREDIT_FLOOR = 42, -27, 0.2   # (163) 신용 3개월 변화 문턱(%) · 잔고율 하한(%)
GSTRONG = {'1M': 1.0, '3M': 2.1, '6M': 3.4, '12M': 5.3, '18M': 6.5, '24M': 7.0}   # (163) 묶음 문턱 — 163 전 묶음×전 주 분포 양 끝 약 15%로 박음(None이면 그때그때 분포로). 재검토는 update_list flow-thresholds
TYPES = {  # 코드: (이름, 설명)
    'S_TURN': ('매도 전환', '앞 기간엔 개인이 사다가 최근 3개월 또는 6개월에 크게 팖'),
    'S_ACC': ('매도 가속', '12개월 내내 팔았고 최근 3개월은 그보다 빠르게 팖'),
    'S_STEADY': ('꾸준한 매도', '12개월 크게 팔았고, 주 단위로도 고르게 팖(한 달에 몰리지 않음)'),
    'S_BURST': ('몰아 팔고 멈춤', '12개월 크게 팔았지만 대부분 한 달에 몰렸고 최근 3개월은 잠잠'),
    'B_TURN': ('매수 전환(주의)', '앞 기간엔 개인이 팔다가 최근 3개월에 크게 삼 — 좋은 수급으로 착각하기 쉬움'),
    'B_STEADY': ('꾸준한 매수', '12개월 크게 샀음'),
    'NONE': ('뚜렷하지 않음', '위 어느 것도 아님'),
}


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def skip_name(n):
    return ('리츠' in n and not n.startswith('메리츠')) or n in ('맵스리얼티',) or n.endswith(('우', '우B', '우C')) or '(전환)' in n


def latest_shares(prices_dir):
    fs = sorted(glob.glob(os.path.join(prices_dir, '20*.json')))
    if not fs:
        return {}
    p = json.load(open(fs[-1], encoding='utf-8')).get('prices', {})
    return {c: v.get('shares') for c, v in p.items() if v.get('shares')}


def calc(rows, end, shares, ST=None):
    """rows: 전 기간 행 목록, end: 이 인덱스까지(포함)만 씀. 결과 dict 또는 None(자료 부족)."""
    if end + 1 < 60:
        return None
    ind = [num(r['개인']) for r in rows[:end + 1]]
    vol = [num(r['거래량']) for r in rows[:end + 1]]
    out = {'w': {}}
    for k, n in WIN:
        n2 = min(n, len(ind))
        s = sum(ind[-n2:]); av = sum(vol[-n2:]) / n2 if n2 else 0
        zero = sum(1 for v in vol[-n2:] if v <= 0) / n2 if n2 else 1
        if zero > 0.2:      # (162) 거래정지가 기간의 20% 넘음 → 평균 거래량이 작아 값이 튐(STX −54일치 등) → 안 셈
            av = 0
        wk = [sum(ind[-n2:][i:i + 5]) for i in range(0, n2, 5)]
        out['w'][k] = {
            'd': round(s / av, 2) if av else None,                    # 거래량 며칠치 (None = 거래정지가 길어 안 셈)
            'pct': round(s / shares * 100, 3) if shares else None,    # 상장주식 대비 %
            'sw': round(sum(1 for x in wk if x < 0) / len(wk), 2) if wk else 0,  # 순매도 주 비율
            'full': n2 == n,
        }
    w = out['w']
    c12 = classify(ind, vol, w, '12M', ST)
    out.update(pre3=c12['pre3'], pre6=c12['pre6'], conc=c12['conc'], type=c12['type'])
    # (162) 긴 기간으로 본 유형 — 같은 규칙에서 「12개월」 자리만 18·24개월로(1·3·6개월은 그대로). 그 기간 자료가 다 있을 때만
    out['views'] = {}
    for LK in ('18M', '24M'):
        if w[LK]['full'] and w[LK]['d'] is not None:
            out['views'][LK] = classify(ind, vol, w, LK, ST)
    return out


def classify(ind, vol, w, LK, ST=None):
    """유형 판단. LK = 긴 기간('12M' 기본, 18M·24M = 긴 기간으로 본 유형).
    앞 기간 = 최근 3개월(6개월)을 뺀 긴 기간 나머지, 쏠림·꾸준함·속도도 그 긴 기간 기준."""
    ST = ST or STRONG
    L = dict(WIN)[LK]; SL = ST[LK]
    def part(a, b):  # 끝에서 a~b 거래일 전 구간 — 거래량 며칠치
        seg_i = ind[-b:-a] if a else ind[-b:]
        seg_v = vol[-b:-a] if a else vol[-b:]
        if len(seg_i) < (b - a) * 0.8:
            return None
        av = sum(seg_v) / len(seg_v)
        return round(sum(seg_i) / av, 2) if av else 0
    r = {'pre3': part(60, L), 'pre6': part(120, L)}
    # 쏠림: 긴 기간 중 가장 많이 판 20거래일 묶음 ÷ 긴 기간 순매도
    seg = ind[-L:]
    sl = sum(seg)
    worst = min((sum(seg[i:i + 20]) for i in range(0, max(1, len(seg) - 19))), default=0)
    r['conc'] = round(worst / sl, 2) if (w[LK]['d'] or 0) <= -ST['12M'] / 5 and worst < 0 else None   # 별로 안 팔았으면 쏠림 안 셈(분모가 작아 튐)
    d1, d3, d6, dl = (w[k]['d'] for k in ('1M', '3M', '6M', LK))
    t = 'NONE'
    if None in (d1, d3, d6, dl):     # 거래정지 등으로 못 셈 → 유형 없음
        r['type'] = t
        return r
    pace3, pacel = d3 / 60, dl / L
    if (d3 <= -ST['3M'] and r['pre3'] is not None and r['pre3'] >= 0) or \
       (d6 <= -ST['6M'] and r['pre6'] is not None and r['pre6'] >= 0):
        t = 'S_TURN'
    elif dl <= -SL and d3 <= -ST['3M'] and pace3 < pacel * 1.5:
        t = 'S_ACC'
    elif dl <= -SL and d6 <= -ST['6M'] / 2 and d3 < 0 and w[LK]['sw'] >= 0.55 and (r['conc'] or 0) < 0.5:
        t = 'S_STEADY'
    elif dl <= -SL and (r['conc'] or 0) >= 0.5 and abs(d3) < ST['3M'] / 2:
        t = 'S_BURST'
    elif d3 >= ST['3M'] and r['pre3'] is not None and r['pre3'] <= 0:
        t = 'B_TURN'
    elif dl >= SL:
        t = 'B_STEADY'
    r['type'] = t
    return r


def peak(rows, end):
    """대한항공 방식: 2025-01-02부터 개인 누적 순매수 최고점 날 = 매도 시작일."""
    cum = 0; best = None; bi = None
    for i, r in enumerate(rows[:end + 1]):
        if r['일자'] < '2025-01-02':
            continue
        cum += num(r['개인'])
        if best is None or cum > best:
            best, bi = cum, i
    return bi


def taker(rows, a, b, total_ind):
    """a~b 구간 외국인·기관·연기금·기타법인 순매수를 개인 순매도 대비 %. 개인이 거래량 하루치도 안 팔았으면 None(분모가 작아 % 튐)."""
    seg = rows[a:b + 1]
    av = sum(num(x['거래량']) for x in seg) / len(seg) if seg else 0
    if total_ind >= 0 or not av or -total_ind < av:
        return None
    r = {}
    for k, col in (('frg', '외국인'), ('ins', '기관계'), ('pen', '연기금등'), ('etc', '기타법인')):
        r[k] = round(sum(num(x[col]) for x in rows[a:b + 1]) / -total_ind * 100)
    return r


def fund_screen(kr_dir):
    """(163) 본업 판정 — 가장 최근 분기 자동. 반환 (분기 이름 '3Q26', {코드: [✅ bool, L 영업이익, L 전년비, 누적 전년비, 매출 전년비, 🟡 bool]}).
    🟡는 ✅가 아닐 때만 참(둘이 겹치지 않음)."""
    Q = {}
    for f in glob.glob(os.path.join(kr_dir, '20??-*.json')):
        y, p = os.path.basename(f)[:-5].split('-', 1)
        if p not in ('q1', 'q2', 'q3', 'annual'):
            continue
        try:
            d = json.load(open(f, encoding='utf-8'))
        except Exception:
            continue
        Q[(int(y), p)] = {s['code']: s for s in (d.get('stocks') or d.get('data') or [])}
    def get(code, y, q, k):
        if q < 1:
            y, q = y - 1, q + 4
        if q <= 3:
            v = Q.get((y, 'q%d' % q), {}).get(code, {}).get(k)
            return v
        a = Q.get((y, 'annual'), {}).get(code, {}).get(k)
        parts = [get(code, y, i, k) for i in (1, 2, 3)]
        return None if a is None or None in parts else a - sum(parts)
    have = sorted([(y, int(p[1])) for y, p in Q if p != 'annual'] + [(y, 4) for y, p in Q if p == 'annual'])
    if not have:
        return None, {}
    y, q = have[-1]
    yoy = lambda a, b: (b / a - 1) * 100 if a is not None and b is not None and a > 0 else None
    out = {}
    codes = set(Q.get((y, 'annual' if q == 4 else 'q%d' % q), {}))
    for c in codes:
        oL, oP = get(c, y, q, 'op'), get(c, y, q - 1, 'op')
        oL1, oP1 = get(c, y - 1, q, 'op'), get(c, y - 1, q - 1, 'op')
        rL, rL1 = get(c, y, q, 'revenue'), get(c, y - 1, q, 'revenue')
        ytd = [get(c, y, i, 'op') for i in range(1, q + 1)]; ytd1 = [get(c, y - 1, i, 'op') for i in range(1, q + 1)]
        if None in (oL, oP, oL1, rL, rL1) or None in ytd or None in ytd1:
            continue
        o3, o2, oc, r3 = yoy(oL1, oL), yoy(oP1, oP), yoy(sum(ytd1), sum(ytd)), yoy(rL1, rL)
        ok = oL > 0 and oP > 0 and o3 is not None and o3 >= 15 and (o2 is None or o2 >= 0) and oc is not None and oc >= 15 and r3 is not None and r3 >= 5
        rd = lambda v: None if v is None else round(v)
        rec = (not ok) and oL > 0 and o3 is not None and o3 >= 15 and r3 is not None and r3 >= 5
        out[c] = [bool(ok), oL, rd(o3), rd(oc), rd(r3), bool(rec)]
    return '%dQ%02d' % (q, y % 100), out


def credit_of(priv, code):
    """(163) [마지막 매매일, 잔고율, 3개월 전 잔고율, 1개월 변화%, 3개월 변화%, 'UP'/'DOWN'/None]"""
    p = os.path.join(priv, 'data/credit', code + '.csv')
    if not os.path.exists(p):
        return None
    r = list(csv.DictReader(open(p, encoding='utf-8')))
    if len(r) < 2:
        return None
    sh = [num(x['융자잔고주']) for x in r]; rt = [num(x['융자잔고율']) for x in r]
    ch = lambda n: round((sh[-1] / sh[-1 - n] - 1) * 100) if len(r) > n and sh[-1 - n] > 0 else None
    c1, c3 = ch(20), ch(60)
    fl = None
    if c3 is not None and rt[-1] >= CREDIT_FLOOR:
        fl = 'UP' if c3 >= CREDIT_UP else 'DOWN' if c3 <= CREDIT_DOWN else None
    return [r[-1]['일자'], round(rt[-1], 2), round(rt[-61], 2) if len(r) > 60 else None, c1, c3, fl]


def qkey(d):
    """(164) 'YYYY-MM-DD' → 'YYYY-Qn'"""
    return '%s-Q%d' % (d[:4], (int(d[5:7]) - 1) // 3 + 1)


def trend_of(rows, code, qopen):
    """(164) 4개 합산용 — 10·40주선(주말 종가 단순평균, 진행 중인 주 포함) · 분기 양봉.
    분기 시가 = _qopen.json(일봉 DB 그 분기 첫 거래일 시가, VM이 씀), 없으면 직전 분기 마지막 종가(근사 — qs 'a').
    반환 {w10, w40, up, wk(같은 상태 연속 주수), qo, qb(이번 분기 양봉), qc(분기 시가 대비 %), pb(직전 분기 양봉 / None), qs('d' DB · 'a' 근사)}"""
    px = [num(r['종가']) for r in rows]; ds = [r['일자'] for r in rows]
    if len(px) < 200 or px[-1] <= 0:
        return None
    wk = []; last = None
    for i, d in enumerate(ds):
        k = datetime.date.fromisoformat(d).isocalendar()[:2]
        if k != last:
            wk.append(px[i]); last = k
        else:
            wk[-1] = px[i]
    if len(wk) < 41:
        return None
    ma = lambda j, n: sum(wk[j - n + 1:j + 1]) / n
    up_at = lambda j: ma(j, 10) > ma(j, 40)
    j = len(wk) - 1; up = up_at(j); n = 1
    while j - n >= 39 and up_at(j - n) == up:
        n += 1
    qs = {}
    for i, d in enumerate(ds):
        k = qkey(d); q = qs.setdefault(k, [i, i]); q[1] = i
    keys = sorted(qs)
    cur = keys[-1]; prev = keys[-2] if len(keys) > 1 else None; prev2 = keys[-3] if len(keys) > 2 else None
    def qopen_of(k, before):
        v = (qopen.get(k) or {}).get(code)
        if v and v[1] > 0:
            return v[1], 'd'
        return (px[qs[before][1]], 'a') if before else (None, 'a')
    qo, src = qopen_of(cur, prev)
    pb = None
    if prev:
        po, _ = qopen_of(prev, prev2)
        if po:
            pb = px[qs[prev][1]] > po
    return {'w10': round(ma(len(wk) - 1, 10)), 'w40': round(ma(len(wk) - 1, 40)), 'up': bool(up), 'wk': n,
            'qo': int(qo) if qo else None, 'qb': bool(qo and px[-1] > qo), 'qc': round((px[-1] / qo - 1) * 100, 1) if qo else None,
            'pb': pb, 'qs': src}


def group_rows(members, D):
    """(163) 묶음 종목 csv를 날짜별로 더함 — 개인 = 개인금액(백만원), 거래량 = 거래대금(거래량×종가, 백만원)."""
    acc = {}
    for code in members:
        p = os.path.join(D, code + '.csv')
        if not os.path.exists(p):
            continue
        for r in csv.DictReader(open(p, encoding='utf-8-sig')):
            a = acc.setdefault(r['일자'], [0.0, 0.0, 0.0, 0.0])
            a[0] += num(r['개인금액']); a[1] += num(r['거래량']) * num(r['종가']) / 1e6
            a[2] += num(r['외국인금액']); a[3] += num(r['기관금액'])
    return [{'일자': d, '개인': v[0], '거래량': v[1], 'frg': v[2], 'ins': v[3]} for d, v in sorted(acc.items())]


def gstrong_from(samples):
    """전 묶음 × 전 주 강도 분포에서 매도·매수 쪽 끝 약 15% 문턱(두 쪽 평균, 소수 1자리)."""
    st = {}
    for k, vs in samples.items():
        vs = sorted(v for v in vs if v is not None)
        if len(vs) < 20:
            return None
        lo, hi = vs[int(len(vs) * 0.15)], vs[int(len(vs) * 0.85)]
        st[k] = max(0.1, round((abs(lo) + abs(hi)) / 2, 1))
    return st


def run_groups(D, stock_codes, hist_dates):
    gp = os.path.join(D, '_groups.csv')
    if not os.path.exists(gp):
        return None, None, None
    G = {}
    for r in csv.DictReader(open(gp, encoding='utf-8-sig')):
        if r['코드'] in stock_codes:
            G.setdefault(r['묶음'], []).append(r['코드'])
    series = {g: group_rows(m, D) for g, m in G.items()}
    # 문턱: 박은 값이 없으면 지금 분포로
    samples = {k: [] for k, _ in WIN}
    weekly = {}
    for g, rows in series.items():
        idx = {}
        for i, r in enumerate(rows):
            y, wk, _ = datetime.date.fromisoformat(r['일자']).isocalendar()
            idx[(y, wk)] = i
        weekly[g] = sorted(i for i in idx.values() if i >= 239)
        for i in weekly[g]:
            c = calc(rows, i, None)
            for k, _ in WIN:
                if c['w'][k]['full']:
                    samples[k].append(c['w'][k]['d'])
    measured = gstrong_from(samples)
    ST = GSTRONG or measured or STRONG
    now, hist = [], {}
    for g, rows in series.items():
        end = len(rows) - 1
        c = calc(rows, end, None, ST)
        if not c:
            continue
        i3 = max(0, end - 59)
        seg = rows[i3:]; ind3 = sum(x['개인'] for x in seg)
        take = None
        if ind3 < 0 and -ind3 >= sum(x['거래량'] for x in seg) / len(seg):
            take = {'frg': round(sum(x['frg'] for x in seg) / -ind3 * 100), 'ins': round(sum(x['ins'] for x in seg) / -ind3 * 100)}
        now.append({'name': g, 'codes': G[g], 'last': rows[-1]['일자'], 'type': c['type'], 'w': c['w'],
                    'pre3': c['pre3'], 'pre6': c['pre6'], 'conc': c['conc'], 'views': c['views'],
                    'eok3': round(ind3 / 100, 1), 'eok12': round(sum(x['개인'] for x in rows[max(0, end - 239):]) / 100, 1),
                    'tv': round(sum(x['거래량'] for x in seg) / len(seg) / 100, 1), 'take3': take})
        for i in weekly[g]:
            h = calc(rows, i, None, ST)
            v = h.get('views', {})
            hist.setdefault(g, {})[rows[i]['일자']] = [h['type'], h['w']['3M']['d'], h['w']['12M']['d'],
                                                       v['18M']['type'] if '18M' in v else None, v['24M']['type'] if '24M' in v else None]
    hg = {g: [v.get(d) for d in hist_dates] for g, v in hist.items()}
    return {'strong': ST, 'measured': measured, 'groups': now}, hg, len(G)


SHOOT = 0.10   # (165) 슈팅 = 종가가 전날보다 +10%↑


def shoot_of(rows):
    """(165) 슈팅 위치 — sf-private handoff/src/165_shoot/shoot2.py(통계)와 같은 정의.
    반환 [1년 저점일, 저점 대비 %, 저점 뒤 슈팅 수 n, 마지막 슈팅 뒤 거래일, 마지막 슈팅일, 6개월(120거래일) 고점 대비 %,
          최근 120거래일 슈팅 수, 저점 뒤 거래일, 1년 자료 다 있음(1/0), 마지막 슈팅 날 +%]
    종가 0(거래정지) 줄은 빼고, 하루 ±30.5% 넘는 날(감자·거래재개) 뒤 자료만 봄."""
    c = [(r['일자'], num(r['종가'])) for r in rows if num(r['종가']) > 0]
    cut = 0
    for j in range(1, len(c)):
        if abs(c[j][1] / c[j - 1][1] - 1) > 0.305:
            cut = j
    c = c[cut:]
    if len(c) < 60:
        return None
    t = len(c) - 1
    a = max(0, t - 250)
    lo = min(range(a, t + 1), key=lambda j: c[j][1])
    up = lambda j: j > 0 and c[j][1] / c[j - 1][1] - 1 >= SHOOT
    sh = [j for j in range(lo + 1, t + 1) if up(j)]
    n120 = sum(1 for j in range(max(1, t - 120), t + 1) if up(j))
    hi120 = max(v for _, v in c[max(0, t - 120):t + 1])
    last = sh[-1] if sh else None
    return [c[lo][0], round((c[t][1] / c[lo][1] - 1) * 100, 1), len(sh), (t - last) if sh else None,
            c[last][0] if sh else None, round((c[t][1] / hi120 - 1) * 100, 1), n120, t - lo, 1 if t >= 250 else 0,
            round((c[last][1] / c[last - 1][1] - 1) * 100, 1) if sh else None]


def jupo_of(rows):
    """(166) 주포 판정 — 가장 최근 슈팅(+10%↑ 날, 최근 120거래일 안)의 그 전 60일 외인·기관 누적 순매수 중 큰 쪽 = 주포
    (둘 다 0 이하면 ''), 슈팅 다음 날부터 최대 5거래일 주포·개인 순매수 ÷ 그 기간 하루 평균 거래량(며칠치).
    통계 = sf-private handoff/src/166_shoot_foreign/jupo.py(H2): 기관 주포가 슈팅 뒤 5일 팔고 개인이 받으면 약했음.
    반환 [슈팅일, 주포, 주포 n일 순매수(일치), 개인 n일(일치), n] 또는 None"""
    c = [r for r in rows if num(r['종가']) > 0]
    t = len(c) - 1
    js = [j for j in range(max(61, t - 120), t + 1) if num(c[j]['종가']) / num(c[j - 1]['종가']) - 1 >= SHOOT]
    if not js:
        return None
    j = js[-1]
    f = sum(num(x['외국인']) for x in c[j - 60:j]); g = sum(num(x['기관계']) for x in c[j - 60:j])
    who = '' if max(f, g) <= 0 else ('외인' if f >= g else '기관')
    a = c[j + 1:j + 6]
    if not a:
        return [c[j]['일자'], who, None, None, 0]
    v = sum(num(x['거래량']) for x in a) / len(a) or 1
    k = '외국인' if who == '외인' else '기관계'
    return [c[j]['일자'], who, round(sum(num(x[k]) for x in a) / v, 2) if who else None, round(sum(num(x['개인']) for x in a) / v, 2), len(a)]


def run(priv, prices_dir):
    D = os.path.join(priv, 'data/flow')
    names = {r['code']: r for r in csv.DictReader(open(os.path.join(D, '_list.csv'), encoding='utf-8-sig'))}
    shares = latest_shares(prices_dir)
    qp = os.path.join(D, '_qopen.json')   # (164) VM fetch_flow_history가 일봉 DB에서 씀
    qopen = json.load(open(qp, encoding='utf-8')) if os.path.exists(qp) else {}
    now = []
    hist_dates = None
    hist = {}
    for code, meta in names.items():
        if skip_name(meta['name']):
            continue
        p = os.path.join(D, code + '.csv')
        if not os.path.exists(p):
            continue
        rows = list(csv.DictReader(open(p, encoding='utf-8-sig')))
        if len(rows) < 60:
            continue
        sh = shares.get(code)
        end = len(rows) - 1
        c = calc(rows, end, sh)
        if not c:
            continue
        bi = peak(rows, end)
        pk = None
        if bi is not None and bi < end:
            after = rows[bi + 1:]
            ind = sum(num(x['개인']) for x in after)
            av = sum(num(x['거래량']) for x in after) / len(after)
            pk = {'date': rows[bi]['일자'], 'days': len(after), 'ind': int(ind),
                  'eok': round(sum(num(x['개인금액']) for x in after) / 100, 1),   # 백만원 → 억원
                  'd': round(ind / av, 1) if av else 0,
                  'chg': round((num(rows[-1]['종가']) / num(rows[bi]['종가']) - 1) * 100, 1) if num(rows[bi]['종가']) else None,
                  'take': taker(rows, bi + 1, end, ind)}
        i3 = max(0, end - 59); i12 = max(0, end - 239)
        ind3 = sum(num(x['개인']) for x in rows[i3:]); ind12 = sum(num(x['개인']) for x in rows[i12:])
        px = num(rows[-1]['종가'])
        now.append({
            'code': code, 'name': meta['name'], 'market': meta['market'], 'sector': meta['sector'],
            'last': rows[-1]['일자'], 'close': int(px), 'type': c['type'], 'w': c['w'],
            'pre3': c['pre3'], 'pre6': c['pre6'], 'conc': c['conc'], 'views': c['views'],
            'eok3': round(sum(num(x['개인금액']) for x in rows[i3:]) / 100, 1),
            'eok12': round(sum(num(x['개인금액']) for x in rows[i12:]) / 100, 1),
            'take3': taker(rows, i3, end, ind3), 'take12': taker(rows, i12, end, ind12),
            'chg3': round((px / num(rows[i3]['종가']) - 1) * 100, 1) if num(rows[i3]['종가']) else None,
            'chg12': round((px / num(rows[i12]['종가']) - 1) * 100, 1) if num(rows[i12]['종가']) else None,
            'peak': pk,
            'tr': trend_of(rows, code, qopen),
            'shoot': shoot_of(rows),   # (165)
            'jupo': jupo_of(rows),     # (166) 주포·슈팅 뒤 5일
        })
        # 주간 기록: 매주 마지막 거래일, 12개월 창이 찰 때부터
        idx = {}
        for i, r in enumerate(rows):
            y, wk, _ = datetime.date.fromisoformat(r['일자']).isocalendar()
            idx[(y, wk)] = i
        for (y, wk), i in sorted(idx.items()):
            if i < 239:
                continue
            h = calc(rows, i, sh)
            if h:
                v = h.get('views', {})   # (162) 18·24개월 기준 유형도 주마다 — 그 기간 자료가 없으면 None
                hist.setdefault(code, {})[rows[i]['일자']] = [h['type'], h['w']['3M']['d'], h['w']['12M']['d'],
                                                              v['18M']['type'] if '18M' in v else None, v['24M']['type'] if '24M' in v else None]
    # 날짜 목록 = 종목 대부분이 가진 주말 날짜
    cnt = {}
    for v in hist.values():
        for d in v:
            cnt[d] = cnt.get(d, 0) + 1
    dates = sorted(d for d, n in cnt.items() if n >= len(hist) * 0.5)
    hj = {'dates': dates, 'stocks': {c: [v.get(d) for d in dates] for c, v in hist.items()}}
    # (163) 본업·업종 묶음
    fq, fund = fund_screen(os.path.dirname(os.path.normpath(prices_dir)))
    for x in now:
        x['fund'] = fund.get(x['code'])
        x['credit'] = credit_of(priv, x['code'])
    gj, hg, _ = run_groups(D, {x['code'] for x in now}, dates)
    if gj is not None:
        hj['groups'] = hg
    asof = max((x['last'] for x in now), default='')
    aj = {'_설명': 'flow_analysis.py(162)가 만듦 — 개인 수급 유형. 단위: w.*.d = 거래량 며칠치(− 매도), pct = 상장주식 대비 %, '
                  'sw = 순매도 주 비율, eok = 억원, take = 개인 순매도 대비 받아 간 % (frg 외국인·ins 기관계·pen 연기금·etc 기타법인)',
          'asof': asof, 'strong': STRONG, 'types': {k: list(v) for k, v in TYPES.items()}, 'stocks': now,
          'fundq': fq, 'grp': gj, 'credit_th': {'up': CREDIT_UP, 'down': CREDIT_DOWN, 'floor': CREDIT_FLOOR}}
    with open(os.path.join(D, '_analysis.json'), 'w', encoding='utf-8') as f:
        json.dump(aj, f, ensure_ascii=False, separators=(',', ':'))
    with open(os.path.join(D, '_history.json'), 'w', encoding='utf-8') as f:
        json.dump(hj, f, ensure_ascii=False, separators=(',', ':'))
    return aj, hj


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--priv', default=os.path.expanduser('~/sf-private'))
    ap.add_argument('--prices', default=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data/kr/prices'))
    a = ap.parse_args()
    aj, hj = run(a.priv, a.prices)
    from collections import Counter
    print(f"기준일 {aj['asof']} · {len(aj['stocks'])}종목 · 주간 기록 {len(hj['dates'])}주")
    for k, n in Counter(s['type'] for s in aj['stocks']).most_common():
        print(f'  {TYPES[k][0]}: {n}')
    print(f"본업({aj['fundq']}) 판정 {sum(1 for s in aj['stocks'] if s['fund'])}종목 · ✅ 좋음 {sum(1 for s in aj['stocks'] if s['fund'] and s['fund'][0])}"
          f" · 🟡 최근 회복 {sum(1 for s in aj['stocks'] if s['fund'] and s['fund'][5])}")
    cr = [s for s in aj['stocks'] if s.get('credit')]
    longsell = lambda s: (s['w']['12M']['d'] or 0) <= -STRONG['12M'] and (s['w']['3M']['d'] or 0) <= -STRONG['3M'] / 2   # (163) 페이지 crMix·crClean과 같은 조건
    print(f"신용 {len(cr)}종목 · 늘어남 {sum(1 for s in cr if s['credit'][5] == 'UP')} · 줄어듦 {sum(1 for s in cr if s['credit'][5] == 'DOWN')}"
          f" · ⚡ 털린 뒤 신용 유입 {sum(1 for s in cr if s['credit'][5] == 'UP' and longsell(s))}"
          f" · 🧹 개인·신용 같이 정리 {sum(1 for s in cr if s['credit'][5] == 'DOWN' and longsell(s))}")
    if aj['grp']:
        g = aj['grp']
        print(f"업종·테마 {len(g['groups'])}묶음 · 문턱 {g['strong']} (지금 분포로 재면 {g['measured']})")
        for k, n in Counter(x['type'] for x in g['groups']).most_common():
            print(f'  묶음 {TYPES[k][0]}: {n}')
