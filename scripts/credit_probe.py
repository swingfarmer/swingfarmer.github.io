#!/usr/bin/env python3
"""
credit_probe.py — (163) 종목별 신용잔고 일별추이 시험: 칸 이름·잔고율·결제일 기준·과거 어디까지 받아지는지.
KIS FHPST04760000 (/uapi/domestic-stock/v1/quotations/daily-credit-balance), 한 번에 최대 30행,
FID_INPUT_DATE_1 = 「결제일자」(거래일 아님) — 가장 옛날 결제일 전날을 넣어 거꾸로 넘김.

실행(VM):  cd ~/swingfarmer.github.io && python3 scripts/credit_probe.py [종목코드 ...]
출력: 화면 요약만(파일 안 씀). 비밀값 없음 — 채팅에 붙여도 됨. 끝나면 이 파일은 지움(임시 조회).
"""
import sys, time, datetime, pathlib

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
import fetch_live_prices as F

CODES = sys.argv[1:] or ['003490', '000720']
STOP = '20221123'          # 수급 과거 자료 시작(162)과 맞춤
PATH = '/uapi/domestic-stock/v1/quotations/daily-credit-balance'
TR = 'FHPST04760000'
SHOW = ['deal_date', 'stlm_date', 'stck_prpr', 'whol_loan_rmnd_stcn', 'whol_loan_rmnd_amt', 'whol_loan_rmnd_rate',
        'whol_loan_gvrt', 'whol_loan_new_stcn', 'whol_loan_rdmp_stcn', 'whol_stln_rmnd_stcn', 'whol_stln_rmnd_rate']


def call(tok, code, d8):
    return F.kis_get(PATH, TR, {'FID_COND_MRKT_DIV_CODE': 'J', 'FID_COND_SCR_DIV_CODE': '20476',
                                'FID_INPUT_ISCD': code, 'FID_INPUT_DATE_1': d8}, tok)


def rows_of(d):
    for k in ('output', 'output1', 'output2'):
        v = d.get(k)
        if isinstance(v, list) and v and isinstance(v[0], dict) and v[0].get('deal_date'):
            return k, v
    return None, []


def main():
    tok = F.get_token()
    if not tok:
        print('❌ 토큰 없음 — 70초 뒤 다시'); return
    print('지금', datetime.datetime.now().strftime('%Y-%m-%d %H:%M'))
    for ci, code in enumerate(CODES):
        d8 = (datetime.date.today() + datetime.timedelta(days=3)).strftime('%Y%m%d')
        seen, t0 = {}, time.time()
        for page in range(1, 41):
            d = call(tok, code, d8)
            if str(d.get('rt_cd')) != '0':
                print(f'❌ {code} {page}번째 실패: {d.get("msg_cd")} {d.get("msg1")} (넣은 결제일 {d8})'); break
            key, rows = rows_of(d)
            if page == 1 and ci == 0:
                print('응답 키:', list(d.keys()), '| 행 칸:', key, '| 한 번에 행 수:', len(rows))
                if rows:
                    print('행 칸 이름:', sorted(rows[0].keys()))
            if page == 1:
                print(f'── {code} 최근 5행')
                for r in rows[:5]:
                    print('  ' + ' | '.join(f'{k.replace("whol_", "")}={r.get(k)}' for k in SHOW))
            new = [r for r in rows if r['deal_date'] not in seen]
            for r in new:
                seen[r['deal_date']] = r
            if not new:
                print(f'  · {page}번째: 새 행 없음 → 멈춤'); break
            oldest = min(new, key=lambda r: r['deal_date'])
            if page % 5 == 1:
                print(f'  · {page}번째: {len(new)}행, 가장 옛날 매매일 {oldest["deal_date"]} 결제일 {oldest["stlm_date"]}')
            if oldest['deal_date'] <= STOP:
                break
            nd = datetime.datetime.strptime(oldest['stlm_date'], '%Y%m%d').date() - datetime.timedelta(days=1)
            d8 = nd.strftime('%Y%m%d')
            time.sleep(0.12)
        ds = sorted(seen)
        if ds:
            rate = [float(seen[x].get('whol_loan_rmnd_rate') or 0) for x in ds]
            gap = sum(1 for a, b in zip(ds, ds[1:]) if (datetime.date.fromisoformat(f'{b[:4]}-{b[4:6]}-{b[6:]}') - datetime.date.fromisoformat(f'{a[:4]}-{a[4:6]}-{a[6:]}')).days > 5)
            print(f'  ✅ {code}: {len(ds)}행 {ds[0]}~{ds[-1]} · 5일 넘게 빈 곳 {gap}곳 · 잔고율 최저 {min(rate)} 최고 {max(rate)} 마지막 {rate[-1]} · {time.time() - t0:.0f}초')
        time.sleep(0.5)


if __name__ == '__main__':
    main()
