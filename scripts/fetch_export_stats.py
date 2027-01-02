#!/usr/bin/env python3
"""
수출 통계 — 품목별(전국) + 기업별 추정(공장이 있는 시군구) 월별 수집 (189)
==========================================================================
화면 = 🔒 /export-stats/ (원본 sf-private/export-stats/index.html). 목록 = sf-private data/export/config.json

1) 품목별: 관세청 품목별 국가별 수출입실적(GW) — HS 4·6자리, 1년치씩 → 나라별 줄을 달마다 더함
2) 기업별: 관세청 시군구별 품목별 수출입실적(data.go.kr 15134343, 2027-01-01 신청, 만료 2029-01-01 key_expiry.json)
   HS 6자리 × 시도 코드 → 그 시도의 시군구 줄이 다 옴. 지역 = 수출은 「제조장소 우편번호」 기준.
   · 금액은 천 달러(품목별 API는 달러) → 달러로 바꿔 저장. 중량은 안 줌(수출 건수만)
   · 공식 안내에 응답 칸 이름이 없어서 첫 응답에서 칸을 찾아 씀(find_cols). 못 찾으면 원문을 찍고 멈춤 — 짐작으로 저장하지 않음
   · 시도 코드가 바뀐 곳(강원 42→51, 전북 45→52, 2026-07 전남·광주 통합, 인천 구 개편)은 코드를 훑어(scan) 시군구 이름으로 이음.
     같은 달·같은 시군구가 옛 코드와 새 코드 양쪽에서 오면 큰 쪽 하나만(더하지 않음)
3) 10일 속보: 관세청 수출 주요품목별·주요국가별 10일 단위 잠정치(15157908·15157941, 같은 날 신청·만료) → data/export/tenday.json
   11일(1~10일)·21일(1~20일)·다음 달 1일(한 달) 발표, 그 달 1일부터의 누계, 천 달러. 매일 10:40에 나올 것이 비어 있을 때만 받음
   · 칸이 번호뿐(…Amt00~10)이라 안내문의 순서로 이름을 붙이고, 처음에 2026-12 기사 값과 대조(TEN_CHECK) — 다르면 저장 안 함
결과(sf-private, VM 자동 — 사람이 안 고침): data/export/region.csv · nation.csv · export.json(화면용) · sido_scan.json
도는 때: fetch_trade_materials.py(매일 10:40) 끝에서 auto() — 지난달 숫자가 없을 때와 매달 16·17일(정정 반영)만 받음. 크론 줄 안 늘림.

  python3 scripts/fetch_export_stats.py --probe   # 응답 원문·칸 이름만 화면에(저장 안 함)
  python3 scripts/fetch_export_stats.py           # 2021-01부터 전부(끊기면 이어 받음)
  python3 scripts/fetch_export_stats.py --auto    # 평소
  python3 scripts/fetch_export_stats.py --ten     # 10일 속보만
"""
import os, sys, re, io, csv, json, time, argparse, urllib.request, urllib.parse, urllib.error
import xml.etree.ElementTree as ET
from datetime import date, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fetch_trade_materials as T          # http·csv·push 같이 씀

REL = 'data/export/'
LIVE = os.path.expanduser(os.environ.get('SF_LIVE_DIR', '~/sf_live'))
CACHE = os.path.join(LIVE, 'export_stats_cache.json')
KR = os.path.join(HERE, '..', 'data', 'kr')
BASE = 'https://apis.data.go.kr/1220000/sigunguperprlstperacrs/'
OPS = ['getSigunguPerPrlstPerAcrs', 'getSigunguPerPrlstPerAcrsList', 'getSigunguperprlstperacrs', 'getSigunguperprlstperacrsList']
START_Y = 2021
DELAY = 0.25
SCAN_HS = '392690'                         # 기타 플라스틱 제품 — 거의 모든 시군구에서 나감
SIDO = {'서울': ['서울'], '부산': ['부산'], '대구': ['대구'], '인천': ['인천'], '광주': ['광주', '전남광주', '광주전남'], '대전': ['대전'],
        '울산': ['울산'], '세종': ['세종'], '경기': ['경기'], '강원': ['강원'], '충북': ['충북', '충청북'], '충남': ['충남', '충청남'],
        '전북': ['전북', '전라북'], '전남': ['전남', '전라남', '전남광주', '광주전남'], '경북': ['경북', '경상북'], '경남': ['경남', '경상남'], '제주': ['제주']}
CODE = {'서울': ['11'], '부산': ['26'], '대구': ['27'], '인천': ['28'], '광주': ['29'], '대전': ['30'], '울산': ['31'], '세종': ['36'], '경기': ['41'],
        '강원': ['42', '51'], '충북': ['43'], '충남': ['44'], '전북': ['45', '52'], '전남': ['46'], '경북': ['47'], '경남': ['48'], '제주': ['49', '50']}


class Stop(Exception):
    """한도 초과·권한 없음처럼 더 불러도 소용없는 것"""


def get(url, q):
    q = dict(q, serviceKey=os.environ.get('DATA_GO_KR_KEY', ''))
    u = url + '?' + urllib.parse.urlencode(q)
    last = ''
    for i in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers=T.UA), timeout=90) as r:
                b = r.read()
            time.sleep(DELAY)
            return b
        except urllib.error.HTTPError as e:
            last = f'HTTP {e.code} ' + e.read().decode('utf-8', 'replace')[:300]
            if e.code in (400, 401, 403, 404): break
        except Exception as e:
            last = f'{type(e).__name__} {str(e)[:120]}'
        time.sleep(4 * (i + 1))
    key = os.environ.get('DATA_GO_KR_KEY', '')
    raise RuntimeError(last.replace(key, '***') if key else last)


