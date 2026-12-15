"""(165) 국제수지 월별 항목 코드 찾기 — 한국은행 ECOS (읽기만, 화면 출력만, 임시 — 끝나면 git rm)
매크로분석 011 요청: sf-private data/macro/bop_flow_monthly.csv 자동 갱신 전에 ECOS 통계표·항목 코드와 단위를 확인.

  python3 scripts/bop_probe.py
   → ① 이름에 「국제수지」·「금융계정」·「경상수지」가 든 월간(M) 통계표 목록
     ② 그 표들의 2026년 10월 값 중 우리 칸과 관련된 항목(경상·직접·증권·주식·기타투자·준비자산·금융계정) — 값은 억달러로 바꿔 찍음
        (csv 10월 줄: 경상 503.6 · 금융계정 496.7 · 직접 내국인해외 59.5 · 외국인국내 42.9 · 증권 내국인해외 169.0(주식 130.8) ·
         외국인국내 −174.0(주식 −188.5) · 기타투자 자산 64.1 · 부채 −69.3 과 맞는 줄을 찾음)
API 키: ~/.env_secrets ECOS_API_KEY (주소에 키가 들어가므로 주소는 출력하지 않음 — 출력은 채팅에 붙여도 됨)
"""
import os, sys, json, urllib.request, urllib.parse

KEY = os.environ.get('ECOS_API_KEY', '')
if not KEY:
    sys.exit('❌ ECOS_API_KEY 없음 — 먼저 . ~/.env_secrets')
BASE = 'https://ecos.bok.or.kr/api/'
MONTH = sys.argv[1] if len(sys.argv) > 1 else '202610'


def call(*parts):
    url = BASE + '/'.join([parts[0], KEY, 'json', 'kr'] + [urllib.parse.quote(str(p)) for p in parts[1:]])
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            j = json.loads(r.read().decode('utf-8'))
    except Exception as e:
        print('  ⚠ 호출 실패:', type(e).__name__)
        return []
    body = j.get(parts[0]) or {}
    if not body:
        res = j.get('RESULT') or {}
        print('  ⚠', res.get('CODE'), res.get('MESSAGE'))
    return body.get('row', [])


KW = ('경상수지', '직접투자', '증권투자', '주식', '부채성증권', '기타투자', '준비자산', '금융계정', '자산', '부채')
rows = call('StatisticTableList', 1, 10000)
hits = [r for r in rows if r.get('SRCH_YN') == 'Y' and any(k in (r.get('STAT_NAME') or '') for k in ('국제수지', '금융계정', '경상수지'))]
print(f'ECOS 통계표 {len(rows)}개 중 관련 {len(hits)}개:')
for r in hits:
    print(' ', r.get('STAT_CODE'), '|', r.get('CYCLE'), '|', r.get('STAT_NAME'))
for r in hits:
    if r.get('CYCLE') != 'M':
        continue
    got = call('StatisticSearch', 1, 2000, r['STAT_CODE'], 'M', MONTH, MONTH)
    if not got:
        continue
    print(f"\n== {r['STAT_CODE']} {r.get('STAT_NAME')} — {MONTH} 항목 {len(got)}개 (단위 {got[0].get('UNIT_NAME')})")
    shown = 0
    for g in got:
        nm = ' > '.join(x for x in (g.get('ITEM_NAME1'), g.get('ITEM_NAME2'), g.get('ITEM_NAME3')) if x)
        if not any(k in nm for k in KW):
            continue
        v = g.get('DATA_VALUE')
        try:
            vv = float(v)
            unit = g.get('UNIT_NAME') or ''
            ev = vv / 100 if '백만' in unit else vv * 10 if '천만' in unit else vv
            vs = f'{ev:,.1f}억$'
        except Exception:
            vs = str(v)
        codes = '/'.join(x for x in (g.get('ITEM_CODE1'), g.get('ITEM_CODE2'), g.get('ITEM_CODE3')) if x)
        print(f'   {codes} | {nm} | {vs}')
        shown += 1
        if shown >= 60:
            print('   … (60줄까지만)')
            break
