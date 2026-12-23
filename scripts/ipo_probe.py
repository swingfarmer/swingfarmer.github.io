"""(177, 임시) 공모주 과열 지표용 자료가 KIS에 있는지 보기 — 읽기만, 저장 없음. 끝나면 지움.
  ① 예탁원 공모주청약일정(HHKDB669108C0) ② 상장정보일정(HHKDB669107C0): 어느 해까지 나오나 · 칸 이름 · 한 번에 몇 줄
  ③ 상장 첫날 일봉(원주가)이 나오나 — 상장폐지된 종목은 어떤가
출력은 공개 자료만(키 안 찍힘 — 채팅에 붙여도 됨)
"""
import os, sys, time, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_live_prices as F

PUB = ('/uapi/domestic-stock/v1/ksdinfo/pub-offer', 'HHKDB669108C0')
LST = ('/uapi/domestic-stock/v1/ksdinfo/list-info', 'HHKDB669107C0')
WIN = [('20261101', '20261130'), ('20260601', '20260630'), ('20240601', '20240630'), ('20210801', '20210831'), ('20180701', '20180731'),
       ('20150701', '20150731'), ('20110701', '20110731'), ('20070701', '20070731'), ('20000101', '20000131')]


def get(p, tok, prm):
    time.sleep(0.4)
    try:
        d = F.kis_get(p[0], p[1], prm, tok)
    except Exception as e:
        return None, '%s: %s' % (type(e).__name__, str(e)[:120])
    if not isinstance(d, dict): return None, str(d)[:120]
    if str(d.get('rt_cd')) != '0': return None, '%s %s' % (d.get('msg_cd'), d.get('msg1'))
    for k, v in d.items():
        if isinstance(v, list): return v, k
    return [], '목록 칸 없음: ' + ', '.join(d)


def main():
    tok = F.get_token()
    if not tok: sys.exit('❌ 토큰 없음 — 2분 뒤 다시')
    last = []
    for nm, p in (('① 공모주청약일정', PUB), ('② 상장정보일정', LST)):
        print('\n' + nm); shown = False
        for a, b in WIN:
            r, m = get(p, tok, {'SHT_CD': '', 'CTS': '', 'F_DT': a, 'T_DT': b})
            if r is None: print('  %s ❌ %s' % (a[:6], m)); continue
            print('  %s %d줄' % (a[:6], len(r)))
            if r and not shown: print('    칸:', ', '.join(r[0])); shown = True
            for x in r[:2]: print('    ', json.dumps(x, ensure_ascii=False)[:420])
            if p is LST and r:
                k = [c for c in r[0] if 'issue_type' in c or 'type' in c]
                for c in k: print('     %s 종류:' % c, sorted({str(x.get(c)).strip() for x in r})[:15])
    print('\n③ 상장 첫날 일봉 (원주가)')
    for code, d, n in (('377300', '20211103', '카카오페이'), ('089860', '20210819', '롯데렌탈'), ('352820', '20201015', '하이브'), ('215600', '20161206', '신라젠'), ('065560', '20020501', '옛 종목(상장폐지)')):
        r, m = get(('/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice', 'FHKST03010100'), tok,
                   {'FID_COND_MRKT_DIV_CODE': 'J', 'FID_INPUT_ISCD': code, 'FID_INPUT_DATE_1': d, 'FID_INPUT_DATE_2': d[:4] + '1231', 'FID_PERIOD_DIV_CODE': 'D', 'FID_ORG_ADJ_PRC': '1'})
        r = [x for x in (r or []) if x.get('stck_bsop_date')]
        x = min(r, key=lambda t: t['stck_bsop_date']) if r else None
        print('  %s %s: %s' % (code, n, '가장 이른 날 %s 시가 %s 종가 %s (%d줄)' % (x['stck_bsop_date'], x.get('stck_oprc'), x.get('stck_clpr'), len(r)) if x else '없음 ' + str(m)))


if __name__ == '__main__':
    main()
