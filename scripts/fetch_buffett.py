"""
버핏지수 자동 계산 — ECOS(GDP) + 네이버 증권(시가총액)
=====================================================
ECOS API: 명목 GDP (분기별, 연환산)
네이버 증권 API: KOSPI+KOSDAQ 전체 시가총액 (종목별 합산)

출력:
  data/buffett.json          — 최신 값 (프론트 로드용)
  data/buffett_history.json  — 일별 누적 (차트용)

사용법:
  python3 scripts/fetch_buffett.py
  python3 scripts/fetch_buffett.py --test-ecos
  python3 scripts/fetch_buffett.py --history     (171) 2005~ 이력만 다시 받기

크론: 평일 18:35 KST

환경변수:
  ECOS_API_KEY — 한국은행 ECOS Open API 키
"""
import os, sys, json
import urllib.request
import ssl
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(SCRIPT_DIR)
OUT_FILE = os.path.join(ROOT_DIR, "data", "buffett.json")
HIST_FILE = os.path.join(ROOT_DIR, "data", "buffett_history.json")
LONG_FILE = os.path.join(ROOT_DIR, "data", "buffett_long.json")   # (171) 2005~ 월말·연말 이력
GDP_FILE = os.path.join(ROOT_DIR, "data", "gdp_nominal.json")   # (171) 연간·분기 명목 GDP — 페이지가 「최근 연도 / 최근 4분기 / 최근 분기×4」 세 기준을 계산

SSL_CTX = ssl.create_default_context()
SSL_CTX.check_hostname = False
SSL_CTX.verify_mode = ssl.CERT_NONE

NAVER_HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
    'Referer': 'https://m.stock.naver.com/',
}


# ── 환경변수 로드 ──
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
load_env()

ECOS_API_KEY = os.environ.get('ECOS_API_KEY', '')


# ═══════════════════════════════════════════
# 1. ECOS — 명목 GDP (KeyStatisticList 방식)
# ═══════════════════════════════════════════
def get_gdp():
    """ECOS KeyStatisticList에서 최신 분기 GDP → 연환산 (조원)."""
    url = f"https://ecos.bok.or.kr/api/KeyStatisticList/{ECOS_API_KEY}/json/kr/1/100"
    try:
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req, timeout=30, context=SSL_CTX) as resp:
            raw = resp.read().decode('utf-8')
        data = json.loads(raw)
        rows = data.get('KeyStatisticList', {}).get('row', [])

        for row in rows:
            nm = row.get('KEYSTAT_NAME', '')
            if 'GDP' in nm and '명목' in nm:
                val_str = row.get('DATA_VALUE', '')
                unit = row.get('UNIT_NAME', '')
                period = row.get('CYCLE', '')
                try:
                    quarterly = float(val_str)
                except:
                    print(f"  ⚠ GDP 파싱 실패: {val_str}")
                    return None, None

                if '십억' in unit:
                    annual_tril = quarterly / 1000 * 4
                elif '조' in unit:
                    annual_tril = quarterly * 4
                else:
                    annual_tril = quarterly / 1000 * 4

                print(f"  GDP: 분기 {quarterly:,.1f}{unit} ({period}) → 연환산 {annual_tril:,.1f}조원")
                return round(annual_tril, 1), period

        print("  ❌ KeyStatisticList에서 GDP 항목 못 찾음")
        return None, None
    except Exception as e:
        print(f"  ⚠ ECOS 호출 실패: {e}")
        return None, None


