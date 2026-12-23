#!/usr/bin/env python3
"""
(171) 관심 종목 공시 알림 — OpenDART 공시검색 → 봇1 DM
========================================================
- 보는 종목 = sf-private data/live/watch.json 「codes」 + 「disclosure_extra」 + /today/ ⭐ 매수 관심(~/sf_live/today_watch.json의 국내 종목)
- 평일 07:03~18:53 10분마다. 중요한 공시는 바로 보냄(잠정실적·계약·자사주·증자·소송·배당 등), 나머지는 저녁 19:10에 한 번에 묶어 보냄.
  DART 공시검색은 접수 「날짜」만 주고 시각이 없음 → 기록의 「본시각」은 VM이 처음 본 때(실제보다 최대 10분 늦음)
- 잠정실적·계약·자사주·배당은 원문(document.xml)에서 핵심 숫자를 같이 뽑아 보냄. 못 뽑으면 제목만 보냄(지어내지 않음).
- 보낸 기록: ~/sf_state/dart_alert.json (접수번호). 텔레그램 발송에 실패하면 기록하지 않아 다음 번에 다시 보냄.
- 중요한 공시 목록은 저녁에 sf-private data/live/dart_log.csv에 쌓음 — 종목 채팅이 인수받을 때 봄.
- 처음 켠 날·새로 넣은 종목의 이미 나온 공시는 알리지 않고 본 것으로만 표시.

사용법 (VM, 먼저 . ~/.env_secrets)
  python3 scripts/dart_alert.py              # 크론용(10분마다)
  python3 scripts/dart_alert.py --digest     # 크론용(저녁 묶음 + csv 저장)
  python3 scripts/dart_alert.py --probe 14   # 최근 14일을 화면에만(발송·기록 안 함) — 고른 것·뽑은 숫자 확인용
"""
import os, sys, io, re, csv, json, time, html, zipfile, argparse, subprocess
import urllib.request, urllib.parse
from datetime import datetime, timedelta, timezone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from telegram_helper import send_dm
from priv_git import pull_rebase
import earnings_draft as ED          # (172) 실적 초안

KST = timezone(timedelta(hours=9))
BASE = os.environ.get('DART_BASE', 'https://opendart.fss.or.kr/api')
KEY = os.environ.get('DART_API_KEY', '')
PRIV = os.path.expanduser(os.environ.get('SF_PRIVATE_DIR', '~/sf-private'))
LIVE = os.path.expanduser(os.environ.get('SF_LIVE_DIR', '~/sf_live'))
STATE = os.path.expanduser(os.environ.get('SF_STATE_DIR', '~/sf_state'))
STATE_FILE = os.path.join(STATE, 'dart_alert.json')
CORP_FILE = os.path.join(STATE, 'dart_corp.json')
LOG_REL = 'data/live/dart_log.csv'
KEEP_DAYS = 20
LOOKBACK = 4          # 주말·연휴를 넘겨 며칠 전 접수분까지 다시 봄

# 바로 알릴 공시 — (제목에 든 말, 그림, 분류). 위에서부터 먼저 맞는 것
RULES = [
    (r'잠정\)?실적|매출액또는손익구조|손익구조', '📊', '실적'),
    (r'결산실적공시예고', '🗓', '실적 예고'),
    (r'사업보고서|반기보고서|분기보고서', '📘', '정기보고서'),
    (r'장래사업|경영계획|기업가치제고|영업실적등에대한전망', '🧭', '계획·전망'),
    (r'공급계약|수주|시공사선정|판매계약', '📝', '계약'),
    (r'자기주식|자사주|주식소각', '♻️', '자사주'),
    (r'유상증자|무상증자|전환사채|신주인수권부사채|교환사채|감자|주식분할|주식병합|상각형', '💸', '증자·사채'),
    (r'합병|분할|영업양수|영업양도|주식교환|주식이전|타법인주식|공개매수|경영권', '🔀', '합병·지분'),
    (r'소송|판결|횡령|배임|벌금|과징금|제재|영업정지|거래정지|상장폐지|회생|파산|부도|관리종목|불성실', '🚨', '소송·제재'),
    (r'배당', '💰', '배당'),
    (r'시설투자|유형자산|생산중단|생산재개|재해발생', '🏭', '투자·생산'),
    (r'조회공시|풍문|해명|미확정', '❓', '풍문·해명'),
    (r'대량보유|최대주주변경|최대주주등소유주식변동신고서\(최대주주변경', '👤', '지분'),
    (r'투자판단관련|기타경영사항|기타주요경영사항|공정공시', '📌', '경영사항'),
]
RULES = [(re.compile(p), i, k) for p, i, k in RULES]
QUIET = re.compile(r'배당기준일|주주명부폐쇄|임원ㆍ주요주주|임원·주요주주|일괄신고|증권발행실적|투자설명서|파생결합|의결권대리행사|대규모기업집단')


