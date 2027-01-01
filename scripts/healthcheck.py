#!/usr/bin/env python3
"""
헬스체크 — 데이터 파일 freshness 감시 + 텔레그램 DM 알림 + status.json 생성
==========================================================================
매일 21:30 크론 (모든 수집 크론 이후).
- 각 데이터 파일의 최종 수정 시각을 확인
- 영업일 기준 허용 범위 초과 시 ⚠ 경고
- data/status.json 생성 → /status/ 페이지에서 표시
- 문제 있으면 텔레그램 DM(봇 주인만)으로 알림
"""
import os, json, time, sys
from datetime import datetime, timedelta

# ── 경로 설정 ──
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(SCRIPT_DIR)
DATA_DIR = os.path.join(ROOT_DIR, "data")
sys.path.insert(0, SCRIPT_DIR)

from telegram_helper import send_dm_admin as send_dm   # (184) 관리 알림 = 봇3

# ── 모니터링 대상 정의 ──
# (파일 경로, 설명, 주기, 허용 stale 일수)
# 주기: "weekday"=평일만, "tue_sat"=화~토(미장 다음 날 아침 수집, 127), "daily"=매일, "weekly"=주1회, "monthly"=월1회
TARGETS = [
    # 환율/금리
    ("data/rates.json",                    "환율/금리",         "daily",   0),
    ("data/rates_history.json",            "환율/금리 히스토리", "daily",   0),
    # 미국채 (084)
    ("data/bond/ust_curve.json",           "미국채 금리곡선",   "daily",   0),
    ("data/bond/ust_list.json",            "미국채 목록",       "daily",   0),
    ("data/bond/ktb_curve.json",           "한국 금리(ECOS)",   "weekday", 0),
    ("data/macro/kr_us_rate_gap.csv",      "한미 금리차(170)",  "weekday", 0),
    ("data/macro/macro_monthly.csv",       "거시 월별(170)",    "weekly",  9),
    ("data/macro/m2.json",                 "통화량 M2(188)",    "weekly",  9),
    # 미국 ETF
    ("data/us_etf.json",                   "미국 ETF",          "weekday", 0),
    ("data/us/index_map.json",             "미국 지수 히트맵",  "weekday", 0),   # (088) 월~토 07:20 — 월요일은 금요일 종가 다시 저장(월요일 경고 방지)
    # 종가
    ("data/kr/prices.json",                "종가 수집",         "weekday", 0),
    # 스크리너
    ("data/kr/screener/index.json",        "스크리너",          "weekday", 0),
    # 모멘텀
    ("data/kr/momentum/intraday.json",     "모멘텀(인트라)",    "weekday", 0),
    # 버핏지수
    ("data/buffett.json",                  "버핏지수",          "weekday", 0),
    # 풋콜레이쇼
    ("data/dashboard/putcall.json",        "풋콜레이쇼",        "tue_sat", 0),   # (127) 화~토 07:15 미장 뒤 수집 → 일요일 밤 1일·월요일 밤 2일 경과가 정상. 125의 「weekday, 1」은 고정 1일이 돼서 일·월 밤마다 경고가 났음
    # 증시자금·코스피 PER (108) — 평일 18:37
    ("data/dashboard/market_funds.json",   "증시자금·코스피 PER", "weekday", 0),
    # 외국인수급
    ("data/dashboard/foreign_flow.json",   "외국인수급 합산",   "weekday", 0),
    # 분기봉 차트 (131) — 평일 16:50 quarter_candle.py --save-only
    ("data/dashboard/quarter_candle.json", "분기봉(코스피·코스닥)", "weekday", 0),
    # KRX 대시보드
    ("data/krx/investor_top.json",         "KRX 외국인/기관",   "weekday", 0),
    ("data/krx/volume_top.json",           "KRX 거래대금",      "weekday", 0),
    ("data/krx/sector_change.json",        "KRX 업종등락",      "weekday", 0),
    ("data/krx/marketcap_top.json",        "KRX 시총순위",      "weekday", 0),
    ("data/krx/new_high_low.json",         "52주 신고가/신저가", "weekday", 0),
    # 국내 ETF (082)
    ("data/kr/etf/latest.json",           "국내 ETF",          "weekday", 0),
    ("data/kr/etf/holdings.json",         "국내 ETF 구성종목", "weekly",  9),
    # 장중 준실시간 — 레포 밖 VM 로컬 파일 (~로 시작하면 홈 기준, 083)
    ("~/sf_live/prices_live.json",        "주식 준실시간",     "weekday", 0),
    ("~/sf_live/etf_live.json",           "국내 ETF 준실시간", "weekday", 0),
    ("~/sf_live/perp_est.json",           "해외 추정가(바이낸스)", "daily", 0),   # (118) 1분마다, 장중엔 session 표시만
    # 선물
    ("data/futures_investor.json",         "선물 투자자별",     "weekday", 0),
    # 시장지표
    ("data/realestate_index.json",         "부동산지표",        "monthly", 35),
    # 주간
    ("data/kr/weekly_ma/latest.json",      "5주선 스크리너",    "weekly",  9),
    ("~/sf-private/data/ma_signal/latest.json", "이평선 시그널(sf-private)", "weekly", 9),   # (147) 공개 data/kr/ma_signal → 비공개로 옮김
    ("data/kr/momentum/weekly.json",       "모멘텀(주간)",      "weekly",  9),
    # 뉴스 — (086) 실제 저장 위치는 VM 로컬 ~/news_data (예전 data/news/index.json 은 없는 경로라 11/8부터 매일 "파일 없음" 경고가 났음)
    ("~/news_data/news.json",              "뉴스",             "daily",   0),
    # (113) 매시간 뉴스 알림이 매번 다시 쓰는 보낸 기록 — 멈추면 여기서 걸림
    ("~/news_data/news_sent.json",         "뉴스 알림(보낸 기록)", "daily", 0),
    # (116) 시장 국면 알림 — 평일 21:25마다 다시 씀(updated는 해시에서 빠짐, 거래일마다 기록이 늘어남). node·데이터 빠짐으로 멈추면 여기서 걸림
    ("~/sf_state/regime.json",             "시장 국면 알림",     "weekday", 0),
    # (171) 관심 종목 공시 알림 — 평일 10분마다 다시 씀(DART가 막히면 안 써서 오래됨으로 잡힘)
    ("~/sf_state/dart_alert.json",         "공시 알림(DART)",    "weekday", 0),
    # (140) Firestore 저장 문서 매일 04:40 백업 상태 — 토큰 끊김·실패 때 오래됨으로 잡힘
    ("~/backups/firestore/last.json",      "Firestore 백업",     "daily",   0),
    # (116) 대한항공 유가 요약 — 바뀔 때만 다시 씀(오피넷 하루 늦음·싱가포르 휴장) → 5일 허용
    ("~/sf-private/data/kal/kal_market_summary.csv", "대한항공 유가 요약(sf-private)", "weekday", 5),
    # (135) 관심 종목 장중 시세 — 평일 15분마다 push(종목 채팅용). 휴장일엔 안 씀 → 1일 허용
    ("~/sf-private/data/flow/_analysis.json", "종목별 수급·개인 수급 유형(sf-private)", "weekday", 1),   # (162) fetch_flow_history 평일 19:40 → flow_analysis
    ("~/sf-private/data/credit/005930.csv", "종목별 신용잔고(sf-private)", "weekday", 1),   # (163) fetch_credit_history 평일 19:30 (2~3영업일 늦은 자료지만 매일 한 줄씩 늘어남)
    ("~/sf-private/data/lending/003490.csv", "관심 종목 대차잔고(sf-private)", "weekday", 1),   # (171) fetch_lending 평일 19:50
    ("~/sf-private/data/live/watch_prices.json", "관심 종목 장중 시세(sf-private)", "weekday", 1),
    # 미국 지수·VIX·환율 (야후, 086 추가)
    ("data/market_indicators.json",        "시장지표(야후)",    "weekday", 0),
    ("data/market_history.json",           "시장지표 히스토리", "weekday", 0),
    # 매크로
    ("data/macro/sector_etf.json",         "매크로 비교",       "weekday", 0),
]
# (172) 다가오는 날짜 알림 — 매일 09:00 세금 알림 뒤에 같이 돎(보낼 게 없어도 다시 씀). 첫 파일이 12/23 09:00에 생겨서 그날부터 봄
if time.strftime('%Y-%m-%d') >= '2026-12-23':
    TARGETS.append(("~/sf_state/deadline_alert.json", "다가오는 날짜 알림", "daily", 0))
