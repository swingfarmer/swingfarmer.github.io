"""(165 매크로분석 011 요청) 국제수지 「민간 달러 순유입」 표 자동 갱신 — 한국은행 ECOS 301Y013(2.5.1.1 국제수지, 월, 백만달러)
sf-private data/macro/bop_flow_monthly.csv(억달러)의 금융·경상 칸을 ECOS 최신값(개정 반영)으로 채우고, 새 달이 나오면 줄을 더하고,
기본순유입·기타포함순유입을 README 식으로 다시 계산. 비고 칸은 손대지 않음(새 달은 빈칸). 바뀐 게 있을 때만 commit·push.

  python3 scripts/fetch_bop.py            # 크론: 매월 5~15일 평일 09:20 (한은 「○월 국제수지(잠정)」 = 보통 둘째 주 08:00)
  python3 scripts/fetch_bop.py --dry      # 받기·비교만(저장 안 함)
  python3 scripts/fetch_bop.py --from 2020-01   # 앞 달까지 넓혀 채움(한 번)
API 키: ~/.env_secrets ECOS_API_KEY (주소에 키가 들어가 주소는 출력 안 함 — 출력은 채팅에 붙여도 됨)
"""
import os, sys, csv, json, io, argparse, subprocess, urllib.request, urllib.parse
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
KEY = os.environ.get('ECOS_API_KEY', '')
BASE = os.environ.get('ECOS_BASE', 'https://ecos.bok.or.kr/api/')
PRIV = os.path.expanduser(os.environ.get('SF_PRIV', '~/sf-private'))
REL = 'data/macro/bop_flow_monthly.csv'
STAT = '301Y013'
# csv 칸 → ECOS 항목 코드 (165 bop_probe로 2026-10 값 대조: 10칸 모두 csv와 같음, 기타투자_부채만 −69.2 vs −69.3 개정)
CODES = {
    '경상수지': '000000', '금융계정_순자산': 'BOPF00000000',
    '직접_내국인해외': 'BOPF11000000', '직접_외국인국내': 'BOPF12000000',
    '증권_내국인해외': 'BOPF21000000', '증권_내국인해외_주식': 'BOPF21100000',
    '증권_외국인국내': 'BOPF22000000', '증권_외국인국내_주식': 'BOPF22100000',
    '기타투자_자산': 'BOPF41000000', '기타투자_부채': 'BOPF42000000',
}
RESERVE_NAME = '준비자산'   # 코드는 이름으로 찾음(probe 60줄 밖)
COLS = ['월', '경상수지', '금융계정_순자산', '직접_내국인해외', '직접_외국인국내', '증권_내국인해외', '증권_내국인해외_주식', '증권_외국인국내',
        '증권_외국인국내_주식', '기타투자_자산', '기타투자_부채', '준비자산', '기본순유입', '기타포함순유입', '비고']


def call(*parts):
    url = BASE + '/'.join([parts[0], KEY, 'json', 'kr'] + [urllib.parse.quote(str(p)) for p in parts[1:]])
    for t in range(3):
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                j = json.loads(r.read().decode('utf-8'))
            body = j.get(parts[0]) or {}
            if body:
                return body.get('row', [])
            res = j.get('RESULT') or {}
            if res.get('CODE') == 'INFO-200':      # 해당 자료 없음
                return []
            print('  ⚠', res.get('CODE'), res.get('MESSAGE'))
        except Exception as e:
            print('  ⚠ 호출 실패:', type(e).__name__)
    sys.exit('❌ ECOS 받기 실패 — 저장 안 함')


def f1(x):
    return '' if x is None else f'{x:.1f}'


