#!/usr/bin/env python3
"""
토지·단독/다가구·상업업무용 실거래 수집 (175) → Oracle RE_EXTRA — 큰 지도용
================================================================
  python3 scripts/fetch_re_extra.py --probe      → API마다 한 번씩만 불러 승인 여부·칸 이름만 봄 (DB 안 건드림)
  python3 scripts/fetch_re_extra.py --years 6    → 처음 채우기 (올해 포함 6년)
  python3 scripts/fetch_re_extra.py --months 2   → 매일 갱신 (최근 2개월이 걸친 연도를 통째로 다시 — 늦은 해제 반영)

- 토지·단독은 국토부가 지번을 일부만 공개(7** 같은 모양) → 지도에서는 동 단위로 묶음.
- (구·연도·종류) 단위로 모든 달이 성공했을 때만 지우고 다시 넣음. 하나라도 실패하면 기존 자료 그대로.
- 지역을 늘리려면 REGIONS에 한 줄. 금액은 만원, 면적은 ㎡.
"""
import os, sys, argparse, urllib.request, urllib.parse, urllib.error
import xml.etree.ElementTree as ET
from datetime import date, timedelta
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from re_api import api_call

API_KEY = os.environ.get('DATA_GO_KR_KEY', '')
B = 'http://apis.data.go.kr/1613000/'
HANAM, BUNDANG, SEJONG, YDP = ('41450', '하남시'), ('41135', '성남분당구'), ('36110', '세종시'), ('11560', '영등포구')
SEOUL5 = [('11470', '양천구'), ('11170', '용산구'), ('11650', '서초구'), ('11680', '강남구'), ('11710', '송파구')]   # 큰 지도에 켜 둔 동네가 있는 구
# 종류키: (화면 종류, 이름, 주소, 지우고 다시 넣을 거래유형, 지역)
KINDS = {
    'land':    ('LND', '토지 매매',         B + 'RTMSDataSvcLandTrade/getRTMSDataSvcLandTrade', ['S'], [HANAM, BUNDANG, SEJONG]),
    'house':   ('DET', '단독·다가구 매매',   B + 'RTMSDataSvcSHTrade/getRTMSDataSvcSHTrade',     ['S'], [SEJONG, BUNDANG, HANAM]),
    'houserent': ('DET', '단독·다가구 전월세', B + 'RTMSDataSvcSHRent/getRTMSDataSvcSHRent',      ['J', 'W'], [SEJONG, BUNDANG, HANAM]),
    'comm':    ('COM', '상업·업무용 매매',   B + 'RTMSDataSvcNrgTrade/getRTMSDataSvcNrgTrade',   ['S'], [YDP] + SEOUL5 + [HANAM, BUNDANG, SEJONG]),
}
COLS = ['prop_type', 'deal_type', 'region', 'dong', 'jibun', 'kind', 'zoning', 'land_m2', 'bldg_m2', 'floor_no', 'price', 'deposit',
        'monthly_rent', 'deal_year', 'deal_month', 'deal_day', 'build_year', 'is_share']
DDL = """CREATE TABLE re_extra (
  prop_type VARCHAR2(5) NOT NULL, deal_type VARCHAR2(2) NOT NULL, region VARCHAR2(60) NOT NULL, dong VARCHAR2(100),
  jibun VARCHAR2(60), kind VARCHAR2(100), zoning VARCHAR2(100), land_m2 NUMBER, bldg_m2 NUMBER, floor_no VARCHAR2(10),
  price NUMBER, deposit NUMBER, monthly_rent NUMBER, deal_year NUMBER(4) NOT NULL, deal_month NUMBER(2) NOT NULL, deal_day NUMBER(2) NOT NULL,
  build_year VARCHAR2(10), is_share VARCHAR2(1))"""


def num(s, f=float):
    s = (s or '').replace(',', '').strip()
    try: return f(s) if s else None
    except ValueError: return None


def parse(xml, key, region):
    prop, dts = KINDS[key][0], KINDS[key][3]
    out = []
    for it in ET.fromstring(xml).iter('item'):
        g = lambda t: (it.findtext(t) or '').strip()
        if g('cdealType') == 'O':      # 해제된 거래
            continue
        r = dict.fromkeys(COLS)
        r.update(prop_type=prop, region=region, dong=g('umdNm'), jibun=g('jibun') or None, zoning=g('landUse') or None,
                 deal_year=num(g('dealYear'), int), deal_month=num(g('dealMonth'), int), deal_day=num(g('dealDay'), int),
                 build_year=g('buildYear')[:10] or None, is_share='Y' if '지분' in g('shareDealingType') else None)
        if not (r['deal_year'] and r['deal_month'] and r['deal_day'] and r['dong']):
            continue
        if key == 'houserent':
            r['deposit'], r['monthly_rent'] = num(g('deposit'), int), num(g('monthlyRent'), int) or 0
            if r['deposit'] is None: continue
            r['deal_type'] = 'W' if r['monthly_rent'] else 'J'
        else:
            r['deal_type'], r['price'] = 'S', num(g('dealAmount'), int)
            if not r['price']: continue
        if key == 'land':
            r['kind'], r['land_m2'] = g('jimok') or None, num(g('dealArea'))
        elif key == 'comm':
            r['kind'] = '·'.join(x for x in (g('buildingUse'), g('buildingType')) if x) or None
            r['land_m2'], r['bldg_m2'], r['floor_no'] = num(g('plottageAr')), num(g('buildingAr')), g('floor')[:10] or None
        else:
            r['kind'], r['land_m2'], r['bldg_m2'] = g('houseType') or None, num(g('plottageAr')), num(g('totalFloorAr'))
        out.append(r)
    return out


