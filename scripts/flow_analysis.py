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
"""
import argparse, csv, glob, json, os, datetime

WIN = [('1M', 20), ('3M', 60), ('6M', 120), ('12M', 240), ('18M', 360), ('24M', 480)]   # 18·24개월은 보기용(유형 판단엔 안 씀, 162)
STRONG = {'1M': 1.5, '3M': 4.0, '6M': 7.0, '12M': 10.0, '18M': 12.0, '24M': 14.0}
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


def calc(rows, end, shares):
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
    c12 = classify(ind, vol, w, '12M')
    out.update(pre3=c12['pre3'], pre6=c12['pre6'], conc=c12['conc'], type=c12['type'])
    # (162) 긴 기간으로 본 유형 — 같은 규칙에서 「12개월」 자리만 18·24개월로(1·3·6개월은 그대로). 그 기간 자료가 다 있을 때만
    out['views'] = {}
    for LK in ('18M', '24M'):
        if w[LK]['full'] and w[LK]['d'] is not None:
            out['views'][LK] = classify(ind, vol, w, LK)
    return out


def classify(ind, vol, w, LK):
    """유형 판단. LK = 긴 기간('12M' 기본, 18M·24M = 긴 기간으로 본 유형).
    앞 기간 = 최근 3개월(6개월)을 뺀 긴 기간 나머지, 쏠림·꾸준함·속도도 그 긴 기간 기준."""
    L = dict(WIN)[LK]; SL = STRONG[LK]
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
    r['conc'] = round(worst / sl, 2) if (w[LK]['d'] or 0) <= -2 and worst < 0 else None   # 별로 안 팔았으면 쏠림 안 셈(분모가 작아 튐)
    d1, d3, d6, dl = (w[k]['d'] for k in ('1M', '3M', '6M', LK))
    t = 'NONE'
    if None in (d1, d3, d6, dl):     # 거래정지 등으로 못 셈 → 유형 없음
        r['type'] = t
        return r
    pace3, pacel = d3 / 60, dl / L
    if (d3 <= -STRONG['3M'] and r['pre3'] is not None and r['pre3'] >= 0) or \
       (d6 <= -STRONG['6M'] and r['pre6'] is not None and r['pre6'] >= 0):
        t = 'S_TURN'
    elif dl <= -SL and d3 <= -STRONG['3M'] and pace3 < pacel * 1.5:
        t = 'S_ACC'
    elif dl <= -SL and d6 <= -STRONG['6M'] / 2 and d3 < 0 and w[LK]['sw'] >= 0.55 and (r['conc'] or 0) < 0.5:
        t = 'S_STEADY'
    elif dl <= -SL and (r['conc'] or 0) >= 0.5 and abs(d3) < STRONG['3M'] / 2:
        t = 'S_BURST'
    elif d3 >= STRONG['3M'] and r['pre3'] is not None and r['pre3'] <= 0:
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


def run(priv, prices_dir):
    D = os.path.join(priv, 'data/flow')
    names = {r['code']: r for r in csv.DictReader(open(os.path.join(D, '_list.csv'), encoding='utf-8-sig'))}
    shares = latest_shares(prices_dir)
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
    asof = max((x['last'] for x in now), default='')
    aj = {'_설명': 'flow_analysis.py(162)가 만듦 — 개인 수급 유형. 단위: w.*.d = 거래량 며칠치(− 매도), pct = 상장주식 대비 %, '
                  'sw = 순매도 주 비율, eok = 억원, take = 개인 순매도 대비 받아 간 % (frg 외국인·ins 기관계·pen 연기금·etc 기타법인)',
          'asof': asof, 'strong': STRONG, 'types': {k: list(v) for k, v in TYPES.items()}, 'stocks': now}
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
