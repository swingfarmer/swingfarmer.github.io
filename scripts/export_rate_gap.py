"""(170 매크로분석 011 요청 ③) 한미 금리차 일별 → data/macro/kr_us_rate_gap.csv (공개 — 공개 파일 두 개로 계산, 외부 호출 없음)
  한국: data/bond/ktb_curve.json (ECOS 국고 3·10년·기준금리, 평일 18:10 export_ktb.py)
  미국: data/bond/ust_curve.json (재무부 par yield 2·10년, 매일 07:10 fetch_ust.py — 미국 장 날짜)
같은 날짜끼리만 맞춤(미국 날짜 D = 미국 장 D 종가, 한국 D = 한국 장 D). 한미 정책금리 차(한은 − 연준)는 월별 macro_monthly(ECOS)에서.
export_ktb.py 끝에서 불림(크론 따로 없음). 손으로: python3 scripts/export_rate_gap.py [--test]"""
import json, os, sys, csv, io
D = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KTB = os.path.join(D, 'data/bond/ktb_curve.json')
UST = os.path.join(D, 'data/bond/ust_curve.json')
OUT = os.path.join(D, 'data/macro/kr_us_rate_gap.csv')
COLS = ['일자', '한국_국고10년', '미국_국채10년', '차_10년', '한국_국고3년', '미국_국채2년', '차_2·3년', '한국_기준금리']


def main(test=False):
    k = json.load(open(KTB, encoding='utf-8')); u = json.load(open(UST, encoding='utf-8'))
    kc = ['일자'] + k['tenors'] + k['extra']; uc = ['일자'] + u['tenors']
    kr = {r[0]: dict(zip(kc, r)) for r in k['rows']}
    us = {r[0]: dict(zip(uc, r)) for r in u['rows']}
    out = []
    for d in sorted(set(kr) & set(us)):
        a, b = kr[d], us[d]
        k10, u10, k3, u2 = a.get('10Y'), b.get('10Y'), a.get('3Y'), b.get('2Y')
        if k10 is None or u10 is None:
            continue
        out.append([d, k10, u10, round(k10 - u10, 3), k3, u2, round(k3 - u2, 3) if k3 is not None and u2 is not None else '', a.get('기준금리')])
    if len(out) < 50:
        print(f'❌ 겹치는 날 {len(out)}일 — 저장 안 함'); return 1
    last = out[-1]
    print(f'한미 금리차: {len(out)}일 {out[0][0]} ~ {last[0]} · 최근 10년 {last[1]} − {last[2]} = {last[3]:+.3f}%p')
    if test:
        return 0
    s = io.StringIO(); w = csv.writer(s, lineterminator='\n'); w.writerow(COLS); w.writerows(out)
    text = s.getvalue()
    old = open(OUT, encoding='utf-8-sig').read() if os.path.exists(OUT) else ''
    # 같아도 다시 씀(파일 시각 = 헬스체크 「오늘 돌았나」), 내용이 같으면 git엔 안 잡힘
    print('내용 같음(새 날 없음)' if old == text else '새 줄 있음')
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    open(OUT + '.tmp', 'w', encoding='utf-8-sig', newline='').write(text); os.replace(OUT + '.tmp', OUT)
    print('💾 data/macro/kr_us_rate_gap.csv')
    return 0


if __name__ == '__main__':
    sys.exit(main('--test' in sys.argv))
