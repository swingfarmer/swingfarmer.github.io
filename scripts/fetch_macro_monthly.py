"""(170 매크로분석 011 요청 ② ①④⑤ + ③ 정책금리 차) 거시 월별 표 → data/macro/macro_monthly.csv (공개 통계만)
  ① 외환보유액(ECOS 732Y001 항목 99 합계, 천달러 → 억달러)
  ③ 한·미 정책금리(ECOS 902Y006 KR·US) → 차(한 − 미). 10년·2/3년 금리차 일별은 export_rate_gap.py(kr_us_rate_gap.csv)
  ④ 수출 전체 = 관세청 품목별 API(HS 2자리 01~97 총계 합 — 총괄 API는 서비스키 미등록 403) · 집적회로 = HS 8542 총계
     (칸 이름 「집적회로8542」 — 산업부 「반도체」는 무역협회 MTI 831 분류라 HS 품목 API로는 같은 값을 못 만듦, 기사 숫자와 비교하지 말 것)
     10일 단위 속보는 API 없음(산업부·관세청 보도자료뿐) → 안 함
     (170 첫 실행 대조) 2026-11 전체 1,216.5억달러 = 산업부 발표 1,216.4억 ✓ · HS 8542(집적회로)는 457.7억 — 산업부 「반도체」 629.8억은 정의가 넓음(SSD·개별소자 등 포함), 같은 값이 아님
  ⑤ 미국 CPI(BLS CUUR0000SA0 원지수·CUSR0000SA0 계절조정)·비농업 고용(BLS CES0000000001, 천 명)·실업률(ECOS 902Y021 USA)
     하이일드 스프레드(FRED BAMLH0A0HYM2 월평균)는 FRED API 키(무료, FRED_API_KEY)가 있을 때만 — FRED csv는 VM에서 막힘(148), api는 열림(170 probe)
     (170 첫 실행) 하이일드는 최근 3년치(35달)만 옴 — ICE 자료라 FRED가 3년치만 내줌. 그 전 칸은 빈칸이 정상, 주마다 받으며 앞으로 쌓임(옛 값은 csv에 남음)
  ⑥ 광의통화 M2(ECOS 161Y005 BBHS00, 평잔·계절조정, 십억원 → 조원, 2003-10~)는 data/macro/m2.json에 따로(188, /macro/ 「통화량」 탭)
  한국 CPI(ECOS 902Y008 KR)도 같이(전년비 비교용).
크론: 토 11:20(주 1회 — 월 지표는 발표일이 제각각이라 주마다 다시 받아 개정값까지 덮음). 관세청은 빈 달만 받음(달마다 98번 호출).
  python3 scripts/fetch_macro_monthly.py              # 저장
  python3 scripts/fetch_macro_monthly.py --dry        # 받기·비교만
  python3 scripts/fetch_macro_monthly.py --customs-from 2023-01   # 관세청 지난 달 채우기(한 번, 달마다 약 1~2분 → nohup)
키: ECOS_API_KEY·DATA_GO_KR_KEY(·FRED_API_KEY 선택). 주소에 키가 들어가 주소는 출력 안 함 — 출력은 채팅에 붙여도 됨."""
import os, sys, csv, io, json, time, argparse, urllib.request, urllib.parse
from datetime import date
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
D = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(D, 'data/macro/macro_monthly.csv')
START = '2010-01'
M2_OUT = os.path.join(D, 'data/macro/m2.json')
UA = {'User-Agent': 'Mozilla/5.0 (compatible; SwingFarmer/1.0)'}
RAW = ['외환보유액_억달러', '한국_기준금리', '미국_정책금리', '한국_CPI', '미국_CPI', '미국_CPI_SA', '미국_비농업_천명', '미국_실업률',
       '수출_전체_억달러', '수출_집적회로8542_억달러', '하이일드_스프레드']
