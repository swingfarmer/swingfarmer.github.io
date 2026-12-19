"""(170 임시 — 매크로분석 011 요청 ①④⑤ 확인용, 확인 끝나면 지움) 읽기만, 저장 안 함. 키·주소는 출력 안 함(채팅에 붙여도 됨).
  ① ECOS 외환보유액·주요국 정책금리·주요국 물가 통계표/항목 코드 찾기
  ④ 관세청 품목별 API가 HS 4자리(8542)·2자리(85)·빈칸으로 되는지, 국가별 총괄 API 권한이 있는지
  ⑤ VM에서 BLS·FRED(api) 열리는지
python3 scripts/macro_probe.py"""
import os, sys, json, urllib.request, urllib.parse, time
import xml.etree.ElementTree as ET
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
EK = os.environ.get('ECOS_API_KEY', ''); DK = os.environ.get('DATA_GO_KR_KEY', '')
UA = {'User-Agent': 'Mozilla/5.0 (compatible; SwingFarmer/1.0)'}


def get(url, timeout=30):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
            return r.status, r.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode('utf-8', 'replace')[:300]
    except Exception as e:
        return 0, type(e).__name__


def ecos(*p):
    u = 'https://ecos.bok.or.kr/api/' + '/'.join([p[0], EK, 'json', 'kr'] + [urllib.parse.quote(str(x)) for x in p[1:]])
    s, t = get(u)
    try:
        j = json.loads(t); return (j.get(p[0]) or {}).get('row', []) or [j.get('RESULT')]
    except Exception:
        return [f'HTTP {s}']


print('== ① ECOS 통계표 찾기')
tabs = ecos('StatisticTableList', 1, 10000)
for kw in ('외환보유', '정책금리', '소비자물가', '실업률', '고용'):
    hit = [r for r in tabs if isinstance(r, dict) and kw in (r.get('STAT_NAME') or '') and r.get('SRCH_YN') == 'Y']
    print(f'  [{kw}]', ' | '.join(f"{r['STAT_CODE']} {r['STAT_NAME'][:40]} ({r.get('CYCLE')})" for r in hit[:8]) or '없음')
for st in ('732Y001', '902Y006', '902Y008', '902Y021'):
    it = ecos('StatisticItemList', 1, 2000, st)
    if not it or not isinstance(it[0], dict) or 'ITEM_CODE' not in it[0]:
        print(f'  {st}: {it[:1]}'); continue
    names = [f"{i['ITEM_CODE']}={i['ITEM_NAME']}({i.get('CYCLE')},{i.get('START_TIME')}~{i.get('END_TIME')})" for i in it]
    pick = [n for n in names if any(k in n for k in ('합계', '미국', '외환보유액', '한국'))]
    print(f'  {st}: 항목 {len(it)}개 · 예 {names[:3]} · 고른 것 {pick[:8]}')
    time.sleep(0.3)

print('== ④ 관세청')
URL = 'https://apis.data.go.kr/1220000/nitemtrade/getNitemtradeList'
for hs in ('8542', '85', '854232', ''):
    q = {'serviceKey': DK, 'strtYymm': '202610', 'endYymm': '202610', 'hsSgn': hs}
    s, t = get(URL + '?' + urllib.parse.urlencode(q), 40)
    try:
        root = ET.fromstring(t); code = root.findtext('.//resultCode'); msg = root.findtext('.//resultMsg') or root.findtext('.//returnAuthMsg')
        items = root.findall('.//item'); tot = [i for i in items if (i.findtext('year') or '').strip() == '총계']
        hsn = sorted({(i.findtext('hsCd') or '')[:6] for i in items})[:5]
        print(f"  hsSgn={hs or '(빈칸)'}: HTTP {s} code {code} {msg} · 줄 {len(items)} · 총계 수출$ {tot[0].findtext('expDlr') if tot else '-'} · hs 예 {hsn}")
    except Exception as e:
        print(f"  hsSgn={hs or '(빈칸)'}: HTTP {s} 읽기 실패 {type(e).__name__} {t[:120]!r}")
    time.sleep(0.5)
for name, url, extra in [('국가별 수출입실적', 'https://apis.data.go.kr/1220000/nationtrade/getNationtradeList', {'strtYymm': '202610', 'endYymm': '202610', 'cntyCd': 'US'}),
                         ('수출입총괄', 'https://apis.data.go.kr/1220000/Newtrade/getNewtradeList', {'strtYymm': '202610', 'endYymm': '202610'})]:
    s, t = get(url + '?' + urllib.parse.urlencode(dict(serviceKey=DK, **extra)), 40)
    try:
        root = ET.fromstring(t)
        print(f"  {name}: HTTP {s} code {root.findtext('.//resultCode') or root.findtext('.//returnReasonCode')} {root.findtext('.//resultMsg') or root.findtext('.//returnAuthMsg')} · 줄 {len(root.findall('.//item'))}")
    except Exception:
        print(f'  {name}: HTTP {s} {t[:100]!r}')

print('== ⑤ 미국 지표 원천이 VM에서 열리나')
for name, url in [('BLS v1 CPI', 'https://api.bls.gov/publicAPI/v1/timeseries/data/CUSR0000SA0'),
                  ('BLS v1 비농업', 'https://api.bls.gov/publicAPI/v1/timeseries/data/CES0000000001'),
                  ('FRED api(키 없음 → 400이면 열림)', 'https://api.stlouisfed.org/fred/series/observations?series_id=BAMLH0A0HYM2&file_type=json'),
                  ('FRED csv', 'https://fred.stlouisfed.org/graph/fredgraph.csv?id=BAMLH0A0HYM2')]:
    s, t = get(url, 25)
    tail = ''
    if 'BLS' in name and s == 200:
        try:
            j = json.loads(t); d = j['Results']['series'][0]['data'][0]; tail = f"{j.get('status')} 최근 {d['year']}-{d['period']} {d['value']}"
        except Exception:
            tail = t[:100]
    elif s == 200:
        tail = t[:60].replace('\n', ' ')
    print(f'  {name}: HTTP {s} {tail}')
