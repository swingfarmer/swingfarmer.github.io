"""
공포(VIX 30/20)·코스피 200일선(±3%) 신호 바뀜 알림 [봇1] (176, 코스피백테스트 002 요청)
================================================================================
규칙·근거: 🔒 research/kospi-backtest-46y.html 1·4·5장 / 계산 원본 sf-private handoff/src/backtest002 (t7·t8의 hyst·tw)
 ① VIX 종가 30 초과 = 공포 켜짐 → 1차 매수   ② 켜진 채 코스피 30·60거래일 지남 = 2차·3차 매수
 ③ VIX 종가 20 미만 = 꺼짐(되돌리기)          ④ 코스피 종가 < 200일선 −3% = 절반 현금 쪽
 ⑤ 코스피 종가 > 200일선 +3% = 전부 주식 쪽   — 사이 구간은 직전 상태 그대로. 거래일은 코스피 기준
- 상태가 마지막으로 기록한 것과 다를 때만 DM 1통. 처음 실행은 기록만.
- 크론 평일 두 번: 10:25(간밤 VIX → 오늘 종가에 쓸 신호. 장이 열렸는지 prices_live.json으로 봄 — 휴장일·늦게 여는 날 때문에 10시 뒤)
  · 18:56(오늘 코스피 종가 → 200일선).
- 자료: 코스피 = data/market_history.json KS11(전날과 같은 값인 줄 = 휴장·아침 줄 → 뺌).
  ⚠ 그 파일의 VIX는 쓰지 않음 — 저녁(18:45)에 받아서 시간외 값이 들어감(2026-11-23 줄 30.24, 실제 전날 미국 종가 35.89).
  VIX 종가 = 시카고옵션거래소(Cboe) 공식 일별 파일 → 못 받은 날은 야후 일봉. 받은 값은 상태 파일에 쌓아 둠.
- 상태: ~/sf_state/fear_signal.json (평일마다 다시 씀 — healthcheck TARGETS)

옵션  --dry 화면만(저장·전송 안 함) · --test 지금 상태로 알림 모양 1통(🧪, 저장 안 함)
"""
import os, sys, json, csv, io, urllib.request
from datetime import datetime, timezone, timedelta

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, 'scripts'))
HIST = os.path.join(REPO, 'data', 'market_history.json')
STATE = os.path.expanduser('~/sf_state/fear_signal.json')
LIVE = os.path.expanduser('~/sf_live/prices_live.json')
CBOE = 'https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv'
VIX_FROM = '2024-06-01'
ON, OFF, STEP, MA, BAND = 30, 20, 30, 200, 0.03
KST = timezone(timedelta(hours=9))


def last_us_close(now):
    """지금 시각에 이미 끝난 마지막 미국 날짜. 미국 마감(16:15 ET)은 한국 06:15 → 07:00 뒤면 어제까지."""
    d = now.date() - timedelta(days=1 if now.hour >= 7 else 2)
    return d.isoformat()


def vix_cboe():
    req = urllib.request.Request(CBOE, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=30) as r:
        t = r.read().decode('utf-8-sig')
    out = {}
    for row in csv.DictReader(io.StringIO(t)):
        m, d, y = row['DATE'].split('/')
        k = f'{y}-{m}-{d}'
        if k >= VIX_FROM:
            out[k] = round(float(row['CLOSE']), 2)
    return out


def vix_yahoo():
    import yfinance as yf
    h = yf.Ticker('^VIX').history(period='3mo', auto_adjust=False)
    return {i.strftime('%Y-%m-%d'): round(float(v), 2) for i, v in h['Close'].items() if v == v}


def get_vix(cache, now):
    lim, got = last_us_close(now), {}
    for name, f in (('Cboe', vix_cboe), ('야후', vix_yahoo)):
        try:
            x = {k: v for k, v in f().items() if k <= lim and 5 < v < 200}
            print(f'  VIX {name}: {len(x)}일' + (f' · 마지막 {max(x)} {x[max(x)]}' if x else ''))
        except Exception as e:
            print(f'  ⚠ VIX {name} 못 받음: {type(e).__name__} {str(e)[:120]}')
            continue
        for k, v in x.items():
            got.setdefault(k, v)          # 먼저 받은 쪽(Cboe 공식)이 우선
    out = dict(cache)
    out.update(got)
    return {k: v for k, v in sorted(out.items()) if VIX_FROM <= k <= lim}


