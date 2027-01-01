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
  (159, 한타 004 요청) 한타 매수 신호의 원재료 쪽:
   · 세계은행 TSR20 새 달이 처음 들어온 날(보통 월초 2~3영업일) 봇1 DM 한 번 — 전월비·연속 상승/하락 개월·최근 12개월 고점 대비
   · 관세청 DM에도 원재료마다 연속 상승/하락 개월 + 최신 TSR20 + 손익 반영 시차 한 줄
   · 시차는 sf-private data/hankook-tire/ht_2027_model.csv 「시차」 줄(한타 채팅 담당)에서 읽음 — 못 읽으면 그 줄만 뺌
   · 주 1회(금) 대신 새 숫자가 나온 날 보냄: 두 원천 다 월 1번 바뀌어 매주 보내면 같은 숫자 반복
파일이 없으면 2023-01부터 한 번에 채움(달마다 8번 호출, 0.3초 간격 — 하루 한도 10,000 중 ~300).

사용법 (레포 루트에서, . ~/.env_secrets 먼저)
  python3 scripts/fetch_trade_materials.py --probe     # 세계은행 칸 찾기 + 관세청 지난달 승용 타이어 한 번 — 화면에만
  python3 scripts/fetch_trade_materials.py --dry       # 받을 것 다 받고 파일·push·DM 안 함 (요약 출력)
  python3 scripts/fetch_trade_materials.py             # 평소 (크론)
  python3 scripts/fetch_trade_materials.py --months 2023-01 2026-11   # 범위 다시 받기
상태 ~/sf_live/.trade_materials_state.json (DM 보낸 달)
(161, 한타 007 요청) 관세청 DM에 「매출 동향」 묶음 + sf-private data/hankook-tire/ht_sales_trend.csv(VM 자동):
   승용+트럭버스 수출 금액 합 — 달러·원화(그 달 월평균 원달러 × 달러, ht_fx_summary) 전월비·전년비,
   분기 누적(그 분기 나온 달까지) 전분기 같은 달 수·전년 같은 분기 같은 달 수 대비, 승용 미국·EU27 금액 전년비,
   같은 달들의 원달러·원유로 평균(영업일 가중) 전분기비·전년비. 원화는 ht_fx_summary가 있는 2024-01부터.
