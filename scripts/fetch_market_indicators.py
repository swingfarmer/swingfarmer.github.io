"""
주요 시장 지표 수집
==================
미국 지수(나스닥/S&P500/다우) + VIX + 미국 금리(2yr/10yr/30yr)
+ WTI 유가 + 코스피/코스닥 → data/market_indicators.json (최신)
+ data/market_history.json (일별 누적, 무제한 보관)

환율·금시세는 fetch_rates.py에서 수집 → data/rates.json 읽어서 통합.
yfinance 기반. 오라클 cron 아침 07:10 + 저녁 18:45.

환경변수: 없음 (yfinance는 키 불필요)
"""

import json
import os
import time
import traceback
from datetime import datetime, timezone, timedelta

import yfinance as yf

KST = timezone(timedelta(hours=9))
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(SCRIPT_DIR)
OUTPUT = os.path.join(ROOT_DIR, "data", "market_indicators.json")
HISTORY_FILE = os.path.join(ROOT_DIR, "data", "market_history.json")
RATES_FILE = os.path.join(ROOT_DIR, "data", "rates.json")
DELAY = 0.5  # yfinance rate limit 대비

# ── 수집 대상 ──
INDICATORS = {
    # 미국 지수
    "^GSPC":  {"name": "S&P 500",     "cat": "us_index", "unit": "pt"},
    "^IXIC":  {"name": "나스닥 종합",  "cat": "us_index", "unit": "pt"},
    "^DJI":   {"name": "다우 산업",    "cat": "us_index", "unit": "pt"},
    # 변동성
    "^VIX":   {"name": "VIX 공포지수", "cat": "volatility", "unit": ""},
    # 미국 금리
    "^IRX":   {"name": "미국 13주 T-Bill", "cat": "us_rate", "unit": "%"},
    "^FVX":   {"name": "미국 5년물",       "cat": "us_rate", "unit": "%"},
    "^TNX":   {"name": "미국 10년물",      "cat": "us_rate", "unit": "%"},
    "^TYX":   {"name": "미국 30년물",      "cat": "us_rate", "unit": "%"},
    # 원유
    "CL=F":   {"name": "WTI 원유",    "cat": "commodity", "unit": "$/bbl"},
    # (170 매크로분석 011 요청 ②) 달러인덱스·구리 — 기록 키 DXY·HGF. 처음 도는 날 market_history 빈 날을 야후 일봉으로 한 번 채움(fill_new_keys)
    "DX-Y.NYB": {"name": "달러인덱스",  "cat": "fx",        "unit": "pt",    "key": "DXY", "fill": True},
    "HG=F":   {"name": "구리 선물",    "cat": "commodity", "unit": "$/lb", "fill": True},
    # 한국 지수
    "^KS11":  {"name": "코스피",       "cat": "kr_index", "unit": "pt"},
    "^KQ11":  {"name": "코스닥",       "cat": "kr_index", "unit": "pt"},

    # 한국 프록시 (야간 방향성)
    "EWY":    {"name": "EWY(한국ETF)", "cat": "kr_proxy", "unit": "$"},

    # 한국 개별종목 (포트폴리오 종목 수익률 비교용)
    "005930.KS": {"name": "삼성전자",     "cat": "kr_stock", "unit": "₩"},
    "000660.KS": {"name": "SK하이닉스",   "cat": "kr_stock", "unit": "₩"},
    "042660.KS": {"name": "한화오션",     "cat": "kr_stock", "unit": "₩"},
    "010140.KS": {"name": "삼성중공업",   "cat": "kr_stock", "unit": "₩"},
    "003490.KS": {"name": "대한항공",     "cat": "kr_stock", "unit": "₩"},
    "000720.KS": {"name": "현대건설",     "cat": "kr_stock", "unit": "₩"},
    "004020.KS": {"name": "현대제철",     "cat": "kr_stock", "unit": "₩"},
    "028670.KS": {"name": "팬오션",       "cat": "kr_stock", "unit": "₩"},
}


_HIST_CACHE = None


