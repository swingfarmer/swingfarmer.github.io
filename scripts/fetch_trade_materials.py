#!/usr/bin/env python3
"""
타이어 수출·원재료 단가 월별 자동 수집 (157 — 한타 002 요청)
=================================================================
결과는 sf-private/data/raw/ 에 VM 자동 파일(사람이 안 고침). 한타·금호석유 채팅이 같이 읽음.

1) 관세청 품목별 국가별 수출입실적(GW) — data.go.kr (DATA_GO_KR_KEY, 157 활용신청, 만료 2028-12-07 key_expiry.json)
   → data/raw/trade_hs_monthly.csv : 월, 품목, HS, 지역, 수출금액($), 수출중량(kg), 수출단가($/kg), 수입금액($), 수입중량(kg), 수입단가($/kg)
   · 한 달 · HS 6자리 · 국가 지정 없이 1번 부르면 나라별 × 10자리 줄이 다 옴 → 나라별로 더해 「전체·미국·EU27·독일·중국·일본」
     (「총계」 줄과 우리가 더한 합이 같은지 확인, 다르면 로그 경고)
   · 품목: 승용 타이어 401110 · 버스·트럭 타이어 401120 · 천연고무 TSNR 400122 · SBR 400219 · BR 400220
           · 부타디엔 290124 · 카본블랙 280300 · 강선(타이어 코드) 731210
   · 타이어 수출은 한국 3사(한타·금호·넥센) 합 — 한타 혼자 숫자 아님. 해외 공장 직판매는 안 잡힘.
   · 수출 FOB, 수입 CIF 기준(관세청 통계 정의). 금액 달러, 중량 kg.
2) 세계은행 Pink Sheet 월간 xlsx (CC BY 4.0) — 천연고무 TSR20·RSS3 ($/kg)
   → data/raw/wb_rubber_monthly.csv : 월, TSR20($/kg), RSS3($/kg)
   · openpyxl 없이 표준 라이브러리(zipfile+xml)로 읽음(VM에 openpyxl 없음 — 157 확인)

크론 매일 10:40: 지난달·지지난달을 다시 받아(확정 수정 반영) 바뀌었을 때만 push.
  지난달 숫자가 처음 생긴 날 봇1 DM 한 번(승용 타이어 수출 물량·단가 전년비, 원재료 수입 단가 전월비). 사이트 링크 없음(130).
  세계은행은 파일의 마지막 달이 지난달보다 옛날일 때만 받음(월 1~2번).
파일이 없으면 2023-01부터 한 번에 채움(달마다 8번 호출, 0.3초 간격 — 하루 한도 10,000 중 ~300).

사용법 (레포 루트에서, . ~/.env_secrets 먼저)
  python3 scripts/fetch_trade_materials.py --probe     # 세계은행 칸 찾기 + 관세청 지난달 승용 타이어 한 번 — 화면에만
  python3 scripts/fetch_trade_materials.py --dry       # 받을 것 다 받고 파일·push·DM 안 함 (요약 출력)
  python3 scripts/fetch_trade_materials.py             # 평소 (크론)
  python3 scripts/fetch_trade_materials.py --months 2023-01 2026-11   # 범위 다시 받기
상태 ~/sf_live/.trade_materials_state.json (DM 보낸 달)
"""
import os, sys, re, io, csv, json, time, zipfile, argparse, subprocess
import urllib.request, urllib.parse
import xml.etree.ElementTree as ET
from datetime import date

PRIV = os.path.expanduser(os.environ.get('SF_PRIV_DIR', '~/sf-private'))
STATE = os.path.join(os.path.expanduser(os.environ.get('SF_LIVE_DIR', '~/sf_live')), '.trade_materials_state.json')
TRADE_REL = 'data/raw/trade_hs_monthly.csv'
WB_REL = 'data/raw/wb_rubber_monthly.csv'
URL = 'https://apis.data.go.kr/1220000/nitemtrade/getNitemtradeList'
WB_PAGE = 'https://www.worldbank.org/en/research/commodity-markets'
WB_FALLBACK = 'https://thedocs.worldbank.org/en/doc/74e8be41ceb20fa0da750cda2f6b9e4e-0050012026/related/CMO-Historical-Data-Monthly.xlsx'
UA = {'User-Agent': 'Mozilla/5.0 (compatible; SwingFarmer/1.0)'}
START = '2023-01'
DELAY = 0.3