def norm(s):
    return re.sub(r'\s+', '', s or '').replace('·', 'ㆍ')


def classify(title):
    """(그림, 분류) 또는 None(= 저녁 묶음)."""
    t = norm(title)
    if QUIET.search(t):
        return None
    for rx, icon, kind in RULES:
        if rx.search(t):
            return icon, kind
    return None


def read_json(p, default):
    try:
        with open(p, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return default


def write_json(p, obj):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False)
    os.replace(p + '.tmp', p)


def http(endpoint, **q):
    q['crtfc_key'] = KEY
    url = '%s/%s?%s' % (BASE, endpoint, urllib.parse.urlencode(q))
    try:
        with urllib.request.urlopen(url, timeout=25) as r:
            return r.read()
    except Exception as e:                      # 주소에 키가 들어 있어 오류 글에서 가림
        raise RuntimeError(str(e).replace(KEY, '***') if KEY else str(e))


def watch_codes():
    w = read_json(os.path.join(PRIV, 'data/live/watch.json'), {}) or {}
    names = dict(w.get('names') or {})
    codes = [str(c).zfill(6) for c in (w.get('codes') or [])]
    for c, n in (w.get('disclosure_extra') or {}).items():
        codes.append(c); names.setdefault(c, n)
    mine = read_json(os.path.join(LIVE, 'today_watch.json'), [])
    for x in mine if isinstance(mine, list) else []:
        if x.get('m') == 'kr' and x.get('c'):
            codes.append(x['c']); names.setdefault(x['c'], x.get('n') or x['c'])
    out = []
    for c in codes:
        if c not in out:
            out.append(c)
    return out, names


def corp_map(codes):
    """종목코드 → DART 고유번호. 새 종목이 있을 때만 전체 목록(3MB)을 받음. 큰 xml이라 한 줄씩 읽고 버림(VM 램 1GB)."""
    have = read_json(CORP_FILE, {})
    need = [c for c in codes if c not in have]
    if need:
        import xml.etree.ElementTree as ET
        zf = zipfile.ZipFile(io.BytesIO(http('corpCode.xml')))
        with zf.open('CORPCODE.xml') as f:
            it = ET.iterparse(f, events=('start', 'end'))
            _, root = next(it)
            for ev, el in it:
                if ev == 'end' and el.tag == 'list':
                    sc = (el.findtext('stock_code') or '').strip()
                    if sc in need:
                        have[sc] = (el.findtext('corp_code') or '').strip()
                    root.clear()
        for c in need:
            have.setdefault(c, '')              # ETF·없는 코드 — 매번 다시 받지 않게 빈칸으로
        write_json(CORP_FILE, have)
    return have


def fetch_list(corp, bgn, end):
    rows, page = [], 1
    while True:
        d = json.loads(http('list.json', corp_code=corp, bgn_de=bgn, end_de=end, page_no=page, page_count=100).decode('utf-8'))
        st = d.get('status')
        if st == '013':                         # 조회된 데이터 없음
            return rows
        if st != '000':
            raise RuntimeError('DART %s %s' % (st, d.get('message', '')))
        rows += d.get('list') or []
        if page >= int(d.get('total_page') or 1) or page >= 10:
            return rows
        page += 1
        time.sleep(0.15)


