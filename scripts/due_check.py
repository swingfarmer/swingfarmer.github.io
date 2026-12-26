#!/usr/bin/env python3
"""
날짜 걸린 확인 대신 보기 (181) — [봇3] 「언제 뒤, 어느 로그에, 어떤 글자가 나와야 정상」을 VM이 보고 한 줄씩 DM
==========================================================================================================
- 따로 크론 없음: 매일 09:00 tax_reminder.py 끝 + 21:30 healthcheck.py 끝에서 부름(헬스체크가 이 스크립트의 죽음도 알림).
- 목록 = ~/sf-private/handoff/check_list.json {"items": [...]}. 칸:
    id      겹치지 않는 이름            what   DM에 나갈 말
    after   "2026-12-24 05:50" — 이 시각이 지나야 봄(작업이 끝날 여유를 두고 적음)
    ── 로그 보기 ──
    log     로그 이름(cron = ~/cron.log, 그 밖 ~/logs/<이름>.log)
    head    실행마다 한 번 찍히는 줄(정규식). 날짜 자리에 {d}(2026-12-24) 또는 {md}(12/24)가 꼭 있어야 함
            → 그 날짜가 after 날짜(day가 있으면 그날, +shift일) 이후인 실행 덩어리만 봄 = 옛 로그의 ✅에 안 걸림
    tail    true면 head가 실행의 「끝 줄」(dart_alert처럼). 없으면 「첫 줄」
    day     도는 날이 after 날짜와 다를 때(밤에 돈 것을 다음 날 아침에 볼 때) "2026-12-25"
    lines   덩어리에서 head 쪽 N줄만 봄(여러 작업이 같이 쓰는 로그의 한 줄짜리)
    shift   로그에 찍히는 날짜가 도는 날과 다를 때(내일 일정 = 1)
    ── 파일 보기 ──
    file    ~/… 경로. ok 글자에 날짜·분기가 들어 있어야 함({d}{md} = after 날짜로 바뀜)
    ── 같이 ──
    ok      [정규식…] 전부 있어야 ✅      bad  [정규식…] 하나라도 있으면 ❌ (Traceback은 늘 봄 — 여러 작업이 섞이는 cron 로그만 뺌)
    eye     눈으로 볼 것 — 로그를 안 보고 「볼 차례」로만 한 번 알림
- 결과 ✅ = 한 번 알리고 끝. ❌ = 바뀐 때만 알리고 7일 동안 다시 봄(늦게 정상이면 ✅로 다시 알림). 로그·글자가 없어도 ❌.
- 정기 갱신 목록(handoff/update_list.json manual)의 next가 된 것도 그날 아침 ⏰ 한 번(181) — 1·16일은 update_due.py가 09:10에 모아 보내므로 뺌.
  못 보낸 날이 있으면 사흘까지 다음 아침에 보냄. next를 바꾸면 새로 알림.
- 상태 ~/sf_state/due_check.json · 기록 ~/logs/due_check.log (/api/vm/log?name=due_check)

  python3 scripts/due_check.py           # 보고 DM
  python3 scripts/due_check.py --dry     # 화면만(DM·상태 저장 안 함)
  python3 scripts/due_check.py --lint    # 목록 형식 검사 + 로그 파일이 있는지
시험용: SF_NOW="2026-12-24 21:31" SF_PRIVATE_DIR SF_STATE_DIR SF_LOG_DIR SF_CRON_LOG
"""
import os, re, sys, json, html
from datetime import datetime, timedelta, timezone, date

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def env(k, d):
    return os.path.expanduser(os.environ.get(k, d))


LIST = os.path.join(env('SF_PRIVATE_DIR', '~/sf-private'), 'handoff', 'check_list.json')
STATE = os.path.join(env('SF_STATE_DIR', '~/sf_state'), 'due_check.json')
LOGS = env('SF_LOG_DIR', '~/logs')
CRON = env('SF_CRON_LOG', '~/cron.log')
KEEP = 7            # ❌를 다시 보는 날 수
TAIL = 5 * 1024 * 1024
D, MD = r'(?P<d>20\d\d-\d\d-\d\d)', r'(?P<md>\d\d/\d\d)'


def now_kst():
    s = os.environ.get('SF_NOW')
    return datetime.strptime(s, '%Y-%m-%d %H:%M') if s else datetime.now(timezone(timedelta(hours=9))).replace(tzinfo=None)


def when(x):
    return datetime.strptime(x['after'], '%Y-%m-%d %H:%M')


def run_day(x):
    d = date.fromisoformat(x['day']) if x.get('day') else when(x).date()
    return d + timedelta(days=x.get('shift', 0))


def log_path(name):
    return CRON if name == 'cron' else os.path.join(LOGS, name + '.log')


def read_tail(path):
    with open(path, 'rb') as f:
        f.seek(0, 2); n = f.tell(); f.seek(max(0, n - TAIL))
        return f.read().decode('utf-8', errors='replace')


