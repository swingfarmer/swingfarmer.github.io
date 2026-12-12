#!/usr/bin/env python3
"""
flow_probe.py — (161) 종목별 투자자 매매동향(일별) 시험: 개인 칸이 있는지, 2025-01까지 거꾸로 받아지는지.
KIS FHPTJ04160001 (investor-trade-by-stock-daily). 날짜를 앞으로 당기며 여러 번 부름.
대한항공(003490)으로 돌려 sf-private data/kal/kal_investor_flow.csv(HTS 엑셀)와 같은 날 숫자를 비교함.

실행(VM):  cd ~/swingfarmer.github.io && python3 scripts/flow_probe.py [종목코드]
출력: 화면 요약만(파일 안 씀). 비밀값 없음 — 채팅에 붙여도 됨.
"""
import sys, time, datetime, pathlib, json

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
import fetch_live_prices as F

CODE = sys.argv[1] if len(sys.argv) > 1 else '003490'
STOP = '20250102'
PATH = '/uapi/domestic-stock/v1/quotations/investor-trade-by-stock-daily'
TR = 'FHPTJ04160001'
CHECK = ['20250102', '20250103', '20251125', '20261130']   # HTS 엑셀과 비교할 날


def call(tok, d8):
    return F.kis_get(PATH, TR, {
        'FID_COND_MRKT_DIV_CODE': 'J', 'FID_INPUT_ISCD': CODE,
        'FID_INPUT_DATE_1': d8, 'FID_ORG_ADJ_PRC': '', 'FID_ETC_CLS_CODE': ''}, tok)


def rows_of(d):
    for k in ('output2', 'output', 'output1'):
        v = d.get(k)
        if isinstance(v, list) and v and isinstance(v[0], dict) and v[0].get('stck_bsop_date'):
            return k, v
    return None, []


def main():
    tok = F.get_token()
    if not tok:
        print('❌ 토큰 없음 — 70초 뒤 다시'); return
    d8 = datetime.date.today().strftime('%Y%m%d')
    seen = {}
    for page in range(1, 61):
        d = call(tok, d8)
        if str(d.get('rt_cd')) != '0':
            print(f'❌ {page}번째 실패: {d.get("msg_cd")} {d.get("msg1")}'); break
        key, rows = rows_of(d)
        if page == 1:
            print('응답 키:', list(d.keys()), '| 행 들어 있는 칸:', key, '| 한 번에 행 수:', len(rows))
            if rows:
                print('행 칸 이름:', sorted(rows[0].keys()))
        new = [r for r in rows if r['stck_bsop_date'] not in seen]
        for r in new:
            seen[r['stck_bsop_date']] = r
        if not new:
            print(f'· {page}번째: 새 행 없음 → 멈춤'); break
        oldest = min(r['stck_bsop_date'] for r in new)
        print(f'· {page}번째: {len(new)}행, 가장 옛날 {oldest}')
        if oldest <= STOP:
            break
        d8 = (datetime.datetime.strptime(oldest, '%Y%m%d') - datetime.timedelta(days=1)).strftime('%Y%m%d')
        time.sleep(0.2)
    if not seen:
        return
    ds = sorted(seen)
    print(f'\n✅ 받은 날 {len(ds)}일: {ds[0]} ~ {ds[-1]}')
    print('\n비교용(개인·외국인·기관 순매수 수량, 종가):')
    for c in CHECK:
        r = seen.get(c)
        if not r:
            print(f'  {c}: 없음'); continue
        print(f"  {c}: 개인 {r.get('prsn_ntby_qty')} / 외국인 {r.get('frgn_ntby_qty')} / 기관 {r.get('orgn_ntby_qty')} / 종가 {r.get('stck_clpr')}")
    print('\n첫 행 전체(칸 확인용):', json.dumps(seen[ds[-1]], ensure_ascii=False)[:900])


if __name__ == '__main__':
    main()