# (173) 이평선 시그널 잠정판 — 평일 15:56(휴장일엔 안 씀 → 1일 허용). 첫 자동 실행 12/23부터 봄
if time.strftime('%Y-%m-%d') >= '2026-12-23':
    TARGETS.append(("~/sf-private/data/ma_signal/daily.json", "이평선 시그널 잠정판(sf-private)", "weekday", 1))

# (176) 공포(VIX)·200일선 신호 알림 — 평일 10:25·18:56마다 다시 씀(평소 조용). 첫 자동 실행 12/24부터 봄
if time.strftime('%Y-%m-%d') >= '2026-12-24':
    TARGETS.append(("~/sf_state/fear_signal.json", "공포·200일선 신호 알림", "weekday", 0))

# (178) 관심 종목 실적 발표일(일정표) — 평일 19:10 공시 묶음 끝에 같이 돎. 첫 자동 실행 12/24부터 봄
if time.strftime('%Y-%m-%d') >= '2026-12-24':
    TARGETS.append(("~/sf_state/earnings_dates.json", "실적 발표일(일정표)", "weekday", 0))
    TARGETS.append(("~/sf_state/schedule_alert.json", "내일 일정 알림", "daily", 0))

# (187) 원화·국고채 동시 약세 경보 — 평일 18:10 export_ktb.py 끝에서 다시 씀. 첫 실행 12/30
if time.strftime('%Y-%m-%d') >= '2026-12-31':
    TARGETS.append(("~/sf_state/bok_watch.json", "원화·국고채 동시 약세 경보", "weekday", 0))
    TARGETS.append(("~/sf_state/bok_news.json", "한은 뉴스 언급 추적", "weekday", 0))

# (187) 관심 종목 장중 수급 추정 DM — 평일 09:45·11:35·13:35·14:45, 보냈을 때만 다시 씀. 첫 온종일 12/29부터 봄
if time.strftime('%Y-%m-%d') >= '2026-12-29':
    TARGETS.append(("~/sf_state/flow_est.json", "장중 수급 추정 알림", "weekday", 0))