def parse(b):
    """XML → item dict 목록. 오류 응답이면 예외"""
    try:
        root = ET.fromstring(b)
    except ET.ParseError:
        raise RuntimeError('XML 아님: ' + b[:200].decode('utf-8', 'replace'))
    if root.tag == 'OpenAPI_ServiceResponse':
        m = (root.findtext('.//returnAuthMsg') or root.findtext('.//errMsg') or '').strip()
        raise (Stop if re.search('LIMITED|DENIED|NOT_REGISTERED|EXPIRED', m) else RuntimeError)(m or '게이트웨이 오류')
    code = (root.findtext('.//resultCode') or '').strip()
    if code not in ('00', '000', '0'):
        m = f'resultCode {code} {root.findtext(".//resultMsg") or ""}'
        if code == '03' or '존재하지 않는 시도코드' in m: return []      # 자료 없음 · 없어진 시도 코드(강원 42·전북 45 — 옛 달도 51·52로 나옴)
        raise (Stop if code in ('20', '22', '30', '31') else RuntimeError)(m)
    return [{c.tag: (c.text or '').strip() for c in it} for it in root.iter('item')]


def ym_of(s):
    m = re.match(r'^\s*(20\d\d)[.\-/년 ]*(0[1-9]|1[0-2])\s*월?\s*$', s or '')
    return f'{m.group(1)}-{m.group(2)}' if m else None


def num(s):
    try: return float((s or '0').replace(',', ''))
    except ValueError: return 0.0


# ── 시군구별 ──
OP, COLS = None, None


def find_cols(items):
    """칸 찾기: 달 · 시군구 이름 · 수출 금액 · 수출 중량. 하나라도 못 정하면 None"""
    tags = []
    for it in items:
        for k in it:
            if k not in tags: tags.append(k)
    v = {t: [it.get(t, '') for it in items] for t in tags}
    ym = [t for t in tags if sum(bool(ym_of(x)) for x in v[t]) >= max(1, len(items) * 0.5)]
    exp = [t for t in tags if re.search('exp', t, re.I) and not re.search('imp', t, re.I)]
    amt = [t for t in exp if re.search('usd|amt|dlr', t, re.I)]
    wgt = [t for t in exp if re.search('wgt|wght|ttwg|wg$', t, re.I)]
    reg = [t for t in tags if not re.search('prlst|hs|stat', t, re.I)
           and sum(bool(re.search('[가-힣](시|군|구|도)$', x)) for x in v[t]) >= max(1, len(items) * 0.5)]
    reg.sort(key=lambda t: -len(set(v[t])))
    if len(ym) < 1 or len(amt) != 1 or not reg: return None
    return {'ym': ym[0], 'amt': amt[0], 'wgt': wgt[0] if wgt else None, 'reg': reg[0], 'tags': tags}


def region(hs, sido, y0, y1, raw=False):
    """→ [(월, 시군구 이름, 수출$, kg)]"""
    global OP, COLS
    q = {'strtYymm': y0, 'endYymm': y1, 'HsSgn': hs, 'sidoCd': sido}
    if OP is None:
        errs = []
        for op in OPS:
            try:
                items = parse(get(BASE + op, q)); OP = op; break
            except Stop: raise
            except RuntimeError as e: errs.append(f'{op}: {str(e)[:160]}')
        if OP is None: raise Stop('주소를 못 찾음 — ' + ' | '.join(errs))
        print('  시군구 API 주소:', OP)
    else:
        items = parse(get(BASE + OP, q))
    if raw: return items
    if not items: return []
    if COLS is None:
        COLS = find_cols(items)
        if COLS is None:
            print('  ❌ 칸을 못 정함. 응답 첫 3줄:', json.dumps(items[:3], ensure_ascii=False)); raise Stop('응답 칸을 못 정함')
        print('  칸:', json.dumps(COLS, ensure_ascii=False)); print('  견본:', json.dumps(items[:2], ensure_ascii=False))
    out = {}
    for it in items:
        m = ym_of(it.get(COLS['ym'])); r = re.sub(r'\s+', '', it.get(COLS['reg'], ''))
        if not m or not r or re.search('합계|총계|소계', r): continue
        a = out.setdefault((m, r), [0.0, 0.0])
        a[0] += num(it.get(COLS['amt'])) * 1000;      # 이 API만 천 달러(2026-03 밀양 51,506 = 기사 5,150.6만 달러로 확인)
        a[1] += num(it.get(COLS['wgt'])) if COLS['wgt'] else 0
    if not out and y0 != y1:                       # 여러 달을 물었는데 달을 못 읽으면 한 달씩
        rows, m = [], f'{y0[:4]}-{y0[4:]}'
        while m.replace('-', '') <= y1:
            rows += region(hs, sido, m.replace('-', ''), m.replace('-', '')); m = T.ym_add(m, 1)
        return rows
    return [(m, r, a, w) for (m, r), (a, w) in out.items()]