def save_gdp_series():
    """(171) 명목 GDP 연간·분기(원계열·계절조정) → data/gdp_nominal.json. 새로 받은 게 이상하면 옛 파일 그대로 둠."""
    now = datetime.now(KST)
    def call(stat, cyc, start, end):
        url = f"https://ecos.bok.or.kr/api/StatisticSearch/{ECOS_API_KEY}/json/kr/1/100/{stat}/{cyc}/{start}/{end}/1400"
        with urllib.request.urlopen(urllib.request.Request(url), timeout=30, context=SSL_CTX) as resp:
            rows = json.loads(resp.read().decode('utf-8')).get('StatisticSearch', {}).get('row', [])
        out = {}
        for x in rows:
            if '십억' not in x.get('UNIT_NAME', '') or '명목' not in x.get('STAT_NAME', ''):
                raise ValueError('단위·통계표가 바뀜: ' + x.get('UNIT_NAME', '') + ' ' + x.get('STAT_NAME', ''))
            out[x['TIME']] = round(float(x['DATA_VALUE']) / 1000, 4)
        return out
    try:
        y = now.year
        d = {'updated': now.strftime('%Y-%m-%d'),
             'source': '한국은행 ECOS 200Y105(원계열)·200Y103(계절조정) 국내총생산(시장가격, 명목), 조원',
             'year': call('200Y105', 'A', y - 6, y), 'q': call('200Y105', 'Q', f'{y - 2}Q1', f'{y}Q4'), 'q_sa': call('200Y103', 'Q', f'{y - 2}Q1', f'{y}Q4')}
        if not d['year'] or len(d['q']) < 4 or max(d['q']) != max(d['q_sa']):
            raise ValueError('빈 값 또는 원계열·계절조정 마지막 분기가 다름')
        old = {}
        if os.path.exists(GDP_FILE):
            with open(GDP_FILE, encoding='utf-8') as f:
                old = json.load(f)
        if old and max(d['q']) < max(old['q']):
            raise ValueError('옛 파일보다 분기가 뒤로 감')
        if {k: old.get(k) for k in ('year', 'q', 'q_sa')} == {k: d[k] for k in ('year', 'q', 'q_sa')}:
            print(f"  GDP 연간·분기: 바뀐 것 없음 (마지막 {max(d['q'])})")
            return
        with open(GDP_FILE, 'w', encoding='utf-8') as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        print(f"  ✅ GDP 연간·분기 저장: {max(d['year'])}년 {d['year'][max(d['year'])]:,.1f}조 · 마지막 분기 {max(d['q'])}")
    except Exception as e:
        print('  ⚠ GDP 연간·분기 못 받음(옛 파일 유지):', str(e).replace(ECOS_API_KEY, '***') if ECOS_API_KEY else e)


def save_long(force=False):
    """(171) 지난 이력: 월말·연말 시가총액(ECOS 901Y014, 2005~) + 명목 GDP 연간·분기(2003~) → data/buffett_long.json
    새 연도·새 달은 한국은행이 올리면 저절로 늘어남. 7일에 한 번만 다시 받음."""
    now = datetime.now(KST)
    if not force and os.path.exists(LONG_FILE) and datetime.now().timestamp() - os.path.getmtime(LONG_FILE) < 7 * 86400:
        return
    def call(stat, cyc, start, end, item, unit, div):
        url = f"https://ecos.bok.or.kr/api/StatisticSearch/{ECOS_API_KEY}/json/kr/1/1000/{stat}/{cyc}/{start}/{end}/{item}"
        with urllib.request.urlopen(urllib.request.Request(url), timeout=40, context=SSL_CTX) as resp:
            rows = json.loads(resp.read().decode('utf-8')).get('StatisticSearch', {}).get('row', [])
        if not rows or any(unit not in (x.get('UNIT_NAME') or '') for x in rows):
            raise ValueError(f'{stat} {item} {cyc}: 빈 값 또는 단위가 {unit}이 아님')
        return {x['TIME']: round(float(x['DATA_VALUE']) / div, 1) for x in rows if float(x['DATA_VALUE']) > 0}
    try:
        y = now.year
        ky, qy = call('901Y014', 'A', 2005, y, '1040000', '천원', 1e9), call('901Y014', 'A', 2005, y, '2040000', '천원', 1e9)
        km, qm = call('901Y014', 'M', '200501', f'{y}12', '1040000', '천원', 1e9), call('901Y014', 'M', '200501', f'{y}12', '2040000', '천원', 1e9)
        d = {'updated': now.strftime('%Y-%m-%d'), 'source': '한국은행 ECOS 901Y014(시가총액) · 200Y105·200Y103(명목 GDP), 조원',
             'cap_y': {k: [ky[k], qy[k]] for k in sorted(ky) if k in qy}, 'cap_m': {k: [km[k], qm[k]] for k in sorted(km) if k in qm},
             'gdp_y': call('200Y105', 'A', 2003, y, '1400', '십억', 1e3), 'gdp_q': call('200Y105', 'Q', '2003Q1', f'{y}Q4', '1400', '십억', 1e3), 'gdp_q_sa': call('200Y103', 'Q', '2003Q1', f'{y}Q4', '1400', '십억', 1e3)}
        old = {}
        if os.path.exists(LONG_FILE):
            with open(LONG_FILE, encoding='utf-8') as f:
                old = json.load(f)
        if len(d['cap_m']) < max(200, len(old.get('cap_m', {}))) or len(d['gdp_q']) < max(80, len(old.get('gdp_q', {}))):
            raise ValueError(f"줄 수가 모자람(월 {len(d['cap_m'])}, 분기 {len(d['gdp_q'])})")
        with open(LONG_FILE, 'w', encoding='utf-8') as f:
            json.dump(d, f, ensure_ascii=False, separators=(',', ':'))
        print(f"  ✅ 버핏 이력 저장: 연말 {min(d['cap_y'])}~{max(d['cap_y'])} · 월말 {min(d['cap_m'])}~{max(d['cap_m'])}({len(d['cap_m'])}달) · GDP {max(d['gdp_y'])}년·{max(d['gdp_q'])}")
    except Exception as e:
        print('  ⚠ 버핏 이력 못 받음(옛 파일 유지):', str(e).replace(ECOS_API_KEY, '***') if ECOS_API_KEY else e)


