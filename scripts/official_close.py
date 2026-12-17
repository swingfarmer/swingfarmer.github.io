"""(168) 16시 뒤 KIS로 받은 「오늘」 종가를 15:30 공식 종가로 덮는 공통 함수.

왜: 2026.9.14부터 KRX 애프터마켓(16:00~20:00)이 있어, 16시 뒤 KIS 일봉·주봉·월봉(FHKST03010100)·
일자별 시세(FHKST01010400)의 「오늘」 종가(stck_clpr)는 애프터마켓 마지막 가격이다(150·167 규칙).
168 확인(12/17): 스크리너 20:45 오늘 값 441종목 중 대부분이 공식 종가와 다름(대한항공 29,850 vs 공식 29,650),
모멘텀·주간 5주선·10주선 신호도 같은 문제.

공식 종가 = fetch_prices 15:50 파일 data/kr/prices/<오늘>.json (updated가 오늘일 때만 — 12/2부터 공식 종가).
파일이 없거나 오늘 것이 아니면(장 안 연 날·15:50 전 실행) 아무것도 안 바꾼다.

쓰는 법
  import official_close as oc
  oc.fix_daily(rows, code)          # 일봉: 날짜가 오늘인 줄의 close만 (줄 순서 상관없음)
  oc.fix_latest(rows, code)         # 주봉·월봉: 가장 최근 봉(오늘이 든 봉)의 close만
  print(oc.summary())               # 「오늘 종가 공식값으로 고침 N」
날짜 칸은 'YYYYMMDD' · 'YYYY-MM-DD' 문자열이나 date 객체 다 됨.
고가·저가·거래량은 그대로(애프터마켓 몫이 섞일 수 있음 — 공식 파일에 값이 없음).
"""
import os, json, datetime

_DIR = os.path.dirname(os.path.abspath(__file__))
_CACHE = {}
FIXED = 0


def _today():
    return datetime.date.today().isoformat()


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
    return _set(last, code, field, day)


def summary():
    n = len(closes())
    if not n:
        return '   (168) 오늘 공식 종가 파일 없음 — 종가 고침 안 함'
    return f'   (168) 오늘 종가 공식값으로 고침 {FIXED}'