# (189) 수출 통계(/export-stats/) — 매일 10:40 fetch_trade_materials 끝에서 돌고, 문제없이 끝난 날만 다시 씀(오류·발표가 늦은 것도 여기서 걸림). 첫 자동 실행 1/2
if time.strftime('%Y-%m-%d') >= '2027-01-02':
    TARGETS.append(("~/sf_state/export_stats.json", "수출 통계(관세청)", "daily", 1))
# (175) 지난해 실거래 다시 받기 — 매월 2일 01:30, 다 성공했을 때만 파일을 새로 씀. 첫 실행 2027-01-02
if time.strftime('%Y-%m-%d') >= '2027-01-02':
    TARGETS.append(("~/sf_state/re_lastyear.json", "지난해 실거래 다시 받기", "monthly", 35))
# 중복 제거
seen = set()
unique_targets = []
for t in TARGETS:
    if t[0] not in seen:
        seen.add(t[0])
        unique_targets.append(t)
TARGETS = unique_targets


def get_effective_max_stale(cycle, max_stale_override, now):
    """요일 기반 동적 stale 허용일수 계산.
    - weekday: 평일만 업데이트 → 월~금은 당일 필수(1), 토(2), 일(3)
    - daily:   매일 업데이트 → 항상 당일 필수(1)
    - weekly/monthly: 고정값 사용 (max_stale_override 그대로)
    """
    dow = now.weekday()  # 0=월 ~ 6=일
    import krx_day       # (181) 평일 휴장(성탄절·연말 등)을 주말처럼 봄 — 마지막 거래일부터 센 날 수 + 1
    kr = (now.date() - krx_day.last_open(now.date())).days + 1

    if max_stale_override > 0:
        # weekly, monthly 등 고정값이 있는 항목
        # (141) 평일·화~토 항목은 고정값이 요일 기준보다 작으면 요일 기준을 씀 — 관심 종목 시세(1일)가
        #   토요일 밤 「1일 경과」로 경고하던 것(금 15:47 → 토 21:30). 4·5일 항목은 그대로
        if cycle in ("weekday", "tue_sat"):
            return max(max_stale_override, get_effective_max_stale(cycle, 0, now))
        return max_stale_override

    if cycle == "weekday":
        return kr       # 거래일 1 · 토 2 · 일 3 · 금요일 휴장이면 금 2·토 3·일 4
    elif cycle == "tue_sat":
        # (127) 화~토 아침 수집: 토요일 것이 일요일 밤 1일·월요일 밤 2일 경과
        if dow == 0:    # 월
            return 3
        elif dow == 6:  # 일
            return 2
        return 1
    elif cycle == "daily":
        return 1        # 매일 업데이트니까 항상 1일
    else:
        return 3        # fallback