CALC = ['정책금리차_한미', '한국_CPI_전년비', '미국_CPI_전년비', '미국_CPI_SA_전월비', '미국_비농업_증감_천명', '집적회로8542_비중']
COLS = ['월'] + RAW + CALC
# (170 매크로분석 011 요청 ③) 칸 이름 바꿈 — 산업부 「반도체」(MTI 831, 무역협회 분류)와 헷갈려서. 옛 파일 칸은 읽을 때 새 이름으로 옮김
RENAME = {'수출_반도체8542_억달러': '수출_집적회로8542_억달러', '반도체_비중': '집적회로8542_비중'}
# 결측 표시(-9 등)가 숫자로 오는 칸 — 0 아래면 빈칸(170: ECOS 902Y021 미국 실업률 2025-10 = -9, 미 셧다운으로 미발표)
NONNEG = ['외환보유액_억달러', '한국_CPI', '미국_CPI', '미국_CPI_SA', '미국_비농업_천명', '미국_실업률', '수출_전체_억달러', '수출_집적회로8542_억달러', '하이일드_스프레드']


def http(url, data=None, timeout=40):
    last = None
    for _ in range(3):
        try:
            req = urllib.request.Request(url, data=data, headers=dict(UA, **({'Content-Type': 'application/json'} if data else {})))
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode('utf-8', 'replace')
        except Exception as e:
            last = e; time.sleep(3)
    raise RuntimeError(type(last).__name__)


def ecos(stat, item, start, end):
    k = os.environ.get('ECOS_API_KEY', '')
    u = 'https://ecos.bok.or.kr/api/' + '/'.join(['StatisticSearch', k, 'json', 'kr', '1', '10000', stat, 'M', start.replace('-', ''), end.replace('-', ''), item])
    j = json.loads(http(u)); rows = (j.get('StatisticSearch') or {}).get('row', [])
    if not rows and (j.get('RESULT') or {}).get('CODE') not in (None, 'INFO-200'):
        raise RuntimeError(f"ECOS {stat} {j['RESULT'].get('CODE')}")
    out = {}
    for r in rows:
        try:
            out[r['TIME'][:4] + '-' + r['TIME'][4:6]] = (float(r['DATA_VALUE']), r.get('UNIT_NAME') or '')
        except (TypeError, ValueError):
            pass
    return out


def bls(series, y0, y1):
    """BLS v1(키 없음): 한 번에 10년까지 → 10년씩 나눠 부름. 하루 25번 한도라 주 1회면 충분."""
    out = {s: {} for s in series}
    y = y0
    while y <= y1:
        body = json.dumps({'seriesid': series, 'startyear': str(y), 'endyear': str(min(y + 9, y1))}).encode()
        j = json.loads(http('https://api.bls.gov/publicAPI/v1/timeseries/data/', data=body))
        if j.get('status') != 'REQUEST_SUCCEEDED':
            raise RuntimeError('BLS ' + str(j.get('status')) + ' ' + ' '.join(j.get('message', []))[:120])
        for s in j['Results']['series']:
            for d in s['data']:
                if d['period'].startswith('M') and d['period'] != 'M13' and d['value'] not in ('-', ''):
                    out[s['seriesID']][f"{d['year']}-{d['period'][1:]}"] = float(d['value'])
        y += 10; time.sleep(1)
    return out


def fred_hy(start):
    k = os.environ.get('FRED_API_KEY', '')
    if not k:
        return None
    q = urllib.parse.urlencode({'series_id': 'BAMLH0A0HYM2', 'api_key': k, 'file_type': 'json', 'frequency': 'm',
                                'aggregation_method': 'avg', 'observation_start': start + '-01'})
    j = json.loads(http('https://api.stlouisfed.org/fred/series/observations?' + q))
    return {o['date'][:7]: float(o['value']) for o in j.get('observations', []) if o['value'] not in ('.', '')}


