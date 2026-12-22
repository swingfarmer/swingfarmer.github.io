"""
이평선 시그널 스크리너 (10WMA 비율 + 5WMA 이탈)
================================================
(147) 상승장 = 10주선 > 40주선(사용자 147 — /stock-tools/chart/ 「나만의 지표」와 같은 기준, 예전엔 종가 > 10주선).
    결과는 비공개 레포 ~/sf-private/data/ma_signal/ 에 쓰고 push(공개 레포 data/kr/ma_signal/은 147에서 지움).
    텔레그램(봇1 DM)은 관심 종목만 — 목록 ~/sf-private/data/ma_signal/watch.json {"codes": [...]}.
    새 신호(147): 80 위로 복귀(back_80) · 10주선이 40주선 아래로(cross_down) · 위로(cross_up).
    구간 신호는 직전 주봉과 견줘서 냄(상태 파일 안 씀 — 기준을 바꿔도 첫 주에 가짜 신호 안 남).
    시험: python3 scripts/fetch_ma_signal.py --dry --only 003490,000720 (KIS만 부름, 파일·DB·push·텔레그램 안 함)
(173) --daily = 평일 15:56 「잠정」 — KIS 안 부름. DB 주봉(PERIOD_PRICES, 지난주까지) + 일봉(DAILY_PRICES 15:42 수집, 이번 주 마지막 종가)으로
    전 종목을 같은 식으로 다시 계산 → data/ma_signal/daily.json 한 파일만 덮어씀. 상태(state.json)·latest.json·MA_SIGNALS·텔레그램은 안 건드림(금요일 21:05 확정판 몫).
    시험: --daily --dry (화면만) · --daily --asof 2026-12-18 --dry (그날 일봉까지로 계산해 그날 확정판 파일과 대조)
1. 10WMA/종가 비율 구간 알림
   - ≤80%: 재매수 관점 (상승장 정상)
   - ≤70%: 반환점 — 기세 확인
   - ≤60%: 매도 구간
2. 5WMA 30%+ 상승 후 이탈 알림
   - 1차 이탈: 분할매도 1차
   - 2차 이탈: 매도 고려

대상: KOSPI 시총 1조↑ + KOSDAQ 5천억↑ (전 종목)
크론: 매주 금요일 21:05

환경변수: KIS_APP_KEY, KIS_APP_SECRET, ORACLE_DB_PASSWORD,
          ORACLE_WALLET_PASSWORD, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID,
          TELEGRAM_CHANNEL_ID

출력:
  ~/sf-private/data/ma_signal/latest.json   (최신 전체 결과)
  ~/sf-private/data/ma_signal/state.json    (라이드 상태 누적)
  Oracle MA_SIGNALS 테이블         (시그널 이력)
"""

import os as _os_pg, sys as _sys_pg
_sys_pg.path.insert(0, _os_pg.path.dirname(_os_pg.path.abspath(__file__)))
from priv_git import pull_rebase   # (160) FETCH_HEAD 겹침 방지
import os, sys, json, time, argparse, subprocess
import html as _h
import urllib.request
from datetime import date, datetime, timedelta

