#!/usr/bin/env python3
"""
fetch_opinions.py — (184) 증권사별 목표주가·투자의견 바뀜 → ~/sf-private/data/broker_track/opinions.csv
목적: 한경컨센서스에 없는 증권사(KB·NH·삼성·키움·신한·미래에셋·한투 등)의 새 리포트를 알아채기. 리포트 원문은 없음.
소스: KIS 「국내주식 종목투자의견」[국내주식-188] FHKST663300C0.
실제 응답 확인(184, 2026-12-27 대한항공 12줄·현대건설 25줄): 목표주가가 바뀐 리포트만 나옴(1년 치 1,220줄에서 바뀜 859 · 그대로 4) + 목표주가 없는 NotRated 26줄.
      「직전투자의견」 칸은 늘 현재와 같아 안 씀 → 직전 목표주가는 같은 증권사 앞 줄에서 찾음.
      「종목추정실적」(HHKST668300C0)은 한투 것 하나뿐이고 1년 전 값이라 안 씀.
대상: sf-private data/live/watch.json 의 codes + disclosure_extra + opinions_extra.
크론 줄 없음 — 평일 19:50 fetch_lending.py 끝에 같이 돎(로그 fetch_lending).

  python3 scripts/fetch_opinions.py                     # 처음엔 1년 치, 그다음엔 최근 30일 → 저장·push
  python3 scripts/fetch_opinions.py --no-push
  python3 scripts/fetch_opinions.py --probe 003490      # 화면에만
"""
import os, sys, csv, io, json, time, datetime, argparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_live_prices as F

PRIV = os.path.expanduser(os.environ.get('SF_PRIV_DIR', '~/sf-private'))
REL = 'data/broker_track/opinions.csv'
PATH, TR = '/uapi/domestic-stock/v1/quotations/invest-opinion', 'FHKST663300C0'
HEAD = ['날짜', '종목코드', '종목', '증권사', '투자의견', '목표주가(원)', '직전목표주가(원)', '전일종가(원)', '원문증권사']
NAMES = {'IM': 'iM', '한국투자': '한투', '한국': '한투', '신한투자': '신한', 'NH투자': 'NH', '한화투자': '한화', '유진투자': '유진', 'IBK투자': 'IBK', '하이투자': 'iM', '하이': 'iM', '현대차투자': '현대차',
         '메리츠종금': '메리츠', '미래에셋대우': '미래에셋', '다올투자': '다올', 'DB금융투자': 'DB', 'DB금투': 'DB', '유안타': '유안타'}


def broker(s):
    b = s.strip()
    if b.endswith('증권'): b = b[:-2].strip()
    return NAMES.get(b, b)


def num(v):
    try: return int(float(str(v).replace(',', '')))
    except ValueError: return 0


def token(force=False):
    for _ in range(3):
        t = F.get_token(force_new=force)
        if t: return t
        print('  토큰 대기 75초…', flush=True); time.sleep(75)
    return None


def ask(T, code, a, b):
    """a~b 원문 줄. 실패면 None"""
    msg = ''
    for i in range(4):
        try:
            d = F.kis_get(PATH, TR, {'FID_COND_MRKT_DIV_CODE': 'J', 'FID_COND_SCR_DIV_CODE': '16633', 'FID_INPUT_ISCD': code,
                                     'FID_INPUT_DATE_1': a.strftime('%Y%m%d'), 'FID_INPUT_DATE_2': b.strftime('%Y%m%d')}, T['t'])
        except F.TokenExpired:
            T['t'] = token(True)
            if not T['t']: return None
            continue
        time.sleep(0.2)
        if str(d.get('rt_cd')) == '0':
            return [r for r in (d.get('output') or []) if str(r.get('stck_bsop_date') or '').strip() and str(r.get('mbcr_name') or '').strip()]
        msg = f"{d.get('msg_cd')} {d.get('msg1')}"
        if 'EGW00201' not in msg and 'NET' not in msg: break
        time.sleep(1.5 * (i + 1))
    print(f'  ⚠ {code} {a}~{b}: {msg}', flush=True)
    return None


def load(p):
    if not os.path.exists(p): return {}
    with open(p, encoding='utf-8-sig') as f:
        L = list(csv.DictReader(f))
    for r in L: r['증권사'] = broker(r['원문증권사'])          # 이름 표를 고치면 옛 줄에도 적용
    return {(r['날짜'], r['종목코드'], r['증권사'], r['목표주가(원)']): r for r in L}