def lint(x):
    """목록 한 줄의 잘못 (없으면 [])"""
    e = []
    if not x.get('id') or not x.get('what'): e.append('id·what 없음')
    try: when(x); run_day(x)
    except Exception: return e + ['after·day 형식(2026-12-24 05:50 / 2026-12-24)']
    if x.get('eye'): return e
    if bool(x.get('log')) == bool(x.get('file')): e.append('log·file 중 하나만')
    if not isinstance(x.get('ok'), list) or not x['ok']: e.append('ok 없음(목록이어야 함)')
    elif x.get('file') and not any(re.search(r'\{d\}|\{md\}|20\d\d', s) for s in x['ok']): e.append('file은 ok에 날짜·분기가 있어야 함')
    if x.get('log') and not re.search(r'\{d\}|\{md\}', x.get('head', '')): e.append('head에 {d} 또는 {md}가 없음 — 옛 로그에 걸림')
    try:
        for s in list(x.get('ok') or []) + list(x.get('bad') or []): re.compile(s.replace('{d}', '').replace('{md}', ''))
        re.compile(x.get('head', '').replace('{d}', D).replace('{md}', MD))
    except re.error as er: e.append('정규식 %s' % er)
    return e


def runs(text, x):
    """로그 글 → [(날짜, 그 실행의 줄들)] 오래된 것부터"""
    head = re.compile(x['head'].replace('{d}', D).replace('{md}', MD)); base = run_day(x)
    lines = text.splitlines(); marks = []
    for i, l in enumerate(lines):
        m = head.search(l)
        if not m: continue
        g = m.groupdict()
        try:
            if g.get('d'): d = date.fromisoformat(g['d'])
            else:                                   # 월/일만 찍히는 로그 — after와 가장 가까운 해로
                mm, dd = map(int, g['md'].split('/'))
                d = min((date(y, mm, dd) for y in (base.year - 1, base.year, base.year + 1)), key=lambda t: abs((t - base).days))
        except ValueError: continue
        marks.append((i, d))
    out = []
    for k, (i, d) in enumerate(marks):
        if x.get('tail'): a, b = (marks[k - 1][0] + 1 if k else 0), i + 1
        else: a, b = i, (marks[k + 1][0] if k + 1 < len(marks) else len(lines))
        n = x.get('lines')
        if n: a, b = (max(a, b - n), b) if x.get('tail') else (a, min(b, a + n))
        out.append((d, lines[a:b]))
    return out


def judge(x, text):
    """글 한 덩어리 → (정상?, 이유)"""
    d = run_day(x)
    f = lambda s: s.replace('{d}', d.isoformat()).replace('{md}', d.strftime('%m/%d'))
    for s in ([] if x.get('log') == 'cron' else ['Traceback']) + list(x.get('bad') or []):
        m = re.search('^.*(?:%s).*$' % f(s), text, re.M)
        if m: return False, '이상: ' + m.group(0).strip()[:120]
    miss = [s for s in x['ok'] if not re.search(f(s), text, re.M)]
    if miss: return False, '없음: ' + f(miss[0])[:80]
    m = re.search('^.*(?:%s).*$' % f(x['ok'][0]), text, re.M)
    return True, (m.group(0).strip()[:120] if m else '')


def check(x):
    if x.get('eye'): return 'eye', ''
    p = log_path(x['log']) if x.get('log') else os.path.expanduser(x['file'])
    if not os.path.isfile(p): return 'bad', '파일 없음: ' + os.path.basename(p)
    text = read_tail(p)
    if x.get('file'):
        ok, why = judge(x, text); return ('ok' if ok else 'bad'), why
    base = run_day(x)
    rs = [r for r in runs(text, x) if r[0] >= base]
    if not rs: return 'bad', '%s 뒤로 돈 기록이 없음 (%s)' % (base.isoformat(), os.path.basename(p))
    first = None
    for k, (d, ls) in enumerate(rs):
        ok, why = judge(x, '\n'.join(ls))
        if ok: return 'ok', why + (' — 첫 실행은 실패, 뒤 실행에서 정상' if k else '')
        first = first or why
    return 'bad', first


def due_today(now):
    """정기 갱신 목록에서 오늘(사흘 전까지) 할 때가 된 것 → [(상태 이름, 말, next)]"""
    if now.hour >= 12 or now.day in (1, 16): return []
    with open(os.path.join(os.path.dirname(LIST), 'update_list.json'), encoding='utf-8') as f: ms = json.load(f)['manual']
    out = []
    for m in ms:
        try: d = date.fromisoformat(m.get('next') or '')
        except ValueError: continue
        if 0 <= (now.date() - d).days <= 3: out.append(('due:' + m['id'], m['what'].split(' — ')[0][:70], m['next']))
    return out


