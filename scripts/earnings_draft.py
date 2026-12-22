#!/usr/bin/env python3
"""
(172) 실적 초안 — 잠정실적 공시 숫자 + 증권사 추정 비교
=====================================================
dart_alert.py가 잠정실적 공시를 읽을 때 부름(따로 크론 없음). 저녁 19:10 묶음 때도 한 번 다시 만듦(추정치가 바뀐 것 반영).

만드는 파일 (sf-private data/live/ — VM 자동만, 사람이 안 고침)
  earnings_draft.csv  공시에서 뽑은 숫자 그대로(억원). 「대조」 = 공시 안의 직전 분기·전년 값이 우리 DART 자료(data/kr)와 같은지
                      (맞음 / 조금 다름 = 재작성 가능 / 다름 = 단위를 잘못 읽은 것으로 보임, 비교·채점에 안 씀 / - = 별도 기준이라 대조 못 함)
  earnings.json       종목별 이번 분기 추정 모음 + 발표되면 실제·오차 → 🔒 시뮬레이터 「실적 초안」 칸·적중 성적표가 읽음
  hits_draft.csv      채점 초안(hits.csv와 같은 칸) — 종목 채팅이 보고 data/broker_track/hits.csv에 옮김
원본 csv(각 종목 폴더·hits.csv)는 종목 채팅 담당이라 여기서 절대 안 고침.

손으로: python3 scripts/earnings_draft.py            # earnings.json·hits_draft.csv만 다시(DART 안 부름, push 안 함)
새 종목 추정 csv가 생기면 est_rows()에 한 덩어리 추가.
"""
import os, re, csv, json, statistics, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
PRIV = os.path.expanduser(os.environ.get('SF_PRIVATE_DIR', '~/sf-private'))
KR = os.environ.get('SF_KR_DIR', os.path.join(HERE, '..', 'data', 'kr'))
DRAFT = 'data/live/earnings_draft.csv'
OUT = 'data/live/earnings.json'
HITS = 'data/live/hits_draft.csv'
D_HEAD = ['접수일', '종목코드', '종목', '기간', '기준', '항목', '값_억원', '직전분기_억원', '전년동기_억원', '대조', '제목', '접수번호']
H_HEAD = ['종목', '기간', '항목', '실제값_억원', '실제발표일', '증권사', '애널리스트', '추정일', '발표까지_일', '추정값_억원', '오차_%', '원문', '비고']
CODE = {'현대건설': '000720', '현대제철': '004020', '한국타이어': '161390', '셀트리온': '068270', '대한항공': '003490',
        'IPARK현대산업개발': '294870', 'HDC': '012630', '팬오션': '028670', '롯데정밀화학': '004000'}
ALIAS = {'한국투자': '한투', '한국투자증권': '한투', '하이': 'iM'}