def own_prev_close(ticker_str, market_time):
    """(111) 우리 기록(market_history.json)에서 '마지막 거래일 바로 앞 평일' 값.
    야후 ^KQ11 info.previousClose가 하루 늦게 오는 일이 있음(11/17: 11/16 종가 665.65 대신
    11/13 종가 699.66 → 등락률 -2.34%가 -7.09%로). 야후 일봉도 날짜가 빠짐(11/18 조회 때 11/17 없음)
    → 둘 다 못 믿어서 우리 기록과 대조. 앞 평일 기록이 없으면(VM이 안 돈 날 등) None = 검산 안 함.
    한국 장 마감 뒤(18:45)·장 전(07:52)에만 도니 한국 종목 기록값은 그날(또는 전날) 종가.
    """
    global _HIST_CACHE
    if not market_time:
        return None
    if _HIST_CACHE is None:
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                _HIST_CACHE = {h.get("date"): h for h in json.load(f)}
        except Exception:
            _HIST_CACHE = {}
    mdate = datetime.fromtimestamp(int(market_time), KST).date()
    p = mdate - timedelta(days=1)
    while p.weekday() >= 5:          # 토·일 건너뜀 (한국 공휴일도 크론이 돌아 기록이 있음)
        p -= timedelta(days=1)
    h = _HIST_CACHE.get(p.strftime("%Y-%m-%d")) or {}
    v = h.get(ticker_str.replace("^", "").replace("=", "").replace(".KS", ""))
    return float(v) if v else None


def fetch_indicator(ticker_str, meta):
    """yfinance로 단일 지표 수집."""
    try:
        tk = yf.Ticker(ticker_str)
        info = tk.info or {}

        price = info.get("regularMarketPrice") or info.get("previousClose")
        prev_close = info.get("previousClose")

        # (111) 전일 종가 검산 — 한국 지수·종목만(kr_index·kr_stock).
        # 미국 쪽은 기록 시각(KST 저녁)과 미국 장 날짜가 어긋나서 이 방식으로 못 봄
        if info.get("regularMarketPrice") and meta["cat"] in ("kr_index", "kr_stock"):
            op = own_prev_close(ticker_str, info.get("regularMarketTime"))
            if op and prev_close and abs(op - float(prev_close)) / op > 0.003:
                print(f"  ⚠ {ticker_str} 전일종가 야후 {prev_close} → 우리 기록 {op} 로 바꿈")
                prev_close = op

        if price is None or price == 0:
            # info 실패 시 history fallback
            hist = tk.history(period="5d")
            if hist is not None and len(hist) > 0:
                price = round(float(hist["Close"].iloc[-1]), 4)
                if len(hist) > 1:
                    prev_close = round(float(hist["Close"].iloc[-2]), 4)

        if price is None or price == 0:
            print(f"  ❌ {ticker_str} ({meta['name']}): 가격 없음")
            return None

        price = round(float(price), 4)
        change = round(price - float(prev_close), 4) if prev_close else 0
        change_pct = round((change / float(prev_close)) * 100, 2) if prev_close and prev_close != 0 else 0

        result = {
            "ticker": ticker_str,
            "key": hist_key(ticker_str),
            "name": meta["name"],
            "cat": meta["cat"],
            "unit": meta["unit"],
            "price": price,
            "prev_close": round(float(prev_close), 4) if prev_close else None,
            "change": change,
            "change_pct": change_pct,
        }
        print(f"  ✅ {ticker_str} ({meta['name']}): {price} ({change_pct:+.2f}%)")
        return result

    except Exception as e:
        print(f"  ❌ {ticker_str} ({meta['name']}): {e}")
        traceback.print_exc()
        return None


def hist_key(t):
    """market_history 키: 티커에서 특수문자 제거(^GSPC → GSPC, CL=F → CLF, 005930.KS → 005930), meta에 key가 있으면 그것(DX-Y.NYB → DXY)."""
    m = INDICATORS.get(t) or {}
    return m.get("key") or t.replace("^", "").replace("=", "").replace(".KS", "")