def kospi():
    with open(HIST, encoding='utf-8') as f:
        rows = json.load(f)
    out, prev = [], None
    for x in sorted(rows, key=lambda r: r['date']):
        v = x.get('KS11')
        if v and v != prev:
            out.append((x['date'], float(v)))
            prev = v
    return out


def open_today(now):
    """오늘이 거래일이면 날짜, 아니면(휴장·주말·모름) None"""
    try:
        with open(LIVE, encoding='utf-8') as f:
            p = json.load(f)
        t = now.strftime('%Y-%m-%d')
        if p.get('date') == t and not p.get('holiday') and str(p.get('time', '')) >= '09:10':
            return t
    except Exception:
        pass
    return None


def calc(ks, vix, today=None):
    """상태 계산(순수 함수). ks [(날짜, 종가)], vix {미국날짜: 종가}, today = 종가가 아직 없는 오늘 거래일"""
    days = [d for d, _ in ks]
    if today and today > days[-1]:
        days.append(today)
    vk, j, cur, on, cnt, stage, since = sorted(vix), 0, None, False, 0, 0, None
    vd = None
    for d in days:
        while j < len(vk) and vk[j] < d:      # 미국 종가는 다음 한국 거래일부터
            cur, vd = vix[vk[j]], vk[j]
            j += 1
        if cur is None:
            continue
        if on and cur < OFF:
            on = False
        elif not on and cur > ON:
            on, cnt = True, 0
        cnt = cnt + 1 if on else 0
        s = min(3, (cnt - 1) // STEP + 1) if on else 0
        if s != stage:
            stage, since = s, d
    half, hs, avg = False, None, None
    for i in range(MA - 1, len(ks)):
        avg = sum(v for _, v in ks[i - MA + 1:i + 1]) / MA
        v = ks[i][1]
        if half and v > avg * (1 + BAND):
            half, hs = False, ks[i][0]
        elif not half and v < avg * (1 - BAND):
            half, hs = True, ks[i][0]
    return {'stage': stage, 'stage_since': since, 'fear_days': cnt, 'vix': cur, 'vix_date': vd,
            'half': half, 'half_since': hs, 'day': days[-1],
            'kospi': ks[-1][1], 'kospi_date': ks[-1][0], 'ma200': round(avg, 2) if avg else None}


def weight(c):
    b = 0.5 if c['half'] else 1.0
    x = c['stage'] / 3
    return round((b + (1 - b) * x) * 100), round((b + (1.5 - b) * x) * 100)


def md(d):
    return f'{int(d[5:7])}/{int(d[8:10])}' if d else '?'


def pct(x):
    return f'{x:+.1f}%'.replace('-', '−')


def message(p, c, test=False):
    """p = 마지막으로 알린 상태, c = 지금"""
    L = []
    if c['stage'] != p['stage']:
        if c['stage'] == 0:
            L.append(f'🔽 공포 꺼짐 — VIX {c["vix"]:.1f} (20 아래) → 공포 때 산 몫 되돌리기')
        elif c['stage'] < p['stage']:           # 꺼졌다가 바로 다시 켜진 것
            L.append(f'🔺 공포 다시 켜짐 — VIX {c["vix"]:.1f} → {c["stage"]}차 매수부터 다시')
        elif c['stage'] == 1:
            L.append(f'🔺 공포 켜짐 — VIX {c["vix"]:.1f} (30 넘음) → 1차 매수 (1/3)')
        else:
            L.append(f'🔺 공포 {(c["stage"] - 1) * STEP}거래일 지남 — VIX {c["vix"]:.1f} (아직 20 위) → {c["stage"]}차 매수 ({c["stage"]}/3)')
        L.append(f'   미국 {md(c["vix_date"])} 종가 · 한국 {md(c["stage_since"])} 종가부터 적용')
    if c['half'] != p['half']:
        g = pct((c['kospi'] / c['ma200'] - 1) * 100)
        L.append(('🔽 200일선 −3% 아래 → 절반 현금 쪽' if c['half'] else '🔺 200일선 +3% 위 → 전부 주식 쪽'))
        L.append(f'   코스피 {c["kospi"]:,.0f} ({md(c["kospi_date"])}) · 200일선 {c["ma200"]:,.0f} · {g}')
    if test and not L:
        L.append('(바뀐 신호 없음 — 모양만)')
    a, b = weight(p), weight(c)
    f = '꺼짐' if not c['stage'] else f'켜짐 {c["fear_days"]}거래일째 ({c["stage"]}/3)'
    L += ['', f'지금: 공포 {f} · 200일선 {"절반 현금" if c["half"] else "전부 주식"} 쪽',
          f'규칙상 비중: 빚 없이 {a[0]}% → <b>{b[0]}%</b> · 빚까지 쓰면 {a[1]}% → {b[1]}%',
          '백테스트 규칙이 가리키는 비중일 뿐, 사라·팔라는 뜻이 아님']
    return ('🧪 테스트 — ' if test else '') + '🧭 <b>공포·200일선 신호 바뀜</b>\n' + '\n'.join(L)


def load():
    try:
        with open(STATE, encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def save(st):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    tmp = STATE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(st, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STATE)


def main():
    dry, test = '--dry' in sys.argv, '--test' in sys.argv
    now = datetime.now(KST)
    print(f'── 공포·200일선 {now:%Y-%m-%d %H:%M}' + (' (dry)' if dry else ' (test)' if test else ''))
    st = load()                                   # 파일이 깨졌으면 여기서 멈춤 → 헬스체크가 잡음(처음 실행으로 착각하지 않게)
    vix = get_vix(st.get('vix_close', {}), now)
    ks = kospi()
    if not vix or len(ks) < MA:
        print(f'  ❌ 자료 부족 (VIX {len(vix)}일 · 코스피 {len(ks)}일) — 기록 안 함')
        sys.exit(1)
    c = calc(ks, vix, open_today(now))
    gap = (c['kospi'] / c['ma200'] - 1) * 100
    print(f'  공포 {c["stage"]}/3 ({c["fear_days"]}거래일째, {c["stage_since"]}부터) · VIX {c["vix"]} (미국 {c["vix_date"]})')
    print(f'  200일선 {"절반 현금" if c["half"] else "전부 주식"} 쪽 ({c["half_since"]}부터) · 코스피 {c["kospi"]} ({c["kospi_date"]}) / {c["ma200"]} = {gap:+.1f}%')
    print(f'  규칙상 비중: 빚 없이 {weight(c)[0]}% · 빚까지 {weight(c)[1]}%')
    from telegram_helper import send_dm, send_dm_admin   # (184) 자료 멈춤 경고만 봇3
    if test:
        m = message(st.get('last') or c, c, test=True)
        print(m)
        print('  전송:', '성공' if send_dm(m) else '실패')
        return
    last, ok = st.get('last'), True
    if not last:
        print('  처음 실행 — 지금 상태만 기록, 알림 없음')
    elif (last['stage'], last['half']) != (c['stage'], c['half']):
        m = message(last, c)
        print('  📨 바뀜 → 알림\n' + m)
        if not dry:
            ok = send_dm(m)
            print('  봇1 DM:', '성공' if ok else '실패 — 다음 실행 때 다시 보냄')
            if ok:
                st.setdefault('log', []).append({'at': now.strftime('%Y-%m-%d %H:%M'), 'from': [last['stage'], last['half']], 'to': [c['stage'], c['half']], 'vix': c['vix'], 'kospi': c['kospi']})
    else:
        print('  바뀐 것 없음 — 알림 없음')
    # VIX가 한 주 가까이 안 들어오면 한 번만 알림(신호가 조용히 멈추지 않게)
    old = (now.date() - datetime.strptime(max(vix), '%Y-%m-%d').date()).days
    if old >= 6 and not st.get('vix_warned'):
        print(f'  ⚠ VIX 종가가 {old}일째 안 들어옴')
        if not dry and send_dm_admin(f'⚠ 공포 신호 자료 멈춤 — VIX 종가가 {max(vix)} 뒤로 안 들어옴 (공포·200일선 알림)'):
            st['vix_warned'] = True
    elif old < 6:
        st.pop('vix_warned', None)
    if dry:
        print('  (dry — 저장·전송 안 함)')
        return
    if ok:
        st['last'] = c
    st['day'], st['vix_close'], st['updated'] = c['day'], vix, now.strftime('%Y-%m-%d %H:%M KST')
    save(st)
    print('  저장:', STATE)


if __name__ == '__main__':
    main()
