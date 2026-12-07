#!/usr/bin/env python3
"""
(157 임시 조회 — 확인 끝나면 git rm) 한타 002 원재료·수출 지표 수집 전에 실제 응답 모양 보기
- 관세청 품목별 국가별 수출입실적(GW): 국가코드 없이 / 미국 / 독일, HS 6자리 vs 10자리, 한 달
- 세계은행 Pink Sheet 월간 xlsx: 링크 찾기 → 시트·천연고무 칸·마지막 3달
화면에만 출력. 키·주소는 안 찍음.
  . ~/.env_secrets && python3 scripts/trade_probe.py
"""
import os, re, io, sys, time, urllib.request, urllib.parse
import xml.etree.ElementTree as ET

KEY = os.environ.get('DATA_GO_KR_KEY', '')
URL = 'https://apis.data.go.kr/1220000/nitemtrade/getNitemtradeList'
UA = {'User-Agent': 'Mozilla/5.0 (compatible; SwingFarmer/1.0)'}


def get(url, timeout=40):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.status, r.read()


def customs(label, **p):
    q = {'serviceKey': KEY, 'strtYymm': '202510', 'endYymm': '202510'}
    q.update(p)
    print(f'\n── 관세청 {label} ({", ".join(f"{k}={v}" for k, v in p.items())})')
    try:
        st, b = get(URL + '?' + urllib.parse.urlencode(q))
    except Exception as e:
        print('  접속 실패:', type(e).__name__, str(e)[:120]); return
    t = b.decode('utf-8', 'replace')
    print(f'  HTTP {st}, {len(t)}자')
    try:
        root = ET.fromstring(t)
    except Exception:
        print('  XML 아님:', re.sub(r'\s+', ' ', t[:300])); return
    for tag in ('resultCode', 'resultMsg', 'returnAuthMsg', 'errMsg', 'totalCount', 'numOfRows'):
        v = root.findtext('.//' + tag)
        if v is not None: print(f'  {tag}: {v}')
    items = root.findall('.//item')
    print(f'  item {len(items)}개')
    for it in items[:4]:
        print('   · ' + ' | '.join(f'{c.tag}={(c.text or "").strip()}' for c in it))
    if len(items) > 4:
        print('   · … 마지막: ' + ' | '.join(f'{c.tag}={(c.text or "").strip()}' for c in items[-1]))


def worldbank():
    print('\n── 세계은행 Pink Sheet')
    link = None
    try:
        st, b = get('https://www.worldbank.org/en/research/commodity-markets')
        m = re.findall(r'https://thedocs\.worldbank\.org/[^"\'\s<>]*CMO-Historical-Data-Monthly\.xlsx', b.decode('utf-8', 'replace'))
        link = m[0] if m else None
        print(f'  안내 페이지 HTTP {st}, xlsx 링크 {len(set(m))}개:', link)
    except Exception as e:
        print('  안내 페이지 실패:', type(e).__name__, str(e)[:120])
    if not link:
        link = 'https://thedocs.worldbank.org/en/doc/74e8be41ceb20fa0da750cda2f6b9e4e-0050012026/related/CMO-Historical-Data-Monthly.xlsx'
        print('  → 알려진 주소로 시도')
    try:
        t0 = time.time(); st, b = get(link, 90)
        print(f'  xlsx HTTP {st}, {len(b)/1e6:.1f}MB, {time.time()-t0:.1f}초')
    except Exception as e:
        print('  xlsx 실패:', type(e).__name__, str(e)[:120]); return
    try:
        import openpyxl
    except ImportError:
        print('  ⚠ openpyxl 없음 — pip 필요'); return
    wb = openpyxl.load_workbook(io.BytesIO(b), read_only=True, data_only=True)
    print('  시트:', wb.sheetnames)
    ws = wb['Monthly Prices'] if 'Monthly Prices' in wb.sheetnames else wb[wb.sheetnames[1]]
    rows = list(ws.iter_rows(values_only=True))
    print(f'  {ws.title}: {len(rows)}줄')
    for i, r in enumerate(rows[:8]):
        cells = [(j, str(v)[:30]) for j, v in enumerate(r) if v is not None and re.search(r'(?i)rubber|unit|\$', str(v))]
        if cells: print(f'   줄{i}:', cells[:8])
    hdr = None
    for i, r in enumerate(rows[:10]):
        if any(isinstance(v, str) and 'Rubber' in v for v in r): hdr = i; break
    if hdr is None:
        print('  고무 칸 못 찾음'); return
    cols = [j for j, v in enumerate(rows[hdr]) if isinstance(v, str) and 'Rubber' in v]
    print('  고무 칸:', [(j, rows[hdr][j].replace('\n', ' ')) for j in cols])
    print('  단위 줄:', [rows[hdr + 1][j] for j in cols] if hdr + 1 < len(rows) else '-')
    for r in rows[-3:]:
        print('   ', r[0], [r[j] for j in cols])


if __name__ == '__main__':
    if not KEY:
        print('❌ DATA_GO_KR_KEY 없음 — . ~/.env_secrets 먼저'); sys.exit(1)
    customs('국가 없이·6자리', hsSgn='401110')
    customs('미국·6자리', hsSgn='401110', cntyCd='US')
    customs('독일·6자리', hsSgn='401110', cntyCd='DE')
    customs('국가 없이·4자리', hsSgn='4011')
    customs('국가 없이·천연고무', hsSgn='400122')
    worldbank()
