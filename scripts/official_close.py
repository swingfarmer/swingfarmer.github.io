"""(168) 16시 뒤 KIS로 받은 「오늘」 종가를 15:30 공식 종가로 덮는 공통 함수.

왜: 2026.9.14부터 KRX 애프터마켓(16:00~20:00)이 있어, 16시 뒤 KIS 일봉·주봉·월봉(FHKST03010100)·
일자별 시세(FHKST01010400)의 「오늘」 종가(stck_clpr)는 애프터마켓 마지막 가격이다(150·167 규칙).
168 확인(12/17): 스크리너 20:45 오늘 값 441종목 중 대부분이 공식 종가와 다름(대한항공 29,850 vs 공식 29,650),
모멘텀·주간 5주선·10주선 신호도 같은 문제.

공식 종가 = fetch_prices 15:50 파일 data/kr/prices/<오늘>.json (updated가 오늘일 때만 — 12/2부터 공식 종가).
여는 날엔 오늘 파일만 봄 — 없으면(15:50 전 실행) 아무것도 안 바꾼다.
(182) 쉬는 날(주말·평일 휴장)엔 마지막 거래일 파일로 고침 — KIS는 다음 장이 열릴 때까지 마지막 거래일 종가를 애프터마켓 가격으로 준다
(12/19 토요일에 받은 12/18 종가 451종목 중 403종목이 공식 종가와 달랐음). 금요일이 휴장이면 주봉·이평선 신호가 통째로 이 값이었음.

쓰는 법
  import official_close as oc
  oc.fix_daily(rows, code)          # 일봉: 날짜가 오늘(쉬는 날엔 마지막 거래일)인 줄의 close만 (줄 순서 상관없음)
  oc.fix_latest(rows, code)         # 주봉·월봉: 가장 최근 봉(오늘이 든 봉)의 close만
  print(oc.summary())               # 「오늘 종가 공식값으로 고침 N」
날짜 칸은 'YYYYMMDD' · 'YYYY-MM-DD' 문자열이나 date 객체 다 됨.
고가·저가·거래량은 그대로(애프터마켓 몫이 섞일 수 있음 — 공식 파일에 값이 없음).
"""
import os, sys, json, datetime

_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _DIR) if _DIR not in sys.path else None
import krx_day   # 휴장일 달력(181)
_CACHE = {}
FIXED = 0


def _today():
    """고칠 날 = 오늘, 쉬는 날이면 마지막 거래일(182)"""
    return krx_day.last_open().isoformat()


def closes(day=None):
    """{종목코드: 공식 종가}. 오늘 파일이 아니면 {}."""
    day = day or _today()
    if day in _CACHE:
        return _CACHE[day]
    out = {}
    path = os.path.join(_DIR, '..', 'data', 'kr', 'prices', f'{day}.json')
    try:
        with open(path, encoding='utf-8') as f:
            J = json.load(f)
        if J.get('updated') == day:
            out = {c: int(v['price']) for c, v in (J.get('prices') or {}).items() if v and v.get('price')}
    except Exception:
        out = {}
    _CACHE[day] = out
    return out


def _key8(v):
    if isinstance(v, (datetime.date, datetime.datetime)):
        return v.strftime('%Y%m%d')
    return str(v).replace('-', '')[:8]


def _set(row, code, field, day):
    global FIXED
    oc = closes(day)
    if code not in oc or not isinstance(row, dict):
        return False
    v = oc[code]
    if row.get(field) == v:
        return False
    row[field] = v
    FIXED += 1
    return True


def fix_daily(rows, code, key='date', field='close', day=None):
    """일봉 목록에서 날짜가 오늘인 줄의 종가를 공식 종가로. 바꿨으면 True."""
    day = day or _today()
    d8 = day.replace('-', '')
    for r in rows or []:
        if isinstance(r, dict) and _key8(r.get(key, '')) == d8:
            return _set(r, code, field, day)
    return False


def fix_latest(rows, code, key='date', field='close', day=None):
    """주봉·월봉: 오늘 장이 열렸으면(공식 파일 있음) 가장 최근 봉이 오늘을 품고 있음 → 그 봉의 종가를 공식 종가로."""
    day = day or _today()
    if not rows or code not in closes(day):
        return False
    last = max((r for r in rows if isinstance(r, dict) and r.get(key)), key=lambda r: _key8(r[key]), default=None)
    if last is None:          # 봉 날짜가 주·달 끝 날짜(앞날)로 붙어 와도 가장 최근 봉 = 오늘이 든 봉
        return False
    k, o = _key8(last[key]), datetime.date.fromisoformat(day)
    if k > day.replace('-', ''):            # (182) 그날보다 뒤 날짜인 봉은 같은 주나 같은 달일 때만(다음 주·달 빈 봉에 지난 종가를 안 넣게)
        b = datetime.date(int(k[:4]), int(k[4:6]), int(k[6:8]))
        if b.isocalendar()[:2] != o.isocalendar()[:2] and (b.year, b.month) != (o.year, o.month):
            return False
    return _set(last, code, field, day)


def summary():
    n = len(closes())
    if not n:
        return f'   (168) {_today()} 공식 종가 파일 없음 — 종가 고침 안 함'
    return f'   (168) {_today()} 종가 공식값으로 고침 {FIXED}'
