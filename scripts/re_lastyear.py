"""(175) 지난해 실거래를 통째로 다시 받기 — 매달 2일 01:30 크론.

왜: 매일 수집(05:30·06:20)은 올해 치만 다시 받는다. 해가 바뀐 뒤 늦게 신고되거나 고쳐진 거래는 안 들어온다
    (175: 2025년 아파트를 다시 받으니 42.0만 → 45.0만 건).
무엇: 아파트 → 오피스텔·상업 → 토지·단독·상업(큰 지도용) 순서로 --year 지난해. 구·연도마다 통째 교체라 여러 번 돌려도 중복 없음.
      한 구라도 실패하면 그 구는 옛 자료 그대로 두고 봇3으로 알림. 다 되면 ~/sf_state/re_lastyear.json (헬스체크가 봄).
손으로: python3 -u scripts/re_lastyear.py [연도]
"""
import json, os, subprocess, sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.expanduser('~/sf_state/re_lastyear.json')
JOBS = [('아파트', 'fetch_realestate.py'), ('오피스텔·상업', 'fetch_offi_comm.py'), ('토지·단독·상업(지도)', 'fetch_re_extra.py')]
BAD = ('⚠️', '❌', 'Traceback', '⏭')


def run(name, script, year):
    """한 스크립트 실행 → 문제 줄 목록 (비었으면 정상)"""
    print(f'━━ {name} {year} ━━ {datetime.now():%H:%M:%S}', flush=True)
    p = subprocess.Popen([sys.executable, '-u', os.path.join(HERE, script), '--year', str(year)],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace')
    bad, done = [], False
    for line in p.stdout:                       # 한 줄씩 — 메모리에 안 쌓음
        if any(b in line for b in BAD): bad.append(line.strip()[:150])
        if line.startswith('✅'): done = True
        if '...' not in line: print(line, end='', flush=True)   # 달마다 찍는 진행 줄은 뺌
    rc = p.wait()
    if rc or not done: bad.append(f'끝까지 못 감(종료 코드 {rc})')
    return bad


def main():
    now = datetime.now()
    year = int(sys.argv[1]) if len(sys.argv) > 1 else now.year - 1
    print(f'━━━ 지난해 실거래 다시 받기 {now:%Y-%m-%d %H:%M} ({year}년)', flush=True)   # (181) 날짜 = due_check.py가 봄
    probs = {n: b for n, s in JOBS for b in [run(n, s, year)] if b}
    if probs:
        import html
        from telegram_helper import send_dm_admin as send_dm   # (184) 관리 알림 = 봇3
        send_dm(f'⚠️ {year}년 실거래 다시 받기 — 일부 실패(그 부분은 옛 자료 그대로)\n'
                + '\n'.join(f'· {n}: {html.escape(b[0], quote=False)}' + (f' 외 {len(b)-1}건' if len(b) > 1 else '') for n, b in probs.items()))
        print('⚠️ 일부 실패', probs); sys.exit(1)
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE + '.tmp', 'w', encoding='utf-8') as f:
        json.dump({'updated': f'{now:%Y-%m-%d}', 'year': year}, f)
    os.replace(STATE + '.tmp', STATE)
    print(f'✅ {year}년 다시 받기 끝 {datetime.now():%H:%M:%S}')


if __name__ == '__main__':
    main()
