#!/usr/bin/env python3
"""
fetch_lending.py — (171) 관심 종목 대차거래 일별 → ~/sf-private/data/lending/<종목코드>.csv
목적: 대한항공 027 요청 — 대차잔고를 HTS 캡처 대신 자동으로.
소스: KIS 「종목별 일별 대차거래추이」 [국내주식-135] HHPST074500C0 (/uapi/domestic-stock/v1/quotations/daily-loan-trans)
      한 번에 최대 100건, 시작일·종료일로 구간을 옮겨 받음.
대상: sf-private data/live/watch.json 의 codes (종목 채팅이 고치면 다음 실행부터 따라감).

쓰는 법(VM):
  python3 scripts/fetch_lending.py             # 먼저 HTS 캡처 값과 대조 → 맞을 때만 저장·push. 새 종목은 STOP까지, 있는 종목은 최근 60일 다시 받음
  python3 scripts/fetch_lending.py --probe     # 대조만(저장 안 함)
  python3 scripts/fetch_lending.py --no-push   # 파일만
  python3 scripts/fetch_lending.py --summary   # (172) KIS 안 부르고 저장된 csv로 요약(_summary.json)만 다시

(172) 끝에 data/lending/_summary.json — 🔒 /stock-tools/flow/ 「📦 대차잔고」 칸이 읽음. 요약이 실패해도 csv 저장·push는 그대로.

대조: data/kal/kal_lending.csv(사용자 HTS 캡처, 2026-12-01~15)의 체결·상환·잔고(주)와 하나라도 다르면 저장하지 않고 끝냄(코드 1).
칸은 kal_lending.csv와 같음. 잔고금액 = 백만원(잔고주 × 종가로 자릿수 확인).
종가: KIS가 16시 뒤 주는 오늘 값은 애프터마켓 가격일 수 있어(150·167) data/flow/<코드>.csv 의 15:30 종가가 있으면 그걸로 바꿈.
      잔고금액은 KIS 원문 그대로.
"""
import os, sys, csv, io, json, math, time, datetime, argparse, subprocess

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)
import fetch_live_prices as F
from priv_git import pull_rebase

PRIV = os.path.expanduser(os.environ.get('SF_PRIV_DIR', '~/sf-private'))
REL_DIR = 'data/lending'
STOP = datetime.date(2022, 11, 23)      # 수급·신용 자료 시작과 맞춤
PATH = '/uapi/domestic-stock/v1/quotations/daily-loan-trans'
TR = 'HHPST074500C0'
DELAY = 0.1
WINDOW = 130                            # 달력 130일 ≈ 거래일 90일 (100건 한도 안)
RECENT = 60
HEAD = ['일자', '종가', '등락률', '거래량', '대차체결량', '대차상환량', '대차잔고(주)', '대차잔고금액(백만원)', '출처']
SRC = 'KIS HHPST074500C0'
CHECK_CODE = '003490'


def now():
    return datetime.datetime.now().strftime('%H:%M:%S')


def num(v):
    try:
        return float(str(v).replace(',', '').strip())
    except ValueError:
        return None


class Kis:
    def __init__(self):
        self.tok, self.calls, self.div = None, 0, '3'

    def token(self, force=False):
        for _ in range(3):
            self.tok = F.get_token(force_new=force)
            if self.tok:
                return
            print(f'[{now()}] 토큰 대기 75초…', flush=True)
            time.sleep(75)
        print('❌ 토큰 못 받음'); sys.exit(1)

    def rows(self, code, a, b, div=None):
        """a~b(date) 구간 원문 줄 목록. 실패면 None."""
        if not self.tok:
            self.token()
        msg = ''
        for attempt in range(4):
            try:
                d = F.kis_get(PATH, TR, {'MRKT_DIV_CLS_CODE': div or self.div, 'MKSC_SHRN_ISCD': code,
                                         'START_DATE': a.strftime('%Y%m%d'), 'END_DATE': b.strftime('%Y%m%d'), 'CTS': ''}, self.tok)
            except F.TokenExpired:
                self.token(force=True); continue
            self.calls += 1
            time.sleep(DELAY)
            if str(d.get('rt_cd')) == '0':
                out = d.get('output1') or d.get('output') or []
                return [r for r in ([out] if isinstance(out, dict) else out) if str(r.get('bsop_date') or '').strip()]
            msg = f"{d.get('msg_cd')} {d.get('msg1')}"
            if 'OPSQ2001' in msg or 'TIME LIMIT' in msg.upper():
                print(f'[{now()}] ❌ {msg} — 조회 시간 제한으로 보임', flush=True); sys.exit(2)
            if 'EGW00201' in msg or 'NET' in msg:
                time.sleep(1.5 * (attempt + 1)); continue
            break
        print(f'  ⚠ {code} {a}~{b}: {msg}', flush=True)
        return None


def flow_closes(code):
    p = os.path.join(PRIV, 'data', 'flow', f'{code}.csv')
    if not os.path.exists(p):
        return {}
    with open(p, encoding='utf-8-sig') as f:
        return {r['일자']: int(float(r['종가'])) for r in csv.DictReader(f) if num(r.get('종가'))}