def scan(months):
    """시도 코드 11~59를 훑어 {달: {코드: [시군구 이름…]}}"""
    out = {}
    for m in months:
        d = out[m] = {}
        for c in (11, 12, 13, 26, 27, 28, 29, 30, 31, 32, 36, 41, 43, 44, 46, 47, 48, 50, 51, 52, 53):   # 189에 11~59를 다 훑어 나온 코드 + 혹시 몰라 옆 번호
            try: rows = region(SCAN_HS, str(c), m.replace('-', ''), m.replace('-', ''))
            except Stop: raise
            except RuntimeError as e: print(f'    {m} {c}: {str(e)[:100]}'); rows = []
            if rows: d[str(c)] = sorted({r[1] for r in rows})
        print(f'  코드 훑기 {m}:', ' '.join(f'{c}({len(v)}: {v[0]})' for c, v in d.items()))
    return out


def match(target, name, sido_hint):
    """'충남 금산군' ↔ API 이름('금산군'·'충청남도금산군' 등). sido_hint = 그 줄이 온 코드가 이 시도의 코드인가"""
    p = target.split(' ')
    if len(p) == 1: return sido_hint or any(name.startswith(x) for x in SIDO[p[0]])
    has = [k for k, v in SIDO.items() if any(name.startswith(x) for x in v)]
    rest = re.sub(r'^.*?(특별자치시|통합특별시|특별시|광역시|특별자치도|도)', '', name) if has else name
    if not rest.startswith(p[1]): return False           # (189) 「인천 동구」가 「남동구」에 걸리지 않게 시도 이름을 떼고 앞에서부터 맞춤
    return (p[0] in has) if has else sido_hint


def codes_for(target, sc):
    """시군구 → 불러 볼 시도 코드. 알려진 코드 + 훑기에서 그 시군구 이름이 나온 새 코드(다른 시도의 알려진 코드는 뺌)"""
    p = target.split(' '); base = list(CODE[p[0]]); known = {c for v in CODE.values() for c in v}
    for d in sc.values():
        for c, names in d.items():
            if c in base or c in known: continue
            if any((p[1] if len(p) > 1 else p[0]) in n for n in names): base.append(c)
    return base


# ── 품목별 전국 ──
def nation(hs, y0, y1):
    """→ {월: [수출$, kg, {나라: $}]}"""
    items = parse(get(T.URL, {'strtYymm': y0, 'endYymm': y1, 'hsSgn': hs}))
    out, tot, names = {}, None, set()
    for it in items:
        if it.get('year') == '총계': tot = num(it.get('expDlr')); continue
        m = ym_of(it.get('year'))
        if not m: continue
        a = out.setdefault(m, [0.0, 0.0, {}]); d = num(it.get('expDlr'))
        a[0] += d; a[1] += num(it.get('expWgt'))
        c = it.get('statCdCntnKor1') or it.get('statCd') or '?'
        a[2][c] = a[2].get(c, 0) + d
        if len(names) < 2: names.add(it.get('statKor', '')[:40])
    if not out and y0 != y1 and any(it.get('year') != '총계' for it in items):      # 1년치 응답에 달이 없으면 한 달씩
        m = f'{y0[:4]}-{y0[4:]}'; nm = ''
        while m.replace('-', '') <= y1:
            o, nm = nation(hs, m.replace('-', ''), m.replace('-', '')); out.update(o); m = T.ym_add(m, 1)
        return out, nm
    if not out and y0 == y1 and len(items) > 1:                                     # 한 달만 물었으면 그 달
        r = [it for it in items if it.get('year') != '총계']; c = {}
        for it in r: k = it.get('statCdCntnKor1') or it.get('statCd') or '?'; c[k] = c.get(k, 0) + num(it.get('expDlr'))
        out[f'{y0[:4]}-{y0[4:]}'] = [sum(c.values()), sum(num(it.get('expWgt')) for it in r), c]
    if not out and any(it.get('year') != '총계' for it in items): raise Stop(f'품목별 응답의 달을 못 읽음: {json.dumps(items[:2], ensure_ascii=False)[:400]}')
    s = sum(a[0] for a in out.values())
    if tot and abs(s - tot) > max(1, tot * 0.001): print(f'  ⚠ {hs} {y0}~{y1}: 나라 합 {s:.0f} ≠ 총계 {tot:.0f}')
    return out, ' / '.join(names)


# ── 저장·화면용 ──
def rd(rel):
    return T.read_csv(REL + rel)


def jload(p, d):
    try: return json.load(open(p, encoding='utf-8'))
    except Exception: return d


def quarters():
    """data/kr → {코드: {'2025-1Q': 매출 억원}} (4분기 = 연간 − 1~3분기)"""
    out, ann = {}, {}
    for f in sorted(os.listdir(KR)):
        m = re.match(r'^(20\d\d)-(q[1-3]|annual)\.json$', f)
        if not m: continue
        for s in jload(os.path.join(KR, f), {}).get('stocks', []):
            v = s.get('revenue')
            if not v: continue
            if m.group(2) == 'annual': ann[(s['code'], m.group(1))] = v
            else: out.setdefault(s['code'], {})[f'{m.group(1)}-{m.group(2)[1]}Q'] = v
    for (c, y), v in ann.items():
        q = out.get(c, {}); p = [q.get(f'{y}-{i}Q') for i in (1, 2, 3)]
        if all(p): q[f'{y}-4Q'] = v - sum(p)
    return out


def corr(a, b):
    n = len(a)
    if n < 5: return None
    ma, mb = sum(a) / n, sum(b) / n
    sa, sb = sum((x - ma) ** 2 for x in a) ** .5, sum((x - mb) ** 2 for x in b) ** .5
    return round(sum((x - ma) * (y - mb) for x, y in zip(a, b)) / sa / sb, 2) if sa and sb else None