"""
import os as _os_pg, sys as _sys_pg
_sys_pg.path.insert(0, _os_pg.path.dirname(_os_pg.path.abspath(__file__)))
from priv_git import pull_rebase   # (160) FETCH_HEAD 겹침 방지
import os, sys, re, io, csv, json, time, zipfile, argparse, subprocess
import urllib.request, urllib.parse
import xml.etree.ElementTree as ET
from datetime import date

PRIV = os.path.expanduser(os.environ.get('SF_PRIV_DIR', '~/sf-private'))
MODEL_REL = 'data/hankook-tire/ht_2027_model.csv'
STATE = os.path.join(os.path.expanduser(os.environ.get('SF_LIVE_DIR', '~/sf_live')), '.trade_materials_state.json')
TRADE_REL = 'data/raw/trade_hs_monthly.csv'
WB_REL = 'data/raw/wb_rubber_monthly.csv'
FX_REL = 'data/hankook-tire/ht_fx_summary.csv'          # (161) 매출 동향 원화 환산 — VM export_ht_fx.py 자동
SALES_REL = 'data/hankook-tire/ht_sales_trend.csv'     # (161, 한타 007 요청) 매출 동향 VM 자동 — 사람이 안 고침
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
    r = pull_rebase(git)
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
        pull_rebase(git)
        r = git('push', '-q', 'origin', 'HEAD:main')
    if r.returncode: print('  ❌ push 실패:', r.stderr.strip()[-300:]); sys.exit(1)
    print('  ✅ sf-private push:', git('log', '--oneline', '-1').stdout.strip())
    return True


# ── 텔레그램 ──
def mark(a, b):
    if a is None or b in (None, 0): return ''
    p = (a / b - 1) * 100
    return f' {"🔺" if p > 0 else ("🔽" if p < 0 else "·")}{p:+.1f}%'


def streak(vals):
    """뒤에서부터 같은 방향으로 몇 달 연속인지: +n 상승 / -n 하락 / 0"""
    v = [x for x in vals if x is not None]
    n = 0; d = 0
    for i in range(len(v) - 1, 0, -1):
        s = (v[i] > v[i - 1]) - (v[i] < v[i - 1])
        if s == 0 or (d and s != d): break
        d = s; n += 1
    return n * d


def streak_txt(k):
    if k < 0: return f' · {-k}개월째 🔽'
    if k > 0: return f' · {k}개월째 🔺'
    return ''


def lag_line():
    """ht_2027_model.csv 시차 줄 → '천연고무 시세 기준 3~6개월 · 합성고무 BD 기준 5~7개월'"""
    out = {}                      # (161) 같은 원재료 줄이 정정으로 또 있으면 뒤 줄(정정)만
    for r in read_csv(MODEL_REL):
        if len(r) < 6 or r[0] != '시차': continue
        m = re.search(r'(\S+) 기준 합계 ([0-9]+~[0-9]+)개월', r[5])
        if m:
            name = r[1].split(":")[0].strip()
            out.pop(name, None)
            out[name] = f'{name} {m.group(1)} 기준 {m.group(2)}개월'
    return ('⏳ 손익 반영 시차: ' + ' · '.join(out.values())) if out else ''


def wb_msg(wb):
    s = [(r[0], float(r[1])) for r in wb if len(r) > 1 and r[1]]
    if len(s) < 2: return None
    ym, t = s[-1]; p = s[-2][1]
    k = streak([x for _, x in s[-24:]])
    yr = s[-12:]
    hm, hv = max(yr, key=lambda x: x[1])
    L = [f'🛞 <b>한타 원재료 — 천연고무 TSR20</b> {int(ym[5:])}월 (세계은행 월평균)',
         f'${t:.2f}/kg{mark(t, p)}(전월){streak_txt(k)}']
    if hm != ym: L.append(f'최근 12개월 고점 {int(hm[5:])}월 ${hv:.2f} 대비 {(t / hv - 1) * 100:+.1f}%')
    else: L.append('최근 12개월 고점 경신')
    lg = lag_line()
    if lg: L += ['', lg]
    L += ['', '합성고무·부타디엔 단가는 관세청 확정(보통 중순) 뒤 따로', '🔺 오름 / 🔽 내림']
    return '\n'.join(L)


# ── (161) 매출 동향 ──
def q_of(ym):
    y, m = int(ym[:4]), int(ym[5:])
    return f'{y}-{(m - 1) // 3 + 1}Q', [f'{y}-{mm:02d}' for mm in range((m - 1) // 3 * 3 + 1, m + 1)]


def fx_months():
    """ht_fx_summary 월평균 → {ym: (원달러, 원유로, 영업일수)}"""
    out = {}
    for r in read_csv(FX_REL):
        if len(r) > 6 and r[0] == '월평균':
            try: out[r[1]] = (float(r[5]), float(r[6]), int(r[4] or 0))
            except ValueError: pass
    return out


def sales_calc(trade, fx):
    """월별 {ym: dict} — usd(합계 $), krw(억원), us·eu(승용 $)"""
    T = {}
    for r in trade:
        if r[1] in ('승용 타이어', '버스·트럭 타이어') and r[3] in ('전체', '미국', 'EU27'):
            try: T[(r[0], r[1], r[3])] = float(r[4])
            except ValueError: pass
    out = {}
    for ym in sorted({k[0] for k in T}):
        a, b = T.get((ym, '승용 타이어', '전체')), T.get((ym, '버스·트럭 타이어', '전체'))
        if not a: continue
        usd = a + (b or 0)
        f = fx.get(ym)
        out[ym] = {'usd': usd, 'krw': usd * f[0] / 1e8 if f else None,
                   'us': T.get((ym, '승용 타이어', '미국')), 'eu': T.get((ym, '승용 타이어', 'EU27'))}
    return out


def _sum(S, months, k):
    v = [S.get(m, {}).get(k) for m in months]
    return None if not v or any(x is None for x in v) else sum(v)


def _fxavg(fx, months, i):
    v = [fx.get(m) for m in months]
    if not v or any(x is None for x in v): return None
    d = sum(x[2] or 1 for x in v)
    return sum(x[i] * (x[2] or 1) for x in v) / d


def _pct(a, b):
    return None if a is None or b in (None, 0) else round((a / b - 1) * 100, 1)


def sales_rows(S, fx):
    """ht_sales_trend.csv 줄 — 월 + 분기누적(그 분기 나온 달까지)"""
    rows = []
    def fmt(x, n=0):
        return '' if x is None else (f'{x:.{n}f}')
    for ym in sorted(S):
        s, pm, py = S[ym], ym_add(ym, -1), ym_add(ym, -12)
        f = fx.get(ym)
        rows.append(['월', ym, 1, fmt(s['usd']), fmt(s['krw'], 1), fmt(f[0] if f else None, 2), fmt(f[1] if f else None, 2),
                     fmt(s['us']), fmt(s['eu']),
                     fmt(_pct(s['usd'], S.get(pm, {}).get('usd')), 1), fmt(_pct(s['usd'], S.get(py, {}).get('usd')), 1),
                     fmt(_pct(s['krw'], S.get(pm, {}).get('krw')), 1), fmt(_pct(s['krw'], S.get(py, {}).get('krw')), 1), ''])
        q, ms = q_of(ym)                 # 그 분기 첫 달~이 달 누적 (달마다 한 줄씩 쌓임)
        full = len(ms) == 3
        span = f'{int(ms[0][5:])}~{int(ms[-1][5:])}월' if len(ms) > 1 else f'{int(ms[0][5:])}월'
        pq = [ym_add(m, -3) for m in ms]; yq = [ym_add(m, -12) for m in ms]
        u, k = _sum(S, ms, 'usd'), _sum(S, ms, 'krw')
        rows.append(['분기누적', q, len(ms), fmt(u), fmt(k, 1), fmt(_fxavg(fx, ms, 0), 2), fmt(_fxavg(fx, ms, 1), 2),
                     fmt(_sum(S, ms, 'us')), fmt(_sum(S, ms, 'eu')),
                     fmt(_pct(u, _sum(S, pq, 'usd')), 1), fmt(_pct(u, _sum(S, yq, 'usd')), 1),
                     fmt(_pct(k, _sum(S, pq, 'krw')), 1), fmt(_pct(k, _sum(S, yq, 'krw')), 1),
                     '' if full else f'{span}만 — 전분기·전년도 같은 달 수와 비교'])
    return rows


SALES_HEAD = ['구분', '기간', '달수', '수출합계($)', '원화환산(억원)', '원달러평균(원)', '원유로평균(원)', '승용미국($)', '승용EU27($)',
              '직전대비_달러(%)', '전년대비_달러(%)', '직전대비_원화(%)', '전년대비_원화(%)', '비고']


def sales_lines(S, fx, ym):
    if ym not in S: return []
    s, pm, py = S[ym], ym_add(ym, -1), ym_add(ym, -12)
    g = lambda m, k: S.get(m, {}).get(k)
    L = ['<b>매출 동향</b> (승용+트럭버스 수출 금액 — 한국 3사 합·한국 공장분)',
         f'{int(ym[5:])}월 ${s["usd"] / 1e8:,.2f}억{mark(s["usd"], g(pm, "usd"))}(전월){mark(s["usd"], g(py, "usd"))}(전년)']
    if s['krw'] is not None:
        L.append(f'   원화 {s["krw"]:,.0f}억원{mark(s["krw"], g(pm, "krw"))}(전월){mark(s["krw"], g(py, "krw"))}(전년)')
    q, ms = q_of(ym)
    pq = [ym_add(m, -3) for m in ms]; yq = [ym_add(m, -12) for m in ms]
    span = f'{int(ms[0][5:])}~{int(ms[-1][5:])}월' if len(ms) > 1 else f'{int(ms[0][5:])}월'
    u, k = _sum(S, ms, 'usd'), _sum(S, ms, 'krw')
    L.append(f'{q[-2:]}{q[2:4]} 누적({span}) 달러{mark(u, _sum(S, pq, "usd"))}(전분기){mark(u, _sum(S, yq, "usd"))}(전년)'
             + (f' · 원화{mark(k, _sum(S, pq, "krw"))}(전분기){mark(k, _sum(S, yq, "krw"))}(전년)' if k is not None else ''))
    parts = []
    for key, nm in (('us', '미국'), ('eu', 'EU27')):
        if s[key] is not None: parts.append(f'{nm} ${s[key] / 1e8:,.2f}억{mark(s[key], g(py, key))}')
    if parts: L.append('   승용 ' + ' · '.join(parts) + ' (전년)')
    fu, fe = _fxavg(fx, ms, 0), _fxavg(fx, ms, 1)
    if fu is not None:
        L.append(f'환율 {span} 평균 원달러 {fu:,.0f}{mark(fu, _fxavg(fx, pq, 0))}(전분기){mark(fu, _fxavg(fx, yq, 0))}(전년)'
                 f' · 원유로 {fe:,.0f}{mark(fe, _fxavg(fx, pq, 1))}(전분기){mark(fe, _fxavg(fx, yq, 1))}(전년)')
    L.append('⚠ 회사 매출 아님 — 3Q26 수출 원화 +12% vs 회사 타이어 매출 +3.7% (해외 공장·판가 차이)')
    return L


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
    try:
        fx = fx_months()
        sl = sales_lines(sales_calc(trade, fx), fx, ym)
        if sl: L += [''] + sl
    except Exception as e:
        print('  ⚠ 매출 동향 계산 실패(DM 나머지는 그대로):', type(e).__name__, str(e)[:150])
    L.append('')
    L.append('<b>원재료 단가</b> (전월비 · 물량 많은 쪽 — 한국은 SBR·BR·카본블랙 수출국이라 수출 단가)')
    for item in ('천연고무 TSNR', 'SBR', 'BR', '부타디엔', '카본블랙'):
        ew, iw = v(ym, item, '전체', 5) or 0, v(ym, item, '전체', 8) or 0
        i, side = (9, '수입') if iw >= ew else (6, '수출')
        u = v(ym, item, '전체', i)
        if u is None: continue
        hist = [v(ym_add(ym, -j), item, '전체', i) for j in range(23, -1, -1)]
        L.append(f'{item} {side} ${u:.2f}/kg{mark(u, v(pm, item, "전체", i))}{streak_txt(streak(hist))}')
    ws = [r for r in wb if len(r) > 1 and r[1]]
    if len(ws) >= 2:
        t = float(ws[-1][1]); k = streak([float(r[1]) for r in ws[-24:]])
        L.append(f'천연고무 국제시세 TSR20 {int(ws[-1][0][5:])}월 ${t:.2f}/kg{mark(t, float(ws[-2][1]))}{streak_txt(k)} (세계은행)')
    lg = lag_line()
    if lg: L += ['', lg]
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
    files = [(TRADE_REL, to_csv(HEAD, trade2)), (WB_REL, to_csv(WB_HEAD, wb2))]
    try:                                           # (161) 매출 동향 csv — 실패해도 나머지는 그대로
        fx = fx_months()
        files.append((SALES_REL, to_csv(SALES_HEAD, sales_rows(sales_calc(trade2, fx), fx))))
    except Exception as e:
        print('  ⚠ 매출 동향 csv 실패:', type(e).__name__, str(e)[:150])
    save_push(files,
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

    # (159) 세계은행 TSR20 새 달 → 한 번
    wl = next((r[0] for r in reversed(wb2) if len(r) > 1 and r[1]), None)
    if wl and st.get('wb_dm_month') != wl and not a.months:
        msg = wb_msg(wb2)
        if msg:
            print('── DM(TSR20) ──\n' + msg)
            if a.dry:
                print('(dry — 안 보냄)')
            else:
                sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
                from telegram_helper import send_dm
                ok = send_dm(msg)
                print('  봇1 DM(TSR20):', '성공' if ok else '실패')
                if ok: st['wb_dm_month'] = wl; save_state(st)
    elif wl:
        print(f'  DM(TSR20): {wl} 이미 보냄')


if __name__ == '__main__':
    try:
        main()
    finally:                                       # (189) 수출 통계 페이지 — 크론 줄을 안 늘리려고 여기 끝에서
        if len(sys.argv) == 1:
            try:
                import fetch_export_stats
                fetch_export_stats.auto()
            except (Exception, SystemExit) as e:
                print('❌ 수출 통계:', type(e).__name__, str(e)[:300])