def fill_new_keys(history):
    """(170) 새로 넣은 지표(INDICATORS에 "fill": True — DXY·HGF)가 기록 날짜 중 비어 있으면 야후 일봉으로 그 날 종가를 한 번 채움.
    빈 날이 5일 이하면(평소: 휴장·하루 실패) 안 부름 → 처음 넣은 날만 호출. 미국 지표라 기록 날짜(KST)와 같은 날짜의 야후 종가가 없으면 그 앞 거래일 값."""
    if not history:
        return 0
    filled = 0
    first = history[0]["date"]
    for t, meta in INDICATORS.items():
        if not meta.get("fill"):      # 새로 넣은 지표만 — 옛 지표의 빈 날(휴장 등)은 건드리지 않음
            continue
        k = hist_key(t)
        miss = [h for h in history[:-1] if h.get(k) is None]
        if len(miss) <= 5:
            continue
        try:
            df = yf.Ticker(t).history(start=first, auto_adjust=False)
            closes = {d.strftime("%Y-%m-%d"): round(float(v), 4) for d, v in df["Close"].items() if v == v}
        except Exception as e:
            print(f"  ⚠ {t} 지난 기록 채우기 실패: {e}")
            continue
        days = sorted(closes)
        n = 0
        for h in miss:
            prev = [d for d in days if d <= h["date"]]
            if prev and (datetime.strptime(h["date"], "%Y-%m-%d") - datetime.strptime(prev[-1], "%Y-%m-%d")).days <= 5:
                h[k] = closes[prev[-1]]; n += 1
        print(f"  ↺ {t}({k}) 지난 기록 빈 날 {len(miss)}일 중 {n}일 채움(야후 일봉)")
        filled += n
        time.sleep(DELAY)
    return filled


def load_rates():
    """fetch_rates.py가 생성한 rates.json 읽기."""
    if not os.path.exists(RATES_FILE):
        print("  ⚠ rates.json 없음 — 환율·금시세 미포함")
        return None
    try:
        with open(RATES_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        rates = data.get("rates", {})
        print(f"  ✅ rates.json 로드: USD {rates.get('USD_KRW')}, 금 {rates.get('GOLD_KRW_G')}")
        return {
            "updated": data.get("updated", ""),
            "USD_KRW": rates.get("USD_KRW"),
            "JPY100_KRW": rates.get("JPY100_KRW"),
            "CNY_KRW": rates.get("CNY_KRW"),
            "GOLD_KRW_G": rates.get("GOLD_KRW_G"),
        }
    except Exception as e:
        print(f"  ⚠ rates.json 읽기 실패: {e}")
        return None


def append_history(entry):
    """히스토리 파일에 오늘 데이터 추가 (같은 날짜면 덮어쓰기, 무제한 보관)."""
    history = []
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                history = json.load(f)
        except:
            history = []

    today = entry["date"]
    history = [h for h in history if h.get("date") != today]
    history.append(entry)
    history.sort(key=lambda x: x["date"])
    fill_new_keys(history)

    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=1)

    print(f"  히스토리: {len(history)}일치 보관 중")


def main():
    now = datetime.now(KST)
    print(f"📊 시장 지표 수집 시작: {now.strftime('%Y-%m-%d %H:%M KST')}")
    print(f"   대상: {len(INDICATORS)}개 지표 + 환율·금시세(rates.json)\n")

    # 1. yfinance 지표 수집
    indicators = []
    ok = fail = 0
    for ticker, meta in INDICATORS.items():
        data = fetch_indicator(ticker, meta)
        if data:
            indicators.append(data)
            ok += 1
        else:
            fail += 1
        time.sleep(DELAY)

    # 2. 환율·금시세 (rates.json에서 읽기)
    rates = load_rates()

    # 3. 최신 파일 저장
    result = {
        "updated": now.strftime("%Y-%m-%d %H:%M KST"),
        "indicators": indicators,
    }
    if rates:
        result["rates"] = rates

    os.makedirs(os.path.join(ROOT_DIR, "data"), exist_ok=True)
    with open(OUTPUT, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)

    # 4. 히스토리 누적 (플랫 구조 — 차트용)
    hist_entry = {"date": now.strftime("%Y-%m-%d")}
    for ind in indicators:
        # 키: 티커에서 특수문자 제거 (^GSPC → GSPC, CL=F → CLF, 005930.KS → 005930)
        hist_entry[hist_key(ind["ticker"])] = ind["price"]
    if rates:
        for k in ["USD_KRW", "JPY100_KRW", "CNY_KRW", "GOLD_KRW_G"]:
            if rates.get(k):
                hist_entry[k] = rates[k]
    append_history(hist_entry)

    size_kb = os.path.getsize(OUTPUT) / 1024
    print(f"\n✅ 저장: {OUTPUT} ({size_kb:.1f}KB)")
    print(f"   성공 {ok} / 실패 {fail}")


if __name__ == "__main__":
    main()