# ── 원문에서 핵심 숫자 ──
def doc_rows(rcept):
    """원문 → 표 줄 목록 [[칸, 칸…]…]"""
    raw = http('document.xml', rcept_no=rcept)
    if raw[:2] != b'PK':
        return []
    zf = zipfile.ZipFile(io.BytesIO(raw))
    info = max(zf.infolist(), key=lambda i: i.file_size)
    if info.file_size > 6_000_000:              # 사업보고서 같은 큰 원문은 안 읽음
        return []
    b = zf.read(info)
    try:
        t = b.decode('utf-8')
    except UnicodeDecodeError:
        t = b.decode('cp949', 'replace')
    t = re.sub(r'(?is)<(style|script)\b.*?</\1>', ' ', t)
    out = []
    for tr in re.findall(r'(?is)<TR\b[^>]*>(.*?)</TR>', t):
        cells = []
        for c in re.findall(r'(?is)<T[DHEU]\b[^>]*>(.*?)</T[DHEU]>', tr):
            c = html.unescape(re.sub(r'(?s)<[^>]+>', ' ', c))
            cells.append(re.sub(r'\s+', ' ', c).strip())
        if any(cells):
            out.append(cells)
    return out


def to_num(s):
    s = (s or '').replace(',', '').replace(' ', '')
    neg = bool(re.match(r'^[\-△▲(]', s))
    m = re.search(r'\d+(\.\d+)?', s)
    if not m or re.search(r'[가-힣A-Za-z]', s):
        return None
    return -float(m.group()) if neg else float(m.group())


UNIT = [('조', 1e12), ('백만', 1e6), ('십억', 1e9), ('억', 1e8), ('천', 1e3), ('원', 1)]


def unit_of(rows):
    for r in rows:
        m = re.search(r'단위\s*[:：]?\s*([^,)\]]+)', ' '.join(r))
        if m:
            u = m.group(1).replace(' ', '')
            for k, v in UNIT:
                if k in u:
                    return v
    return None


