"""(154) 국민대차대조표 시계열 찾기 — 한국은행 ECOS (읽기만, 화면 출력)

1단계 (표 찾기):     python3 scripts/nbs_probe.py
   → 이름에 「대차대조표」·「순자산」이 든 ECOS 통계표와, 그 표 안 「가계」 항목 코드를 출력
2단계 (받아 저장):   python3 scripts/nbs_probe.py --save 통계표코드 항목코드1[/항목코드2] ...   (154: 291Y505 'SEC04/*' = 가계 및 비영리단체 × 계정항목 전부)
   → ~/sf-private/data/raw/nbs/ecos_series.csv (연간 전 기간) — 비공개 레포에만. 출력은 개수·첫/끝 해만
API 키: ~/.env_secrets ECOS_API_KEY (주소에 키가 들어가므로 주소는 출력하지 않음)
"""
import os, sys, json, csv, urllib.request, urllib.parse

KEY = os.environ.get('ECOS_API_KEY', '')
if not KEY:
    sys.exit('❌ ECOS_API_KEY 없음 — 먼저 . ~/.env_secrets')
BASE = 'https://ecos.bok.or.kr/api/'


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


def find():
    rows = call('StatisticTableList', 1, 10000)
    print('ECOS 통계표', len(rows), '개 중:')
    hits = [r for r in rows if any(k in (r.get('STAT_NAME') or '') for k in ('대차대조표', '순자산')) and r.get('SRCH_YN') == 'Y']
    for r in hits:
        print(' ', r.get('STAT_CODE'), '|', r.get('CYCLE'), '|', r.get('STAT_NAME'))
    for r in hits:
        nm = r.get('STAT_NAME') or ''
        if not any(k in nm for k in ('대차대조표', '순자산')):
            continue
        items = call('StatisticItemList', 1, 2000, r['STAT_CODE'])
        hh = [i for i in items if any(k in (i.get('ITEM_NAME') or '') for k in ('가계', '1인당', '가구당', '순자산', '주택'))]
        print('\n==', r['STAT_CODE'], nm, '— 항목', len(items), '개, 관련', len(hh), '개')
        for i in hh[:40]:
            print('   ', i.get('GRP_NAME'), '|', i.get('ITEM_CODE'), '|', i.get('ITEM_NAME'), '|', i.get('CYCLE'), i.get('START_TIME'), '~', i.get('END_TIME'), '|', i.get('UNIT_NAME'))


def save(stat, items):
    out = os.path.expanduser('~/sf-private/data/raw/nbs/ecos_series.csv')
    os.makedirs(os.path.dirname(out), exist_ok=True)
    rows = []
    # (154) 「SEC04/*」 = 앞 코드(제도부문) × 다른 분류(계정항목) 전부
    full = []
    for it in items:
        if it.endswith('/*'):
            first = it[:-2]
            allit = call('StatisticItemList', 1, 2000, stat)
            g1 = [i.get('GRP_NAME') for i in allit if i.get('ITEM_CODE') == first][:1]
            others = [i.get('ITEM_CODE') for i in allit if g1 and i.get('GRP_NAME') != g1[0]]
            print(' ', it, '→ 다른 분류 항목', len(others), '개')
            full += [first + '/' + c for c in others]
        else:
            full.append(it)
    items = full
    for it in items:
        codes = it.split('/')
        got = call('StatisticSearch', 1, 1000, stat, 'A', 1970, 2100, *codes)
        print(' ', it, '→', len(got), '줄', (got[0]['TIME'] + '~' + got[-1]['TIME']) if got else '', (got[0].get('ITEM_NAME1') or '') if got else '', (got[0].get('UNIT_NAME') or '') if got else '')
        for g in got:
            rows.append([stat, it, g.get('ITEM_NAME1'), g.get('ITEM_NAME2') or '', g.get('TIME'), g.get('DATA_VALUE'), g.get('UNIT_NAME')])
    if not rows:
        sys.exit('❌ 받은 줄 없음 — 저장 안 함')
    with open(out, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['stat', 'item', 'name1', 'name2', 'year', 'value', 'unit'])
        w.writerows(rows)
    print('💾', out, len(rows), '줄')


if __name__ == '__main__':
    if len(sys.argv) > 2 and sys.argv[1] == '--save':
        save(sys.argv[2], sys.argv[3:])
    else:
        find()
