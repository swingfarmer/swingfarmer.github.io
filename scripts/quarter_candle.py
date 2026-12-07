"""
분기봉 양봉·음봉 알림 (131) — [봇1] 매월 말일 장마감 뒤
==========================================================
대상: 코스피(^KS11)·코스닥(^KQ11) 지수 (사용자 131: 지수만, 매달 말일)
      + (156) 관심 종목 — 목록 ~/sf-private/data/quarter_candle/watch.json {"codes": [...]} (사용자가 말하면 Claude가 고침).
        종목은 텔레그램에만(공개 차트 json엔 안 넣음 — 관심 종목은 비공개). --save-only(평일 16:50)는 종목을 안 받음
- 분기봉: 분기 첫 거래일 시가 → 마지막 거래일 종가. 종가 > 시가 양봉(🔴), < 음봉(🔵), 같으면 보합
- 3·6·9·12월 말일 = 「확정」 → 이번 분기 색 + 몇 분기 연속인지
- 그 밖의 달 말일 = 「중간점검」 → 진행 중인 분기가 지금 양/음봉인지 + 이대로 끝나면 몇 분기 연속인지
- 최근 8분기 색 줄도 같이 (왼쪽이 오래된 것)
- 엔벨로프 (사용자 131: 종목 볼 때 쓰는 두 설정 「20 20 20 L」「10 10 10 L」 = 분기 저가 N분기 이동평균 ± N%)
  상단(평균×(1+N%)) 에서 음봉 = 분기 고가가 상단 이상 + 음봉 → ⚠ / 하단(평균×(1−N%)) 에서 양봉 = 분기 저가가 하단 이하 + 양봉 → ✅
  평균은 진행 중 분기까지 넣어 계산(HTS와 같게). 중간점검 때는 「진행 중」이라 확정 아님
- 사이트 링크 넣지 않음 (130 규칙)

데이터: yfinance 월봉(period=max) → 분기로 묶음 (시가 = 분기 첫 달 시가, 종가 = 마지막 달 종가)
         마지막 거래일은 일봉으로 확인해 메시지에 「M/D 종가 기준」으로 적음

사용법:
  python3 scripts/quarter_candle.py          # 계산 + 텔레그램 발송
  python3 scripts/quarter_candle.py --dry    # 화면에만 출력 (발송 안 함)
  python3 scripts/quarter_candle.py --final  # 분기 마지막 달이 아니어도 「확정」 모양으로 (시험용)
  python3 scripts/quarter_candle.py --save-only  # 차트용 json만 저장, 발송 안 함 (평일 16:50 크론)

(131) 차트: data/dashboard/quarter_candle.json → /dashboard/#qcandle 「🕯 분기봉」 탭
  모든 실행(--dry 빼고)이 json을 저장. 칸: q(분기)·m(월, 131) = [분기 또는 월, 시가, 고가, 저가, 종가, 20하단, 20상단, 10하단, 10상단, 판정20, 판정10, 연속]
  판정 T = 상단에서 음봉 / B = 하단에서 양봉 / '' = 아님. 연속 = +n 양봉 n분기째 / −n 음봉 / 0 보합. 엔벨 값은 그 분기까지의 저가 평균(앞 분기 모자라면 null)
"""

import os, sys, argparse
from datetime import datetime, timezone, timedelta

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)

KST = timezone(timedelta(hours=9))
INDICES = [('^KS11', '코스피'), ('^KQ11', '코스닥')]
PRIV = os.path.expanduser(os.environ.get('SF_PRIVATE_DIR', '~/sf-private'))
WATCH_FILE = os.path.join(PRIV, 'data', 'quarter_candle', 'watch.json')
DEFAULT_WATCH = ['005930', '000660', '000720', '161390', '003490']   # (156) 삼성전자·SK하이닉스·현대건설·한국타이어앤테크놀로지·대한항공
RECENT = 8      # 최근 몇 분기 색 줄
ENVS = [(20, 20), (10, 10)]  # (기간 분기, ±%) — 기준가 저가(L)
JUMP_WARN = 5.0  # 최근 2분기 시가가 직전 분기 종가와 이만큼(%) 넘게 벌어지면 로그 경고 (야후 시가 빠짐 의심 — 실제 갭일 수도 있음: 2026-04-01 +8% 상승일)


def color(o, c):
    if c > o: return 'up'
    if c < o: return 'down'
    return 'flat'


EMO = {'up': '🔴', 'down': '🔵', 'flat': '⚪'}
NAME = {'up': '양봉', 'down': '음봉', 'flat': '보합'}