def customs_total(ym):
    """한 달 수출 전체(HS 2자리 01~97 총계 합)·반도체 HS 8542 총계, 달러. 실패면 예외."""
    import fetch_trade_materials as T
    tot = 0.0; got = 0
    for c in range(1, 98):
        rows, t = T.customs_month(f'{c:02d}', ym)
        if t:
            tot += t[0]; got += 1
    _, s = T.customs_month('8542', ym)
    if got < 80 or not s:
        raise RuntimeError(f'{ym} 장(章) {got}개만 받음')
    return tot, s[0]


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def ym_add(ym, k):
    y, m = int(ym[:4]), int(ym[5:7]) + k
    while m > 12: y, m = y + 1, m - 12
    while m < 1: y, m = y - 1, m + 12
    return f'{y}-{m:02d}'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry', action='store_true'); ap.add_argument('--customs-from')
    a = ap.parse_args()
    for k in ('ECOS_API_KEY', 'DATA_GO_KR_KEY'):
        if not os.environ.get(k):
            sys.exit(f'❌ {k} 없음 — . ~/.env_secrets 먼저')
    print(f'── 거시 월별 시작 {date.today()}')
    old_text = open(OUT, encoding='utf-8-sig').read() if os.path.exists(OUT) else ''
    rows = {r['월']: {RENAME.get(k, k): v for k, v in r.items()} for r in csv.DictReader(io.StringIO(old_text))} if old_text else {}
    today = date.today(); end = today.strftime('%Y-%m')
    def put(col, data, f=lambda v: v):
        n = 0
        for m, v in data.items():
            if m < START or m > end:
                continue
            if col in NONNEG and v < 0:
                continue
            r = rows.setdefault(m, {'월': m})
            nv = f(v)
            if num(r.get(col)) is None or abs(num(r.get(col)) - nv) > 1e-9:
                n += 1
            r[col] = f'{nv:g}'
        return n
    log, bad = [], []
    def step(name, fn):
        try:
            log.append(f'{name}: {fn()}')
        except Exception as e:
            bad.append(f'{name} 실패({str(e)[:80]})')
    def fx():
        d = ecos('732Y001', '99', START, end); unit = next(iter(d.values()))[1] if d else ''
        div = {'천달러': 1e5, '백만달러': 1e2, '억달러': 1}.get(unit)
        if not div:
            raise RuntimeError(f'단위 모름 {unit}')
        return f"{put('외환보유액_억달러', {m: v for m, (v, _) in d.items()}, lambda v: round(v / div, 1))}칸 바뀜/새로 · 단위 {unit} · 마지막 {max(d)}"
    step('① 외환보유액(ECOS 732Y001)', fx)
    def pol():
        kr = ecos('902Y006', 'KR', START, end); us = ecos('902Y006', 'US', START, end)
        return f"{put('한국_기준금리', {m: v for m, (v, _) in kr.items()})}+{put('미국_정책금리', {m: v for m, (v, _) in us.items()})}칸 · 마지막 한 {max(kr)} 미 {max(us)}"
    step('③ 정책금리(ECOS 902Y006)', pol)
    def cpi_kr():
        d = ecos('902Y008', 'KR', START, end)
        return f"{put('한국_CPI', {m: v for m, (v, _) in d.items()})}칸 · 마지막 {max(d)}"
    step('한국 CPI(ECOS 902Y008)', cpi_kr)
    def unemp():
        d = ecos('902Y021', 'USA', START, end)
        return f"{put('미국_실업률', {m: v for m, (v, _) in d.items()})}칸 · 마지막 {max(d)}"
    step('⑤ 미국 실업률(ECOS 902Y021)', unemp)
    def b():
        d = bls(['CUUR0000SA0', 'CUSR0000SA0', 'CES0000000001'], int(START[:4]), today.year)
        n = put('미국_CPI', d['CUUR0000SA0']) + put('미국_CPI_SA', d['CUSR0000SA0']) + put('미국_비농업_천명', d['CES0000000001'])
        return f"{n}칸 · 마지막 CPI {max(d['CUUR0000SA0'])} 고용 {max(d['CES0000000001'])}"
    step('⑤ 미국 CPI·비농업(BLS)', b)
    def hy():
        d = fred_hy(START)
        if d is None:
            return '건너뜀(FRED_API_KEY 없음)'
        return f"{put('하이일드_스프레드', d, lambda v: round(v, 2))}칸 · 마지막 {max(d)}"
    step('⑤ 하이일드 스프레드(FRED)', hy)
    def m2():
        d = ecos('161Y005', 'BBHS00', '2003-10', end); ms2 = sorted(d)
        if any((u or '').strip() != '십억원' for _, u in d.values()):
            raise RuntimeError('단위가 십억원이 아님')
        old = len(json.load(open(M2_OUT, encoding='utf-8'))['rows']) if os.path.exists(M2_OUT) else 0
        if len(ms2) < max(270, old):
            raise RuntimeError(f'{len(ms2)}달뿐 — 저장 안 함')
        rs = [[m, round(d[m][0] / 1000, 1)] for m in ms2]
        if not a.dry:
            open(M2_OUT + '.tmp', 'w', encoding='utf-8').write(json.dumps({'unit': '조원', 'src': 'ECOS 161Y005 BBHS00', 'rows': rs}, ensure_ascii=False, separators=(',', ':')))
            os.replace(M2_OUT + '.tmp', M2_OUT)
        return f'{len(rs)}달 · 마지막 {rs[-1][0]} {rs[-1][1]:,.1f}조원'
    step('⑥ 광의통화 M2(ECOS 161Y005)', m2)
    # ④ 관세청: 빈 달만(+ --customs-from). 지난달은 15일 전엔 안 나옴
    last_ok = ym_add(end, -1 if today.day >= 16 else -2)
    want = [m for m in sorted(rows) if (a.customs_from and m >= a.customs_from) and m <= last_ok and num(rows[m].get('수출_전체_억달러')) is None]
    if num((rows.get(last_ok) or {}).get('수출_전체_억달러')) is None and last_ok not in want:
        want.append(last_ok)
    for m in want:
        try:
            t, s = customs_total(m)
            put('수출_전체_억달러', {m: t}, lambda v: round(v / 1e8, 1)); put('수출_집적회로8542_억달러', {m: s}, lambda v: round(v / 1e8, 1))
            log.append(f'④ 관세청 {m}: 전체 {t / 1e8:,.1f}억달러 · 집적회로(8542) {s / 1e8:,.1f}억달러')
        except Exception as e:
            bad.append(f'④ 관세청 {m} 실패({str(e)[:60]})')
    # 결측 표시가 이미 들어간 칸 비우기
    for r in rows.values():
        for c in NONNEG:
            if (num(r.get(c)) or 0) < 0:
                log.append(f"{r['월']} {c} {r[c]} → 빈칸(결측 표시)"); r[c] = ''
    # 계산 칸
    ms = sorted(rows)
    def g(m, c):
        return num((rows.get(m) or {}).get(c))
    for m in ms:
        r = rows[m]
        def setc(c, v, d=2):
            r[c] = '' if v is None else f'{round(v, d):g}'
        k, u = g(m, '한국_기준금리'), g(m, '미국_정책금리'); setc('정책금리차_한미', k - u if k is not None and u is not None else None)
        for c, cc in (('한국_CPI', '한국_CPI_전년비'), ('미국_CPI', '미국_CPI_전년비')):
            x, y = g(m, c), g(ym_add(m, -12), c); setc(cc, (x / y - 1) * 100 if x and y else None)
        x, y = g(m, '미국_CPI_SA'), g(ym_add(m, -1), '미국_CPI_SA'); setc('미국_CPI_SA_전월비', (x / y - 1) * 100 if x and y else None)
        x, y = g(m, '미국_비농업_천명'), g(ym_add(m, -1), '미국_비농업_천명'); setc('미국_비농업_증감_천명', x - y if x is not None and y is not None else None, 0)
        x, y = g(m, '수출_집적회로8542_억달러'), g(m, '수출_전체_억달러'); setc('집적회로8542_비중', x / y * 100 if x and y else None, 1)
    s = io.StringIO(); w = csv.DictWriter(s, COLS, lineterminator='\n', extrasaction='ignore'); w.writeheader()
    for m in ms:
        w.writerow({c: rows[m].get(c, '') for c in COLS})
    text = s.getvalue()
    for l in log: print(' ', l)
    for l in bad: print('  ⚠', l)
    last = rows[ms[-1]] if ms else {}
    print(f'거시 월별 {date.today()}: {len(ms)}달 {ms[0] if ms else "-"} ~ {ms[-1] if ms else "-"} · 바뀜 {"있음" if text != old_text.replace(chr(65279), "") else "없음"} · 실패 {len(bad)}건')
    if a.dry:
        print('(--dry) 저장 안 함'); return 1 if bad else 0
    if len(ms) < 100:
        print('❌ 달 수가 너무 적음 — 저장 안 함'); return 1
    open(OUT + '.tmp', 'w', encoding='utf-8-sig', newline='').write(text); os.replace(OUT + '.tmp', OUT)
    print('💾 data/macro/macro_monthly.csv')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