def main():
    dry = '--dry' in sys.argv; now = now_kst()
    with open(LIST, encoding='utf-8') as f: items = json.load(f)['items']     # 못 읽으면 그대로 죽음 → 헬스체크가 DM
    errs = {(x.get('id') or '%d번째' % i): e for i, x in enumerate(items, 1) for e in [lint(x)] if e}
    ids = [x.get('id') for x in items]
    for i in {i for i in ids if ids.count(i) > 1}: errs.setdefault(i, []).append('id가 겹침')
    if '--lint' in sys.argv:
        for x in items:
            t = '' if x.get('eye') or not x.get('log') else ('' if os.path.isfile(log_path(x['log'])) else ' · 로그 아직 없음')
            print(x.get('after'), x.get('id'), '❌ ' + ', '.join(errs[x.get('id')]) if x.get('id') in errs else '형식 맞음' + t)
        sys.exit(1 if errs else 0)
    st = {}
    if os.path.isfile(STATE):
        with open(STATE, encoding='utf-8') as f: st = json.load(f).get('items', {})
    new, tell = dict(st), []
    for x in items:
        i = x.get('id') or '?'; o = st.get(i, {})
        if i in errs: r, why = 'bad', '목록이 잘못됨: ' + ', '.join(errs[i])
        else:
            if o.get('after') != x['after']: o = {}      # 날짜를 바꿔 다시 넣은 것 = 새로 봄
            if now < when(x) or o.get('r') in ('ok', 'eye'): continue
            if o.get('r') == 'bad' and now > when(x) + timedelta(days=KEEP): continue
            try: r, why = check(x)
            except Exception as e: r, why = 'bad', '보다가 실패 %s: %s' % (type(e).__name__, str(e)[:80])
        new[i] = {'r': r, 'why': why, 'after': x.get('after'), 'at': now.strftime('%Y-%m-%d %H:%M')}
        if o.get('r') != r: tell.append((r, x.get('what') or i, why))
    try: dues = due_today(now)
    except Exception as e:
        dues = []; tell.append(('bad', '정기 갱신 목록(update_list.json)을 못 읽음', type(e).__name__))
    for i, w, nx in dues:
        if st.get(i, {}).get('after') == nx: continue
        new[i] = {'r': 'due', 'why': '', 'after': nx, 'at': now.strftime('%Y-%m-%d %H:%M')}; tell.append(('due', w, ''))
    icon = {'ok': '✅', 'bad': '❌', 'eye': '👀', 'due': '⏰'}
    out = ['── 확인 대신 보기 %s · 목록 %d · 알릴 것 %d%s' % (now.strftime('%Y-%m-%d %H:%M'), len(items), len(tell), ' (dry)' if dry else '')]
    out += ['  %s %s%s' % (icon[r], w, ' — ' + y if y else '') for r, w, y in tell]
    failed = False
    if tell and not dry:
        from telegram_helper import send_dm_admin as send_dm   # (184) 관리 알림 = 봇3
        esc = lambda s: html.escape(s, quote=False); tell.sort(key=lambda t: ('bad', 'due', 'eye', 'ok').index(t[0]))
        body, more = '🔎 <b>날짜 걸린 확인</b> %d/%d %s' % (now.month, now.day, now.strftime('%H:%M')), 0
        for r, w, y in tell:
            l = '\n%s %s%s' % (icon[r], esc(w), '\n   ' + esc(y) if y and r == 'bad' else ' (눈으로 볼 차례)' if r == 'eye' else ' (할 때 됨)' if r == 'due' else '')
            if len(body) + len(l) < 3800: body += l
            else: more += 1
        if any(t[0] == 'due' for t in tell): body += '\n\n⏰는 채팅에서 「정기 갱신 보자」 하면 Claude가 같이 봄'
        failed = not send_dm(body + ('\n… 외 %d건' % more if more else ''))
        out.append('  봇3 DM: ' + ('실패 — 다음 번에 다시' if failed else '성공'))
    print('\n'.join(out))
    if dry: return
    os.makedirs(LOGS, exist_ok=True)
    with open(os.path.join(LOGS, 'due_check.log'), 'a', encoding='utf-8') as f: f.write('\n'.join(out) + '\n')
    if failed: sys.exit(1)                              # 상태를 안 바꿈 → 다음 번에 같은 것을 다시 보냄
    keep = {k: v for k, v in new.items() if k in ids or (k.startswith('due:') and v['after'] >= (now.date() - timedelta(days=10)).isoformat())}   # 목록에서 뺀 것은 상태도 지움
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE + '.tmp', 'w', encoding='utf-8') as f: json.dump({'updated': now.strftime('%Y-%m-%d %H:%M'), 'items': keep}, f, ensure_ascii=False, indent=1)
    os.replace(STATE + '.tmp', STATE)


if __name__ == '__main__':
    main()