# (HS 6자리, 이름, 나라별로 나눌지)
ITEMS = [('401110', '승용 타이어', True), ('401120', '버스·트럭 타이어', True),
         ('400122', '천연고무 TSNR', False), ('400219', 'SBR', False), ('400220', 'BR', False),
         ('290124', '부타디엔', False), ('280300', '카본블랙', False), ('731210', '강선', False)]
EU27 = set('AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE'.split())
REGIONS = [('전체', None), ('미국', {'US'}), ('EU27', EU27), ('독일', {'DE'}), ('중국', {'CN'}), ('일본', {'JP'})]
HEAD = ['월', '품목', 'HS', '지역', '수출금액($)', '수출중량(kg)', '수출단가($/kg)', '수입금액($)', '수입중량(kg)', '수입단가($/kg)']
WB_HEAD = ['월', 'TSR20($/kg)', 'RSS3($/kg)']


def today():
    t = os.environ.get('SF_TODAY')
    return date.fromisoformat(t) if t else date.today()


def ym_add(ym, k):
    y, m = int(ym[:4]), int(ym[5:7]) + k
    while m > 12: y, m = y + 1, m - 12
    while m < 1: y, m = y - 1, m + 12
    return f'{y}-{m:02d}'


def http(url, timeout=40):
    last = None
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
                return r.read()
        except Exception as e:
            last = e
            time.sleep(3)
    raise last


# ── 관세청 ──
def customs_month(hs, ym):
    """한 달·HS 6자리 → [(나라코드, 수출$, 수출kg, 수입$, 수입kg)], 총계(같은 순서 4값) / 실패면 예외"""
    q = {'serviceKey': os.environ.get('DATA_GO_KR_KEY', ''), 'strtYymm': ym.replace('-', ''),
         'endYymm': ym.replace('-', ''), 'hsSgn': hs}
    t = http(URL + '?' + urllib.parse.urlencode(q)).decode('utf-8', 'replace')
    time.sleep(DELAY)
    root = ET.fromstring(t)
    if root.tag == 'OpenAPI_ServiceResponse':
        raise RuntimeError(root.findtext('.//returnAuthMsg') or root.findtext('.//errMsg') or '게이트웨이 오류')
    code = (root.findtext('.//resultCode') or '').strip()
    if code not in ('00', '000'):
        raise RuntimeError(f'resultCode {code} {root.findtext(".//resultMsg") or ""}')
    rows, total = [], None

    def n(it, k):
        try: return float((it.findtext(k) or '0').replace(',', ''))
        except ValueError: return 0.0
    for it in root.findall('.//item'):
        v = (n(it, 'expDlr'), n(it, 'expWgt'), n(it, 'impDlr'), n(it, 'impWgt'))
        if (it.findtext('year') or '').strip() == '총계':
            total = v
        else:
            rows.append(((it.findtext('statCd') or '').strip(),) + v)
    return rows, total


def unit(d, w):
    return f'{d / w:.3f}' if w else ''


def month_rows(ym):
    out = []
    for hs, name, split in ITEMS:
        rows, total = customs_month(hs, ym)
        s = [sum(r[i] for r in rows) for i in range(1, 5)]
        if total and any(abs(a - b) > max(1, abs(b) * 0.001) for a, b in zip(s, total)):
            print(f'  ⚠ {ym} {name}: 나라 합 {s} ≠ 총계 {total}')
        for reg, codes in (REGIONS if split else REGIONS[:1]):
            g = [r for r in rows if codes is None or r[0] in codes]
            ed, ew, idl, iw = (sum(r[i] for r in g) for i in range(1, 5))
            out.append([ym, name, hs, reg, f'{ed:.0f}', f'{ew:.0f}', unit(ed, ew), f'{idl:.0f}', f'{iw:.0f}', unit(idl, iw)])
    return out


# ── 세계은행 xlsx (표준 라이브러리) ──
NS = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main',
      'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'}


def col_idx(ref):
    c = re.match(r'[A-Z]+', ref).group(0)
    k = 0
    for ch in c: k = k * 26 + ord(ch) - 64
    return k - 1