# ═══════════════════════════════════════════
# 2. 네이버 증권 — KOSPI/KOSDAQ 전체 시가총액
# ═══════════════════════════════════════════
def fetch_naver_total_mktcap(market, page_size=100):
    """네이버 증권 marketValue API로 시장 전체 종목 시총 합산 (페이지네이션)."""
    import time
    total_won = 0
    valid = 0
    total_count = 0
    page = 1

    while True:
        url = f"https://m.stock.naver.com/api/stocks/marketValue/{market}?page={page}&pageSize={page_size}"
        try:
            req = urllib.request.Request(url, headers=NAVER_HEADERS)
            with urllib.request.urlopen(req, timeout=30, context=SSL_CTX) as resp:
                raw = resp.read().decode('utf-8')
            data = json.loads(raw)
            stocks = data.get('stocks', [])
            if page == 1:
                total_count = data.get('totalCount', 0)

            if not stocks:
                break

            for s in stocks:
                if s.get('stockEndType') != 'stock':
                    continue
                mv = s.get('marketValueRaw')
                if mv:
                    try:
                        total_won += int(mv)
                        valid += 1
                    except:
                        pass

            if valid >= total_count or len(stocks) < page_size:
                break

            page += 1
            time.sleep(0.1)
        except Exception as e:
            print(f"  ⚠ 네이버 {market} p{page} 실패: {e}")
            break

    total_조 = round(total_won / 1_000_000_000_000, 1)
    print(f"  {market}: {valid}/{total_count}종목 합산 = {total_조:,.1f}조원 ({page}페이지)")
    return total_조, valid


def get_market_caps():
    """KOSPI + KOSDAQ 시가총액."""
    print("📊 시가총액 조회 (네이버 증권 API)...")

    kospi_조, kospi_cnt = fetch_naver_total_mktcap('KOSPI')
    kosdaq_조, kosdaq_cnt = fetch_naver_total_mktcap('KOSDAQ')

    if kospi_조 is None and kosdaq_조 is None:
        return None

    kospi_조 = kospi_조 or 0
    kosdaq_조 = kosdaq_조 or 0
    total_조 = round(kospi_조 + kosdaq_조, 1)

    print(f"  합계: {total_조:,.1f}조원")

    return {
        'kospi': kospi_조,
        'kosdaq': kosdaq_조,
        'total': total_조,
        'kospi_count': kospi_cnt,
        'kosdaq_count': kosdaq_cnt,
        'date': datetime.now(KST).strftime('%Y-%m-%d'),
        'source': '네이버 증권 (전 종목 합산)',
    }


# ═══════════════════════════════════════════
# 3. 역대 기록 (하드코딩)
# ═══════════════════════════════════════════
HISTORICAL = {
    "korea": {
        "all_time_high": {"value": 261, "date": "2026-05", "note": "코스피 7500선, 반도체 슈퍼사이클"},
        "all_time_low": {"value": 48, "date": "2008-10", "note": "글로벌 금융위기"},
        "covid_high": {"value": 135, "date": "2021-08", "note": "동학개미 강세장"},
        "avg_10yr": {"value": 95, "note": "2014~2024 평균"}
    },
    "us": {
        "all_time_high": {"value": 237, "date": "2026-05", "note": "AI 슈퍼사이클"},
        "all_time_low": {"value": 36, "date": "1982-04", "note": "볼커 긴축"},
        "dotcom_peak": {"value": 163, "date": "2000-03", "note": "닷컴 버블"},
        "gfc_low": {"value": 69, "date": "2009-03", "note": "글로벌 금융위기"},
        "avg_historical": {"value": 85, "note": "1970~2024 평균"}
    }
}


