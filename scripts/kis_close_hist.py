"""(165) 종목 여러 개의 과거 일별 종가를 KIS 일봉(J = KRX)으로 한 번 받아 sf-private csv 한 파일로 올림.
첫 쓰임: HDC아이파크 001 요청 — 현산(294870)·HDC(012630) 2018-06-12 ~ 2022-11-22 → data/hdc-ipark/price_hist.csv

  python3 scripts/kis_close_hist.py --codes 294870:현산,012630:HDC --from 2018-06-12 --to 2022-11-22 --out data/hdc-ipark/price_hist.csv
  (--dry = 저장·push 없이 확인만)

- 종가 = KIS J 일봉 stck_clpr, 원주가(FID_ORG_ADJ_PRC=1). 지난 날 J 일봉 종가 = 15:30 공식 종가(150 규칙). 수정주가(0)도 같이 받아 다른 날 수를 찍음.
- 확인: ① 사슬 — 그날 종가 − 전일대비 = 전날 종가(전 기간, 끊긴 날은 찍기만 — 권리락 날은 기준가가 바뀌어 원래 끊김) ② 겹침 — 끝 날짜 다음 3거래일을
  sf-private data/flow/<코드>.csv 종가와 대조(flow 파일이 있을 때) ③ 종목마다 같은 날짜인지. ②③이 틀리면 저장 안 함.
- 출력은 개수·날짜·첫/끝 종가만(키 안 찍힘 — 채팅에 붙여도 됨). 칸: 일자,<이름>_종가,... UTF-8 BOM, CRLF.
"""
import os, sys, csv, json, time, argparse, subprocess, urllib.request
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def load_env():
    f = os.path.expanduser('~/.env_secrets')
    if os.path.exists(f):
        for line in open(f):
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            if line.startswith('export '):
                line = line[7:]
            if '=' in line:
                k, v = line.split('=', 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


load_env()
KEY = os.environ.get('KIS_APP_KEY', '')
SECRET = os.environ.get('KIS_APP_SECRET', '')
BASE = os.environ.get('KIS_BASE_URL', 'https://openapi.koreainvestment.com:9443')
PRIV = os.path.expanduser(os.environ.get('SF_PRIV', '~/sf-private'))
DELAY = float(os.environ.get("KIS_DELAY", "0.3"))


def chart(token, code, d1, d2, adj):
    url = (f'{BASE}/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice'
           f'?FID_COND_MRKT_DIV_CODE=J&FID_INPUT_ISCD={code}&FID_INPUT_DATE_1={d1}&FID_INPUT_DATE_2={d2}'
           f'&FID_PERIOD_DIV_CODE=D&FID_ORG_ADJ_PRC={adj}')
    req = urllib.request.Request(url, headers={
        'Content-Type': 'application/json; charset=UTF-8', 'authorization': f'Bearer {token}',
        'appkey': KEY, 'appsecret': SECRET, 'tr_id': 'FHKST03010100'})
    for t in range(3):
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                d = json.loads(r.read().decode('utf-8'))
            if d.get('rt_cd') == '0':
                return d.get('output2') or []
            msg = f"{d.get('msg_cd')} {d.get('msg1')}"
        except Exception as e:
            msg = str(e)[:120]
        print(f'  ⚠ {code} {d1}~{d2} 실패({t + 1}/3): {msg}')
        time.sleep(2)
    sys.exit(f'❌ {code} 받기 실패 — 저장 안 함')


def fetch(token, code, d1, d2, adj):
    """KIS는 한 번에 최근 100개 → 끝 날짜를 앞으로 옮겨 가며. 반환 {날짜: (종가, 전일대비)}"""
    out, end = {}, d2
    for _ in range(200):
        rows = chart(token, code, d1.strftime('%Y%m%d'), end.strftime('%Y%m%d'), adj)
        time.sleep(DELAY)
        got = []
        for it in rows:
            ds, c = it.get('stck_bsop_date', ''), it.get('stck_clpr', '')
            if not ds or not c or c == '0':
                continue
            dt = datetime.strptime(ds, '%Y%m%d').date()
            if d1 <= dt <= d2:
                sign = it.get('prdy_vrss_sign', '3')
                v = abs(int(it.get('prdy_vrss', 0) or 0))
                out[dt] = (int(c), -v if sign in ('4', '5') else v)
                got.append(dt)
        if not got:
            break
        oldest = min(got)
        if oldest <= d1:
            break
        end = oldest - timedelta(days=1)
    return out


def flow_close(code):
    p = os.path.join(PRIV, 'data/flow', f'{code}.csv')
    if not os.path.exists(p):
        return {}
    return {datetime.strptime(r['일자'], '%Y-%m-%d').date(): int(float(r['종가']))
            for r in csv.DictReader(open(p, encoding='utf-8-sig')) if r.get('종가')}


def git(*a):
    return subprocess.run(['git', '-C', PRIV] + list(a), capture_output=True, text=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--codes', required=True)   # 294870:현산,012630:HDC
    ap.add_argument('--from', dest='d1', required=True)
    ap.add_argument('--to', dest='d2', required=True)
    ap.add_argument('--out', required=True)      # sf-private 안 경로
    ap.add_argument('--dry', action='store_true')
    a = ap.parse_args()
    codes = [c.split(':') for c in a.codes.split(',')]
    d1, d2 = date.fromisoformat(a.d1), date.fromisoformat(a.d2)
    import kis_token
    token = kis_token.issue_token(BASE, KEY, SECRET)
    data, bad = {}, []
    for code, name in codes:
        raw = fetch(token, code, d1, d2 + timedelta(days=10), 1)      # 원주가 + 겹침 확인용 10일 더
        adjd = fetch(token, code, d1, d2, 0)                          # 수정주가 — 다른 날 수만 봄
        ds = sorted(raw)
        # ① 사슬
        brk = [d for p, d in zip(ds, ds[1:]) if raw[d][0] - raw[d][1] != raw[p][0]]
        # ② 겹침
        fl = flow_close(code)
        ov = [d for d in ds if d > d2][:3]
        ovbad = [d for d in ov if d in fl and fl[d] != raw[d][0]]
        ovn = sum(1 for d in ov if d in fl)
        diff_adj = sum(1 for d in adjd if d in raw and adjd[d][0] != raw[d][0])
        keep = {d: raw[d][0] for d in ds if d <= d2}
        k = sorted(keep)
        print(f'{name}({code}): {len(keep)}일 {k[0] if k else "-"} {keep.get(k[0]) if k else ""} → {k[-1] if k else "-"} {keep.get(k[-1]) if k else ""}'
              f' · 사슬 끊김 {len(brk)} · flow 겹침 {ovn}일 중 다름 {len(ovbad)} · 수정주가와 다른 날 {diff_adj}')
        for d in brk[:10]:
            print(f'    사슬 끊김 {d}: 종가 {raw[d][0]} 전일대비 {raw[d][1]} / 전날 종가 {raw[ds[ds.index(d) - 1]][0]}')
        for d in ovbad:
            print(f'    겹침 다름 {d}: KIS {raw[d][0]} / flow {fl[d]}')
        if ovbad or not keep:
            bad.append(name)
        data[name] = keep
    dates = [sorted(v) for v in data.values()]
    if any(x != dates[0] for x in dates):
        print('⚠ 종목끼리 날짜 목록이 다름:', [len(x) for x in dates]); bad.append('날짜')
    if bad:
        sys.exit(f'❌ 확인 실패({", ".join(bad)}) — 저장 안 함. 이 출력을 채팅에 붙여 줘')
    if a.dry:
        print('(--dry) 확인 통과 — 저장 안 함'); return
    r = __import__('priv_git').pull_rebase(git)
    if r.returncode:
        sys.exit('❌ sf-private 받기 실패: ' + r.stderr.strip()[-200:])
    path = os.path.join(PRIV, a.out)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    names = [n for _, n in codes]
    with open(path, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f, lineterminator='\r\n')
        w.writerow(['일자'] + [f'{n}_종가' for n in names])
        for d in dates[0]:
            w.writerow([d.isoformat()] + [data[n][d] for n in names])
    git('add', a.out)
    r = git('commit', '-q', '-m', f'{a.out} — KIS J 일봉 원주가 종가 {d1}~{d2} (kis_close_hist.py)')
    if r.returncode:
        print('바뀐 것 없음'); return
    r = git('push', '-q', 'origin', 'HEAD:main')
    if r.returncode:
        r2 = __import__('priv_git').pull_rebase(git)
        r = git('push', '-q', 'origin', 'HEAD:main') if not r2.returncode else r2
    print('✅ 저장·push 완료' if not r.returncode else '❌ push 실패: ' + r.stderr.strip()[-200:])


if __name__ == '__main__':
    main()
