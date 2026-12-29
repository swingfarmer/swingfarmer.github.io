"""
(187) [봇1] 원화·국고채 동시 약세 경보 — 한은 세종 이전 논란 추적
=================================================================
보는 것: 국고채 10년이 있는 날 기준 5거래일 변화
  🔴 원달러 +40원 이상 그리고 국고 10년 +0.20%p 이상 (사용자가 가져온 글의 경보선 — 검증은 아래 기록을 볼 것)
  꺼짐: 환율 +20원 미만 또는 10년물 +0.10%p 미만으로 돌아오면
  물가: 한국 소비자물가 전년비가 3.0% 이상으로 다시 올라온 달 → 1통
같은 기간 미국 10년물 변화도 적음(+0.15%p 이상이면 세계 금리 탓일 수 있음 → 한은 문제로 단정 못 함)
자료: 한국은행 ECOS 731Y003/0000003(원달러 15:30 종가) · 817Y002/010210000(국고 10년) / 미국 = FRED DGS10(기록 계산),
      data/bond/ust_curve.json(매일) / 물가 = data/macro/macro_monthly.csv. ECOS 국고채는 하루 늦게 들어올 수 있음
도는 때: 평일 18:10 export_ktb.py 끝에서 불림(크론 따로 없음). 처음 한 번은 2010년부터 몇 번 걸렸는지 계산해 로그(export_ktb)에 찍음
상태: ~/sf_state/bok_watch.json · DM은 상태가 바뀔 때만, 전송 실패면 상태를 안 바꿔 다음 날 다시
옵션: --dry 화면만 · --history 2010년부터 다시 계산
"""
import csv, json, os, ssl, sys, urllib.request
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
STATE = os.path.join(os.path.expanduser(os.environ.get('SF_STATE_DIR', '~/sf_state')), 'bok_watch.json')
KST = timezone(timedelta(hours=9))
N, FX_ON, Y_ON, FX_OFF, Y_OFF, US_NOTE, CPI_ON = 5, 40, 0.20, 20, 0.10, 0.15, 3.0


def log(m):
    print(f'{datetime.now(KST):%H:%M:%S} [한은 경보] {m}', flush=True)


def get(url):
    with urllib.request.urlopen(url, timeout=60, context=ssl.create_default_context()) as r:
        return json.loads(r.read().decode('utf-8'))


def ecos(stat, item, start):
    end = datetime.now(KST).strftime('%Y%m%d')
    d = get(f"https://ecos.bok.or.kr/api/StatisticSearch/{os.environ['ECOS_API_KEY']}/json/kr/1/100000/{stat}/D/{start}/{end}/{item}")
    out = {}
    for r in d.get('StatisticSearch', {}).get('row', []):
        t, v = r.get('TIME', ''), r.get('DATA_VALUE')
        if len(t) == 8 and v not in ('', None) and float(v) > 0:
            out[f'{t[:4]}-{t[4:6]}-{t[6:]}'] = float(v)
    if not out:
        raise RuntimeError(f"ECOS {stat} 응답 없음: {str(d.get('RESULT', ''))[:100]}")
    return out


def us10_file():
    with open(os.path.join(ROOT, 'data/bond/ust_curve.json'), encoding='utf-8') as f:
        d = json.load(f)
    i = d['tenors'].index('10Y') + 1
    return {r[0]: r[i] for r in d['rows'] if r[i] is not None}


def us10_fred(start):
    k = os.environ.get('FRED_API_KEY', '')
    if not k:
        return {}
    d = get(f'https://api.stlouisfed.org/fred/series/observations?series_id=DGS10&observation_start={start}&file_type=json&api_key={k}')
    return {o['date']: float(o['value']) for o in d.get('observations', []) if o['value'] not in ('.', '')}


def upto(s, keys, day):
    """day까지의 마지막 값(미국 휴장일 메움)"""
    import bisect
    i = bisect.bisect_right(keys, day)
    return s[keys[i - 1]] if i else None


def changes(fx, y, us):
    """[(날짜, 원달러, 환율 변화, 10년물, 10년물 변화, 미국 10년 변화)]"""
    days = sorted(set(fx) & set(y))
    uk, out = sorted(us), []
    for i in range(N, len(days)):
        a, b = days[i - N], days[i]
        ua, ub = (upto(us, uk, a), upto(us, uk, b)) if us else (None, None)
        out.append((b, fx[b], round(fx[b] - fx[a], 1), y[b], round(y[b] - y[a], 3),
                    None if ua is None or ub is None else round(ub - ua, 2)))
    return out