def xlsx_rows(b, want='Monthly Prices'):
    z = zipfile.ZipFile(io.BytesIO(b))
    ss = []
    if 'xl/sharedStrings.xml' in z.namelist():
        for si in ET.fromstring(z.read('xl/sharedStrings.xml')).findall('m:si', NS):
            ss.append(''.join(t.text or '' for t in si.iter('{%s}t' % NS['m'])))
    wb = ET.fromstring(z.read('xl/workbook.xml'))
    rels = {r.get('Id'): r.get('Target') for r in ET.fromstring(z.read('xl/_rels/workbook.xml.rels'))}
    sheets = [(s.get('name'), rels[s.get('{%s}id' % NS['r'])]) for s in wb.find('m:sheets', NS)]
    name, target = next((s for s in sheets if s[0] == want), sheets[min(1, len(sheets) - 1)])
    target = target.lstrip('/')
    path = target if target.startswith('xl/') else 'xl/' + target
    rows = []
    for row in ET.fromstring(z.read(path)).iter('{%s}row' % NS['m']):
        r = {}
        for c in row.findall('m:c', NS):
            v = c.find('m:v', NS)
            if c.get('t') == 's' and v is not None: val = ss[int(v.text)]
            elif c.get('t') == 'inlineStr': val = ''.join(t.text or '' for t in c.iter('{%s}t' % NS['m']))
            elif v is not None:
                try: val = float(v.text)
                except ValueError: val = v.text
            else: val = None
            r[col_idx(c.get('r'))] = val
        rows.append([r.get(i) for i in range(max(r) + 1)] if r else [])
    return name, [s[0] for s in sheets], rows


def wb_fetch(verbose=False):
    link = WB_FALLBACK
    try:
        m = re.findall(r'https://thedocs\.worldbank\.org/[^"\'\s<>]*CMO-Historical-Data-Monthly\.xlsx',
                       http(WB_PAGE).decode('utf-8', 'replace'))
        if m: link = m[0]
    except Exception as e:
        print('  ⚠ 세계은행 안내 페이지 실패 — 알려진 주소로:', type(e).__name__)
    name, sheets, rows = xlsx_rows(http(link, 90))
    hdr = next((i for i, r in enumerate(rows[:12]) if any(isinstance(v, str) and 'Rubber' in v for v in r)), None)
    if hdr is None:
        raise RuntimeError(f'고무 칸 못 찾음 (시트 {sheets})')
    cols = {}
    for j, v in enumerate(rows[hdr]):
        if isinstance(v, str) and 'Rubber' in v:
            k = 'TSR20' if 'TSR20' in v else 'RSS3' if 'RSS3' in v else None
            if k: cols[k] = j
    unit_row = rows[hdr + 1] if hdr + 1 < len(rows) else []
    out = []
    for r in rows[hdr + 1:]:
        if not r or not isinstance(r[0], str): continue
        mm = re.match(r'^(\d{4})M(\d{2})$', r[0].strip())
        if not mm: continue
        def g(k):
            j = cols.get(k)
            v = r[j] if j is not None and j < len(r) else None
            return f'{v:.4f}' if isinstance(v, float) else ''
        out.append([f'{mm.group(1)}-{mm.group(2)}', g('TSR20'), g('RSS3')])
    if verbose:
        print(f'  시트 {sheets} → {name}, 머리줄 {hdr}, 고무 칸 {cols}, 단위 {[unit_row[j] if j < len(unit_row) else None for j in cols.values()]}')
        print(f'  {len(out)}달 ({out[0][0] if out else "-"} ~ {out[-1][0] if out else "-"}), 마지막 3달 {out[-3:]}')
    if len(out) < 200 or not cols:
        raise RuntimeError(f'세계은행 줄 수 이상 {len(out)}, 칸 {cols}')
    return out


# ── 파일·push ──
def read_csv(rel):
    p = os.path.join(PRIV, rel)
    if not os.path.exists(p): return []
    with open(p, encoding='utf-8-sig') as f:
        return list(csv.reader(f))[1:]


def to_csv(head, rows):
    b = io.StringIO()
    w = csv.writer(b, lineterminator='\n')
    w.writerow(head); w.writerows(rows)
    return '﻿' + b.getvalue()


def git(*a):
    return subprocess.run(['git', '-C', PRIV] + list(a), capture_output=True, text=True)