def check_db_freshness():
    """Oracle DB 테이블 freshness 체크. status 리스트 반환."""
    DB_TARGETS = [
        # (쿼리, 설명, 주기, 허용 stale 일수 override — 0이면 동적)
        ("SELECT MAX(rate_date) FROM exchange_rates", "수출입은행 환율 (DB)", "weekday", 0),
        # (086) 추가. 금은 미국 전날 종가 날짜라 4일 허용, ECOS는 하루 늦게 올라오는 날이 있어 4일
        ("SELECT MAX(trade_date) FROM daily_prices",  "일봉 (DB)",          "weekday", 0),
        ("SELECT MAX(trade_date) FROM sector_prices", "업종 일봉 (DB)",     "weekday", 0),
        ("SELECT MAX(price_date) FROM gold_prices",   "금 시세(야후, DB)",  "weekday", 4),
        ("SELECT MAX(rate_date) FROM interest_rates", "ECOS 금리 (DB)",     "weekday", 4),
        # (107) 오피넷 국제유가 — 화~토 전날치, 싱가포르 휴장도 있어 5일 허용
        ("SELECT MAX(price_date) FROM oil_intl_prices", "오피넷 국제유가 (DB)", "weekday", 5),
        ("SELECT MAX(trade_date) FROM us_daily_prices", "미국 주식 일봉 (DB, 160 차트용)", "weekday", 5),
        # (145) 주봉·월봉 긴 기간 — 금 21:35 주 1회 (fetch_period_prices.py)
        # (160) 주봉 날짜는 그 주 월요일(12/4 금 수집 → 11/30) — 다음 금 21:35 전까지 최대 11~12일이라 허용 13일(10이면 매주 목요일 거짓 경고). 한 주 빠지면 18일 → 경고
        ("SELECT MAX(trade_date) FROM period_prices WHERE period = 'W'", "주봉·월봉 (DB, 종목 차트)", "weekly", 13),
        # (175) 토지·단독·상업 실거래(매일 06:20) — 날짜 = 가장 최근 「계약일」. 신고가 계약 뒤 30일 이내라 평소에도 1~2주 늦음 → 25일 허용
        ("SELECT MAX(TO_DATE(TO_CHAR(deal_year*10000+deal_month*100+deal_day),'YYYYMMDD')) FROM re_extra", "토지·단독 실거래 (DB, 큰 지도)", "daily", 25),
    ]
    results = []
    try:
        import oracledb
        WALLET_DIR = os.path.expanduser('~/wallet')
        conn = oracledb.connect(
            user='ADMIN', password=os.environ.get('ORACLE_DB_PASSWORD', ''),
            dsn='db1007_tp', config_dir=WALLET_DIR, wallet_location=WALLET_DIR,
            wallet_password=os.environ.get('ORACLE_WALLET_PASSWORD', ''))
        cur = conn.cursor()
        now = datetime.now()
        for query, desc, cycle, max_stale_override in DB_TARGETS:
            max_stale = get_effective_max_stale(cycle, max_stale_override, now)
            entry = {"file": "Oracle DB", "desc": desc, "cycle": cycle, "max_stale_days": max_stale}
            try:
                cur.execute(query)
                row = cur.fetchone()
                if row and row[0]:
                    last_date = row[0]  # DATE 타입
                    if hasattr(last_date, 'strftime'):
                        delta = (now - datetime(last_date.year, last_date.month, last_date.day)).days
                        entry["last_modified"] = last_date.strftime("%Y-%m-%d")
                    else:
                        delta = 999
                        entry["last_modified"] = str(last_date)
                    entry["stale_days"] = delta
                    if delta >= max_stale:
                        entry["status"] = "stale"
                        entry["message"] = f"{delta}일 경과 (허용 {max_stale}일)"
                    else:
                        entry["status"] = "ok"
                        entry["message"] = "정상"
                else:
                    entry["status"] = "missing"
                    entry["message"] = "데이터 없음"
                    entry["last_modified"] = None
                    entry["stale_days"] = None
            except Exception as e:
                entry["status"] = "stale"
                entry["message"] = f"쿼리 실패: {e}"
                entry["last_modified"] = None
                entry["stale_days"] = None
            results.append(entry)
        # (117) 무료 한도 20GB = SAMPLESCHEMA 뺀 데이터 파일 할당 합계. 116에 113%까지 차서 DB 쓰기 실패(ORA-65114)
        #       80% 넘으면 경고 → python3 scripts/db_tables.py --shrink-plan 부터 (절차는 db_tables.py 맨 위)
        ue = {"file": "Oracle DB", "desc": "DB 용량 (무료 한도 20GB)", "cycle": "daily",
              "max_stale_days": None, "last_modified": now.strftime("%Y-%m-%d"), "stale_days": None}
        try:
            cur.execute("SELECT ROUND(SUM(bytes)/1048576) FROM dba_data_files WHERE tablespace_name <> 'SAMPLESCHEMA'")
            mb = cur.fetchone()[0] or 0
            pct = mb / 20480 * 100
            ue["status"] = "stale" if pct >= 80 else "ok"
            ue["message"] = f"{pct:.0f}% 사용" + (" — db_tables.py --shrink-plan 확인" if pct >= 80 else "")
        except Exception as e:
            ue["status"] = "stale"; ue["message"] = f"용량 조회 실패: {str(e)[:80]}"
        results.append(ue)
        cur.close()
        conn.close()
    except Exception as e:
        print(f"  ⚠ Oracle DB 연결 실패: {e}")
        now_fb = datetime.now()
        for _, desc, cycle, max_stale_override in DB_TARGETS:
            ms = get_effective_max_stale(cycle, max_stale_override, now_fb)
            results.append({"file": "Oracle DB", "desc": desc, "cycle": cycle,
                            "max_stale_days": ms, "status": "stale",
                            "message": f"DB 연결 실패: {e}", "last_modified": None, "stale_days": None})
    return results


# ── (122) VM 메모리 감시 ──
# 11/22 05:30 부동산 수집이 300MB까지 커져 1GB VM이 메모리 부족으로 굳음(swap 없음) → swap 2GB 추가 + 수집 고침.
# swap은 안전장치일 뿐 1GB 안에서 도는 게 정상 → 리눅스 누적 카운터(/proc/vmstat, 부팅 뒤부터 셈)를
# 지난 점검 때 값과 비교해 「그사이 1GB를 넘은 적이 있었나」를 본다. 순간 값만 보면 새벽에 넘쳤다 돌아온 걸 못 잡음.
#   oom_kill  = 메모리 부족으로 강제 종료된 프로그램 수 → 1 이상이면 경고
#   pswpout   = swap으로 밀려난 쪽수(4KB) → 50MB 넘으면 경고
#   SwapTotal = 0이면(swap 꺼짐) 경고
# 상태는 ~/.sf_memwatch_state.json(VM 로컬). 재부팅하면 카운터가 0부터라 boot_id로 알아챔.
MEM_STATE = os.path.expanduser(os.environ.get("SF_MEMWATCH_STATE", "~/.sf_memwatch_state.json"))
PROC = os.environ.get("SF_PROC_DIR", "/proc")   # 시험 때만 바꿈
SWAP_WARN_MB = 50
# (187) 새벽 업데이트가 커널을 깔면 04시쯤 스스로 재부팅함 → 그 뒤 하루 동안 쉬는 프로그램 몫이 여유 500MB에서도
# 조금씩(한 번에 5~12MB) 밀려나 12/25 63MB·12/29 68MB로 헛경고 → 재부팅한 날만 기준을 올림. 강제 종료·swap 꺼짐은 그대로 경고
SWAP_WARN_BOOT_MB = 120
# (149) 새벽 우분투 자동 업데이트(apt-daily 03:20·03:40 고정, 133)가 거의 매일 swap을 수십 MB 밀어내서
# 11/26~12/2 경고가 같은 이유로 매일 옴 → mem_watch.log에서 지난 점검 뒤 「03:15~03:59 + 큰 프로세스에
# unattended-upgrade·dpkg·apt·depmod(03:20~23·03:40~43은 이름 없어도)」 줄의 +MB를 빼고 남은 게 50MB를 넘을 때만 경고. 뺀 양은 정상 문구에 적음.
MEM_LOG = os.path.expanduser(os.environ.get("SF_MEMWATCH_LOG", "~/logs/mem_watch.log"))
AUTO_UPD_WORDS = ("unattended-upgrade", "/usr/bin/dpkg", "apt-get", "/usr/lib/apt/", "depmod")