def convert(raw, closes):
    """원문 줄들 → {일자: 행}. 아직 집계 안 된 날(체결·상환·잔고 모두 0/빈칸)은 뺌."""
    days = sorted(closes)
    prev = {d: days[i - 1] for i, d in enumerate(days) if i}
    out = {}
    for k in raw:
        d8 = k['bsop_date'].strip()
        day = f'{d8[:4]}-{d8[4:6]}-{d8[6:8]}'
        new, red, rem, amt = (num(k.get(c)) for c in ('new_stcn', 'rdmp_stcn', 'rmnd_stcn', 'rmnd_amt'))
        if not (new or red or rem):
            continue
        px, pct, vol = num(k.get('stck_prpr')), num(k.get('prdy_ctrt')), num(k.get('acml_vol'))
        if amt and rem and px:                       # 금액 자릿수 → 백만원 (원·천원으로 와도 맞춤)
            p = 3 * round(math.log10(amt / (rem * px / 1e6)) / 3)
            amt = amt / 10 ** p
        fc = closes.get(day)
        if fc and px != fc:
            px = fc
            pc = closes.get(prev.get(day))
            pct = (fc / pc - 1) * 100 if pc else None
        i = lambda v: '' if v is None else str(int(round(v)))
        out[day] = dict(zip(HEAD, [day, i(px), '' if pct is None else f'{pct:.2f}', i(vol), i(new), i(red), i(rem), i(amt), SRC]))
    return out


def check(api):
    """HTS 캡처 값과 대조. 맞으면 True (맞는 시장 구분값을 api.div에 둠)."""
    p = os.path.join(PRIV, 'data', 'kal', 'kal_lending.csv')
    with open(p, encoding='utf-8-sig') as f:
        hts = {r['일자']: r for r in csv.DictReader(f) if 'HTS' in (r.get('출처') or '')}
    a, b = (datetime.date.fromisoformat(x) for x in (min(hts), max(hts)))
    cols = HEAD[4:7]
    for div in ('3', '1'):
        raw = api.rows(CHECK_CODE, a, b, div)
        if raw is None:
            continue
        got = convert(raw, {})
        same = [d for d in hts if d in got and all(num(hts[d][c]) == num(got[d][c]) for c in cols)]
        bad = [d for d in sorted(hts) if d not in same]
        print(f'대조(구분 {div}): HTS 캡처 {len(hts)}일 중 {len(same)}일 같음', flush=True)
        for d in bad[:4]:
            print(f'   다름 {d}: HTS {[hts[d][c] for c in cols]} / KIS {[got[d][c] for c in cols] if d in got else "없음"}')
        if raw and not same:
            print('   KIS 원문 첫 줄:', json.dumps(raw[0], ensure_ascii=False)[:500])
        if not bad:
            api.div = div
            return True
    return False


def fetch_code(api, code, have):
    """실패가 하나라도 있으면 None(그 종목은 저장 안 함 — 다음 실행 때 다시)."""
    today = datetime.date.today()
    full = not have or min(have) > (STOP + datetime.timedelta(days=8)).isoformat()
    raw, b, empty = [], today, 0
    while True:
        a = max(STOP, b - datetime.timedelta(days=WINDOW if full else RECENT))
        r = api.rows(code, a, b)
        if r is None:
            return None
        raw += r
        empty = 0 if r else empty + 1
        if not full or a <= STOP or empty >= 2:      # 두 구간 연속 빈칸 = 상장 전
            break
        b = a - datetime.timedelta(days=1)
    return convert(raw, flow_closes(code))


def load(path):
    if not os.path.exists(path):
        return {}
    with open(path, encoding='utf-8-sig') as f:
        return {r['일자']: r for r in csv.DictReader(f)}


def text_of(rows):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=HEAD, lineterminator='\n')
    w.writeheader()
    for k in sorted(rows):
        w.writerow(rows[k])
    return '\ufeff' + buf.getvalue()


UP, DOWN = 23, -18                      # 3개월 변화 표시 문턱(%) — 14종목 2022-11~ 분포의 양 끝 약 20% (172 backtest.py)