def build(cfg, nat, reg, ctry, last, sc):
    months = []; m = f'{START_Y}-01'
    while m <= last: months.append(m); m = T.ym_add(m, 1)
    items = []
    for x in cfg['items']:
        e = [round(sum(nat.get((m, h), (0, 0))[0] for h in x['hs'])) if any((m, h) in nat for h in x['hs']) else None for m in months]
        w = [round(sum(nat.get((m, h), (0, 0))[1] for h in x['hs'])) if any((m, h) in nat for h in x['hs']) else None for m in months]
        c12, p12 = {}, {}
        for h in x['hs']:
            for k, mm in enumerate(reversed(months[-24:])):
                for c, v in ctry.get(h, {}).get(mm, {}).items():
                    t = c12 if k < 12 else p12; t[c] = t.get(c, 0) + v
        top = [[c, round(v), round(p12.get(c, 0))] for c, v in sorted(c12.items(), key=lambda z: -z[1])[:10]]
        if not any(e): continue                 # 새로 넣고 아직 안 받은 품목
        items.append({'g': x['g'], 'n': x['n'], 'hs': x['hs'], 'co': x.get('co', []), 'e': e, 'w': w, 'c': top})
    fx = {m: v[0] for m, v in T.fx_months().items()}
    rev = quarters(); cos = []
    for x in cfg['companies']:
        if x.get('hide'): continue             # 신고 지역을 못 찾은 회사 — 이유만 화면 아래에
        e, w, parts = [], [], {}
        for m in months:
            te = tw = 0.0; ok = False
            for s in x['sgg']:
                if s == '전국':
                    for h in x['hs']:
                        if (m, h) in nat: te += nat[(m, h)][0]; tw += nat[(m, h)][1]; ok = True
                    continue
                pe = 0.0
                for h in x['hs']:
                    v = reg.get((m, h, s))
                    if v: pe += v[0]; tw += v[1]; ok = True
                parts.setdefault(s, []).append(round(pe)); te += pe
            e.append(round(te) if ok else None); w.append(round(tw) if ok else None)
        # 어느 지역에서도 안 나온 달: 그 달 전국 자료가 있으면 0, 없으면 빈칸
        e = [0 if v is None and any((m, h) in nat for h in x['hs']) else v for m, v in zip(months, e)]
        ns = [sum(nat.get((m, h), (0, 0))[0] for h in x['hs']) for m in months]
        share = round(sum(v or 0 for v in e[-12:]) / sum(ns[-12:]) * 100, 1) if sum(ns[-12:]) else None
        q = []
        for y in range(2025, int(last[:4]) + 1):
            for k in range(4):
                ms = [f'{y}-{k * 3 + i:02d}' for i in (1, 2, 3)]
                got = [(m, e[months.index(m)]) for m in ms if m in months and e[months.index(m)] is not None]
                if not got: continue
                krw = sum(v * fx[m] for m, v in got if m in fx) / 1e8 if all(m in fx for m, _ in got) else None
                q.append({'q': f'{y}-{k + 1}Q', 'usd': round(sum(v for _, v in got)), 'krw': None if krw is None else round(krw),
                          'rev': rev.get(x['code'], {}).get(f'{y}-{k + 1}Q'), 'n': len(got)})
        full = [z for z in q if z['rev'] and z['krw'] and z['n'] == 3]
        cos.append({'code': x['code'], 'n': x['n'], 'hs': x['hs'], 'sgg': x['sgg'], 'trust': x['trust'], 'basis': x['basis'], 'note': x['note'],
                    'e': e, 'w': w, 'p': parts, 'share': share, 'q': q, 'r': corr([z['krw'] for z in full], [z['rev'] for z in full]), 'rn': len(full)})
    chk = {x['n'] for x in cfg['companies'] if x.get('check')}      # (189) 받아서 계산은 하되 화면에는 아직 안 올리는 회사
    return {'updated': datetime.now().strftime('%Y-%m-%d %H:%M'), 'last': last, 'months': months, 'items': items, 'companies': [c for c in cos if c['n'] not in chk], 'check': [c for c in cos if c['n'] in chk],
            'hidden': [[x['n'], x['hide']] for x in cfg['companies'] if x.get('hide')] + ([[f'확인 중 {len(chk)}곳', '신고 지역을 분기 매출과 대조한 뒤 올림: ' + ' · '.join(x['n'] for x in cfg['companies'] if x.get('check'))]] if chk else [])}


