#!/usr/bin/env python3
"""(178 임시) 자사주 소각 취득가액을 DART가 어떤 모양으로 주는지 보기 — 읽기만, 화면 출력만. 다 보면 지움
  python3 scripts/buyback_probe.py > ~/probe.txt"""
import sys, os, re, json, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dart_alert as DA
T = {'005930': '삼성전자', '105560': 'KB금융', '055550': '신한지주', '033780': 'KT&G', '005380': '현대차', '011780': '금호석유화학', '005490': 'POSCO홀딩스', '011200': 'HMM', '068270': '셀트리온', '138040': '메리츠금융지주'}
Y = '2025'; corp = DA.corp_map(list(T))
def j(ep, **q):
    d = json.loads(DA.http(ep, **q).decode('utf-8')); time.sleep(.2); return d.get('list') or []
for c, n in T.items():
    print('\n■', n, c)
    try:
        for fs in ('CFS', 'OFS'):
            L = j('fnlttSinglAcntAll.json', corp_code=corp[c], bsns_year=Y, reprt_code='11011', fs_div=fs)
            S = [x for x in L if x.get('sj_div') == 'SCE']; print(' [자본변동표 %s] %d줄' % (fs, len(S)))
            for x in S:
                if re.search('소각', x.get('account_nm') or ''): print('   %s | %s | %s | %s' % (x['account_nm'], (x.get('account_detail') or '')[-60:], x.get('thstrm_amount'), x.get('account_id', '')[-40:]))
        for x in j('tesstkAcqsDspsSttus.json', corp_code=corp[c], bsns_year=Y, reprt_code='11011'):
            if '총계' in (x.get('acqs_mth1') or '') + (x.get('acqs_mth3') or ''): print(' [현황 총계] %s 기초 %s 취득 %s 처분 %s 소각 %s 기말 %s' % tuple(x.get(k) for k in ('stock_knd', 'bsis_qy', 'change_qy_acqs', 'change_qy_dsps', 'change_qy_incnr', 'trmend_qy')))
        k = 0
        for x in j('list.json', corp_code=corp[c], bgn_de=Y + '0101', end_de='20261223', pblntf_ty='I', page_no=1, page_count=100):
            t = DA.norm(x['report_nm'])
            if '소각' in t:
                print(' [공시]', x['rcept_dt'], t); k += 1
                if k <= 2:
                    for r in DA.doc_rows(x['rcept_no'])[:22]: print('     ', ' | '.join(r)[:150])
    except Exception as e: print('  ❌', str(e)[:200])