def _auto_update_swap_mb(since):
    """mem_watch.log에서 since("YYYY-MM-DD HH:MM") 뒤 자동 업데이트 시간대 줄의 swap +MB 합."""
    import re as _re
    total, cur_mb, cur_auto = 0.0, None, False
    def flush():
        nonlocal total
        if cur_mb is not None and cur_auto:
            total += cur_mb
    try:
        with open(MEM_LOG, encoding="utf-8", errors="replace") as f:
            for line in f:
                m = _re.match(r"── (\d{4}-\d{2}-\d{2}) (\d{2}):(\d{2})\s+swap으로 \+(\d+)MB", line)
                if m:
                    flush()
                    stamp = f"{m.group(1)} {m.group(2)}:{m.group(3)}"
                    hm = int(m.group(2)) * 60 + int(m.group(3))
                    if since and stamp > since and 3 * 60 + 15 <= hm <= 3 * 60 + 59:
                        # 타이머 직후 몇 분은 기록 때 이미 끝났을 수 있음(12/1 03:21) → 프로세스 이름 없이도 자동 업데이트 몫
                        cur_mb, cur_auto = float(m.group(4)), (200 <= hm <= 203 or 220 <= hm <= 223)
                    else:
                        cur_mb, cur_auto = None, False
                elif cur_mb is not None and any(w in line for w in AUTO_UPD_WORDS):
                    cur_auto = True
        flush()
    except Exception:
        return 0.0
    return total

def _read_kv(path):
    out = {}
    with open(path) as f:
        for line in f:
            parts = line.replace(":", " ").split()
            if len(parts) >= 2:
                try: out[parts[0]] = int(parts[1])
                except ValueError: pass
    return out

def check_memory():
    now = datetime.now()
    e = {"file": "VM", "desc": "VM 메모리 (1GB)", "cycle": "daily", "max_stale_days": None,
         "last_modified": now.strftime("%Y-%m-%d"), "stale_days": None}
    try:
        vm = _read_kv(os.path.join(PROC, "vmstat"))
        mi = _read_kv(os.path.join(PROC, "meminfo"))   # kB
        with open(os.path.join(PROC, "sys/kernel/random/boot_id")) as f:
            boot = f.read().strip()
        oom, pout = vm.get("oom_kill", 0), vm.get("pswpout", 0)
        try:
            with open(MEM_STATE) as f: prev = json.load(f)
        except Exception:
            prev = {}
        rebooted = bool(prev) and prev.get("boot") != boot
        base = prev if (prev and not rebooted) else {"oom": 0, "pout": 0}   # 재부팅·첫 실행 = 부팅 뒤 전체
        d_oom = max(0, oom - base.get("oom", 0))
        d_swap_mb = max(0, pout - base.get("pout", 0)) * 4096 / 1048576
        swap_total = mi.get("SwapTotal", 0) // 1024
        swap_used = (mi.get("SwapTotal", 0) - mi.get("SwapFree", 0)) // 1024
        avail = mi.get("MemAvailable", 0) // 1024
        since = "지난 점검 뒤" if (prev and not rebooted) else "부팅 뒤"
        warn = []
        if d_oom:
            warn.append(f"{since} 메모리 부족으로 프로그램 {d_oom}개 강제 종료됨 — journalctl -k --since '1 day ago' | grep -i 'killed process'")
        if swap_total == 0:
            warn.append("swap 꺼짐(0MB) — free -m 확인, /etc/fstab의 /swapfile 줄")
        auto_mb = min(d_swap_mb, _auto_update_swap_mb(prev.get("at"))) if (prev and not rebooted) else 0.0
        rest_mb = d_swap_mb - auto_mb
        limit = SWAP_WARN_BOOT_MB if rebooted else SWAP_WARN_MB
        if rest_mb > limit:
            extra = f" (새벽 자동 업데이트 몫 {auto_mb:.0f}MB 빼고 {rest_mb:.0f}MB)" if auto_mb >= 1 else ""
            warn.append(f"{since} swap으로 {d_swap_mb:.0f}MB 밀려남{extra} = 1GB를 넘게 쓴 작업이 있었음(시각·작업은 tail -40 ~/logs/mem_watch.log)")
        info = f"여유 {avail}MB · swap 사용 {swap_used}/{swap_total}MB" + (" · 재부팅 있었음" if rebooted else "")
        if auto_mb >= 1 and rest_mb <= limit:
            info += f" · 새벽 자동 업데이트로 swap +{auto_mb:.0f}MB(경고에서 뺌)"
        e["status"] = "stale" if warn else "ok"
        e["message"] = (" / ".join(warn) + " · " + info) if warn else ("정상 · " + info)
        with open(MEM_STATE, "w") as f:
            json.dump({"boot": boot, "oom": oom, "pout": pout, "at": now.strftime("%Y-%m-%d %H:%M")}, f)
    except Exception as ex:
        e["status"] = "stale"
        e["message"] = f"메모리 점검 실패: {str(ex)[:80]}"
    return [e]