def probe():
    """승인·칸 이름만. 거래 값은 개수만 찍음"""
    last = date.today().replace(day=1) - timedelta(days=1)
    for key, (prop, label, url, _, regs) in KINDS.items():
        code, rg = regs[0]
        q = urllib.parse.urlencode({'serviceKey': API_KEY, 'LAWD_CD': code, 'DEAL_YMD': last.strftime('%Y%m'), 'pageNo': 1, 'numOfRows': 500})
        try:
            with urllib.request.urlopen(url + '?' + q, timeout=25) as r:
                xml = r.read().decode('utf-8', 'replace')
        except urllib.error.HTTPError as e:
            print(f'❌ {label}: HTTP {e.code} — ' + ('활용신청이 안 된 API (data.go.kr에서 신청 필요)' if e.code in (401, 403) else e.reason)); continue
        except Exception as e:
            print(f'❌ {label}: {type(e).__name__}'); continue
        try: root = ET.fromstring(xml)
        except ET.ParseError: print(f'❌ {label}: XML 아님 — {xml[:80]!r}'); continue
        items = list(root.iter('item'))
        msg = root.findtext('.//returnAuthMsg') or root.findtext('.//resultMsg') or ''
        rows = parse(xml, key, rg)
        masked = sum(1 for x in rows if '*' in (x['jibun'] or ''))
        print(f"{'✅' if items else '⚠️'} {label}: {rg} {last:%Y-%m} {len(items)}건(전체 {root.findtext('.//totalCount')}) · 읽음 {len(rows)} · 지번 가림 {masked}·없음 {sum(1 for x in rows if not x['jibun'])} · {msg}")
        if items: print('   칸: ' + ' '.join(sorted({c.tag for i in items for c in i})))


def conn_():
    import oracledb
    w = os.path.expanduser('~/wallet')
    return oracledb.connect(user='ADMIN', password=os.environ.get('ORACLE_DB_PASSWORD', ''), dsn='db1007_tp',
                            config_dir=w, wallet_location=w, wallet_password=os.environ.get('ORACLE_WALLET_PASSWORD', ''))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--probe', action='store_true'); ap.add_argument('--months', type=int); ap.add_argument('--years', type=int); ap.add_argument('--year', type=int, help='그 해만')
    ap.add_argument('--type', choices=list(KINDS))
    a = ap.parse_args()
    if not API_KEY: print('❌ DATA_GO_KR_KEY 미설정 — . ~/.env_secrets 먼저'); sys.exit(1)
    if a.probe: probe(); return
    t = date.today()
    if a.months:
        years = sorted({(t.replace(day=1) - timedelta(days=30 * i)).year for i in range(a.months)})
    elif a.year: years = [a.year]
    elif a.years: years = list(range(t.year - a.years + 1, t.year + 1))
    else: ap.error('--probe / --months N / --years N / --year Y 중 하나')
    conn = conn_(); cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM user_tables WHERE table_name='RE_EXTRA'")
    if not cur.fetchone()[0]:
        cur.execute(DDL); cur.execute('CREATE INDEX ix_re_extra ON re_extra (prop_type, region, dong, deal_year)'); print('🗄️ RE_EXTRA 표 만듦')
    print(f'🌱 토지·단독·상업 수집 {years[0]}~{years[-1]}')
    fail = 0
    for key, (prop, label, url, dts, regs) in KINDS.items():
        if a.type and a.type != key: continue
        bad_run = 0
        for code, rg in regs:
            for y in years:
                rows, ok = [], True
                for m in range(1, (t.month if y == t.year else 12) + 1):
                    pages = api_call(url, API_KEY, code, f'{y}{m:02d}')
                    if pages is None: ok = False; break      # 이 연도는 어차피 안 넣으니 헛호출 안 함
                    for x in pages: rows += parse(x, key, rg)
                if not ok:
                    fail += 1; bad_run += 1; print(f'  ⚠️ {label} {rg} {y}: 호출 실패 — 기존 자료 유지', flush=True)
                    if bad_run >= 2: break
                    continue
                bad_run = 0
                try:
                    b = {'p': prop, 'r': rg, 'y': y}; b.update({f't{i}': d for i, d in enumerate(dts)})
                    cur.execute(f"DELETE FROM re_extra WHERE prop_type=:p AND region=:r AND deal_year=:y AND deal_type IN ({','.join(f':t{i}' for i in range(len(dts)))})", b)
                    n = cur.rowcount
                    for i in range(0, len(rows), 500):
                        cur.executemany(f"INSERT INTO re_extra ({','.join(COLS)}) VALUES ({','.join(':' + c for c in COLS)})", rows[i:i + 500])
                    conn.commit(); print(f'  💾 {label} {rg} {y}: {n:,} → {len(rows):,}건', flush=True)
                except Exception as e:
                    conn.rollback(); fail += 1; print(f'  ⚠️ {label} {rg} {y}: DB 실패(되돌림) {e}', flush=True)
            if bad_run >= 2: print(f'  ⏭ {label}: 연속 실패라 나머지 건너뜀(활용신청 확인)'); break
    cur.execute('SELECT prop_type, deal_type, COUNT(*) FROM re_extra GROUP BY prop_type, deal_type ORDER BY 1, 2')
    print('✅ 끝 — ' + ' · '.join(f'{p}/{d} {n:,}' for p, d, n in cur.fetchall()) + (f' · 실패 {fail}' if fail else ''))
    conn.close()


if __name__ == '__main__':
    main()
