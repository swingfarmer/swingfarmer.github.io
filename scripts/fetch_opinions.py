#!/usr/bin/env python3
"""
fetch_opinions.py — (184) 증권사별 투자의견·목표주가, 종목 추정실적 (KIS) — 지금은 시험(--probe)만
목적: 새 리포트가 나온 날·증권사·목표주가를 자동으로 알아채기(리포트 원문은 없음 → 필요한 것만 사용자가 구함).
소스: KIS 「국내주식 종목투자의견」[국내주식-188] FHKST663300C0 · 「국내주식 종목추정실적」[국내주식-187] HHKST668300C0
      칸 이름은 공식 예제 기준이라 실제 응답을 먼저 봄. 저장하지 않음.

  python3 scripts/fetch_opinions.py --probe                 # 대한항공·현대건설, 최근 120일
  python3 scripts/fetch_opinions.py --probe 161390 --days 60
"""
import os, sys, json, time, datetime, argparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_live_prices as F

OP = ('/uapi/domestic-stock/v1/quotations/invest-opinion', 'FHKST663300C0')
ES = ('/uapi/domestic-stock/v1/quotations/estimate-perform', 'HHKST668300C0')


def token():
    for _ in range(3):
        t = F.get_token()
        if t: return t
        print('토큰 대기 75초…', flush=True); time.sleep(75)
    print('❌ 토큰 못 받음'); sys.exit(1)


def call(tok, path_tr, params):
    for i in range(3):
        d = F.kis_get(path_tr[0], path_tr[1], params, tok); time.sleep(0.3)
        if str(d.get('rt_cd')) == '0': return d
        if 'EGW00201' not in str(d.get('msg_cd')): break
        time.sleep(1.5 * (i + 1))
    print(f"  ⚠ {path_tr[1]} 실패: {d.get('msg_cd')} {d.get('msg1')}"); return {}


def probe(codes, days):
    tok = token(); b = datetime.date.today(); a = b - datetime.timedelta(days=days)
    for c in codes:
        d = call(tok, OP, {'FID_COND_MRKT_DIV_CODE': 'J', 'FID_COND_SCR_DIV_CODE': '16633', 'FID_INPUT_ISCD': c,
                           'FID_INPUT_DATE_1': a.strftime('%Y%m%d'), 'FID_INPUT_DATE_2': b.strftime('%Y%m%d')})
        L = d.get('output') or []
        print(f'\n■ 투자의견 {c} {a}~{b}: {len(L)}줄')
        if L: print('  첫 줄 칸 전부:', json.dumps(L[0], ensure_ascii=False))
        for r in L[:25]:
            print('  ', ' | '.join(str(r.get(k, '')).strip() for k in ('stck_bsop_date', 'mbcr_name', 'invt_opnn', 'rgbf_invt_opnn', 'hts_goal_prc', 'stck_prdy_clpr')))
    d = call(tok, ES, {'SHT_CD': codes[0]})
    print(f'\n■ 추정실적 {codes[0]}')
    for k in ('output1', 'output2', 'output3', 'output4'):
        print(' ', k, json.dumps(d.get(k), ensure_ascii=False)[:900])


if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('--probe', action='store_true'); ap.add_argument('codes', nargs='*'); ap.add_argument('--days', type=int, default=120)
    x = ap.parse_args()
    if not x.probe: print(__doc__); sys.exit(0)
    probe(x.codes or ['003490', '000720'], x.days)