# ── (086) 내용이 며칠째 그대로인지 감시 ──
# 파일 갱신 시각만 보면 "스크립트는 돌았는데 소스(야후 등)가 옛 값·빈 값을 준 경우"를 못 잡음.
# 갱신 시각 같은 칸을 빼고 내용 해시를 비교해, 바뀌어야 하는 날이 3번 지나도록 그대로면 경고.
# 상태는 VM 로컬 파일(~/.sf_healthcheck_state.json)에만 저장 — 레포·공개 페이지에 안 올라감.
import hashlib
HASH_STATE = os.path.expanduser("~/.sf_healthcheck_state.json")
HASH_DAYS = 3
HASH_SKIP = {"data/bond/ust_list.json", "~/sf_state/deadline_alert.json", "~/sf_state/schedule_alert.json", "~/sf_state/earnings_dates.json",
             "~/sf_state/export_stats.json"}          # 월말 기준 목록 / 알릴 일정이 있을 때만 내용이 바뀌는 기록(184: 일정 없는 사흘을 고장으로 봄) — 파일 갱신 시각은 계속 봄
VOLATILE_KEYS = {"updated", "generated", "last_updated", "checked_at", "updated_at", "fetched_at", "ts"}

def load_hash_state():
    try:
        with open(HASH_STATE) as f: return json.load(f)
    except Exception: return {}

def save_hash_state(st):
    try:
        with open(HASH_STATE, "w") as f: json.dump(st, f, indent=1)
    except Exception as e:
        print(f"  ⚠ 해시 상태 저장 실패: {e}")