def to_quarters(months):
    """months: [(datetime 월초, open, close, high, low)] 오래된 순 → [{'key':(y,q), 'open','close','n'}]"""
    qs = []
    for d, o, c, h, l in months:
        key = (d.year, (d.month - 1) // 3 + 1)
        if qs and qs[-1]['key'] == key:
            qs[-1]['close'] = c; qs[-1]['n'] += 1
            qs[-1]['high'] = max(qs[-1]['high'], h); qs[-1]['low'] = min(qs[-1]['low'], l)
        else:
            qs.append({'key': key, 'open': o, 'close': c, 'high': h, 'low': l, 'n': 1})
    for q in qs:
        q['color'] = color(q['open'], q['close'])
        q['pct'] = (q['close'] / q['open'] - 1) * 100 if q['open'] else 0.0
    return qs


def to_months(months):
    """(131) 월봉 보기용 — to_quarters와 같은 모양(key = (연, 월))"""
    out = []
    for d, o, c, h, l in months:
        out.append({'key': (d.year, d.month), 'open': o, 'close': c, 'high': h, 'low': l, 'n': 1,
                    'color': color(o, c), 'pct': (c / o - 1) * 100 if o else 0.0})
    return out


def streak(qs, upto):
    """qs[upto] 를 포함해 거꾸로 같은 색이 몇 분기 이어졌나 (보합이면 1)"""
    col = qs[upto]['color']
    if col == 'flat': return 1
    n = 0
    for i in range(upto, -1, -1):
        if qs[i]['color'] != col: break
        n += 1
    return n


def envelope(qs, n, pct, i=None):
    """i번째(기본 마지막) 분기 기준 저가 n분기 평균 ± pct% → (하단, 상단, 판정) / 분기 모자라면 None"""
    if i is None: i = len(qs) - 1
    if i + 1 < n: return None
    ma = sum(q['low'] for q in qs[i + 1 - n:i + 1]) / n
    lo, hi = ma * (1 - pct / 100), ma * (1 + pct / 100)
    cur = qs[i]; hit = None
    if cur['color'] == 'down' and cur['high'] >= hi: hit = 'top'
    elif cur['color'] == 'up' and cur['low'] <= lo: hit = 'bottom'
    return lo, hi, hit


def env_lines(qs, final):
    out = []
    for n, pct in ENVS:
        e = envelope(qs, n, pct)
        if not e: continue
        lo, hi, hit = e
        if hit == 'top': j = '⚠️ <b>상단에서 음봉' + (' 확정' if final else ' 진행 중') + '</b>'
        elif hit == 'bottom': j = '✅ <b>하단에서 양봉' + (' 확정' if final else ' 진행 중') + '</b>'
        else: j = '상단 음봉·하단 양봉 아님'
        out.append(f"   엔벨 {n}·{pct}(저가) 하단 {lo:,.0f} · 상단 {hi:,.0f} → {j}")
    return out


def jump_check(qs, label):
    for i in range(max(1, len(qs) - 2), len(qs)):  # 최근 2분기만 (131: 옛 분기 실제 갭(2026 2Q +5.5% 등)이 매달 로그에 반복되지 않게)
        prev, cur = qs[i - 1]['close'], qs[i]['open']
        if prev and abs(cur / prev - 1) * 100 > JUMP_WARN:
            y, q = qs[i]['key']
            print(f'  ⚠ {label} {y} {q}Q 시가 {cur:,.2f} vs 직전 분기 종가 {prev:,.2f} ({(cur/prev-1)*100:+.1f}%) — 야후 시가 확인 필요')


def index_lines(label, qs, final, d=2):
    cur = qs[-1]
    y, q = cur['key']
    s_now = streak(qs, len(qs) - 1)
    recent = ''.join(EMO[x['color']] for x in qs[-RECENT:])
    base = f"<b>{label}</b> {EMO[cur['color']]}{NAME[cur['color']]} {cur['pct']:+.2f}%  (시가 {cur['open']:,.{d}f} → {cur['close']:,.{d}f})"
    def run(n, col):  # 「3분기 연속 양봉」 / 1이면 「직전 분기 양봉」 모양
        return f"{n}분기 연속 {NAME[col]}" if n >= 2 else f"분기 {NAME[col]}"
    prev = f"직전 {run(streak(qs, len(qs) - 2), qs[-2]['color'])}" if len(qs) >= 2 and qs[-2]['color'] != 'flat' else '직전 분기 보합'
    if cur['color'] == 'flat':
        tail = ('보합 — 연속 끊김' if final else '지금 보합') + f" ({prev})"
    elif s_now >= 2:
        tail = ('' if final else '이대로 끝나면 ') + f"<b>{s_now}분기 연속 {NAME[cur['color']]}</b>"
    else:
        tail = ('' if final else '이대로 끝나면 ') + f"<b>{NAME[cur['color']]} 전환</b> ({prev}{' 끝' if final else ''})"
    return [base, f"   {tail}"] + env_lines(qs, final) + [f"   최근 {min(RECENT, len(qs))}분기 {recent}{'' if final else '(진행)'}"]


def build_message(data, today, final, last_trade, stocks=()):
    """data: [(label, quarters)] 지수 / stocks: [(label, quarters)] 관심 종목 (156)"""
    y, q = data[0][1][-1]['key']
    m_in_q = (today.month - 1) % 3 + 1
    lt = f'{last_trade.month}/{last_trade.day} 종가 기준' if last_trade else '종가 기준'
    if final:
        head = f'🕯 <b>분기봉 확정</b> {y} {q}Q ({lt})'
    else:
        head = f'🕯 <b>분기봉 중간점검</b> {y} {q}Q {m_in_q}/3개월째 ({lt})'
    lines = [head, '']
    for label, qs in data:
        lines += index_lines(label, qs, final)
    if stocks:   # (156)
        lines += ['', '📌 <b>관심 종목</b>']
        for label, qs in stocks:
            lines += index_lines(label, qs, final, d=0)
    lines += ['', '🔴 양봉 = 분기 첫 거래일 시가보다 종가가 높음 / 🔵 음봉 = 낮음',
              '엔벨 = 분기 저가 N분기 평균 ±N% · 상단에서 음봉(고가가 상단 위) ⚠️ / 하단에서 양봉(저가가 하단 아래) ✅']
    return '\n'.join(lines)


def save_json(data_syms, today, last_trade):
    """차트용 json (data/dashboard/quarter_candle.json)"""
    import json
    r2 = lambda v: None if v is None else round(v, 2)
    out = {'updated': today.strftime('%Y-%m-%d %H:%M'),
           'last_trade': last_trade.strftime('%Y-%m-%d') if last_trade else None,
           'envs': ENVS, 'basis': '저가 L',
           'cols': ['분기', '시가', '고가', '저가', '종가'] + [f'{n}{x}' for n, _ in ENVS for x in ('하단', '상단')] + [f'판정{n}' for n, _ in ENVS] + ['연속'],
           'indices': {}}
    def rows_of(qs, lab):
        rows = []
        for i, q in enumerate(qs):
            row = [lab(q['key']), r2(q['open']), r2(q['high']), r2(q['low']), r2(q['close'])]
            hits = []
            for n, pct in ENVS:
                e = envelope(qs, n, pct, i)
                row += [r2(e[0]), r2(e[1])] if e else [None, None]
                hits.append({'top': 'T', 'bottom': 'B'}.get(e[2], '') if e else '')
            sk = streak(qs, i)  # + 양봉 연속 / − 음봉 연속 / 0 보합
            rows.append(row + hits + [sk if q['color'] == 'up' else -sk if q['color'] == 'down' else 0])
        return rows
    for sym, label, qs, ms in data_syms:
        out['indices'][sym.lstrip('^')] = {'name': label,
            'q': rows_of(qs, lambda k: '%dQ%d' % k),
            'm': rows_of(ms, lambda k: '%d-%02d' % k)}  # (131) 월봉 — HTS 월봉 엔벨과 대조용
    path = os.path.join(SCRIPT_DIR, '..', 'data', 'dashboard', 'quarter_candle.json')
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, separators=(',', ':'))
    os.replace(tmp, path)
    cnt = ', '.join('%s %d분기·%d개월' % (k, len(v['q']), len(v['m'])) for k, v in out['indices'].items())
    print('  💾 저장: data/dashboard/quarter_candle.json (' + cnt + ')')