def run(years, rescan, dry, push=True):
    cfg = jload(os.path.join(T.PRIV, REL + 'config.json'), None)
    if not cfg: raise Stop('config.json 없음')
    cache = jload(CACHE, {'nat': {}, 'reg': {}, 'ctry': {}})
    nat = {(r[0], r[1]): (float(r[2]), float(r[3])) for r in rd('nation.csv')}
    reg = {(r[0], r[1], r[2]): (float(r[3]), float(r[4])) for r in rd('region.csv')}
    sc = jload(os.path.join(T.PRIV, REL + 'sido_scan.json'), {})
    lm = T.ym_add(date.today().strftime('%Y-%m'), -1)
    last_y = int(lm[:4]); today = date.today().isoformat(); allhs = []
    for x in cfg['items'] + [x for x in cfg['companies'] if not x.get('hide')]:
        for h in x['hs']:
            if h not in allhs: allhs.append(h)
    have_h = {k[1] for k in nat}; have_r = {(k[1], k[2]) for k in reg}

    def span(y): return f'{y}01', (f'{y}12' if y < last_y else lm.replace('-', ''))
    def save_cache():
        os.makedirs(LIVE, exist_ok=True); tmp = CACHE + '.tmp'
        json.dump(cache, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False); os.replace(tmp, CACHE)
    # 1) 전국
    n = 0
    for h in allhs:
        for y in range(START_Y, last_y + 1):
            if y not in years and h in have_h: continue
            k = f'{h}|{y}'
            if cache['nat'].get(k) == today: continue         # 오늘 이미 받음(끊긴 뒤 이어 받기)
            out, nm = nation(h, *span(y)); n += 1
            if y == last_y and len(years) > 2: print(f'  전국 {h} {nm}', flush=True)
            for m, (e, w, c) in out.items():
                nat[(m, h)] = (e, w)
                if y >= last_y - 2: cache['ctry'].setdefault(h, {})[m] = dict(sorted(((a, round(b)) for a, b in c.items() if b), key=lambda z: -z[1])[:40])
            cache['nat'][k] = today
        if n and cache['nat'].get(f'{h}|{last_y}') == today and last_y in years: write_raw(nat, reg); save_cache()
    write_raw(nat, reg); save_cache()
    print(f'  전국 {n}번 받음, 마지막 달 {max((k[0] for k in nat), default="-")}')
    # 2) 시군구
    sc = sc or cache.get('scan') or {}
    if rescan or not sc:
        sc = scan(['2021-06', '2025-06', T.ym_add(lm, -1)])
        if not any(sc.values()): raise Stop('코드 훑기에서 한 곳도 안 나옴')
        cache['scan'] = sc; save_cache()
    want = {}
    for x in cfg['companies']:
        if x.get('hide'): continue
        for s in x['sgg']:
            if s == '전국': continue
            for h in x['hs']: want.setdefault(h, set()).add(s)
    n = 0; fails = []
    for h, ss in want.items():
        codes = {}
        for s in ss:
            for c in codes_for(s, sc): codes.setdefault(c, set()).add(s)
        for y in range(START_Y, last_y + 1):
            todo = [s for s in ss if y in years or (h, s) not in have_r]
            k = f'{h}|{y}|' + ','.join(sorted(ss))
            if not todo or cache['reg'].get(k) == today: continue
            acc = {}; bad = False
            for c, tg in codes.items():
                by = {}
                try: got = region(h, c, *span(y))
                except RuntimeError as e:          # 한 번 못 받은 것은 적어 두고 넘어감 → 다음 날 auto()가 다시 받음
                    print(f'    ⚠ 못 받음 {h} {c} {y}: {str(e)[:120]}'); fails.append(f'{h}|{c}|{y}'); bad = True; continue
                for m, name, e, w in got:
                    for s in tg:
                        if match(s, name, c in CODE[s.split(' ')[0]] or c not in {z for v in CODE.values() for z in v}):
                            a = by.setdefault((m, h, s), {}); b = a.get(name, (0, 0)); a[name] = (b[0] + e, b[1] + w)
                n += 1
                for key, names in by.items():      # 같은 코드 안 여러 구(창원 의창·성산…)는 더하고, 옛·새 코드끼리는 큰 쪽
                    v = (sum(a for a, _ in names.values()), sum(b for _, b in names.values()))
                    if v[0] > acc.get(key, (0, 0))[0]: acc[key] = v
            for key, v in acc.items(): reg[key] = v
            if not bad: cache['reg'][k] = today
        if n: write_raw(nat, reg); save_cache()
    print(f'  시군구 {n}번 받음, {len(reg)}줄')
    lacks = [(h, s) for h, ss in want.items() for s in ss if not any(k[1] == h and k[2] == s for k in reg)]
    if lacks: print('  ⚠ 한 번도 안 나온 지역·품목:', lacks)
    write_raw(nat, reg); save_cache()
    last = max(k[0] for k in nat)
    if reg: last = min(last, max(k[0] for k in reg))
    d = build(cfg, nat, reg, cache['ctry'], last, sc); d['fails'] = fails
    if fails: print(f'  ⚠ 못 받은 것 {len(fails)}개 — 다음 10:40에 다시 받음')
    for c in d['companies']:
        print(f"  {c['n']}: {last} {(c['e'][-1] or 0) / 1e6:.1f}백만$ · 전국 비중 {c['share']}% · 매출과 상관 {c['r']}({c['rn']}분기)")
    files = raw_files(nat, reg) + [(REL + 'export.json', json.dumps(d, ensure_ascii=False, separators=(',', ':'))),
                                   (REL + 'sido_scan.json', json.dumps(sc, ensure_ascii=False, indent=0))]
    for c in d['check']:
        print(f"  [확인 중] {c['n']}: {last} {(c['e'][-1] or 0) / 1e6:.1f}백만$ · 전국 비중 {c['share']}% · 매출과 상관 {c['r']}({c['rn']}분기)")
    T.save_push(files, f'auto: 수출 통계 {last}', dry)
    print('✅ 수출 통계 끝 —', last)