def save_push(files, msg, dry):
    """files = [(rel, text)] — 바뀐 것만 써서 한 커밋으로 push"""
    ch = []
    for rel, text in files:
        p = os.path.join(PRIV, rel)
        old = open(p, encoding='utf-8').read() if os.path.exists(p) else None
        if old != text: ch.append((rel, text))
    if not ch:
        print('  바뀐 것 없음 — push 안 함'); return False
    print('  바뀜:', ', '.join(r for r, _ in ch))
    if dry:
        print('  (dry — 안 씀)'); return True
    r = git('pull', '-q', '--rebase', '--autostash')
    if r.returncode: print('  ⚠ pull 실패:', r.stderr.strip()[-300:])
    for rel, text in ch:
        p = os.path.join(PRIV, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w', encoding='utf-8') as fp: fp.write(text)
        git('add', rel)
    r = git('-c', 'user.name=swingfarmer-vm', '-c', 'user.email=vm@swingfarmer.local', 'commit', '-q', '-m', msg)
    if r.returncode: print('  ❌ commit 실패:', (r.stderr or r.stdout).strip()[-300:]); sys.exit(1)
    r = git('push', '-q', 'origin', 'HEAD:main')
    if r.returncode:
        git('pull', '-q', '--rebase', '--autostash')
        r = git('push', '-q', 'origin', 'HEAD:main')
    if r.returncode: print('  ❌ push 실패:', r.stderr.strip()[-300:]); sys.exit(1)
    print('  ✅ sf-private push:', git('log', '--oneline', '-1').stdout.strip())
    return True


# ── 텔레그램 ──
def mark(a, b):
    if a is None or b in (None, 0): return ''
    p = (a / b - 1) * 100
    return f' {"🔺" if p > 0 else ("🔽" if p < 0 else "·")}{p:+.1f}%'


def build_msg(trade, wb, ym):
    T = {(r[0], r[1], r[3]): r for r in trade}
    def v(m, item, reg, i):
        r = T.get((m, item, reg))
        try: return float(r[i]) if r and r[i] != '' else None
        except ValueError: return None
    py, pm = ym_add(ym, -12), ym_add(ym, -1)
    if v(ym, '승용 타이어', '전체', 5) is None: return None
    L = [f'🛞 <b>타이어 수출·원재료</b> {int(ym[5:])}월 (관세청, 한국 3사 합)']
    for item in ('승용 타이어', '버스·트럭 타이어'):
        w = v(ym, item, '전체', 5); u = v(ym, item, '전체', 6)
        if w is None: continue
        L.append(f'<b>{item}</b> 수출 {w / 1000:,.0f}톤{mark(w, v(py, item, "전체", 5))}(전년비) · 단가 ${u:.2f}/kg{mark(u, v(py, item, "전체", 6))}')
        if item == '승용 타이어':
            parts = []
            for reg in ('미국', 'EU27'):
                x = v(ym, item, reg, 5)
                if x is not None: parts.append(f'{reg} {x / 1000:,.0f}톤{mark(x, v(py, item, reg, 5))}')
            if parts: L.append('   ' + ' · '.join(parts))
    L.append('')
    L.append('<b>원재료 단가</b> (전월비 · 물량 많은 쪽 — 한국은 SBR·BR·카본블랙 수출국이라 수출 단가)')
    for item in ('천연고무 TSNR', 'SBR', 'BR', '부타디엔', '카본블랙'):
        ew, iw = v(ym, item, '전체', 5) or 0, v(ym, item, '전체', 8) or 0
        i, side = (9, '수입') if iw >= ew else (6, '수출')
        u = v(ym, item, '전체', i)
        if u is not None: L.append(f'{item} {side} ${u:.2f}/kg{mark(u, v(pm, item, "전체", i))}')
    W = {r[0]: r for r in wb}
    if ym in W and W[ym][1]:
        t = float(W[ym][1]); p = W.get(pm)
        L.append(f'천연고무 국제시세 TSR20 ${t:.2f}/kg{mark(t, float(p[1]) if p and p[1] else None)} (세계은행)')
    L.append('')
    L.append('🔺 오름 / 🔽 내림')
    return '\n'.join(L)


def load_state():
    try: return json.load(open(STATE, encoding='utf-8'))
    except Exception: return {}


def save_state(s):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE + '.tmp', 'w', encoding='utf-8') as f: json.dump(s, f, ensure_ascii=False)
    os.replace(STATE + '.tmp', STATE)