def num(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def git(*a):
    return subprocess.run(['git', '-C', PRIV] + list(a), capture_output=True, text=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry', action='store_true')
    ap.add_argument('--from', dest='frm')
    a = ap.parse_args()
    if not KEY:
        sys.exit('❌ ECOS_API_KEY 없음 — 먼저 . ~/.env_secrets')
    if not a.dry:
        r = __import__('priv_git').pull_rebase(git)
        if r.returncode:
            sys.exit('❌ sf-private 받기 실패: ' + r.stderr.strip()[-200:])
    path = os.path.join(PRIV, REL)
    raw = open(path, 'rb').read().decode('utf-8-sig')
    nl = '\r\n' if '\r\n' in raw else '\n'
    old = list(csv.DictReader(io.StringIO(raw)))
    assert list(old[0].keys()) == COLS, '칸 구성이 바뀜 — 스크립트 COLS 확인'
    rows = {r['월']: dict(r) for r in old}
    start = (a.frm or min(rows)).replace('-', '')
    end = date.today().strftime('%Y%m')
    # 준비자산 코드 찾기
    items = call('StatisticItemList', 1, 1000, STAT)
    rc = [i['ITEM_CODE'] for i in items if (i.get('ITEM_NAME') or '').strip() == RESERVE_NAME]
    codes = dict(CODES)
    if rc:
        codes['준비자산'] = rc[0]
    else:
        print('  ⚠ 준비자산 항목을 못 찾음 — 그 칸은 그대로 둠')
    got = {}
    for col, code in codes.items():
        for g in call('StatisticSearch', 1, 1000, STAT, 'M', start, end, code):
            v = num(g.get('DATA_VALUE'))
            if v is not None:
                m = g['TIME'][:4] + '-' + g['TIME'][4:6]
                got.setdefault(m, {})[col] = round(v / 100, 1)     # 백만달러 → 억달러
    if not got:
        sys.exit('❌ ECOS에서 받은 값 없음 — 저장 안 함')
    ch, new, filled = [], [], 0
    for m in sorted(got):
        if len(got[m]) < len(CODES):        # 그 달 일부 항목만 나온 상태면 건너뜀
            print(f'  {m}: 항목 {len(got[m])}/{len(CODES)}개만 있어 건너뜀')
            continue
        if m not in rows:
            rows[m] = {c: '' for c in COLS}; rows[m]['월'] = m; new.append(m)
        r = rows[m]
        for col, v in got[m].items():
            o = num(r[col])
            if o is None:
                filled += 1 if m not in new else 0
            elif abs(o - v) >= 0.05:
                ch.append(f'{m} {col} {o} → {v}')
            r[col] = f1(v)
        g = lambda c: num(r[c]) or 0.0
        base = g('경상수지') - g('직접_내국인해외') + g('직접_외국인국내') - g('증권_내국인해외') + g('증권_외국인국내')
        b0, e0 = num(r['기본순유입']), num(r['기타포함순유입'])
        r['기본순유입'] = f1(base)
        r['기타포함순유입'] = f1(base - g('기타투자_자산') + g('기타투자_부채'))
        if b0 is not None and abs(b0 - base) >= 0.05:
            ch.append(f'{m} 기본순유입 {b0} → {r["기본순유입"]}')
        if e0 is not None and abs(e0 - num(r['기타포함순유입'])) >= 0.05:
            ch.append(f'{m} 기타포함순유입 {e0} → {r["기타포함순유입"]}')
    ms = sorted(rows)
    print(f'ECOS {STAT}: {min(got)} ~ {max(got)} · 표 {ms[0]} ~ {ms[-1]} {len(ms)}달 · 새 달 {new or "없음"} · 빈칸 채움 {filled}칸 · 값 바뀜 {len(ch)}건')
    for c in ch[:40]:
        print('   ', c)
    for m in new:
        r = rows[m]
        print(f'  🆕 {m}: 경상 {r["경상수지"]} · 기본순유입 {r["기본순유입"]} · 외국인 국내주식 {r["증권_외국인국내_주식"]} · 내국인 해외주식 {r["증권_내국인해외_주식"]} · 기타투자_자산 {r["기타투자_자산"]}')
    out = io.StringIO()
    w = csv.DictWriter(out, COLS, lineterminator=nl)
    w.writeheader()
    for m in ms:
        w.writerow(rows[m])
    text = out.getvalue()
    if text == raw:
        print('바뀐 것 없음'); return
    if a.dry:
        print('(--dry) 저장 안 함'); return
    open(path, 'w', encoding='utf-8-sig', newline='').write(text)
    git('add', REL)
    msg = f'{REL} — ECOS 국제수지 갱신(fetch_bop.py): 새 달 {",".join(new) or "없음"} · 빈칸 {filled} · 바뀜 {len(ch)}'
    r = git('commit', '-q', '-m', msg)
    if r.returncode:
        print('커밋할 것 없음'); return
    r = git('push', '-q', 'origin', 'HEAD:main')
    if r.returncode:
        r2 = __import__('priv_git').pull_rebase(git)
        r = git('push', '-q', 'origin', 'HEAD:main') if not r2.returncode else r2
    print('✅ 저장·push 완료' if not r.returncode else '❌ push 실패: ' + r.stderr.strip()[-200:])


if __name__ == '__main__':
    main()