def raw_files(nat, reg):
    return [(REL + 'nation.csv', T.to_csv(['월', 'HS', '수출금액($)', '수출중량(kg)'], [[m, h, f'{e:.0f}', f'{w:.0f}'] for (m, h), (e, w) in sorted(nat.items())])),
            (REL + 'region.csv', T.to_csv(['월', 'HS', '시군구', '수출금액($)', '수출중량(kg)'], [[m, h, s, f'{e:.0f}', f'{w:.0f}'] for (m, h, s), (e, w) in sorted(reg.items())]))]


def write_raw(nat, reg):
    """중간 저장(끊겨도 이어 받게) — push는 끝에서 한 번. 레포 폴더를 더럽히지 않게 상태 폴더에"""
    os.makedirs(LIVE, exist_ok=True)
    for rel, t in raw_files(nat, reg):
        open(os.path.join(LIVE, 'export_' + os.path.basename(rel)), 'w', encoding='utf-8').write(t)


_rd = rd
def rd(rel):
    """중간 저장이 있으면 레포 판보다 줄이 많은 쪽"""
    a = _rd(rel); p = os.path.join(LIVE, 'export_' + rel)
    if os.path.exists(p):
        b = list(csv.reader(open(p, encoding='utf-8-sig')))[1:]
        if len(b) > len(a): return b
    return a


# ── 10일 속보 ──
TEN = {'item': ('prlstMmUtPrviExpAcrs/getPrlstMmUtPrviExpAcrs', ['전체', '반도체', '철강제품', '승용차', '석유제품', '무선통신기기', '선박', '자동차부품', '컴퓨터 주변기기', '정밀기기', '가전제품']),
       'cnty': ('cntyMmUtPrviExpAcrs/getCntyMmUtPrviExpAcrs', ['전체', '중국', '미국', '유럽연합', '베트남', '홍콩', '일본', '대만', '인도', '싱가포르', '말레이시아'])}
# 2026-12 한 달, 억 달러 (토큰포스트 2027-01-01 기사) — 잠정치가 확정으로 바뀌어도 들어오게 ±5%
TEN_CHECK = {'item': {'전체': 1412.98, '반도체': 746.16, '컴퓨터 주변기기': 108, '석유제품': 64.7, '승용차': 58.5, '철강제품': 47.3},
             'cnty': {'전체': 1412.98, '미국': 324.44, '중국': 319.81, '대만': 144, '베트남': 108, '유럽연합': 94.4, '홍콩': 70.1}}
TEN_START = '2022-01'
# 일요일이 아닌 공휴일(파이썬 holidays 목록) — 조업일수 어림용(평일 1 · 토 0.5 · 일·공휴일 0)
HOL = set(('2022-01-01 2022-01-31 2022-02-01 2022-02-02 2022-03-01 2022-03-09 2022-05-05 2022-06-01 2022-06-06 2022-08-15 '
            '2022-09-09 2022-09-10 2022-09-12 2022-10-03 2022-10-10 2023-01-21 2023-01-23 2023-01-24 2023-03-01 2023-05-05 '
            '2023-05-27 2023-05-29 2023-06-06 2023-08-15 2023-09-28 2023-09-29 2023-09-30 2023-10-02 2023-10-03 2023-10-09 '
            '2023-12-25 2024-01-01 2024-02-09 2024-02-10 2024-02-12 2024-03-01 2024-04-10 2024-05-06 2024-05-15 2024-06-06 '
            '2024-08-15 2024-09-16 2024-09-17 2024-09-18 2024-10-01 2024-10-03 2024-10-09 2024-12-25 2025-01-01 2025-01-27 '
            '2025-01-28 2025-01-29 2025-01-30 2025-03-01 2025-03-03 2025-05-05 2025-05-06 2025-06-03 2025-06-06 2025-08-15 '
            '2025-10-03 2025-10-06 2025-10-07 2025-10-08 2025-10-09 2025-12-25 2026-01-01 2026-02-16 2026-02-17 2026-02-18 '
            '2026-03-02 2026-05-01 2026-05-05 2026-05-25 2026-06-03 2026-06-06 2026-07-17 2026-08-15 2026-08-17 2026-09-24 '
            '2026-09-25 2026-09-26 2026-10-03 2026-10-05 2026-10-09 2026-12-25 2027-01-01 2027-02-06 2027-02-08 2027-02-09 '
            '2027-03-01 2027-05-01 2027-05-03 2027-05-05 2027-05-13 2027-07-17 2027-07-19 2027-08-16 2027-09-14 2027-09-15 '
            '2027-09-16 2027-10-04 2027-10-09 2027-10-11 2027-12-25 2027-12-27 ').split())


def workdays(ym, end):
    y, m = int(ym[:4]), int(ym[5:]); n = 0.0
    for k in range(1, end + 1):
        d = date(y, m, k)
        if d.isoformat() in HOL or d.weekday() == 6: continue
        n += 0.5 if d.weekday() == 5 else 1
    return n


def ten_month(kind, ym):
    """→ {'10': [11칸 천 달러], '20': […], 'm': […]}"""
    op, names = TEN[kind]; k = ym.replace('-', '')
    items = parse(get('https://apis.data.go.kr/1220000/' + op, {'strtYymm': k, 'endYymm': k})); out = {}
    for it in items:
        amt = sorted(t for t in it if re.search(r'amt\d\d$', t, re.I))
        per = [m.group(1) for t, v in it.items() if re.search('dt|prd|priod', t, re.I) for m in [re.match(r'^\s*0?1\D*(10|20|28|29|30|31)\D*$', v or '')] if m]
        if len(amt) != len(names) or not per: raise Stop(f'10일 속보 응답 모양이 다름({kind}): ' + json.dumps(it, ensure_ascii=False)[:600])
        v = [num(it[t]) for t in amt]
        if v[0] <= 0: continue
        out['m' if int(per[0]) > 20 else per[0]] = v
    return out