def won(v):
    a = abs(v); s = '-' if v < 0 else ''
    if a >= 1e12:
        return '%s%s조 %s억원' % (s, format(int(a // 1e12), ','), format(int(round(a % 1e12 / 1e8)), ',')) if round(a % 1e12 / 1e8) else '%s%s조원' % (s, format(int(a // 1e12), ','))
    if a >= 1e8:
        return '%s%s억원' % (s, format(int(round(a / 1e8)), ','))
    return '%s%s만원' % (s, format(int(round(a / 1e4)), ','))


def pct_from(now, base):
    if now is None or base is None or base == 0:
        return ''
    if base < 0 or now < 0:
        return '흑자전환' if base < 0 <= now else '적자전환' if now < 0 <= base else '적자 계속'
    p = (now / base - 1) * 100
    return '%s%.1f%%' % ('🔺' if p > 0 else '🔽' if p < 0 else '', abs(p))


def parse_earnings(rows):
    """잠정실적 표: 구분 | (당해실적) | 당기 | 전기 | 증감% | 전년동기 | 증감% → [(항목, 당기, 전기, 전년)] 원 단위
    단위가 없거나 줄 모양이 다르면 빈 목록."""
    u = unit_of(rows)
    if not u:
        return []
    out = []
    for name in ('매출액', '영업이익', '당기순이익', '지배기업 소유주지분 순이익'):
        for r in rows:
            k = norm(r[0])
            if not k.startswith(norm(name)):
                continue
            cells = r[1:]
            if cells and '당해' in cells[0]:
                cells = cells[1:]
            elif cells and '누계' in cells[0]:
                continue
            if len(cells) < 4:
                continue
            now, prev = to_num(cells[0]), to_num(cells[1])
            # 흑자·적자전환 칸이 하나 더 있는 서식: 당기 전기 증감% 전환 전년 증감% 전환
            yoy = to_num(cells[4]) if len(cells) >= 7 else to_num(cells[3])
            if now is None:
                continue
            out.append((name.replace('지배기업 소유주지분 ', '지배'),) + tuple(None if v is None else v * u for v in (now, prev, yoy)))
            break
    return out


def pick_earnings(rows):
    out = []
    for name, now, prev, yoy in parse_earnings(rows):
        bits = [b for b in ('전년 ' + pct_from(now, yoy) if yoy is not None else '', '직전 분기 ' + pct_from(now, prev) if prev is not None else '') if b]
        out.append('%s %s%s' % (name, won(now), ' (' + ' · '.join(bits) + ')' if bits else ''))
    return out


def make_draft(x, rows):
    """(172) 잠정실적 → 초안 csv + 증권사 추정 비교 한 줄. 실패해도 알림은 그대로 나감."""
    try:
        new = ED.add(x['code'], x['name'], x['title'], x['no'], x['date'], rows, parse_earnings(rows))
        x['draft'] = bool(new)
        new = new or [r for r in ED.rows(ED.DRAFT) if r['접수번호'] == x['no']]   # 발송 실패 뒤 다시 보낼 때
        if not new:
            return []
        ln = ED.line(ED.build(), x['code'], new[0]['기간'])
        if new[0]['대조'] == '다름':
            print('  ⚠ 초안 대조 다름 %s %s %s' % (x['name'], new[0]['기간'], x['no']))
        return [ln] if ln else []
    except Exception as e:
        print('  ⚠ 실적 초안 실패 %s: %s' % (x['no'], repr(e)[:200]))
        return []


def push_live(msg):
    """data/live 의 초안 파일들 push"""
    git('add', ED.DRAFT, ED.OUT, ED.HITS)
    r = git('-c', 'user.name=swingfarmer-vm', '-c', 'user.email=vm@swingfarmer.local', 'commit', '-q', '-m', 'auto: ' + msg, '--', ED.DRAFT, ED.OUT, ED.HITS)
    if r.returncode:
        return                                  # 바뀐 것 없음
    pull_rebase(git); r = git('push', '-q', 'origin', 'HEAD:main')
    if r.returncode:
        pull_rebase(git); r = git('push', '-q', 'origin', 'HEAD:main')
    print('  %s 실적 초안 push' % ('❌' if r.returncode else '✅'))


def backfill(codes, names, corp, now):
    """초안 파일이 처음 없을 때 한 번: 최근 80일 잠정실적으로 채움(알림 없음)."""
    items, _ = collect(codes, names, corp, (now - timedelta(days=80)).strftime('%Y%m%d'), now.strftime('%Y%m%d'))
    n = 0
    for x in items:
        if x['kind'] == '실적' and '잠정' in x['title']:
            try:
                rows = doc_rows(x['no']); new = ED.add(x['code'], x['name'], x['title'], x['no'], x['date'], rows, parse_earnings(rows))
                op = next((r for r in new if r['항목'] == '영업이익'), None)
                print('  초안 %s %s %s %s' % (x['date'], x['name'], x['title'][:40], '%s %s 영업이익 %s억원 · 대조 %s' % (op['기간'], op['기준'], op['값_억원'], op['대조']) if op else '⚠ 못 뽑음 — 머리글: ' + ' | '.join(' '.join(r) for r in rows[:6])[:300]))
                n += bool(new)
            except Exception as e:
                print('  ⚠ 초안 %s: %s' % (x['no'], repr(e)[:200]))
            time.sleep(0.2)
    print('  초안 처음 채우기 %d건' % n)


LABELS = {
    '계약': [('판매ㆍ공급계약내용', '내용'), ('판매ㆍ공급계약구분', '내용'), ('체결계약명', '계약명'), ('계약금액', '금액'), ('매출액대비', '매출 대비'), ('계약상대', '상대'), ('시작일', '시작'), ('종료일', '끝')],
    '자사주': [('취득예정금액', '취득 예정'), ('처분예정금액', '처분 예정'), ('소각예정금액', '소각 예정'), ('취득목적', '목적'), ('처분목적', '목적'), ('계약금액', '신탁 금액')],
    '배당': [('주당배당금', '1주당'), ('시가배당', '시가배당률'), ('배당금총액', '총액'), ('배당기준일', '기준일')],
    '투자·생산': [('투자금액', '금액'), ('투자목적', '목적'), ('자기자본대비', '자기자본 대비')],
    '경영사항': [('제목', '제목')],
    '소송·제재': [('사건의명칭', '사건'), ('청구금액', '청구'), ('판결ㆍ결정금액', '판결 금액'), ('영업정지금액', '정지 금액'), ('영업정지일자', '정지일')],
}


MONEY = {'금액', '취득 예정', '처분 예정', '소각 예정', '신탁 금액', '총액', '청구', '판결 금액', '정지 금액'}


def pick_labels(rows, kind):
    out, used = [], set()
    for key, show in LABELS.get(kind, []):
        if show in used:
            continue
        for r in rows:
            i = next((j for j, c in enumerate(r[:-1]) if norm(c).replace('-', '').lstrip('0123456789.) ').startswith(key)), None)
            if i is None:
                continue
            lab, val = norm(r[i]), next((c for c in reversed(r[i + 1:]) if c and c != '-'), '')
            # 1주당 배당금은 보통주 줄만
            if key == '주당배당금' and not any('보통' in c for c in r):
                continue
            if not val or len(val) > 90 or norm(val) in ('금액', '내용', '비고'):
                continue
            n = to_num(val)
            if show in MONEY and n is None:     # 금액 칸인데 숫자가 아님 = 표 모양이 다름 → 지어내지 않고 뺌
                continue
            if n is not None:
                if '%' in lab or '율' in lab or '대비' in key:
                    val = '%g%%' % n
                elif '(원)' in lab and key != '주당배당금':
                    val = won(n)
                elif key == '주당배당금':
                    val = '%s원' % format(int(n), ',') if n == int(n) else '%s원' % n
            out.append('%s %s' % (show, val)); used.add(show)
            break
    return out


def details(x):
    kind = x['kind']
    try:
        if kind == '실적':
            rows = doc_rows(x['no'])
            return pick_earnings(rows) + ([] if x.get('probe') else make_draft(x, rows)) if '잠정' in x['title'] else []
        if kind == '지분':
            return ['낸 곳 ' + x['by']] if x.get('by') else []
        if kind == '자사주' and '결과' in x['title']:
            return []
        if kind in LABELS:
            return pick_labels(doc_rows(x['no']), kind)
    except Exception as e:
        print('  ⚠ 원문 읽기 실패 %s: %s' % (x['no'], e))
    return []


def message(x):
    link = 'https://dart.fss.or.kr/dsaf001/main.do?rcpNo=' + x['no']
    s = '%s <b>%s</b> · %s\n%s' % (x['icon'], html.escape(x['name']), x['kind'], html.escape(x['title']))
    for d in x.get('details') or []:
        s += '\n· ' + html.escape(d)
    return s + '\n<a href="%s">DART 원문</a> · 접수 %s/%s' % (link, x['date'][4:6], x['date'][6:])


def collect(codes, names, corp, bgn, end):
    """[공시…], [실패한 종목…]"""
    out, bad = [], []
    for c in codes:
        if not corp.get(c):
            continue
        try:
            for r in fetch_list(corp[c], bgn, end):
                t = re.sub(r'\s+', ' ', r.get('report_nm') or '').strip()
                cl = classify(t)
                out.append({'code': c, 'name': names.get(c) or r.get('corp_name') or c, 'no': r['rcept_no'], 'date': r.get('rcept_dt') or r['rcept_no'][:8],
                            'title': t, 'by': (r.get('flr_nm') or '').strip(), 'icon': cl[0] if cl else '', 'kind': cl[1] if cl else ''})
        except Exception as e:
            bad.append(c); print('  ⚠ %s: %s' % (c, e))
            if len(bad) >= 4 and not out:       # 점검·한도 초과면 나머지도 안 됨
                break
        time.sleep(0.12)
    out.sort(key=lambda x: x['no'])
    return out, bad


def git(*a):
    return subprocess.run(['git', '-C', PRIV] + list(a), capture_output=True, text=True)


def save_log(items):
    """중요한 공시를 sf-private csv에 쌓음 (접수번호 겹치면 건너뜀)."""
    path = os.path.join(PRIV, LOG_REL)
    r = pull_rebase(git)
    if r.returncode:
        print('  ⚠ 받기 실패:', r.stderr.strip()[-200:])
    head = ['접수일', '종목코드', '종목', '분류', '제목', '핵심', '접수번호', '본시각']
    rows = []
    if os.path.exists(path):
        with open(path, encoding='utf-8-sig', newline='') as f:
            rows = list(csv.DictReader(f))
    have = {x['접수번호'] for x in rows}
    new = [x for x in items if x['no'] not in have]
    if not new:
        return True
    for x in new:
        rows.append(dict(zip(head, ['%s-%s-%s' % (x['date'][:4], x['date'][4:6], x['date'][6:]), x['code'], x['name'], x['kind'], x['title'], ' / '.join(x.get('details') or []), x['no'], x.get('seen', '')])))
    rows.sort(key=lambda r: r['접수번호'])
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, head); w.writeheader(); w.writerows(rows)
    git('add', LOG_REL)
    r = git('-c', 'user.name=swingfarmer-vm', '-c', 'user.email=vm@swingfarmer.local', 'commit', '-q', '-m', 'auto: 관심 종목 공시 %d건' % len(new))
    if not r.returncode:
        r = git('push', '-q', 'origin', 'HEAD:main')
        if r.returncode:
            r = pull_rebase(git)
            r = git('push', '-q', 'origin', 'HEAD:main') if not r.returncode else r
    if r.returncode:
        print('  ❌ 올리기 실패:', (r.stderr or r.stdout).strip()[-200:]); return False
    print('  ✅ 공시 기록 %d건 push' % len(new)); return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--digest', action='store_true'); ap.add_argument('--probe', type=int, metavar='일수')
    a = ap.parse_args()
    now = datetime.now(KST); tag = now.strftime('[%m/%d %H:%M]')
    if not KEY:
        print(tag, '❌ DART_API_KEY 없음 (. ~/.env_secrets)'); sys.exit(1)
    codes, names = watch_codes()
    try:
        corp = corp_map(codes)
    except Exception as e:
        print(tag, '❌ 고유번호 받기 실패:', str(e)[:200]); sys.exit(1)
    end = now.strftime('%Y%m%d')

    if a.probe:
        items, bad = collect(codes, names, corp, (now - timedelta(days=a.probe)).strftime('%Y%m%d'), end)
        hot = [x for x in items if x['kind']]
        print('%d종목 · 최근 %d일 %d건 (바로 알림 %d · 저녁 묶음 %d) · 실패 %d종목' % (len([c for c in codes if corp.get(c)]), a.probe, len(items), len(hot), len(items) - len(hot), len(bad)))
        no = [names.get(c, c) for c in codes if not corp.get(c)]
        if no:
            print('DART에 없는 코드(ETF 등):', ', '.join(no))
        for x in hot:
            x['probe'] = True                   # 화면만 — 초안 파일 안 씀
            x['details'] = details(x)
            print('%s %s %s [%s] %s' % (x['date'][4:], x['icon'], x['name'], x['kind'], x['title']))
            for d in x['details']:
                print('       ·', d)
        cnt = {}
        for x in items:
            if not x['kind']:
                cnt[x['title']] = cnt.get(x['title'], 0) + 1
        print('── 저녁 묶음으로 가는 것')
        for t, n in sorted(cnt.items(), key=lambda z: -z[1]):
            print('  %d건 %s' % (n, t))
        return

    st = read_json(STATE_FILE, {})
    seen = st.get('seen') or {}                 # 접수번호 → 접수일
    known = set(st.get('codes') or [])          # 전에도 보던 종목
    quiet = st.get('quiet') or []               # 저녁에 묶어 보낼 것
    log = st.get('log') or []                   # csv에 쌓을 것
    items, bad = collect(codes, names, corp, (now - timedelta(days=LOOKBACK)).strftime('%Y%m%d'), end)
    sent = fail = first = 0
    for x in items:
        if x['no'] in seen:
            continue
        x['seen'] = now.strftime('%Y-%m-%d %H:%M')
        if x['code'] not in known:              # 처음 보는 종목 — 이미 나온 공시는 알리지 않음
            seen[x['no']] = x['date']; first += 1
            continue
        if not x['kind']:
            seen[x['no']] = x['date']; quiet.append({k: x[k] for k in ('name', 'title', 'by', 'no')})
            continue
        x['details'] = details(x)
        if send_dm(message(x)):
            seen[x['no']] = x['date']; sent += 1
            log.append({k: x[k] for k in ('no', 'date', 'code', 'name', 'kind', 'title', 'details', 'seen')})
            time.sleep(0.4)
        else:
            fail += 1
    n_corp = len([c for c in codes if corp.get(c)])
    if n_corp and len(bad) >= min(4, n_corp) and not items:   # DART 점검·한도 초과 — 기록을 안 써서 헬스체크가 「오래됨」으로 잡게 함
        print('%s ❌ 조회 실패(%d종목) — 다음 번에 다시' % (tag, len(bad))); sys.exit(1)
    known = (known | {c for c in codes if c not in bad}) & set(codes)

    if a.digest:
        if quiet:
            g = {}
            for q in quiet:
                g.setdefault(q['name'], {}).setdefault(q['title'], 0)
                g[q['name']][q['title']] += 1
            lines = ['🗂 <b>오늘 그 밖의 공시</b> %d건' % len(quiet)]
            for n, ts in g.items():
                lines.append('<b>%s</b> %s' % (html.escape(n), ' · '.join(html.escape(t) + (' %d건' % c if c > 1 else '') for t, c in ts.items())))
            text, more = '', 0                 # 텔레그램 한 글 4,096자 — 줄 단위로 자름(태그가 깨지지 않게)
            for ln in lines:
                if len(text) + len(ln) < 3800:
                    text += ln + '\n'
                else:
                    more += 1
            if send_dm(text + ('… 외 %d종목' % more if more else '')):
                quiet = []
        if log and save_log(log):
            log = []
    cut = (now - timedelta(days=KEEP_DAYS)).strftime('%Y%m%d')
    seen = {k: v for k, v in seen.items() if v >= cut}
    ok = not bad
    prev_ok = st.get('last_ok')
    write_json(STATE_FILE, {'updated': now.strftime('%Y-%m-%d %H:%M'), 'date': now.strftime('%Y-%m-%d'), 'last_ok': now.strftime('%Y-%m-%d %H:%M') if ok else prev_ok,
                            'codes': sorted(known), 'seen': seen, 'quiet': quiet, 'log': log})
    try:                                        # (172) 실적 초안 — 여기서 실패해도 위 알림·기록은 이미 끝남
        if a.digest:
            if not os.path.exists(os.path.join(PRIV, ED.DRAFT)):
                backfill(codes, names, corp, now)
            ED.build()
        if a.digest or any(x.get('draft') for x in items):
            push_live('실적 초안')
    except Exception as e:
        print('  ⚠ 실적 초안:', repr(e)[:300])
    if a.digest:                                # (178) 실적 발표일(일정표) — 실패해도 위는 이미 끝남
        try:
            import fetch_earnings_dates
            fetch_earnings_dates.run()
        except Exception as e:
            print('  ⚠ 실적 발표일:', repr(e)[:300])
    if sent or fail or first or bad or a.digest:
        print('%s %d종목 · 보냄 %d · 저녁 묶음 대기 %d%s%s%s' % (tag, len([c for c in codes if corp.get(c)]), sent, len(quiet), ' · 처음 본 것 %d(알림 안 함)' % first if first else '', ' · 발송 실패 %d' % fail if fail else '', ' · 조회 실패 %d종목' % len(bad) if bad else ''))


if __name__ == '__main__':
    main()