# ═══════════════════════════════════════════
# 4. 히스토리 누적
# ═══════════════════════════════════════════
def save_history(date_str, buffett_index, kospi, kosdaq, total, gdp):
    """일별 버핏지수 누적 저장."""
    history = []
    if os.path.exists(HIST_FILE):
        try:
            with open(HIST_FILE, 'r', encoding='utf-8') as f:
                history = json.load(f)
        except:
            history = []

    # 같은 날짜 → 덮어쓰기
    history = [h for h in history if h.get('date') != date_str]
    history.append({
        'date': date_str,
        'buffett': buffett_index,
        'kospi': kospi,
        'kosdaq': kosdaq,
        'total': total,
        'gdp': gdp,
    })

    history.sort(key=lambda x: x['date'])

    with open(HIST_FILE, 'w', encoding='utf-8') as f:
        json.dump(history, f, ensure_ascii=False, indent=1)

    print(f"  📈 히스토리: {len(history)}일치 누적")


# ═══════════════════════════════════════════
# 메인
# ═══════════════════════════════════════════
def main():
    now = datetime.now(KST)
    today = now.strftime('%Y-%m-%d')
    print(f"🐂 버핏지수 자동 계산: {now.strftime('%Y-%m-%d %H:%M KST')}")

    if '--test-ecos' in sys.argv:
        print("\nKeyStatisticList GDP 테스트:")
        gdp, period = get_gdp()
        if gdp:
            print(f"  ✅ 연환산 GDP: {gdp:,.1f}조원 ({period})")
        else:
            print("  ❌ 실패")
        return

    if not ECOS_API_KEY:
        print("❌ ECOS_API_KEY 없음")
        sys.exit(1)

    if '--history' in sys.argv:        # (171) 이력만 지금 다시 받기 (시총·오늘 값은 안 건드림)
        save_long(force=True)
        return

    # 기존 데이터
    existing = {}
    if os.path.exists(OUT_FILE):
        with open(OUT_FILE, 'r', encoding='utf-8') as f:
            existing = json.load(f)

    # 1. GDP
    print("\n📈 ECOS 명목 GDP 조회...")
    gdp, gdp_period = get_gdp()
    save_gdp_series()
    save_long()

    # 2. 시가총액
    mktcap = get_market_caps()

    # 3. 결과 조립
    result = {
        "updated": now.strftime("%Y-%m-%d %H:%M KST"),
        "gdp": {
            "value": gdp,
            "unit": "조원",
            "period": gdp_period,
            "source": "한국은행 ECOS"
        } if gdp else existing.get("gdp"),
        "mktcap": mktcap if mktcap else existing.get("mktcap"),
        "historical": HISTORICAL
    }

    # 4. 버핏지수 계산
    gdp_val = result.get("gdp", {}).get("value") if result.get("gdp") else None
    mktcap_data = result.get("mktcap", {})
    total_cap = mktcap_data.get("total") if mktcap_data else None
    kospi_cap = mktcap_data.get("kospi", 0) if mktcap_data else 0
    kosdaq_cap = mktcap_data.get("kosdaq", 0) if mktcap_data else 0

    if gdp_val and total_cap and gdp_val > 0:
        buffett = round(total_cap / gdp_val * 100, 1)
        result["buffett_index"] = buffett
        # (171) 최근 4분기 합 기준 — 시장 국면 점수(sf-regime.js)와 페이지 기본값. buffett_index(최근 분기×4)는 자산배분 판정·이력용으로 그대로
        try:
            with open(GDP_FILE, encoding='utf-8') as f:
                q = json.load(f)['q']
            ks = sorted(q)[-4:]
            result["gdp_ttm"] = {"value": round(sum(q[k] for k in ks), 1), "period": f"{ks[0]}~{ks[-1]}"}
            result["buffett_ttm"] = round(total_cap / result["gdp_ttm"]["value"] * 100, 1)
            print(f"   최근 4분기 합 기준: {result['buffett_ttm']}%")
        except Exception as e:
            print('  ⚠ 최근 4분기 합 계산 못 함:', e)
        print(f"\n🐂 버핏지수: {buffett}% = {total_cap:,.1f}조 / {gdp_val:,.1f}조 × 100")
        print(f"   (KOSPI {kospi_cap:,.1f}조 + KOSDAQ {kosdaq_cap:,.1f}조)")

        # 히스토리 누적
        save_history(today, buffett, kospi_cap, kosdaq_cap, total_cap, gdp_val)
    else:
        result["buffett_index"] = existing.get("buffett_index")
        print("\n⚠ 버핏지수 계산 불가 (데이터 부족)")

    # 저장
    os.makedirs(os.path.dirname(OUT_FILE), exist_ok=True)
    with open(OUT_FILE, 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    print(f"✅ 저장: {OUT_FILE}")


if __name__ == '__main__':
    import krx_day; krx_day.stop_if_closed('버핏지수')   # (181) 휴장일엔 전날 값을 새 날짜로 저장·발송하지 않게
    main()