def text_of(have):
    prev = {}
    rows = sorted(have.values(), key=lambda r: (r['날짜'], r['종목코드'], r['증권사']))
    for r in rows:
        k = (r['종목코드'], r['증권사'])
        r['직전목표주가(원)'] = prev.get(k, '')
        if r['목표주가(원)']: prev[k] = r['목표주가(원)']
    s = io.StringIO(); w = csv.DictWriter(s, HEAD, lineterminator='\n'); w.writeheader(); w.writerows(reversed(rows))
    return '\ufeff' + s.getvalue()


def targets():
    with open(os.path.join(PRIV, 'data', 'live', 'watch.json'), encoding='utf-8') as f: W = json.load(f)
    n = dict(W.get('names', {})); n.update(W.get('disclosure_extra', {})); n.update(W.get('opinions_extra', {}))
    return {c: n.get(c, c) for c in list(W['codes']) + list(W.get('disclosure_extra', {})) + list(W.get('opinions_extra', {}))}


def run(push=True):
    print(f'── {datetime.datetime.now():%Y-%m-%d %H:%M} 목표주가 바뀜', flush=True)
    T = {'t': token()}
    if not T['t']: print('❌ 목표주가: 토큰 못 받음'); return False
    p = os.path.join(PRIV, REL); have = load(p); seen = {k[1] for k in have}; new, fail = [], []
    today = datetime.date.today()
    for c, name in targets().items():
        b = today; stop = today - datetime.timedelta(days=30 if c in seen else 370)
        while b > stop:
            a = max(stop, b - datetime.timedelta(days=90)); L = ask(T, c, a, b)
            if L is None: fail.append(name); break
            for r in L:
                d8 = r['stck_bsop_date'].strip(); tp = num(r.get('hts_goal_prc'))
                x = {'날짜': f'{d8[:4]}-{d8[4:6]}-{d8[6:]}', '종목코드': c, '종목': name, '증권사': broker(r['mbcr_name']), '투자의견': str(r.get('invt_opnn') or '').strip(),
                     '목표주가(원)': str(tp or ''), '전일종가(원)': str(num(r.get('stck_prdy_clpr')) or ''), '원문증권사': r['mbcr_name'].strip()}
                k = (x['날짜'], c, x['증권사'], x['목표주가(원)'])
                if k not in have: have[k] = x; new.append(k)
            b = a - datetime.timedelta(days=1)
    for k in sorted(new)[-15:]: print(f"  새 줄 {k[0]} {have[k]['종목']} {k[2]} {format(int(k[3]), ',') + '원' if k[3] else '목표주가 없음(' + have[k]['투자의견'] + ')'}", flush=True)
    print(f'목표주가 끝 — 새 줄 {len(new)}, 모두 {len(have)}, 실패 {len(fail)} {" ".join(fail)}', flush=True)
    old = open(p, encoding='utf-8').read() if os.path.exists(p) else ''
    if have and text_of(have) != old:
        with open(p + '.tmp', 'w', encoding='utf-8') as f: f.write(text_of(have))
        os.replace(p + '.tmp', p)
        if push:
            import fetch_lending as L2
            L2.git('add', REL); L2.git('-c', 'user.name=swingfarmer-vm', '-c', 'user.email=vm@swingfarmer.local', 'commit', '-q', '-m', f'auto: 증권사 목표주가 바뀜 {today} ({len(new)}줄)')
            L2.pull_rebase(L2.git); r = L2.git('push', '-q', 'origin', 'HEAD:main')
            if r.returncode: L2.pull_rebase(L2.git); r = L2.git('push', '-q', 'origin', 'HEAD:main')
            print('✅ 목표주가 push' if not r.returncode else '❌ 목표주가 push 실패: ' + r.stderr.strip()[-300:])
    return not fail


if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('--probe', action='store_true'); ap.add_argument('--no-push', action='store_true'); ap.add_argument('codes', nargs='*'); x = ap.parse_args()
    if x.probe:
        t = datetime.date.today(); T = {'t': token()}
        for c in x.codes or ['003490']:
            for r in ask(T, c, t - datetime.timedelta(days=120), t) or []: print(c, json.dumps(r, ensure_ascii=False))
        sys.exit(0)
    sys.exit(0 if run(not x.no_push) else 1)