def fetch(sym):
    import yfinance as yf  # 월 1번만 돌아서 무거운 import 괜찮음
    t = yf.Ticker(sym)
    m = t.history(period='max', interval='1mo', auto_adjust=False)
    d = t.history(period='10d', interval='1d', auto_adjust=False)
    months = []
    for idx, row in m.iterrows():
        o, c, h, l = float(row['Open']), float(row['Close']), float(row['High']), float(row['Low'])
        if o > 0 and c > 0 and h > 0 and l > 0:  # 0·빈 값(휴장·결측)은 버림 (107 규칙)
            months.append((datetime(idx.year, idx.month, 1), o, c, max(h, o, c), min(l, o, c)))
    last_trade = None
    if not d.empty:
        li = d.index[-1]; last_trade = datetime(li.year, li.month, li.day)
        # 월봉 마지막 칸 종가를 일봉 마지막 종가로 맞춤 (월봉 갱신이 늦을 때 대비)
        lc = float(d['Close'].iloc[-1])
        if months and lc > 0 and (months[-1][0].year, months[-1][0].month) == (li.year, li.month):
            dm = d[[(x.year, x.month) == (li.year, li.month) for x in d.index]]  # 이번 달 일봉으로 고가·저가도 보강
            h = max([months[-1][3]] + [float(x) for x in dm['High'] if x > 0] + [lc])
            l = min([months[-1][4]] + [float(x) for x in dm['Low'] if x > 0] + [lc])
            months[-1] = (months[-1][0], months[-1][1], lc, h, l)
    return months, last_trade