def episodes(ch, fx_on, y_on):
    """걸린 날을 14일 안쪽이면 한 번으로 묶음"""
    out = []
    for r in ch:
        if r[2] >= fx_on and r[4] >= y_on:
            if out and (datetime.fromisoformat(r[0]) - datetime.fromisoformat(out[-1][-1][0])).days <= 14:
                out[-1].append(r)
            else:
                out.append([r])
    return out


def history():
    ch = changes(ecos('731Y003', '0000003', '20100101'), ecos('817Y002', '010210000', '20100101'), us10_fred('2010-01-01'))
    log(f'2010년부터 {len(ch)}일 계산({ch[0][0]} ~ {ch[-1][0]})')
    for f, y in ((FX_ON, Y_ON), (30, 0.15), (FX_OFF, Y_OFF)):
        ep = episodes(ch, f, y)
        print(f'  기록 {f}원·{y:.2f}%p 이상: {len(ep)}번')
        for e in ep[:40]:
            m = max(e, key=lambda r: r[2])
            print(f'    {e[0][0]}~{e[-1][0]} {len(e)}일 · 가장 큰 날 {m[0]} 환율 {m[2]:+.1f}원 · 10년 {m[4]:+.2f}%p · 미국 10년 {"-" if m[5] is None else format(m[5], "+.2f")}')


def cpi():
    with open(os.path.join(ROOT, 'data/macro/macro_monthly.csv'), encoding='utf-8-sig') as f:
        r = [x for x in csv.DictReader(f) if x.get('한국_CPI_전년비')]
    return (r[-1]['월'], float(r[-1]['한국_CPI_전년비'])) if r else (None, None)


def step(st, last, cp):
    """상태 + 오늘 값 → (새 상태, 보낼 글 목록). 처음이면 기록만"""
    day, fx, dfx, y, dy, du = last
    on = st.get('on', False)
    now_on = (dfx >= FX_ON and dy >= Y_ON) or (on and dfx >= FX_OFF and dy >= Y_OFF)
    hot = cp[1] is not None and cp[1] >= CPI_ON
    new, msg = {'date': day, 'on': now_on, 'cpi_month': cp[0], 'cpi_hot': hot, 'last': list(last)}, []
    if not st:
        return new, msg
    line = f'원달러 {fx:,.1f}원 (5거래일 {dfx:+.1f}원)\n국고채 10년 {y:.3f}% ({dy:+.2f}%p)' + ('' if du is None else f'\n미국채 10년 ({du:+.2f}%p)')
    if now_on and not on:
        tail = ('미국 금리도 같이 올라 한은 문제로 단정할 수 없음' if du is not None and du >= US_NOTE else
                '미국 금리는 크게 안 올랐음 → 국내 요인(한은·정책 뉴스)부터 확인')
        msg.append(f'<b>🚨 원화·국고채 동시 약세</b> ({day})\n{line}\n\n{tail}')
    if on and not now_on:
        msg.append(f'<b>✅ 원화·국고채 동시 약세 풀림</b> ({day})\n{line}')
    if hot and not st.get('cpi_hot'):
        msg.append(f'<b>⚠ 소비자물가 3% 위로</b>\n{cp[0]} 전년비 {cp[1]:.2f}%')
    return new, msg


def main(dry=False, hist=False):
    print(f'── {datetime.now(KST):%Y-%m-%d %H:%M} 한은 경보', flush=True)
    try:
        with open(STATE, encoding='utf-8') as f:
            st = json.load(f)
    except Exception:
        st = {}
    done = st.get('history_at')
    if hist or not done:
        try:
            history(); done = datetime.now(KST).strftime('%Y-%m-%d')
        except Exception as e:
            log(f'기록 계산 실패(다음에 다시): {type(e).__name__}')      # 주소에 키가 있어 오류 글은 안 찍음
    s = (datetime.now(KST) - timedelta(days=40)).strftime('%Y%m%d')
    ch = changes(ecos('731Y003', '0000003', s), ecos('817Y002', '010210000', s), us10_file())
    last, cp = ch[-1], cpi()
    log(f'{last[0]} 환율 {last[1]:,.1f}({last[2]:+.1f}원) · 10년 {last[3]}({last[4]:+.2f}%p) · 미국 {last[5]} · 물가 {cp[0]} {cp[1]}%')
    new, msg = step({k: v for k, v in st.items() if k != 'history_at'}, last, cp)
    new['history_at'] = done
    if dry:
        print('\n'.join(msg) or '  보낼 것 없음'); return
    if msg:
        from telegram_helper import send_dm
        if not all([send_dm(m) for m in msg]):
            log('❌ DM 실패 — 상태 그대로 두고 다음 날 다시'); return
        log(f'봇1 DM: 성공 {len(msg)}통')
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(new, f, ensure_ascii=False)
    os.replace(STATE + '.tmp', STATE)


if __name__ == '__main__':
    main('--dry' in sys.argv, '--history' in sys.argv)