# ── 환경 ──
def load_env():
    f = os.path.expanduser('~/.env_secrets')
    if os.path.exists(f):
        for line in open(f):
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            if line.startswith('export '):
                line = line[7:]
            if '=' in line:
                k, v = line.split('=', 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
load_env()

KIS_APP_KEY    = os.environ.get('KIS_APP_KEY', '')
KIS_APP_SECRET = os.environ.get('KIS_APP_SECRET', '')
KIS_BASE       = os.environ.get('KIS_BASE_URL',
                                'https://openapi.koreainvestment.com:9443')
WALLET_DIR     = os.path.expanduser('~/wallet')

SCRIPT_DIR  = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR    = os.path.dirname(SCRIPT_DIR)
STOCK_LIST  = os.path.join(SCRIPT_DIR, 'kospi200_list.csv')
KOSDAQ_LIST = os.path.join(SCRIPT_DIR, 'kosdaq_list.csv')
PRIV        = os.path.expanduser(os.environ.get('SF_PRIVATE_DIR', '~/sf-private'))
OUT_REL     = 'data/ma_signal'
OUT_DIR     = os.path.join(PRIV, OUT_REL)   # (147) 비공개 레포로 옮김
STATE_FILE  = os.path.join(OUT_DIR, 'state.json')
LATEST_FILE = os.path.join(OUT_DIR, 'latest.json')

CALL_DELAY  = 0.08
DAYS_BACK   = 690    # ~98주 주봉 (156: 500→690 — 「40주선 위·아래 몇 주째」를 60주까지 셀 수 있게. KIS 한 번에 100봉까지)
INDEX_FILE  = os.path.join(OUT_DIR, 'index.json')

# ── 관심종목 (텔레그램에 보냄) — (147) ~/sf-private/data/ma_signal/watch.json {"codes": [...]}에서 읽음 ──
WATCH_FILE = os.path.join(OUT_DIR, 'watch.json')
DEFAULT_WATCH = ['003490', '000720', '000660', '005930']   # 대한항공·현대건설·SK하이닉스·삼성전자 (사용자 147)

# telegram
sys.path.insert(0, SCRIPT_DIR)
from telegram_helper import send_dm
import official_close           # (168) 16시 뒤 「오늘」 종가 = 애프터마켓 → 15:30 공식 종가로


# ── 종목 로드 ──
def load_stock_list():
    stocks = []
    for path, market in [(STOCK_LIST, 'KOSPI'), (KOSDAQ_LIST, 'KOSDAQ')]:
        if not os.path.exists(path):
            print(f'  ⚠️ {os.path.basename(path)} 없음 — {market} 건너뜀')
            continue
        with open(path, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith('#'):
                    continue
                parts = line.split(',')
                if len(parts) >= 2:
                    stocks.append({
                        'code': parts[0].strip(),
                        'name': parts[1].strip(),
                        'sector': parts[2].strip() if len(parts) > 2 else '',
                        'market': market,
                    })
    print(f'📋 종목 로드: {len(stocks)}개')
    return stocks


# ── KIS API ──
def get_access_token():
    """(153) 토큰 발급 — scripts/kis_token.py 공통(실패하면 65초 쉬고 최대 3번)."""
    import kis_token
    return kis_token.issue_token(KIS_BASE, KIS_APP_KEY, KIS_APP_SECRET)


def fetch_weekly_bars(token, code):
    """주봉 데이터 (~71주)."""
    end_date = date.today().strftime('%Y%m%d')
    start_date = (date.today() - timedelta(days=DAYS_BACK)).strftime('%Y%m%d')

    url = (f'{KIS_BASE}/uapi/domestic-stock/v1/quotations/'
           f'inquire-daily-itemchartprice'
           f'?FID_COND_MRKT_DIV_CODE=J'
           f'&FID_INPUT_ISCD={code}'
           f'&FID_INPUT_DATE_1={start_date}'
           f'&FID_INPUT_DATE_2={end_date}'
           f'&FID_PERIOD_DIV_CODE=W'
           f'&FID_ORG_ADJ_PRC=0')

    req = urllib.request.Request(url, headers={
        'Content-Type':  'application/json; charset=UTF-8',
        'authorization': f'Bearer {token}',
        'appkey':        KIS_APP_KEY,
        'appsecret':     KIS_APP_SECRET,
        'tr_id':         'FHKST03010100',
    })
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode('utf-8'))
        if data.get('rt_cd') != '0':
            return []
        rows = data.get('output2', [])
        result = []
        for r in rows:
            d = r.get('stck_bsop_date', '')
            if not d:
                continue
            c = int(r.get('stck_clpr', 0))
            if c <= 0:
                continue
            result.append({
                'date':  d,
                'close': c,
                'high':  int(r.get('stck_hgpr', 0)),
                'low':   int(r.get('stck_lwpr', 0)),
            })
        result.sort(key=lambda x: x['date'])
        official_close.fix_latest(result, code)   # (168) 이번 주 봉 종가 → 공식 종가(10주선÷종가 비율도 이 값으로)
        return result
    except Exception as e:
        return []


def fetch_sector_weekly(token, code):
    """(169) 업종·지수 주봉 — KIS 업종 차트(FHKUP03500100, fetch_sector_prices와 같은 호출). 값은 ×100 정수로 바꿔 계산
    (이평선을 정수로 반올림하는 코드라 지수 소수점이 묻히지 않게) — 화면에 쓸 땐 ÷100."""
    import fetch_sector_prices as fsp
    rows, err = fsp.fetch_paged(token, code, 98, 'W')
    if err or not rows:
        return []
    out = [{'date': r['date'].strftime('%Y%m%d'), 'close': int(round(r['close'] * 100)),
            'high': int(round(r['high'] * 100)), 'low': int(round(r['low'] * 100))} for r in rows if r['close'] > 0]
    out.sort(key=lambda x: x['date'])
    return out


def load_watch_sectors():
    """(169) watch.json 「sectors」: 업종지수 코드(scripts/sector_list.csv) → [(코드, 이름)]"""
    try:
        with open(WATCH_FILE, encoding='utf-8') as f:
            codes = [str(c).zfill(4) for c in ((json.load(f) or {}).get('sectors') or [])]
    except Exception:
        return []
    names = {}
    try:
        for line in open(os.path.join(SCRIPT_DIR, 'sector_list.csv'), encoding='utf-8'):
            pt = line.strip().split(',')
            if len(pt) >= 3 and not line.startswith('#'):
                nm, mk = pt[1].strip(), pt[2].strip()
                # KRX·코스피200 섹터는 이름에 이미 구분이 있음(KRX 헬스케어·K헬스케어), 나머지는 「코스피 의약품」「코스닥 제약」
                names[pt[0].strip()] = nm if (mk in ('KRX', '코스피200') or nm.startswith(mk) or nm.startswith('KOSPI')) else f'{mk} {nm}'
    except Exception:
        pass
    fix = {'0001': '코스피', '1001': '코스닥'}
    return [(c, fix.get(c) or names.get(c, c)) for c in codes]


def load_watch_etfs():
    """(169) watch.json 「etfs」: "all"이면 scripts/etf_list.csv 전부, 목록이면 그 코드만 → [(코드, 이름)]"""
    try:
        with open(WATCH_FILE, encoding='utf-8') as f:
            want = (json.load(f) or {}).get('etfs')
    except Exception:
        return []
    if not want:
        return []
    rows = []
    try:
        for line in open(os.path.join(SCRIPT_DIR, 'etf_list.csv'), encoding='utf-8'):
            pt = line.strip().split(',')
            if len(pt) >= 2 and not line.startswith('#'):
                rows.append((pt[0].strip(), pt[1].strip(), pt[2].strip() if len(pt) > 2 else ''))
    except Exception:
        return []
    if want == 'all':
        return rows
    keep = {str(c).zfill(6) for c in want}
    return [r for r in rows if r[0] in keep]


def etf_daily_close(conn, code, bars):
    """(169) ETF 이번 주 봉 종가 → 일봉 DB(15:42 수집 = 15:30 종가)의 마지막 날 값(같은 주일 때만). ETF는 공식 종가 파일에 없음."""
    if not conn or not bars:
        return
    try:
        cur = conn.cursor()
        cur.execute("SELECT TO_CHAR(trade_date,'YYYYMMDD'), close_price FROM daily_prices WHERE stock_code = :c "
                    "AND trade_date = (SELECT MAX(trade_date) FROM daily_prices WHERE stock_code = :c)", {'c': code})
        r = cur.fetchone(); cur.close()
    except Exception:
        return
    if r and r[1] and r[0] >= bars[-1]['date'] and (datetime.strptime(r[0], '%Y%m%d') - datetime.strptime(bars[-1]['date'], '%Y%m%d')).days < 7:
        bars[-1]['close'] = int(r[1])


# ── 이동평균 ──
def add_ma(bars):
    for i, bar in enumerate(bars):
        bar['wma5']  = round(sum(bars[j]['close'] for j in range(i-4, i+1)) / 5) if i >= 4 else None
        bar['wma10'] = round(sum(bars[j]['close'] for j in range(i-9, i+1)) / 10) if i >= 9 else None
        bar['wma40'] = round(sum(bars[j]['close'] for j in range(i-39, i+1)) / 40) if i >= 39 else None   # (147) 상승장 판정
    return bars


# ── Oracle DB ──
def get_db():
    import oracledb
    return oracledb.connect(
        user='ADMIN',
        password=os.environ.get('ORACLE_DB_PASSWORD', ''),
        dsn='db1007_tp',
        config_dir=WALLET_DIR,
        wallet_location=WALLET_DIR,
        wallet_password=os.environ.get('ORACLE_WALLET_PASSWORD', ''))


def ensure_table(conn):
    """MA_SIGNALS 테이블 없으면 생성."""
    cur = conn.cursor()
    cur.execute("""
        SELECT COUNT(*) FROM user_tables WHERE table_name = 'MA_SIGNALS'
    """)
    if cur.fetchone()[0] == 0:
        print('📦 MA_SIGNALS 테이블 생성...')
        cur.execute("""
            CREATE TABLE MA_SIGNALS (
                id            NUMBER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                stock_code    VARCHAR2(10)  NOT NULL,
                stock_name    VARCHAR2(50),
                signal_date   VARCHAR2(10)  NOT NULL,
                signal_type   VARCHAR2(20)  NOT NULL,
                close_price   NUMBER,
                wma5          NUMBER,
                wma10         NUMBER,
                wma10_ratio   NUMBER(5,1),
                ride_start_price NUMBER,
                ride_peak_price  NUMBER,
                ride_gain_pct    NUMBER(6,2),
                peak_drop_pct    NUMBER(6,2),
                created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                CONSTRAINT uq_ma_signal UNIQUE (stock_code, signal_date, signal_type)
            )
        """)
        conn.commit()
        print('  ✅ 테이블 생성 완료')


def save_signal(conn, sig):
    """시그널 1건 DB 저장 (중복 무시)."""
    cur = conn.cursor()
    try:
        cur.execute("""
            INSERT INTO MA_SIGNALS
                (stock_code, stock_name, signal_date, signal_type,
                 close_price, wma5, wma10, wma10_ratio,
                 ride_start_price, ride_peak_price, ride_gain_pct, peak_drop_pct)
            VALUES
                (:code, :name, :sdate, :stype,
                 :close, :wma5, :wma10, :ratio,
                 :rstart, :rpeak, :rgain, :pdrop)
        """, {
            'code':   sig.get('code'),
            'name':   sig.get('name'),
            'sdate':  sig.get('signal_date'),
            'stype':  sig.get('signal_type'),
            'close':  sig.get('close'),
            'wma5':   sig.get('wma5'),
            'wma10':  sig.get('wma10'),
            'ratio':  sig.get('ratio'),
            'rstart': sig.get('ride_start_price'),
            'rpeak':  sig.get('ride_peak_price'),
            'rgain':  sig.get('ride_gain_pct'),
            'pdrop':  sig.get('peak_drop_pct'),
        })
        conn.commit()
        return True
    except Exception as e:
        if 'ORA-00001' in str(e):  # unique constraint
            return False
        print(f'  ⚠️ DB 저장 실패 ({sig.get("name")}): {e}')
        conn.rollback()
        return False


# ── 분석 엔진 ──
def get_ratio_bucket(ratio):
    """10WMA/종가 비율 구간."""
    if ratio > 80:
        return 'above_80'
    elif ratio > 70:
        return '70_80'
    elif ratio > 60:
        return '60_70'
    else:
        return 'below_60'


def analyze_stock(bars, prev_state):
    """
    종목 1개 분석.
    Returns: (current_state, signals[])
    """
    if len(bars) < 10:
        return None, []

    bars = add_ma(bars)
    latest = bars[-1]
    prev = bars[-2] if len(bars) >= 2 else None

    if latest['wma5'] is None or latest['wma10'] is None:
        return None, []

    close = latest['close']
    wma5  = latest['wma5']
    wma10 = latest['wma10']
    wma40 = latest.get('wma40')
    above_5  = close >= wma5
    above_10 = close > wma10
    uptrend  = wma40 is not None and wma10 > wma40   # (147) 상승장 = 10주선 > 40주선 (40주 안 된 종목은 상승장 아님)
    # (156) 10주선이 40주선의 몇 % 자리인지 + 10주선이 40주선 위(또는 아래)에 몇 주째 있는지 (사용자 156)
    pct40 = round(wma10 / wma40 * 100, 1) if wma40 else None
    streak40, streak40_capped = 0, False
    if wma40:
        side = wma10 > wma40
        for b in reversed(bars):
            if b.get('wma40') is None or b.get('wma10') is None:
                streak40_capped = True; break      # 받은 주봉 처음까지 같은 쪽 = 「N주 이상」
            if (b['wma10'] > b['wma40']) != side:
                break
            streak40 += 1

    signals = []
    date_label = f'{latest["date"][:4]}-{latest["date"][4:6]}-{latest["date"][6:]}'

    # ── 10WMA/종가 비율 (상승장만) ──
    ratio = round(wma10 / close * 100, 1) if close > 0 else 100
    ratio_bucket = get_ratio_bucket(ratio) if uptrend else 'downtrend'

    # (147) 직전 주봉으로 직전 구간을 다시 계산(상태 파일 대신 — 기준 바꾼 첫 주 가짜 신호 막음)
    prev_bucket = 'above_80'
    if prev and prev.get('wma10') and prev.get('wma40') and prev['close'] > 0:
        prev_bucket = get_ratio_bucket(round(prev['wma10'] / prev['close'] * 100, 1)) if prev['wma10'] > prev['wma40'] else 'downtrend'
    if prev and prev.get('wma10') and prev.get('wma40') and wma40 is not None:
        if prev['wma10'] >= prev['wma40'] and wma10 < wma40:
            signals.append({'signal_type': 'cross_down', 'signal_date': date_label, 'ratio': ratio})
        elif prev['wma10'] <= prev['wma40'] and wma10 > wma40:
            signals.append({'signal_type': 'cross_up', 'signal_date': date_label, 'ratio': ratio})

    # 새로 진입한 구간만 알림 (이전보다 악화된 경우)
    bucket_rank = {'above_80': 0, '70_80': 1, '60_70': 2, 'below_60': 3, 'downtrend': -1}
    curr_rank = bucket_rank.get(ratio_bucket, -1)
    prev_rank = bucket_rank.get(prev_bucket, -1)

    if uptrend and prev_rank >= 1 and curr_rank == 0:   # (147) 과열(80 아래)에서 80 위로 돌아옴 = 정상 복귀
        signals.append({'signal_type': 'back_80', 'signal_date': date_label, 'ratio': ratio})
    if uptrend and curr_rank > prev_rank and curr_rank >= 1:
        if ratio_bucket == 'below_60':
            signals.append({
                'signal_type': 'ratio_60',
                'signal_date': date_label,
                'ratio': ratio,
            })
        elif ratio_bucket == '60_70':
            signals.append({
                'signal_type': 'ratio_70',
                'signal_date': date_label,
                'ratio': ratio,
            })
        elif ratio_bucket == '70_80':
            signals.append({
                'signal_type': 'ratio_80',
                'signal_date': date_label,
                'ratio': ratio,
            })

    # ── 5WMA 라이드 추적 ──
    prev_above_5 = prev_state.get('above_5wma', False)
    ride_start   = prev_state.get('ride_start_price')
    ride_peak    = prev_state.get('ride_peak', 0)
    threshold_hit = prev_state.get('threshold_hit', False)
    break_count  = prev_state.get('break_count', 0)

    # 새 돌파 → 라이드 시작
    if above_5 and not prev_above_5 and ride_start is None:
        ride_start = close
        ride_peak = close
        threshold_hit = False
        break_count = 0

    # 라이드 중 고점 갱신
    if above_5 and ride_start is not None:
        if close > ride_peak:
            ride_peak = close
        gain = (close / ride_start - 1) * 100 if ride_start > 0 else 0
        if gain >= 30:
            threshold_hit = True

    # 이탈 감지
    if not above_5 and prev_above_5 and ride_start is not None and threshold_hit:
        break_count += 1
        gain_now  = round((close / ride_start - 1) * 100, 2) if ride_start > 0 else 0
        peak_drop = round((close / ride_peak - 1) * 100, 2) if ride_peak > 0 else 0

        if break_count == 1:
            signals.append({
                'signal_type': 'break_1st',
                'signal_date': date_label,
                'ride_start_price': ride_start,
                'ride_peak_price': ride_peak,
                'ride_gain_pct': gain_now,
                'peak_drop_pct': peak_drop,
            })
        elif break_count == 2:
            signals.append({
                'signal_type': 'break_2nd',
                'signal_date': date_label,
                'ride_start_price': ride_start,
                'ride_peak_price': ride_peak,
                'ride_gain_pct': gain_now,
                'peak_drop_pct': peak_drop,
            })

    # 재돌파 (이탈 후 복귀) — 라이드 이어감
    if above_5 and not prev_above_5 and ride_start is not None:
        pass  # 유지

    # 라이드 완전 종료: 10주선 하회 or 3차 이탈
    if ride_start is not None:
        if (wma10 and close < wma10) or break_count >= 3:
            ride_start = None
            ride_peak = 0
            threshold_hit = False
            break_count = 0

    # 현재 상태
    new_state = {
        'above_5wma':      above_5,
        'close':           close,
        'wma5':            wma5,
        'wma10':           wma10,
        'wma40':           wma40,
        'uptrend':         uptrend,
        'pct40':           pct40,
        'streak40':        streak40,
        'streak40_capped': streak40_capped,
        'ratio':           ratio,
        'ratio_bucket':    ratio_bucket,
        'ride_start_price': ride_start,
        'ride_peak':       ride_peak,
        'threshold_hit':   threshold_hit,
        'break_count':     break_count,
    }

    return new_state, signals


# ── 텔레그램 메시지 구성 ──
# (147) 관심 종목만 보냄(사용자: 「전 종목 말고 그때그때 관심 종목만 지금 지표가 몇인지」). 전 종목 구간·5주선 이탈 목록은 /strategy/ 페이지에만.
BUCKET_TXT = {'above_80': '80 위', '70_80': '70~80 · 재매수 관점', '60_70': '60~70 · 기세 확인',
              'below_60': '🔵 60 아래 · 매도 가까움', 'downtrend': ''}
SIGNAL_TXT = {'ratio_80': '80 아래로 들어옴(과열 시작)', 'ratio_70': '⚠️ 70 아래로 들어옴(기세 확인)',
              'ratio_60': '🔵 60 아래로 들어옴(매도 가까움)', 'back_80': '80 위로 복귀(정상 — 분할매수 관점)',
              'cross_down': '🔽 10주선이 40주선 아래로(주도주 끝 신호)', 'cross_up': '🔺 10주선이 40주선 위로(상승장 시작)',
              'break_1st': '⚡ 30%+ 오른 뒤 5주선 1차 이탈', 'break_2nd': '💥 30%+ 오른 뒤 5주선 2차 이탈'}


def _detail_lines(name, st, signals, code):
    name = _h.escape(name)   # (169) 텔레그램 HTML — 「S&P500」의 &가 글 전체를 깨뜨림
    lines = [(f"<b>{name}</b> {st['close']:,} · <b>{st['ratio']:.1f}%</b> " + BUCKET_TXT.get(st['ratio_bucket'], '')).rstrip()]
    sub = ['상승장' if st.get('uptrend') else '상승장 아님', '5주선 ' + ('위' if st.get('above_5wma') else '아래')]
    if st.get('threshold_hit'):
        sub.append(f"30%+ 라이드 중(이탈 {st.get('break_count', 0)}회)")
    lines.append('  ' + ' · '.join(sub))
    if st.get('pct40') is not None:   # (156)
        up = st['pct40'] > 100 or (st['pct40'] == 100 and st.get('uptrend'))
        n = '%d주%s' % (st.get('streak40', 0), ' 이상' if st.get('streak40_capped') else '째')
        lines.append('  40주선: 10주선 <b>%.1f%%</b> · %s %s' % (st['pct40'], '🔺 위' if up else '🔽 아래', n))
    else:
        lines.append('  40주선: 아직 없음(주봉 40개 안 됨)')
    for sg in [x for x in signals if x.get('code') == code]:
        lines.append('  이번 주: ' + SIGNAL_TXT.get(sg['signal_type'], sg['signal_type']))
    return lines


def build_telegram_msgs(date_label, watch, states, signals, sectors=(), etfs=()):
    """① 관심 종목 — 자세히(종목마다 3~4줄). (169) ② 지수·업종·ETF — 한 줄씩, 상승장/아님으로 묶어 한 통 더.
    sectors = [(코드, 이름)] → states 키 'IX'+코드(값 ×100) · etfs = [(코드, 이름, 구분)] → 'EF'+코드."""
    md = date_label[5:].replace("-", "/")
    lines = [f'📐 <b>나만의 지표 — {md} 주봉</b>',
             '10주선 ÷ 종가 (낮을수록 과열) · 상승장 = 10주선 > 40주선',
             '40주선 = 10주선이 40주선의 몇 % 자리(100 넘으면 위) · 위·아래 몇 주째', '']
    for code, name in watch:
        st = states.get(code)
        if not st:
            lines += [f'<b>{_h.escape(name)}</b> — 수집 목록 밖(값 없음)', '']
            continue
        lines += _detail_lines(name, st, signals, code) + ['']
    msgs = ['\n'.join(lines).rstrip()]

    # (169) 순서: ① 시장 지수(코스피·코스닥 + 대표지수 ETF) 고정 순서 → ② 업종지수 → ③ ETF. ②③은 상승장(과열 순) 먼저, 그다음 아님(40주선에 가까운 순)
    TOP = ('0001', '1001')
    g_idx = [('IX' + c, n) for c in TOP for cc, n in sectors if cc == c] + [('EF' + c, n) for c, n, cat in etfs if cat == '대표지수']
    g_sec = [('IX' + c, n) for c, n in sectors if c not in TOP]
    g_etf = [('EF' + c, n) for c, n, cat in etfs if cat != '대표지수']
    if not (g_idx or g_sec or g_etf):
        return msgs
    miss = []
    def one(key, name, st):
        up = bool(st.get('uptrend'))
        n = '%d주%s' % (st.get('streak40', 0), ' 이상' if st.get('streak40_capped') else '째')
        t = f"{'🔺' if up else '🔽'} {_h.escape(name)} <b>{st['ratio']:.1f}%</b> · 40주선 {st['pct40']:.1f}% {'위' if up else '아래'} {n}"
        if not st.get('above_5wma'):
            t += ' · 5주선 아래'
        for sg in [x for x in signals if x.get('code') == key]:
            t += ' · ' + SIGNAL_TXT.get(sg['signal_type'], sg['signal_type'])
        return t
    def block(title, group, keep_order):
        rows = []
        for key, name in group:
            st = states.get(key)
            if not st or st.get('pct40') is None:
                miss.append(name); continue
            rows.append((key, name, st))
        if not rows:
            return []
        if not keep_order:
            ups = sorted([x for x in rows if x[2].get('uptrend')], key=lambda x: x[2]['ratio'])       # 상승장: 과열 순
            dns = sorted([x for x in rows if not x[2].get('uptrend')], key=lambda x: -x[2]['pct40'])  # 아님: 전환에 가까운 순
            rows = ups + dns
            title += f" — 상승장 {len(ups)} · 아님 {len(dns)}"
        return ['', f'<b>{title}</b>'] + [one(*x) for x in rows]
    l2 = [f'📊 <b>지수·업종·ETF — {md} 주봉</b>',
          '앞 숫자 = 10주선 ÷ 종가 · 40주선 % = 10주선이 40주선의 몇 % · 위/아래로 바뀐 지 몇 주째',
          '업종·ETF는 🔺상승장(과열 순) 먼저, 🔽아님(전환에 가까운 순) 다음']
    l2 += block('시장', g_idx, True) + block('업종지수', g_sec, False) + block('ETF', g_etf, False)
    if miss:
        l2 += ['', '값 없음(못 받음·주봉 40개 안 됨): ' + _h.escape(', '.join(miss))]
    msgs.append('\n'.join(l2))
    return msgs


def load_watch(stocks):
    w = {}
    try:
        with open(WATCH_FILE, encoding='utf-8') as f:
            w = json.load(f) or {}
    except Exception:
        pass
    codes = [str(c).zfill(6) for c in (w.get('codes') or DEFAULT_WATCH)]
    names = {s['code']: s['name'] for s in stocks}
    return [(c, names.get(c, c)) for c in codes]


def git_priv(*a):
    return subprocess.run(['git', '-C', PRIV] + list(a), capture_output=True, text=True)


def push_priv(date_label):
    """(147) 비공개 레포에 결과 올림 — export_watch_prices 방식(거부되면 한 번 더 pull 후 push)."""
    git_priv('add', OUT_REL)
    r = git_priv('-c', 'user.name=swingfarmer-vm', '-c', 'user.email=vm@swingfarmer.local',
                 'commit', '-q', '-m', 'auto: 이평선 시그널 %s' % date_label)
    if r.returncode:
        print('  ⚠ commit 안 됨(바뀐 것 없음?):', (r.stderr or r.stdout).strip()[-200:]); return
    r = git_priv('push', '-q', 'origin', 'HEAD:main')
    if r.returncode:
        r2 = pull_rebase(git_priv)
        r = git_priv('push', '-q', 'origin', 'HEAD:main') if not r2.returncode else r2
    print('  ✅ sf-private push' if not r.returncode else '  ❌ sf-private push 실패: ' + r.stderr.strip()[-300:])


# ── (173) 평일 잠정판 — DB만 읽음 ──
DAILY_FILE = os.path.join(OUT_DIR, 'daily.json')


def _monday(d):
    return d - timedelta(days=d.weekday())


def daily_bars(weekly, daily, asof):
    """weekly·daily = [(date, 종가)] 오름차순 → (이번 주까지 주봉 목록, 보정 배수). 이번 주 일봉이 없으면 (None, 1).
    지난주까지는 DB 주봉, 빠진 주만 일봉으로 채움. 이번 주 = 일봉 마지막 종가.
    주중에 액면분할·권리락이 있으면 일봉(최근 10일은 매일 다시 받음)만 새 기준이라, 지난주 종가가 0.5% 넘게 다르면 옛 주봉을 그 배수로 맞춤."""
    this = _monday(asof)
    wk = {_monday(d): c for d, c in weekly if _monday(d) < this}
    dw = {}
    for d, c in daily:
        if d <= asof:
            dw[_monday(d)] = (d, c)          # 오름차순이라 그 주 마지막 날이 남음
    if this not in dw:
        return None, 1
    adj, last = 1, this - timedelta(days=7)
    if wk.get(last) and last in dw and abs(dw[last][1] / wk[last] - 1) > 0.005:
        adj = dw[last][1] / wk[last]
        wk = {m: c * adj for m, c in wk.items()}
    if wk:
        first = max(wk)
        for m, (_d, c) in dw.items():
            if first < m < this:
                wk[m] = c
    bars = [{'date': m.strftime('%Y%m%d'), 'close': int(round(wk[m]))} for m in sorted(wk)]
    bars.append({'date': dw[this][0].strftime('%Y%m%d'), 'close': int(dw[this][1])})
    return bars, adj


def _as_date(v):
    return v.date() if isinstance(v, datetime) else v


def run_daily(args):
    from itertools import groupby
    asof = datetime.strptime(args.asof, '%Y-%m-%d').date() if args.asof else date.today()
    print(f'📊 이평선 시그널 잠정판 {datetime.now():%Y-%m-%d %H:%M} (기준일 {asof})')
    stocks = load_stock_list()
    if args.only:
        keep = {c.strip().zfill(6) for c in args.only.split(',') if c.strip()}
        stocks = [s for s in stocks if s['code'] in keep]
    codes = {s['code'] for s in stocks}
    if not args.dry:
        r = pull_rebase(git_priv)
        if r.returncode:
            print('  ⚠ sf-private pull 실패:', r.stderr.strip()[-200:])
    latest = {}
    try:
        with open(LATEST_FILE, encoding='utf-8') as f:
            latest = json.load(f)
    except Exception:
        pass

    conn = get_db()
    cur = conn.cursor()
    cur.arraysize = 2000
    # 종목별로 묶어 읽음(메모리 1GB — 전부 쌓지 않고 종목 하나씩 넘김)
    cur.execute("""SELECT stock_code, trade_date, close_price FROM daily_prices
                   WHERE trade_date >= :a AND trade_date <= :b AND close_price > 0 ORDER BY stock_code, trade_date""",
                {'a': datetime.combine(asof - timedelta(days=30), datetime.min.time()), 'b': datetime.combine(asof, datetime.min.time())})
    daily = {c: [(_as_date(r[1]), float(r[2])) for r in g] for c, g in groupby(cur, key=lambda r: r[0]) if c in codes}
    if not daily:
        print('❌ 일봉이 없음'); conn.close(); sys.exit(1)
    day = max(v[-1][0] for v in daily.values())
    have = sum(1 for v in daily.values() if v[-1][0] == day)
    label = day.isoformat()
    if not args.asof:
        if day != asof:
            print(f'  오늘({asof}) 일봉 없음(휴장 또는 15:42 수집 실패) — 마지막 {day}, 저장 안 함'); conn.close(); return
        if have < len(stocks) * 0.9:
            print(f'❌ 오늘 일봉이 {have}/{len(stocks)}종목뿐 — 15:42 수집이 덜 끝났거나 실패, 저장 안 함'); conn.close(); sys.exit(1)
        if latest.get('date', '') >= label:
            print(f'  확정판({latest["date"]})이 이미 있음 — 저장 안 함'); conn.close(); return
    prev_states = {}
    if os.path.exists(STATE_FILE) and not args.asof:      # 5주선 이탈 추적은 지난 금요일 상태에서 이어 봄(저장은 안 함)
        with open(STATE_FILE, encoding='utf-8') as f:
            prev_states = json.load(f)

    names = {s['code']: s['name'] for s in stocks}
    states, signals, adjs, miss = {}, [], [], []
    cur.execute("""SELECT stock_code, trade_date, close_price FROM period_prices
                   WHERE period = 'W' AND trade_date >= :a AND trade_date <= :b AND close_price > 0 ORDER BY stock_code, trade_date""",
                {'a': datetime.combine(asof - timedelta(days=DAYS_BACK), datetime.min.time()), 'b': datetime.combine(asof, datetime.min.time())})
    for code, g in groupby(cur, key=lambda r: r[0]):
        if code not in codes or code not in daily:
            continue
        bars, adj = daily_bars([(_as_date(r[1]), float(r[2])) for r in g], daily[code], day)
        if not bars or len(bars) < 10:
            continue
        ps = dict(prev_states.get(code, {}))
        if adj != 1:
            adjs.append(f'{names[code]} ×{adj:.3f}')
            for k in ('ride_start_price', 'ride_peak'):
                if ps.get(k):
                    ps[k] = int(round(ps[k] * adj))
        st, sigs = analyze_stock(bars, ps)
        if st is None:
            continue
        p = bars[-2]
        st = {'name': names[code], **st, 'fri_ratio': round(p['wma10'] / p['close'] * 100, 1) if p.get('wma10') else None}
        if adj != 1:
            st['adj'] = round(adj, 6)
        states[code] = st
        for sg in sigs:
            sg.update(code=code, name=names[code], close=st['close'], wma5=st['wma5'], wma10=st['wma10'], signal_date=label)
            sg.setdefault('ratio', st['ratio'])
            signals.append(sg)
    cur.close(); conn.close()
    states = {s['code']: states[s['code']] for s in stocks if s['code'] in states}      # 확정판과 같은 순서
    miss = [s['name'] for s in stocks if s['code'] not in states]
    summary = {'total': len(states), 'uptrend': sum(1 for v in states.values() if v['ratio_bucket'] != 'downtrend'),
               'active_rides': sum(1 for v in states.values() if v.get('threshold_hit'))}
    print(f'   {label} · 계산 {summary["total"]}/{len(stocks)}종목 · 상승장 {summary["uptrend"]} · 이번 주 들어 바뀐 것 {len(signals)}건')
    if adjs:
        print('   주가 기준 바뀜(분할·권리락)으로 옛 주봉 맞춤:', ', '.join(adjs[:10]))
    if miss:
        print(f'   값 없음 {len(miss)}: ' + ', '.join(miss[:15]))

    if args.asof:       # 그날 확정판과 대조
        f = os.path.join(OUT_DIR, f'{args.asof}.json')
        if os.path.exists(f):
            with open(f, encoding='utf-8') as fp:
                old = json.load(fp)['all_states']
            both = [c for c in states if c in old]
            bad = [c for c in both if any((states[c].get(k) or 0) != (old[c].get(k) or 0) for k in ('close', 'wma5', 'wma10', 'wma40', 'ratio', 'ratio_bucket'))]
            print(f'   확정판 {args.asof}과 대조: 같음 {len(both) - len(bad)} · 다름 {len(bad)}')
            for c in bad[:10]:
                print('    ', names[c], [(k, old[c].get(k), states[c].get(k)) for k in ('close', 'wma10', 'wma40', 'ratio') if old[c].get(k) != states[c].get(k)])
    if args.dry or args.asof or args.only:
        for w, n in load_watch(stocks):
            if w in states:
                print(f"   ⭐ {n} {states[w]['close']:,} · {states[w]['ratio']}% (지난 금요일 {states[w]['fri_ratio']}%) · {states[w]['ratio_bucket']}")
        print('(시험 — 저장 안 함)')
        return
    if summary['total'] < len(stocks) * 0.9:
        print('❌ 계산된 종목이 90% 아래 — 저장 안 함'); sys.exit(1)
    out = {'date': label, 'provisional': True, 'at': datetime.now().strftime('%Y-%m-%d %H:%M'), 'week_start': _monday(day).isoformat(),
           'base': latest.get('date'), 'summary': summary, 'signals': signals,
           'watchlist': {w: states[w] for w, _n in load_watch(stocks) if w in states}, 'all_states': states}
    tmp = DAILY_FILE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, separators=(',', ':'))
    os.replace(tmp, DAILY_FILE)
    push_priv(label + ' 잠정')
    print('✅ 잠정판 저장:', DAILY_FILE)