def load_watch():
    """(156) [(코드, 이름, 야후 기호)] — 이름·시장은 수집 목록 csv에서"""
    import json
    try:
        codes = [str(c).zfill(6) for c in (json.load(open(WATCH_FILE, encoding='utf-8')).get('codes') or [])]
    except Exception:
        codes = []
    codes = codes or DEFAULT_WATCH
    names, kq = {}, set()
    for fn, is_kq in (('kospi200_list.csv', False), ('kosdaq_list.csv', True)):
        try:
            for line in open(os.path.join(SCRIPT_DIR, fn), encoding='utf-8'):
                p = line.strip().split(',')
                if len(p) >= 2 and p[0].isdigit():
                    names[p[0]] = p[1]
                    if is_kq: kq.add(p[0])
        except Exception:
            pass
    return [(c, names.get(c, c), c + ('.KQ' if c in kq else '.KS')) for c in codes]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry', action='store_true', help='출력만, 발송 안 함')
    ap.add_argument('--final', action='store_true', help='확정 모양으로 (시험용)')
    ap.add_argument('--save-only', action='store_true', help='차트 json만 저장, 발송 안 함')
    a = ap.parse_args()
    today = datetime.now(KST)
    final = a.final or today.month % 3 == 0
    print(f'🕯 분기봉 {"확정" if final else "중간점검"} 시작 {today:%Y-%m-%d %H:%M}')
    data, syms, last_trade = [], [], None
    for sym, label in INDICES:
        try:
            months, lt = fetch(sym)
        except Exception as e:
            print(f'  ❌ {label} 받기 실패: {e}'); continue
        if len(months) < 6:
            print(f'  ❌ {label} 월봉 {len(months)}개뿐 — 건너뜀'); continue
        qs = to_quarters(months)
        jump_check(qs, label)
        if (qs[-1]['key'][0], qs[-1]['key'][1]) != (today.year, (today.month - 1) // 3 + 1):
            print(f'  ⚠ {label} 마지막 분기 {qs[-1]["key"]} ≠ 이번 분기 — 야후 갱신 늦음?')
        print(f'  {label}: 월봉 {len(months)}개 ({months[0][0]:%Y-%m}~{months[-1][0]:%Y-%m}), 마지막 거래일 {lt:%Y-%m-%d}' if lt else f'  {label}: 월봉 {len(months)}개')
        data.append((label, qs)); syms.append((sym, label, qs, to_months(months))); last_trade = last_trade or lt
    if not data:
        print('  ❌ 받은 지수 없음 — 발송 안 함'); sys.exit(1)
    if len(syms) == len(INDICES) and not a.dry:  # 하나라도 못 받으면 옛 json 유지
        save_json(syms, today, last_trade)
    if a.save_only:
        return
    stocks = []   # (156) 관심 종목 — 하나 못 받아도 나머지는 보냄
    for code, label, sym in load_watch():
        try:
            months, _ = fetch(sym)
        except Exception as e:
            print(f'  ❌ {label} 받기 실패: {e}'); continue
        if len(months) < 6:
            print(f'  ❌ {label} 월봉 {len(months)}개뿐 — 건너뜀'); continue
        qs = to_quarters(months)
        jump_check(qs, label)
        print(f'  {label}: 월봉 {len(months)}개 ({months[0][0]:%Y-%m}~{months[-1][0]:%Y-%m})')
        stocks.append((label, qs))
    msg = build_message(data, today, final, last_trade, stocks)
    print(msg)
    if a.dry:
        print('  (--dry: 발송 안 함)'); return
    from telegram_helper import send_dm
    send_dm(msg)
    print('  [봇1] 분기봉 메시지 발송')


if __name__ == '__main__':
    main()
