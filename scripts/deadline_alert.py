#!/usr/bin/env python3
"""
다가오는 날짜 알림 (172) — 증권 수수료 우대 종료 · 카드 실적 마감/해지 가능 · 통신 약정 끝 → 봇1 DM
====================================================================================================
- 자료 = 새벽 04:40 Firestore 백업(backup_firestore.py, VM 안에만 있음)의 세 칸. 새로 접속하지 않음.
  이름·날짜만 씀(사용자 172 허락) — 금액·수수료율·전화번호·계좌 끝자리·메모는 안 꺼냄. 규칙은 /sf-deadlines.js.
- 끝나는 날짜(우대·약정·실적 마감): 7일 전 + 하루 전. 가능해지는 날짜(카드 해지 가능·의무유지 끝 등): 그날(놓치면 3일 안까지).
- 같은 것은 한 번만(~/sf_state/deadline_alert.json). 보낼 게 없으면 조용함.
- 이 로그는 /api/vm/log로 보이므로 이름은 안 찍고 개수만 찍음.

  python3 scripts/deadline_alert.py          # 매일 09:00 tax_reminder.py가 끝에 부름(따로 크론 없음)
  python3 scripts/deadline_alert.py --count  # 보내지 않고 개수만
"""
import os, sys, re, json, glob, html, subprocess, datetime
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from telegram_helper import send_dm

KST = datetime.timezone(datetime.timedelta(hours=9))
BACKUP = os.path.expanduser(os.environ.get('SF_FB_BACKUP', '~/backups/firestore'))
STATE = os.path.expanduser(os.environ.get('SF_STATE_DIR', '~/sf_state'))
FILE = os.path.join(STATE, 'deadline_alert.json')
WD = '월화수목금토일'


def stage(x):
    """지금 보낼 단계. 없으면 None"""
    d = x['d']
    if x['end']:
        return '1' if 0 <= d <= 1 else '7' if 1 < d <= 7 else None
    return '0' if -3 <= d <= 0 else None


def when(x):
    dt = datetime.date.fromisoformat(x['date'])
    s = '%d/%d(%s)' % (dt.month, dt.day, WD[dt.weekday()])
    return s + (' · 오늘' if x['d'] == 0 else ' · 내일' if x['d'] == 1 else ' · %d일 남음' % x['d'] if x['d'] > 0 else ' · %d일 지남' % -x['d'])


def main():
    now = datetime.datetime.now(KST); today = os.environ.get('SF_TODAY') or now.strftime('%Y-%m-%d'); tag = '[%s %s]' % (today, now.strftime('%H:%M'))
    files = sorted(f for f in glob.glob(os.path.join(BACKUP, 'calc_data_*.json')) if re.search(r'calc_data_\d{4}-\d{2}-\d{2}\.json$', f))
    if not files:
        print(tag, '❌ 백업 파일 없음'); sys.exit(1)
    r = subprocess.run(['node', os.path.join(HERE, 'deadline_calc.js'), files[-1], today, os.path.join(HERE, '..')], capture_output=True, text=True, timeout=60)
    if r.returncode or not r.stdout:
        print(tag, '❌ 날짜 뽑기 실패 (node %s)' % r.returncode); sys.exit(1)      # 오류 글에 기록 내용이 섞일 수 있어 안 찍음
    items = json.loads(r.stdout)['items']
    try:
        with open(FILE, encoding='utf-8') as f:
            st = json.load(f)
    except Exception:
        st = {}
    sent = st.get('sent') or {}
    todo = []
    for x in items:
        s = stage(x)
        k = '|'.join([x['src'], x['name'], x['what'], x['date'], s or ''])
        if s and k not in sent:
            todo.append((k, x))
    age = (datetime.date.fromisoformat(today) - datetime.date.fromisoformat(files[-1][-15:-5])).days
    note = '%s 날짜 %d개 · 앞으로 30일 안 %d개 · 보낼 것 %d개%s' % (tag, len(items), sum(1 for x in items if 0 <= x['d'] <= 30), len(todo), ' · ⚠ 백업이 %d일 전 것' % age if age > 1 else '')
    if '--count' in sys.argv:
        print(note, '· 저장 있는 칸 %d/3' % len({x['src'] for x in items})); return
    ok = True
    if todo:
        L = ['⏰ <b>다가오는 날짜</b>']
        for _, x in todo:
            L.append('%s <b>%s</b> %s\n   %s' % ({'증권 수수료': '🏦', '카드': '💳', '통신': '📱'}.get(x['src'], '·'), html.escape(x['name']), html.escape(x['what']), when(x)))
        ok = bool(send_dm('\n'.join(L)[:4000]))
        if ok:
            for k, x in todo:
                sent[k] = x['date']
    cut = (datetime.date.fromisoformat(today) - datetime.timedelta(days=40)).isoformat()
    os.makedirs(STATE, exist_ok=True)
    with open(FILE + '.tmp', 'w', encoding='utf-8') as f:
        json.dump({'updated': '%s %s' % (today, now.strftime('%H:%M')), 'sent': {k: v for k, v in sent.items() if v >= cut}}, f, ensure_ascii=False)
    os.chmod(FILE + '.tmp', 0o600); os.replace(FILE + '.tmp', FILE)
    print(note + ('' if ok else ' · ❌ 발송 실패(내일 다시)'))
    if not ok:
        sys.exit(1)


if __name__ == '__main__':
    main()