def ten_expect(d):
    ym = d.strftime('%Y-%m')
    return (ym, '20') if d.day >= 21 else (ym, '10') if d.day >= 11 else (T.ym_add(ym, -1), 'm')


def ten_run(dry=False):
    import calendar
    p = os.path.join(T.PRIV, REL + 'tenday.json'); d = jload(p, None); t = date.today(); ey, ek = ten_expect(t)
    if d and ek in d['item'].get(ey, {}) and ek in d['cnty'].get(ey, {}) and t.day != 16: print(f'  10일 속보: {ey} {ek} 이미 있음'); return
    new = d is None
    if new: d = {'names': {k: v[1] for k, v in TEN.items()}, 'item': {}, 'cnty': {}}
    months = []; m = TEN_START if new else T.ym_add(ey, -2)
    while m <= ey: months.append(m); m = T.ym_add(m, 1)
    for kind in TEN:
        for m in months:
            r = ten_month(kind, m)
            if r: d[kind].setdefault(m, {}).update(r)
    if new:
        for kind, c in TEN_CHECK.items():
            v = d[kind].get('2026-12', {}).get('m')
            if not v: raise Stop(f'10일 속보 {kind}: 대조할 2026-12 한 달 값이 아직 없음')
            now = {n: round(v[TEN[kind][1].index(n)] / 1e5, 1) for n in c}
            bad = [n for n, x in c.items() if abs(now[n] / x - 1) > 0.05]
            print(f'  10일 속보 대조 {kind}: ' + (f'안 맞음 {bad}' if bad else f'기사 {len(c)}개와 모두 맞음') + f' — 받은 값 {now}')
            if bad: raise Stop('10일 속보 칸 순서가 기사와 안 맞음 — 저장 안 함')
    ms = sorted(set(d['item']) & set(d['cnty'])); got = ek in d['item'].get(ey, {}) and ek in d['cnty'].get(ey, {})
    d['wd'] = {m: {'10': workdays(m, 10), '20': workdays(m, 20), 'm': workdays(m, calendar.monthrange(int(m[:4]), int(m[5:]))[1])} for m in ms}
    lm = ms[-1]; lk = [k for k in ('m', '20', '10') if k in d['item'][lm]][0]
    d['last'] = [lm, lk]; d['updated'] = datetime.now().strftime('%Y-%m-%d %H:%M')
    print(f'  10일 속보: 달 {len(ms)}개, 마지막 {lm} {lk} 전체 {d["item"][lm][lk][0] / 1e5:.1f}억 달러' + ('' if got else f' ({ey} {ek}은 아직 안 나옴)'))
    if got or new: T.save_push([(REL + 'tenday.json', json.dumps(d, ensure_ascii=False, separators=(',', ':')))], f'auto: 수출 10일 속보 {lm} {lk}', dry)


def ten_safe(dry=False):
    try: ten_run(dry); return True
    except (Stop, RuntimeError) as e: print('  ❌ 10일 속보:', type(e).__name__, str(e)[:900]); return False


def where(dry=False):
    """회사 목록에 쓰는 품목마다 최근 석 달 수출이 어느 시군구로 신고됐나(상위 20) → where.json
    공장이 아니라 본사 주소로 신고하는 회사가 있어서(189 한국타이어 등) 지역을 고를 때 봄. 없는 품목만 받음"""
    p = os.path.join(T.PRIV, REL + 'where.json'); d = jload(p, {}); cfg = jload(os.path.join(T.PRIV, REL + 'config.json'), {})
    last = (jload(os.path.join(T.PRIV, REL + 'export.json'), {}) or {}).get('last')
    hs = [h for h in dict.fromkeys(h for x in cfg.get('companies', []) + cfg.get('candidates', []) for h in x['hs']) if h not in d]
    if not last or not hs: return
    print(f'  품목별 신고 지역 훑기: {len(hs)}개'); y0 = T.ym_add(last, -2)
    for h in hs:
        t = {}
        try:
            for c in (11, 12, 26, 27, 28, 29, 30, 31, 36, 41, 43, 44, 46, 47, 48, 50, 51, 52):
                for m, r, e, w in region(h, str(c), y0.replace('-', ''), last.replace('-', '')): t[r] = t.get(r, 0) + e
        except RuntimeError as e: print(f'    ⚠ {h}: {str(e)[:100]}'); continue
        d[h] = {'기간': f'{y0}~{last}', '합계$': round(sum(t.values())), '상위': [[r, round(v)] for r, v in sorted(t.items(), key=lambda z: -z[1])[:20] if v]}
        print(f"    {h} 전체 {d[h]['합계$'] / 1e6:.0f}백만$: " + ' · '.join(f'{r} {v / 1e6:.0f}' for r, v in d[h]['상위'][:5]), flush=True)
    T.save_push([(REL + 'where.json', json.dumps(d, ensure_ascii=False, indent=0))], 'auto: 수출 품목별 신고 지역', dry)