def summarize(codes, names):
    """저장된 csv → 종목별 요약. 상장주식수는 최신 시세 파일(data/kr/prices)."""
    from flow_analysis import latest_shares
    shares = latest_shares(os.path.join(SCRIPT_DIR, '..', 'data', 'kr', 'prices'))
    out = []
    for code in codes:
        rows = load(os.path.join(PRIV, REL_DIR, f'{code}.csv'))
        L = [(d, num(rows[d]['대차잔고(주)']), num(rows[d]['거래량']), num(rows[d]['대차잔고금액(백만원)'])) for d in sorted(rows)]
        L = [x for x in L if x[1]]
        if not L:
            continue
        bal = [x[1] for x in L]
        ch = lambda n: round((bal[-1] / bal[-1 - n] - 1) * 100, 1) if len(bal) > n else None
        vol = [x[2] for x in L[-60:] if x[2]]
        y = bal[-250:]
        sh = shares.get(code)
        m3 = ch(60)
        out.append({'code': code, 'name': names.get(code, code), 'date': L[-1][0], 'bal': int(bal[-1]), 'shares': sh,
                    'pct': round(bal[-1] / sh * 100, 2) if sh else None, 'eok': round(L[-1][3] / 100) if L[-1][3] else None,
                    'w1': ch(5), 'm1': ch(20), 'm3': m3, 'mk': None if m3 is None else 'UP' if m3 >= UP else 'DOWN' if m3 <= DOWN else None,
                    'days': round(bal[-1] / (sum(vol) / len(vol)), 1) if vol else None,
                    'pos': round((bal[-1] - min(y)) / (max(y) - min(y)) * 100) if max(y) > min(y) else None})
    d = {'_설명': 'fetch_lending.py(172)가 만듦. pct = 대차잔고 ÷ 상장주식수 %, eok = 잔고금액 억원, w1·m1·m3 = 5·20·60거래일 전 대비 잔고(주) %, '
                 'days = 잔고 ÷ 최근 60일 하루 평균 거래량, pos = 최근 1년(250거래일) 최저 0 ~ 최고 100 중 위치',
         'asof': max((x['date'] for x in out), default=None), 'th': {'up': UP, 'down': DOWN}, 'stocks': out}
    p = os.path.join(PRIV, REL_DIR, '_summary.json')
    with open(p + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(p + '.tmp', p)
    print(f'요약 {len(out)}종목 · {d["asof"]}', flush=True)


def git(*a):
    return subprocess.run(['git', '-C', PRIV] + list(a), capture_output=True, text=True)


def push(n):
    if not n:
        print('바뀐 것 없음 — push 안 함'); return
    git('add', REL_DIR)
    r = git('-c', 'user.name=swingfarmer-vm', '-c', 'user.email=vm@swingfarmer.local',
            'commit', '-q', '-m', f'auto: 관심 종목 대차잔고 일별 {datetime.date.today()} ({n}종목)')
    if r.returncode:
        print('❌ commit 실패:', (r.stderr or r.stdout).strip()[-300:]); return
    r = pull_rebase(git)
    if r.returncode:
        print('⚠ pull 실패:', r.stderr.strip()[-300:])
    r = git('push', '-q', 'origin', 'HEAD:main')
    if r.returncode:
        pull_rebase(git); r = git('push', '-q', 'origin', 'HEAD:main')
    print('✅ sf-private push' if not r.returncode else '❌ push 실패: ' + r.stderr.strip()[-300:])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--probe', action='store_true')
    ap.add_argument('--no-push', action='store_true')
    ap.add_argument('--summary', action='store_true')
    a = ap.parse_args()
    if a.summary:
        with open(os.path.join(PRIV, 'data', 'live', 'watch.json'), encoding='utf-8') as f:
            W = json.load(f)
        summarize(W['codes'], W.get('names', {}))
        return
    print(f'── {datetime.datetime.now():%Y-%m-%d %H:%M} 대차잔고', flush=True)
    api = Kis()
    if not check(api):
        print('❌ HTS 값과 안 맞음(또는 조회 실패) — 저장하지 않음'); sys.exit(1)
    if a.probe:
        return
    with open(os.path.join(PRIV, 'data', 'live', 'watch.json'), encoding='utf-8') as f:
        W = json.load(f)
    out_dir = os.path.join(PRIV, REL_DIR)
    os.makedirs(out_dir, exist_ok=True)
    changed, fail = 0, []
    for code in W['codes']:
        path = os.path.join(out_dir, f'{code}.csv')
        have = load(path)
        got = fetch_code(api, code, have)
        name = W.get('names', {}).get(code, '')
        if got is None or not (got or have):
            fail.append(f'{name}({code})'); print(f'  ⚠ {name} {code}: 못 받음', flush=True); continue
        old = text_of(have) if have else ''
        have.update(got)
        t = text_of(have)
        if t != old:
            with open(path + '.tmp', 'w', encoding='utf-8') as f:
                f.write(t)
            os.replace(path + '.tmp', path)
            changed += 1
        last = have[max(have)]
        print(f"  {name} {code}: {len(have)}일 {min(have)}~{max(have)} · 잔고 {int(last['대차잔고(주)']):,}주", flush=True)
    print(f'[{now()}] 끝 — 바뀐 종목 {changed}, 실패 {len(fail)} {" ".join(fail)}, 호출 {api.calls}번', flush=True)
    try:
        summarize(W['codes'], W.get('names', {}))
    except Exception as e:                       # 요약은 화면용 — 실패해도 원자료 push는 함
        print('⚠ 요약 실패:', repr(e)[:300], flush=True)
    if not a.no_push:
        push(changed)
    if fail:
        sys.exit(1)


if __name__ == '__main__':
    code = 0
    try:
        main()
    except SystemExit as e:
        code = e.code or 0
    if len(sys.argv) == 1:                       # (184) 증권사 목표주가 바뀜도 같이 — 대차가 실패해도 돌고, 여기서 실패해도 대차 결과는 그대로
        try:
            import fetch_opinions; fetch_opinions.run()
        except Exception as e:
            print('⚠ 목표주가 수집 실패:', repr(e)[:300], flush=True)
    sys.exit(code)