def main():
    ap = argparse.ArgumentParser(description='타이어 수출·원재료 단가 월별 → sf-private data/raw')
    ap.add_argument('--probe', action='store_true')
    ap.add_argument('--dry', action='store_true')
    ap.add_argument('--months', nargs=2, metavar=('부터', '까지'))
    a = ap.parse_args()
    if not os.environ.get('DATA_GO_KR_KEY'):
        print('❌ DATA_GO_KR_KEY 없음 — . ~/.env_secrets 먼저'); sys.exit(1)
    t = today()
    last = ym_add(t.strftime('%Y-%m'), -1)          # 지난달 = 받을 수 있는 마지막 달
    print(f'── 타이어 수출·원재료 {t} (지난달 {last})')

    if a.probe:
        try: wb_fetch(verbose=True)
        except Exception as e: print('  ❌ 세계은행:', type(e).__name__, str(e)[:200])
        try:
            for r in month_rows(last)[:6]: print('  ', ' | '.join(r))
        except Exception as e: print('  ❌ 관세청:', type(e).__name__, str(e)[:200])
        return

    trade = read_csv(TRADE_REL)
    have = sorted({r[0] for r in trade})
    if a.months:
        want = []; m = a.months[0]
        while m <= a.months[1]: want.append(m); m = ym_add(m, 1)
    elif not have:
        want = []; m = START
        while m <= last: want.append(m); m = ym_add(m, 1)
        print(f'  파일 없음 — {START} ~ {last} {len(want)}달 처음 채움')
    else:
        want = [ym_add(last, -1), last]
    new = {}
    for m in want:
        try:
            new[m] = month_rows(m)
        except Exception as e:
            print(f'  ❌ {m} 관세청 실패: {type(e).__name__} {str(e)[:150]}')
            if not have and not a.months: sys.exit(1)
            continue
        tot = next((r for r in new[m] if r[1] == '승용 타이어' and r[3] == '전체'), None)
        if tot and float(tot[5]) == 0:
            print(f'  {m}: 아직 숫자 없음(승용 타이어 수출 0) — 안 넣음')
            new.pop(m)
    keep = [r for r in trade if r[0] not in new]
    trade2 = sorted(keep + [r for rows in new.values() for r in rows],
                    key=lambda r: (r[0], [i[1] for i in ITEMS].index(r[1]) if r[1] in [i[1] for i in ITEMS] else 99,
                                   [x[0] for x in REGIONS].index(r[3]) if r[3] in [x[0] for x in REGIONS] else 99))
    if have and len(trade2) < len(trade):
        print(f'❌ 줄이 줄어듦 {len(trade)} → {len(trade2)} — 저장 안 함'); sys.exit(1)
    months2 = sorted({r[0] for r in trade2})
    print(f'  관세청: {len(months2)}달 ({months2[0] if months2 else "-"} ~ {months2[-1] if months2 else "-"}), {len(trade2)}줄')

    wb = read_csv(WB_REL)
    wb2 = wb
    if not wb or wb[-1][0] < last or a.months:
        try:
            wb2 = wb_fetch()
            print(f'  세계은행: {wb2[0][0]} ~ {wb2[-1][0]} ({len(wb2)}달)')
        except Exception as e:
            print('  ⚠ 세계은행 실패(관세청은 계속):', type(e).__name__, str(e)[:150])
    else:
        print(f'  세계은행: 이미 {wb[-1][0]}까지 있음 — 안 받음')

    for m in months2[-2:]:
        for r in trade2:
            if r[0] == m and r[3] == '전체' and r[1] in ('승용 타이어', '천연고무 TSNR'):
                print('   ', ' | '.join(r))
    save_push([(TRADE_REL, to_csv(HEAD, trade2)), (WB_REL, to_csv(WB_HEAD, wb2))],
              f'auto: 타이어 수출·원재료 단가 {t}', a.dry)

    st = load_state()
    if last in months2 and st.get('dm_month') != last and not a.months:
        msg = build_msg(trade2, wb2, last)
        if msg:
            print('── DM ──\n' + msg)
            if a.dry:
                print('(dry — 안 보냄)')
            else:
                sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
                from telegram_helper import send_dm
                ok = send_dm(msg)
                print('  봇1 DM:', '성공' if ok else '실패')
                if ok: st['dm_month'] = last; save_state(st)
    elif st.get('dm_month') == last:
        print(f'  DM: {last} 이미 보냄')


if __name__ == '__main__':
    main()