def full(rescan=False, dry=False):
    """처음부터 전부. 기사로 아는 값(2026-03 밀양 라면 5,150.6만 달러)으로 칸·단위를 먼저 검산 — 안 맞으면 저장하지 않음"""
    rows = region('190230', '48', '202603', '202603')
    v = sum(r[2] for r in rows if '밀양' in r[1]); print(f'  검산: 2026-03 밀양 라면 {v:,.0f}달러 (기사 51,506,000)', flush=True)
    if not 46e6 < v < 57e6: raise Stop('검산이 안 맞음 — 칸·단위를 볼 것. 견본 ' + json.dumps(rows[:8], ensure_ascii=False))
    run(set(range(START_Y, int(T.ym_add(date.today().strftime('%Y-%m'), -1)[:4]) + 1)), rescan, dry)


STATE = os.path.expanduser(os.environ.get('SF_STATE_DIR', '~/sf_state') + '/export_stats.json')


def auto():
    """매일 10:40. 문제없이 끝난 날만 ~/sf_state/export_stats.json을 새로 씀 → 헬스체크(21:30)가 오래되면 봇3으로 알림.
    문제 = 오류로 끝남 · 못 받은 것이 남음 · 10일 속보가 발표 뒤 사흘 넘게 빔 · 지난달 숫자가 19일까지 안 들어옴"""
    print(f'── 수출 통계 {datetime.now():%Y-%m-%d %H:%M}')
    bad = []
    if not ten_safe(): bad.append('10일 속보 오류')
    try: where()
    except (Stop, RuntimeError) as e: bad.append('신고 지역 훑기 ' + str(e)[:200])
    try: monthly()
    except (Exception, SystemExit) as e: bad.append(f'월별 {type(e).__name__} {str(e)[:300]}')
    t = date.today(); d = jload(os.path.join(T.PRIV, REL + 'export.json'), {}) or {}; n = jload(os.path.join(T.PRIV, REL + 'tenday.json'), {}) or {}
    ey, ek = ten_expect(date.fromordinal(t.toordinal() - 3)); lm = T.ym_add(t.strftime('%Y-%m'), -1)
    if any(ek not in n.get(k, {}).get(ey, {}) for k in TEN): bad.append(f'10일 속보 {ey} {ek} 늦음')
    if d.get('last', '') < (lm if t.day >= 19 else T.ym_add(lm, -1)): bad.append(f"월별 자료 늦음(마지막 {d.get('last')})")
    if d.get('fails'): bad.append(f"못 받은 것 {len(d['fails'])}개")
    if bad: print('  ❌ 수출 통계 문제:', ' / '.join(bad)); return
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    json.dump({'updated': datetime.now().strftime('%Y-%m-%d %H:%M'), 'last': d.get('last'), 'ten': n.get('last')}, open(STATE, 'w', encoding='utf-8'), ensure_ascii=False)
    print('  상태 정상 기록')


def monthly():
    lm = T.ym_add(date.today().strftime('%Y-%m'), -1)
    d = jload(os.path.join(T.PRIV, REL + 'export.json'), None)
    if d is None: print('  첫 채우기가 안 끝남 — 이어서 전부 받음'); return full()
    if d.get('fails'): print('  지난번에 못 받은 것이 있어 다시 받음'); return full()
    cfg = jload(os.path.join(T.PRIV, REL + 'config.json'), {}); co = [x for x in cfg.get('companies', []) if not x.get('hide')]
    hn = {r[1] for r in rd('nation.csv')}; hr = {(r[1], r[2]) for r in rd('region.csv')}
    new = [h for x in cfg.get('items', []) + co for h in x['hs'] if h not in hn] + [f'{h} {s}' for x in co for s in x['sgg'] if s != '전국' and not any((k, s) in hr for k in x['hs']) for h in x['hs'][:1]]
    if new: print(f'  새로 넣은 품목·지역 {len(new)}개를 과거까지 채움: {new[:30]}'); run(set(), False, False); d = jload(os.path.join(T.PRIV, REL + 'export.json'), d)
    if d['last'] >= lm and date.today().day not in (16, 17): print(f'  {lm} 이미 있음 — 안 받음'); return
    y = int(lm[:4])
    out, _ = nation('401110', lm.replace('-', ''), lm.replace('-', ''))
    if not out.get(lm) or not out[lm][0]: print(f'  {lm} 아직 안 나옴'); return
    run({y} | ({y - 1} if int(lm[5:]) <= 2 else set()), False, False)


def main():
    ap = argparse.ArgumentParser()
    for k in ('probe', 'auto', 'dry', 'rescan', 'ten'): ap.add_argument('--' + k, action='store_true')
    a = ap.parse_args()
    if not os.environ.get('DATA_GO_KR_KEY'): sys.exit('❌ DATA_GO_KR_KEY 없음 — . ~/.env_secrets 먼저')
    try:
        if a.auto: return auto()
        if a.ten: return ten_run(a.dry)
        print(f'── 수출 통계 {datetime.now():%Y-%m-%d %H:%M} {"시험" if a.probe else "전부 받기"}')
        if not a.probe: ten_safe(a.dry)
        if a.probe:
            it = region('190230', '48', '202603', '202603', raw=True)
            print(f'  경남 라면 2026-03 {len(it)}줄:', json.dumps(it[:40], ensure_ascii=False)); print('  칸:', find_cols(it)); return
        full(a.rescan, a.dry)
    except (Stop, RuntimeError) as e:      # 받은 데까지는 상태 폴더에 있음 — 같은 명령을 다시 치면 이어 받음
        print('❌ 멈춤:', type(e).__name__, str(e)[:900]); sys.exit(1)


if __name__ == '__main__':
    main()