def content_hash(abs_path):
    with open(abs_path, encoding="utf-8") as f:
        d = json.load(f)
    if isinstance(d, dict):
        d = {k: v for k, v in d.items() if k not in VOLATILE_KEYS}
    return hashlib.sha1(json.dumps(d, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()

def change_days(since, today, cycle):
    """since 다음 날부터 today까지, 데이터가 바뀌어야 하는 날 수 (weekday면 월~금만)"""
    a = datetime.strptime(since, "%Y-%m-%d"); b = datetime.strptime(today, "%Y-%m-%d")
    import krx_day       # (181) 평일 = 한국 거래일(추석 사흘 연휴에 「그대로」 거짓 경고가 안 나게)
    n, d = 0, a + timedelta(days=1)
    while d <= b:
        if cycle == "daily" or (cycle == "tue_sat" and 1 <= d.weekday() <= 5) or (cycle == "weekday" and krx_day.is_open(d.date())): n += 1
        d += timedelta(days=1)
    return n

def check_unchanged(rel_path, abs_path, cycle, st, today):
    """그대로면 (일수, since) 반환, 아니면 None"""
    if cycle not in ("weekday", "tue_sat", "daily") or rel_path in HASH_SKIP:
        return None
    try:
        h = content_hash(abs_path)
    except Exception:
        return None
    prev = st.get(rel_path)
    if not prev or prev.get("h") != h:
        st[rel_path] = {"h": h, "since": today}
        return None
    n = change_days(prev["since"], today, cycle)
    return (n, prev["since"]) if n >= HASH_DAYS else None


def bad_const(x):
    raise ValueError(f'값이 {x}')


def check_freshness():
    """각 파일의 freshness 체크. status 리스트 반환."""
    now = datetime.now()
    results = []
    st = load_hash_state(); today = now.strftime("%Y-%m-%d")

    for rel_path, desc, cycle, max_stale_days in TARGETS:
        abs_path = os.path.expanduser(rel_path) if rel_path.startswith('~') else os.path.join(ROOT_DIR, rel_path)
        effective_max = get_effective_max_stale(cycle, max_stale_days, now)
        entry = {
            "file": rel_path,
            "desc": desc,
            "cycle": cycle,
            "max_stale_days": effective_max,
        }

        if not os.path.exists(abs_path):
            entry["status"] = "missing"
            entry["message"] = "파일 없음"
            entry["last_modified"] = None
            entry["stale_days"] = None
        else:
            mtime = os.path.getmtime(abs_path)
            last_mod = datetime.fromtimestamp(mtime)
            delta = now - last_mod
            stale_days = delta.days

            entry["last_modified"] = last_mod.strftime("%Y-%m-%d %H:%M")
            entry["stale_days"] = stale_days
            entry["size_kb"] = round(os.path.getsize(abs_path) / 1024, 1)

            broken = None
            # date 필드 읽기 시도
            try:
                with open(abs_path) as f:
                    d = json.load(f, parse_constant=bad_const)
                if isinstance(d, dict) and "date" in d:
                    entry["data_date"] = d["date"]
            except (ValueError, UnicodeDecodeError) as e:      # (181) 깨진 json·NaN = 화면이 못 읽음. 갱신은 되니 날짜만 봐선 안 잡혔음
                if abs_path.endswith('.json'): broken = str(e)[:60]
            except Exception:
                pass

            if broken:
                entry["status"] = "stale"
                entry["message"] = f"파일이 깨짐({broken}) — 화면에서 못 읽음, 만든 스크립트 확인"
            elif stale_days >= effective_max:
                entry["status"] = "stale"
                entry["message"] = f"{stale_days}일 경과 (허용 {effective_max}일)"
            else:
                entry["status"] = "ok"
                entry["message"] = "정상"
                un = check_unchanged(rel_path, abs_path, cycle, st, today)
                if un:
                    entry["status"] = "stale"
                    entry["message"] = f"파일은 갱신되는데 내용이 {un[1]} 이후 그대로 ({un[0]}일) — 소스 주소·차단 확인 (연휴면 무시)"

        results.append(entry)

    save_hash_state(st)
    return results


# ── (085) API 키·계정 만료 감시 ──
# 목록: vm/key_expiry.json (이름·날짜만, 값 없음). 결과는 status.json(공개 페이지)에 안 넣고 텔레그램 DM으로만 보냄.
# 알림: 남은 날 8~30일은 월요일·D-30에만, 7일 이하는 매일, 지난 것도 매일.
KEY_FILE = os.path.join(ROOT_DIR, "vm", "key_expiry.json")

def oracle_admin_expiry():
    """Oracle ADMIN 비번 (상태, 만료일 date|None). 실패 시 (None, None)."""
    try:
        import oracledb
        WALLET_DIR = os.path.expanduser('~/wallet')
        conn = oracledb.connect(
            user='ADMIN', password=os.environ.get('ORACLE_DB_PASSWORD', ''),
            dsn='db1007_tp', config_dir=WALLET_DIR, wallet_location=WALLET_DIR,
            wallet_password=os.environ.get('ORACLE_WALLET_PASSWORD', ''))
        cur = conn.cursor()
        try:
            cur.execute("SELECT account_status, expiry_date FROM dba_users WHERE username='ADMIN'")
        except Exception:
            cur.execute("SELECT account_status, expiry_date FROM user_users")
        r = cur.fetchone()
        conn.close()
        if not r: return (None, None)
        return (r[0], r[1].date() if r[1] else None)
    except Exception as e:
        print(f"  ⚠ Oracle 계정 만료 조회 실패: {str(e)[:120]}")
        return (None, None)

def check_key_expiry(now=None):
    """[(이름, 남은일수|None, 만료일문자열, 연장방법, 알림여부)]"""
    now = now or datetime.now()
    today = now.date()
    try:
        with open(KEY_FILE, encoding="utf-8") as f:
            items = json.load(f).get("items", [])
    except Exception as e:
        print(f"  ⚠ key_expiry.json 읽기 실패: {e}")
        return []
    out = []
    for it in items:
        exp = it.get("expires")
        if not exp: continue
        if exp == "db":
            st, d = oracle_admin_expiry()
            if st and st != "OPEN":
                out.append((it["name"], 0, f"상태 {st}", it.get("renew", ""), True)); continue
            if not d:
                out.append((it["name"], None, "만료 없음" if st else "조회 실패", it.get("renew", ""), False)); continue
            exp_d = d
        else:
            try: exp_d = datetime.strptime(exp, "%Y-%m-%d").date()
            except ValueError: continue
        left = (exp_d - today).days
        alert = left <= 7 or (left <= 30 and (today.weekday() == 0 or left == 30))
        out.append((it["name"], left, exp_d.isoformat(), it.get("renew", ""), alert))
    return out

def key_watch_map():
    """healthcheck 항목 이름 → 의심 키 이름 목록"""
    try:
        with open(KEY_FILE, encoding="utf-8") as f:
            items = json.load(f).get("items", [])
    except Exception:
        return {}
    m = {}
    for it in items:
        for w in it.get("watch", []): m.setdefault(w, []).append(it["name"])
    return m

def send_key_alert(keys):
    hits = [k for k in keys if k[4]]
    if not hits:
        print("🔑 키 만료 알림 없음"); return
    lines = ["🔑 <b>API 키·계정 만료 임박</b>"]
    for name, left, exp, renew, _ in hits:
        when = "이미 만료" if (left is not None and left < 0) else (f"D-{left}" if left is not None else "")
        lines.append(f"• <b>{name}</b> {when} ({exp})")
        if renew: lines.append(f"   {renew}")
    if send_dm("\n".join(lines)):
        print(f"📱 키 만료 DM 발송 ({len(hits)}건)")
    else:
        print("⚠ 키 만료 DM 발송 실패")


def build_status_json(results):
    """status.json 생성 + 일자별 히스토리 저장."""
    now = datetime.now()
    today = now.strftime("%Y-%m-%d")

    status = {
        "checked_at": now.strftime("%Y-%m-%d %H:%M:%S"),
        "total": len(results),
        "ok": sum(1 for r in results if r["status"] == "ok"),
        "stale": sum(1 for r in results if r["status"] == "stale"),
        "missing": sum(1 for r in results if r["status"] == "missing"),
        "items": results,
    }

    # status.json (최신)
    out_path = os.path.join(DATA_DIR, "status.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(status, f, ensure_ascii=False, indent=2)
    print(f"💾 status.json 저장 ({len(results)}건)")

    # 일자별 히스토리 — data/status_history.json
    # 구조: { "dates": ["2026-10-31", ...], "daily": { "2026-10-31": { ok, stale, missing, problems: [...] }, ... } }
    hist_path = os.path.join(DATA_DIR, "status_history.json")
    try:
        with open(hist_path) as f:
            hist = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        hist = {"dates": [], "daily": {}}

    # 오늘자 기록
    problems = [{"desc": r["desc"], "file": r["file"], "message": r["message"]}
                for r in results if r["status"] != "ok"]
    hist["daily"][today] = {
        "ok": status["ok"],
        "stale": status["stale"],
        "missing": status["missing"],
        "problems": problems,
    }
    if today not in hist["dates"]:
        hist["dates"].append(today)
    hist["dates"].sort()

    # 90일 롤링
    if len(hist["dates"]) > 90:
        old = hist["dates"][:-90]
        for d in old:
            hist["daily"].pop(d, None)
        hist["dates"] = hist["dates"][-90:]

    with open(hist_path, "w", encoding="utf-8") as f:
        json.dump(hist, f, ensure_ascii=False, indent=2)
    print(f"📅 status_history.json 저장 ({len(hist['dates'])}일)")

    return status


def send_alert(status):
    """문제 있으면 텔레그램 DM 알림."""
    problems = [r for r in status["items"] if r["status"] != "ok"]
    if not problems:
        print("✅ 전체 정상 — 알림 없음")
        return

    lines = [f"⚠️ <b>데이터 헬스체크 경고</b> ({status['checked_at'][:10]})"]
    lines.append(f"문제: {len(problems)}건 / 전체 {status['total']}건\n")

    watch = key_watch_map()
    for p in problems:
        icon = "❌" if p["status"] == "missing" else "⏰"
        lines.append(f"{icon} <b>{p['desc']}</b>")
        lines.append(f"   {p['file']}")
        lines.append(f"   {p['message']}")
        if p.get("last_modified"):
            lines.append(f"   최종: {p['last_modified']}")
        if p["desc"] in watch:   # (085) 키·로그인 만료도 의심해볼 것
            lines.append(f"   🔑 키·로그인 확인: {', '.join(watch[p['desc']])}")
        lines.append("")

    msg = "\n".join(lines)
    if send_dm(msg):
        print(f"📱 텔레그램 DM 발송 (문제 {len(problems)}건)")
    else:
        print("⚠ 텔레그램 발송 실패")


def print_keys(keys):
    print("\n🔑 키·계정 만료")
    for name, left, exp, renew, alert in keys:
        tag = "🔔" if alert else "  "
        print(f"  {tag} {name:34s} {exp:>12s}  " + (f"D-{left}" if left is not None and left >= 0 else ("만료" if left is not None else "-")))


def main():
    if "--keys" in sys.argv:   # (085) 만료 목록만 출력 (status.json·텔레그램 안 건드림)
        print_keys(check_key_expiry()); return
    print(f"\n{'='*50}")
    print(f"헬스체크 ({datetime.now().strftime('%Y-%m-%d %H:%M')})")
    print(f"{'='*50}\n")

    results = check_freshness()
    results += check_db_freshness()
    results += check_memory()   # (122)
    status = build_status_json(results)

    ok = status["ok"]
    stale = status["stale"]
    missing = status["missing"]
    total = status["total"]

    print(f"\n✅ 정상: {ok}  ⏰ 지연: {stale}  ❌ 없음: {missing}  (총 {total})\n")

    # (093) 파일 없음·DB 실패 항목은 last_modified가 None → 예전엔 여기서 TypeError로 죽어서
    #       아래 send_alert까지 못 가고 텔레그램이 아예 안 갔음(11/12 실행). None이면 "-"로 찍고,
    #       찍다가 무슨 에러가 나도 알림은 무조건 보내도록 항목마다 감쌈.
    for r in results:
        try:
            icon = {"ok": "✅", "stale": "⏰", "missing": "❌"}.get(r.get("status"), "?")
            mod = str(r.get("last_modified") or "-")
            print(f"  {icon} {str(r.get('desc')):20s} {mod:>16s}  {r.get('message', '')}")
        except Exception as e:
            print(f"  ? 출력 실패 {r.get('desc')}: {e}")

    send_alert(status)
    keys = check_key_expiry()
    print_keys(keys)
    send_key_alert(keys)
    print(f"\n{'='*50}")
    print("완료!")


if __name__ == "__main__":
    # (093) 헬스체크 자체가 죽으면 "알림 없음 = 정상"으로 착각하게 됨 → 죽었다는 DM을 따로 보냄
    try:
        main()
    except Exception as e:
        import traceback
        traceback.print_exc()
        try:
            send_dm(f"🚨 <b>헬스체크 자체 에러</b>\n{type(e).__name__}: {str(e)[:200]}\n로그: tail -40 ~/logs/healthcheck.log")
        except Exception:
            pass
        sys.exit(1)
    # (181) 날짜 걸린 확인 대신 보기 — 위 기록까지 로그에 내려쓴 뒤 돌려야 오늘 헬스체크 줄도 볼 수 있음. 이것이 죽으면 DM
    import subprocess
    sys.stdout.flush()
    try:
        r = subprocess.run([sys.executable, os.path.join(SCRIPT_DIR, "due_check.py")], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
        txt, rc = r.stdout.decode("utf-8", "replace"), r.returncode
    except Exception as e:
        txt, rc = f"{type(e).__name__}: {e}", 1
    print(txt)
    if rc:
        send_dm("🚨 <b>날짜 걸린 확인(due_check) 자체 에러</b>\n" + (txt.strip().splitlines() or ["-"])[-1][:200].replace("&", "&amp;").replace("<", "&lt;"))