# ── 기간 ──
def q_of(d):
    return '%dQ%02d' % ((d.month - 1) // 3 + 1, d.year % 100)


def shift(p, n):
    k = int(p[2:]) * 4 + int(p[0]) - 1 + n
    return '%dQ%02d' % (k % 4 + 1, k // 4)


def ended(p, d):
    """그날 전에 끝난 분기인가"""
    return (int(p[2:]), int(p[0])) < (d.year % 100, (d.month - 1) // 3 + 1)


def target(today):
    """지금 볼 분기 — 분기 시작 50일 뒤부터 그 분기(그 전엔 앞 분기 발표철)"""
    return q_of(today - datetime.timedelta(days=50))


def period_of(rows, rcept):
    """공시 표 머리글에서 기간. 머리글에 없으면 접수일 직전 분기. 아직 안 끝난 기간(월별 실적 등)이면 None."""
    head = []
    for r in rows:
        if re.sub(r'\s+', '', r[0]).startswith('매출액'):
            break
        head += r
    t = ' '.join(head)
    for rx, y, q in ((r"'?(?:20)?(\d{2})\s*[.년]\s*([1-4])\s*(?:Q|분기)", 1, 2), (r"([1-4])\s*Q\s*'?(?:20)?(\d{2})\b", 2, 1)):
        m = re.search(rx, t)
        if m:
            p = '%sQ%s' % (m.group(q), m.group(y))
            return p if ended(p, rcept) else None
    # 「2026.10.01 ~ 2026.12.31」「2026-10 ~ 2026-12」 — 끝 달로 봄. 한 달짜리(월별 실적)는 뺌
    m = re.search(r"20(\d{2})\s*[.\-년/]\s*(\d{1,2})[^~]{0,8}~\s*(?:20(\d{2})\s*[.\-년/]\s*)?(\d{1,2})", t)
    if m and 1 <= int(m.group(4)) <= 12:
        if int(m.group(2)) == int(m.group(4)):
            return None
        p = '%dQ%s' % ((int(m.group(4)) - 1) // 3 + 1, m.group(3) or m.group(1))
        return p if ended(p, rcept) else None
    return shift(q_of(rcept), -1)


# ── 우리 DART 자료(연결, 억원) ──
_kr = {}


def kr_file(name):
    if name not in _kr:
        try:
            with open(os.path.join(KR, name + '.json'), encoding='utf-8') as f:
                d = json.load(f)
            L = d.get('stocks') or d.get('data') or []
            _kr[name] = {str(x['code']): x for x in (L if isinstance(L, list) else L.values())}
        except Exception:
            _kr[name] = {}
    return _kr[name]


def actual(code, p, key='op'):
    """분기 값. 4분기는 연간 − 1~3분기(하나라도 없으면 None)."""
    y, q = 2000 + int(p[2:]), int(p[0])
    if q < 4:
        return (kr_file('%d-q%d' % (y, q)).get(code) or {}).get(key)
    v = [(kr_file(n).get(code) or {}).get(key) for n in ['%d-annual' % y] + ['%d-q%d' % (y, i) for i in (1, 2, 3)]]
    return None if None in v else v[0] - v[1] - v[2] - v[3]


# ── 읽기·쓰기 ──
def rows(rel):
    p = os.path.join(PRIV, rel)
    if not os.path.exists(p):
        return []
    with open(p, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def write_csv(rel, head, data):
    p = os.path.join(PRIV, rel)
    with open(p + '.tmp', 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, head, lineterminator='\n'); w.writeheader(); w.writerows(data)
    os.replace(p + '.tmp', p)


def f1(s):
    m = re.fullmatch(r'\s*(-?[\d,]+(?:\.\d+)?)\s*', str(s or ''))
    return float(m.group(1).replace(',', '')) if m else None


def fmt(v):
    return ('%.1f' % v).rstrip('0').rstrip('.')


def split(h):
    """「유진(이재일)」 → 유진, 이재일"""
    m = re.match(r'\s*([^()]+?)\s*(?:\((.+)\))?\s*$', h or '')
    b, a = (m.group(1), m.group(2) or '') if m else (h, '')
    return ALIAS.get(b, b), a


def est_rows():
    """모든 종목 추정치(영업이익, 억원) → [{st, p, basis, br, an, d, v, lo, hi, own}]"""
    out = []

    def add(st, p, basis, br, an, d, v, own=False, lo=None, hi=None, memo=''):
        p = (p or '').rstrip('E')
        if re.fullmatch(r'[1-4]Q\d\d', p) and (v is not None or lo is not None):
            out.append(dict(st=st, p=p, basis=basis, br=br, an=an, d=d, v=v, own=own, lo=lo, hi=hi, memo=memo))
    for r in rows('data/hd-enc/hd_enc_estimates.csv'):
        if r['항목'] == '연결OP' and r['단위'] == '억원':
            b, a = split(r['하우스']); add('현대건설', r['연도'], '연결', b, a, r['날짜'], f1(r['값']))
    for r in rows('data/hankook-tire/ht_estimates.csv'):
        if r['항목'] == '연결OP':
            b, a = split(r['하우스'])
            if 'Claude' in a:
                m = re.match(r'(-?[\d,]+)\s*~\s*(-?[\d,]+)', r['값(억원)'])
                if m:
                    add('한국타이어', r['기간'], '연결', '내 모델', '', r['기준일'], None, True, f1(m.group(1)), f1(m.group(2)))
            else:
                add('한국타이어', r['기간'], '연결', b, a, r['기준일'], f1(r['값(억원)']))
    for r in rows('data/hdc-ipark/estimates.csv'):
        if r['항목'] == '영업이익' and r['단위'] == '억원':
            b, a = split(r['하우스']); con = b.startswith('컨센서스')
            add({'현산': 'IPARK현대산업개발'}.get(r['종목'], r['종목']), r['기간'], '연결', '컨센서스' if con else b, '' if con else a, r['기준일'], f1(r['값']))
    for r in rows('data/celltrion/estimates.csv'):
        add('셀트리온', r['연도'], '연결', ALIAS.get(r['증권사'], r['증권사']), r['애널리스트'], r['날짜'], f1(r['영업이익_억원']))
    for r in rows('data/hdsteel/broker_est.csv'):
        v = f1(r['4Q26E 연결OP(십억원)'])
        if v is not None and r['기준'] != '참고':
            add('현대제철', '4Q26', '연결', r['증권사'], r['애널리스트'], r['발간일'], v * 10)
    # (팬오션 004·롯데정밀화학 002 요청, 172) 한 줄 = 리포트 × 기간, 기간 빈 줄은 목표주가만. 4분기 줄이 없는 곳은 3분기 실적 뒤 연간 추정 − 1~3분기 실제로 역산. 같은 칸의 csv를 쓰는 종목은 이 목록에 한 줄
    for st, path in (('팬오션', 'data/pan-ocean/estimates.csv'), ('롯데정밀화학', 'data/lotte-finechem/estimates.csv')):
        est = rows(path)
        has = {(r['증권사'], r['기간'].rstrip('E')) for r in est}
        for r in est:
            b, v, m = ALIAS.get(r['증권사'], r['증권사']), f1(r['영업이익_억원']), re.fullmatch(r'20(\d\d)E', r['기간'])
            if m and v is not None:
                y = m.group(1); q3 = released(st, '3Q' + y); a = [actual(CODE[st], '%dQ%s' % (i, y)) for i in (1, 2, 3)]
                if q3 and r['날짜'] >= q3 and None not in a and (r['증권사'], '4Q' + y) not in has:
                    add(st, '4Q' + y, '연결', b, r['애널리스트'], r['날짜'], v - sum(a), memo='연간 추정 − 1~3분기 역산')
            else:
                add(st, r['기간'], '연결', b, r['애널리스트'], r['날짜'], v)
    q = rows('data/kal/kal_qest.csv')
    for r in q:
        if r['구분'] == '셀사이드' and r['단위'] == '억원':
            b, a = split(r['항목']); add('대한항공', r['분기'], '별도', b, a, r['기준일'], f1(r['값']))
        elif r['항목'] == '점추정 합계':
            add('대한항공', r['분기'], '별도', '내 모델', '', r['기준일'], f1(r['값']), True, memo='합병 일회성 제외')
    for r in rows('data/broker_track/hits.csv'):     # 지난 분기 비교용(이미 채점된 추정)
        if r['항목'] == '영업이익(연결)' and '채점 제외' not in r['비고'] and r['추정일']:
            add(r['종목'], r['기간'], '연결', ALIAS.get(r['증권사'], r['증권사']), r['애널리스트'], r['추정일'], f1(r['추정값_억원']))
    return out


def released(st, p):
    """그 분기 실적 발표일 (hits.csv → 없으면 초안의 접수일)"""
    d = [r['실제발표일'] for r in rows('data/broker_track/hits.csv') if r['종목'] == st and r['기간'] == p]
    d = d or [r['접수일'] for r in rows(DRAFT) if r['종목코드'] == CODE.get(st) and r['기간'] == p]
    return min(d) if d else ''


def drafts():
    """(코드, 기간, 기준) → {항목: 줄}. 정정 공시가 있으면 늦은 접수번호가 이김."""
    out = {}
    for r in sorted(rows(DRAFT), key=lambda r: r['접수번호']):
        out.setdefault((r['종목코드'], r['기간'], r['기준']), {})[r['항목']] = r
    return out


def first_date(code, p, basis):
    d = [r['접수일'] for r in rows(DRAFT) if (r['종목코드'], r['기간'], r['기준']) == (code, p, basis)]
    return min(d) if d else ''


def compare(st, code, p, E, D):
    """한 종목·한 분기: 추정 모음 + (발표됐으면) 실제·오차. 추정도 공시도 없으면 None."""
    mine = [e for e in E if e['st'] == st and e['p'] == p]
    basis = mine[0]['basis'] if mine else '연결' if (code, p, '연결') in D else '별도'
    dr = D.get((code, p, basis)) or {}
    if not mine and not dr:
        return None
    day = first_date(code, p, basis) if dr else ''
    if day:
        mine = [e for e in mine if e['d'] < day]     # 발표 뒤에 낸 값은 예측이 아님
    prev_day = released(st, shift(p, -1))
    last = {}
    for e in sorted(mine, key=lambda e: e['d']):
        last[e['br']] = e
    bad = bool(dr) and next(iter(dr.values()))['대조'] == '다름'      # 단위를 잘못 읽은 것으로 보임 → 비교에 안 씀
    act = f1(dr['영업이익']['값_억원']) if '영업이익' in dr and not bad else None
    ests = []
    for e in last.values():
        x = {k: e[k] for k in ('br', 'an', 'd', 'v', 'lo', 'hi', 'memo') if e[k] not in (None, '')}
        x['kind'] = 'own' if e['own'] else 'con' if e['br'] == '컨센서스' else 'old' if prev_day and e['d'] < prev_day else 'new'
        if act and e['v'] is not None:
            x['err'] = round((e['v'] - act) / abs(act) * 100, 1)
        ests.append(x)
    use = [x['v'] for x in ests if x['kind'] == 'new'] or [x['v'] for x in ests if x['kind'] == 'old']
    o = {'st': st, 'code': code, 'p': p, 'basis': basis, 'ests': sorted(ests, key=lambda x: -(x.get('v') or 0)),
         'n': len(use), 'only_old': bool(use) and not any(x['kind'] == 'new' for x in ests), 'med': round(statistics.median(use)) if use else None,
         'min': min(use) if use else None, 'max': max(use) if use else None}
    if basis == '연결':
        o['prev'], o['yoy'] = actual(code, shift(p, -1)), actual(code, shift(p, -4))
    elif code == '003490':
        k = {r['분기']: f1(r.get('KE_별도OP(억원)')) for r in rows('data/kal/kal_quarterly.csv')}
        o['prev'], o['yoy'] = k.get(shift(p, -1)), k.get(shift(p, -4))
    if dr:
        any_ = next(iter(dr.values()))
        o['act'] = {'day': day, 'no': any_['접수번호'], 'check': any_['대조'],
                    'items': [{'k': k, 'v': f1(r['값_억원']), 'prev': f1(r['직전분기_억원']), 'yoy': f1(r['전년동기_억원'])} for k, r in dr.items()]}
        if act is not None and o['med']:
            o['gap'] = round((act - o['med']) / abs(o['med']) * 100, 1)
    return o


def build(today=None):
    today = today or datetime.date.fromisoformat(os.environ.get('SF_TODAY') or datetime.date.today().isoformat())
    try:
        with open(os.path.join(PRIV, 'data/live/watch.json'), encoding='utf-8') as f:
            w = json.load(f)
    except Exception:
        w = {}
    names = dict(w.get('names') or {}); names.update(w.get('disclosure_extra') or {})
    back = {v: k for k, v in CODE.items()}
    codes = list(CODE.values()) + [c for c in names if c not in back]
    E, D, p = est_rows(), drafts(), target(today)
    cur = [compare(back.get(c, names.get(c, c)), c, p, E, D) for c in codes]
    old = [compare(back.get(c, names.get(c, c)), c, shift(p, -1), E, D) for c in codes]
    d = {'_설명': 'earnings_draft.py(172)가 만듦. 단위 억원. ests.kind: new=앞 분기 실적 뒤 추정, old=그 전 추정, con=컨센서스, own=내 모델. med·min·max는 new만(없으면 old). gap = 실제가 가운데값보다 몇 %',
         'updated': datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).strftime('%Y-%m-%d %H:%M'), 'period': p, 'last_period': shift(p, -1),
         'cur': [x for x in cur if x], 'last': [x for x in old if x and x.get('act')]}
    path = os.path.join(PRIV, OUT)
    try:                                              # 내용이 그대로면 만든 시각도 그대로(날마다 헛 push 안 하게)
        with open(path, encoding='utf-8') as f:
            was = json.load(f)
        if dict(was, updated='') == json.loads(json.dumps(dict(d, updated=''))):
            d['updated'] = was['updated']
    except Exception:
        pass
    with open(path + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(path + '.tmp', path)
    # 채점 초안 — 이미 hits.csv에 있는 (종목·기간)은 뺌
    done = {(r['종목'], r['기간']) for r in rows('data/broker_track/hits.csv')}
    H = []
    for x in d['cur'] + d['last']:
        a = next((i['v'] for i in (x.get('act') or {}).get('items', []) if i['k'] == '영업이익'), None)
        if not a or x['act']['check'] == '다름' or (x['st'], x['p']) in done:
            continue
        for e in x['ests']:
            if e['kind'] != 'own' and 'v' in e:
                n = (datetime.date.fromisoformat(x['act']['day']) - datetime.date.fromisoformat(e['d'])).days
                H.append(dict(zip(H_HEAD, [x['st'], x['p'], '영업이익(%s)' % x['basis'], fmt(a), x['act']['day'], e['br'], e.get('an', ''), e['d'], n, fmt(e['v']), e['err'], '', '잠정; 자동 초안' + ('; ' + e['memo'] if e.get('memo') else '')])))
    write_csv(HITS, H_HEAD, H)
    return d


def add(code, name, title, rcept_no, rcept_day, tbl, items):
    """공시 한 건 → earnings_draft.csv. items = [(항목, 이번, 직전, 전년)] 원 단위. 넣은 줄 목록(이미 있거나 기간을 모르면 [])."""
    day = datetime.date(int(rcept_day[:4]), int(rcept_day[4:6]), int(rcept_day[6:8]))
    p = period_of(tbl, day)
    have = rows(DRAFT)
    if not p or not items or any(r['접수번호'] == rcept_no for r in have):
        return []
    basis = '연결' if '연결' in title else '별도'
    eok = lambda v: '' if v is None else fmt(v / 1e8)
    chk = '-'
    if basis == '연결':                               # 공시 속 직전 분기·전년 값이 우리 자료와 같은가 = 단위·칸을 바로 읽었나
        got = {i[0]: i for i in items}

        def pairs(k, key):
            i = got.get(k)
            L = [(v / 1e8, actual(code, shift(p, n), key)) for v, n in ((i[2], -1), (i[3], -4)) if v is not None] if i else []
            return [(x, y) for x, y in L if y]
        op, rev = pairs('영업이익', 'op'), pairs('매출액', 'revenue')
        if op and all(abs(x - y) <= max(5, abs(y) * .01) for x, y in op):
            chk = '맞음'
        elif rev:                                     # 재작성(합병·회계기준 변경)이면 조금만 다름, 단위를 잘못 읽었으면 10배씩 다름
            chk = '조금 다름' if all(.3 < x / y < 3 for x, y in rev) else '다름'
        elif op:
            chk = '조금 다름' if all(.2 < x / y < 5 for x, y in op) else '다름'
    new = [dict(zip(D_HEAD, [day.isoformat(), code, name, p, basis, k, eok(a), eok(b), eok(c), chk, title, rcept_no])) for k, a, b, c in items]
    write_csv(DRAFT, D_HEAD, sorted(have + new, key=lambda r: r['접수번호']))
    return new


def line(d, code, p):
    """DM 한 줄: 증권사 가운데값과 비교 + 가장 가까운 곳"""
    x = next((x for x in d['cur'] + d['last'] if x['code'] == code and x['p'] == p and x.get('act')), None)
    if not x or x.get('gap') is None:
        return ''
    g = x['gap']
    s = '증권사 %d곳%s %s억원 — 실제가 %s%.1f%%' % (x['n'], ' 가운데' if x['n'] > 1 else ' 추정', format(x['med'], ','), '🔺' if g > 0 else '🔽' if g < 0 else '', abs(g))
    if x['n'] < 2:
        return s
    near = sorted((e for e in x['ests'] if e['kind'] in ('new', 'old') and 'err' in e), key=lambda e: abs(e['err']))
    return s + (' · 가장 가까운 곳 %s %s억원' % (near[0]['br'], format(round(near[0]['v']), ',')) if near else '')


if __name__ == '__main__':
    r = build()
    print('이번 분기 %s · %d종목(추정 있는 곳 %d · 발표 %d) · 지난 분기 %s %d종목' % (r['period'], len(r['cur']), sum(1 for x in r['cur'] if x['n']), sum(1 for x in r['cur'] if x.get('act')), r['last_period'], len(r['last'])))