# ── 메인 ──
def main():
    ap = argparse.ArgumentParser(description='이평선 시그널(10주선÷종가) — 금요일 크론')
    ap.add_argument('--dry', action='store_true', help='화면에만(DB·파일·push·텔레그램 안 함)')
    ap.add_argument('--only', default='', help='이 종목만(쉼표, 시험용 — --dry와 같이)')
    ap.add_argument('--daily', action='store_true', help='(173) 평일 잠정판 — DB만 읽어 daily.json (KIS·텔레그램·상태 저장 안 함)')
    ap.add_argument('--asof', default='', help='(173) --daily와 같이: 이 날짜까지로 계산해 확정판과 대조(저장 안 함)')
    args = ap.parse_args()
    if args.daily:
        return run_daily(args)
    if not KIS_APP_KEY or not KIS_APP_SECRET:
        print('❌ KIS_APP_KEY / KIS_APP_SECRET 환경변수 필요')
        sys.exit(1)

    today = date.today()
    date_label = today.strftime('%Y-%m-%d')

    print(f'📊 이평선 시그널 스크리너 시작: {date_label}')

    token = get_access_token()
    stocks = load_stock_list()
    if not stocks:
        print('❌ 종목 리스트 없음')
        sys.exit(1)
    keep = set()
    if args.only:
        keep = {c.strip().zfill(6) for c in args.only.split(',') if c.strip()}
        stocks = [s for s in stocks if s['code'] in keep]
        print(f'  --only: {len(stocks)}종목')
    if not args.dry:
        r = pull_rebase(git_priv)
        if r.returncode:
            print('  ⚠ sf-private pull 실패:', r.stderr.strip()[-200:])
    os.makedirs(OUT_DIR, exist_ok=True)

    # DB 연결 & 테이블 확인
    conn = None
    if args.dry:
        print('  (dry — DB 안 씀)')
    else:
        try:
            conn = get_db()
            ensure_table(conn)
            print('🗄️ Oracle 연결 완료')
        except Exception as e:
            print(f'⚠️ Oracle 연결 실패 — DB 저장 없이 진행: {e}')

    # 이전 상태 로드
    prev_states = {}
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, 'r', encoding='utf-8') as f:
            prev_states = json.load(f)

    new_states = {}
    all_signals = []
    errors = 0
    summary = {'total': 0, 'uptrend': 0, 'active_rides': 0}

    for i, stock in enumerate(stocks):
        code = stock['code']
        name = stock['name']

        bars = fetch_weekly_bars(token, code)
        time.sleep(CALL_DELAY)

        if len(bars) < 10:
            errors += 1
            continue

        prev_st = prev_states.get(code, {})
        new_st, signals = analyze_stock(bars, prev_st)

        if new_st is None:
            errors += 1
            continue

        new_states[code] = new_st
        summary['total'] += 1

        if new_st['ratio_bucket'] != 'downtrend':
            summary['uptrend'] += 1

        if new_st.get('threshold_hit'):
            summary['active_rides'] += 1

        # 시그널에 종목 정보 추가
        for sig in signals:
            sig['code'] = code
            sig['name'] = name
            sig['close'] = new_st['close']
            sig['wma5'] = new_st['wma5']
            sig['wma10'] = new_st['wma10']
            if 'ratio' not in sig:
                sig['ratio'] = new_st['ratio']
            all_signals.append(sig)

            # DB 저장
            if conn:
                save_signal(conn, sig)

        # 진행률
        if (i + 1) % 50 == 0:
            print(f'  진행: {i+1}/{len(stocks)} (시그널 {len(all_signals)}건)')

    print(f'\n📊 처리 완료: {summary["total"]}개 (에러 {errors})')
    print(f'   상승장: {summary["uptrend"]}개')
    print(f'   30%+ 라이드: {summary["active_rides"]}개')
    print(f'   신규 시그널: {len(all_signals)}건')

    # ── (169) 지수·업종 (watch.json 「sectors」) — 전체 통계·DB에는 안 넣고 상태 이어 가기·텔레그램만 ──
    sectors = [] if args.only else load_watch_sectors()
    sector_states, sector_signals = {}, []
    for scode, sname in sectors:
        k = 'IX' + scode
        bars = fetch_sector_weekly(token, scode)
        if len(bars) < 10:
            print(f'  ⚠ 지수·업종 {sname}({scode}) 주봉 못 받음'); continue
        st, sigs = analyze_stock(bars, prev_states.get(k, {}))
        if st is None:
            continue
        new_states[k] = st
        sector_states[k] = dict(st, name=sname, scale=100)
        for sg in sigs:
            sg['code'] = k; sg['name'] = sname; sector_signals.append(sg)
    if sectors:
        print(f'   지수·업종: {len(sector_states)}/{len(sectors)}개')
    etfs = [] if args.only else load_watch_etfs()
    etf_states = {}
    for ecode, ename, _cat in etfs:
        k = 'EF' + ecode
        bars = fetch_weekly_bars(token, ecode)
        time.sleep(CALL_DELAY)
        if len(bars) < 10:
            print(f'  ⚠ ETF {ename}({ecode}) 주봉 못 받음'); continue
        etf_daily_close(conn, ecode, bars)
        st, sigs = analyze_stock(bars, prev_states.get(k, {}))
        if st is None:
            continue
        new_states[k] = st
        etf_states[k] = dict(st, name=ename)
        for sg in sigs:
            sg['code'] = k; sg['name'] = ename; sector_signals.append(sg)
    if etfs:
        print(f'   ETF: {len(etf_states)}/{len(etfs)}개')

    # ── 관심종목 현황 수집 ──
    watch = load_watch(stocks if not args.only else load_stock_list())
    if args.only:
        watch = [w for w in watch if w[0] in keep] or [(s['code'], s['name']) for s in stocks]
    watchlist_states = {}
    for wcode, wname in watch:
        if wcode in new_states:
            ws = dict(new_states[wcode])
            ws['name'] = wname
            watchlist_states[wcode] = ws
    summary['watchlist_states'] = watchlist_states

    if args.dry:
        print('\n── (dry) 텔레그램으로 갈 글 ──')
        for m in build_telegram_msgs(date_label, watch, new_states, all_signals + sector_signals, sectors, etfs):
            print(m); print('────')
        for s_ in all_signals:
            print(f"  [{s_['signal_type']}] {s_['name']} ratio={s_.get('ratio','')}")
        print('(dry — 파일·DB·push·텔레그램 안 함)')
        return

    # ── 상태 저장 ──
    with open(STATE_FILE, 'w', encoding='utf-8') as f:
        json.dump(new_states, f, ensure_ascii=False, indent=1)

    # ── latest.json ──
    output = {
        'date': date_label,
        'summary': summary,
        'signals': all_signals,
        'watchlist': watchlist_states,
        'sectors': sector_states,   # (169) 지수·업종 — close·이평선은 ×100
        'etfs': etf_states,         # (169) ETF(scripts/etf_list.csv)
        'all_states': {code: {
            'name': next((s['name'] for s in stocks if s['code'] == code), code),
            **st
        } for code, st in new_states.items() if not code.startswith(('IX', 'EF'))},
    }
    with open(LATEST_FILE, 'w', encoding='utf-8') as f:
        json.dump(output, f, ensure_ascii=False, indent=1)

    # ── 날짜별 아카이브 ──
    archive_path = os.path.join(OUT_DIR, f'{date_label}.json')
    with open(archive_path, 'w', encoding='utf-8') as f:
        json.dump(output, f, ensure_ascii=False, indent=1)

    # index.json 갱신
    index = []
    if os.path.exists(INDEX_FILE):
        with open(INDEX_FILE, 'r', encoding='utf-8') as f:
            index = json.load(f)
    if date_label not in index:
        index.append(date_label)
        index.sort(reverse=True)
    with open(INDEX_FILE, 'w', encoding='utf-8') as f:
        json.dump(index, f, ensure_ascii=False)

    # ── 시그널 상세 출력 ──
    if all_signals:
        print('\n── 시그널 상세 ──')
        for s in all_signals:
            print(f"  [{s['signal_type']}] {s['name']} ratio={s.get('ratio','')} "
                  f"gain={s.get('ride_gain_pct','')} peak_drop={s.get('peak_drop_pct','')}")

    push_priv(date_label)

    # ── 텔레그램 (봇 DM만, 관심 종목만 — 147) ──
    msgs = build_telegram_msgs(date_label, watch, new_states, all_signals + sector_signals, sectors, etfs)
    for i, msg in enumerate(msgs):
        send_dm(msg)
        if i < len(msgs) - 1:
            time.sleep(0.3)
    print(official_close.summary())
    print(f'\n✅ 완료: {date_label} (텔레그램 {len(msgs)}건 발송)')

    if conn:
        conn.close()


if __name__ == '__main__':
    main()
