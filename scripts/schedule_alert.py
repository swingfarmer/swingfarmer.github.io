#!/usr/bin/env python3
"""
내일 일정 알림 (178) — 관심 종목 실적 발표 + 큰 경제지표를 하루 전 아침에 봇1 DM 한 통
=====================================================================================
- 따로 크론 없음: 매일 09:00 tax_reminder.py가 끝에 부름. 내일 일정이 없으면 조용함.
- 실적 = sf-private data/live/earnings_dates.json(확정·예상), 지표 = /sf-econ.js 중 ECON에 든 것만. 날짜를 바꾸면 여기 고칠 것 없음.
- 같은 날짜는 한 번만(~/sf_state/schedule_alert.json). 발송 실패면 기록하지 않음.

  python3 scripts/schedule_alert.py            # 보냄
  python3 scripts/schedule_alert.py --dry 2027-01-06   # 그날 아침에 돌았다면(화면만)
"""
import os, sys, json, html, subprocess, datetime
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from telegram_helper import send_dm

KST = datetime.timezone(datetime.timedelta(hours=9))
PRIV = os.path.expanduser(os.environ.get('SF_PRIVATE_DIR', '~/sf-private'))
FILE = os.path.join(os.path.expanduser(os.environ.get('SF_STATE_DIR', '~/sf_state')), 'schedule_alert.json')
ECON = ('FOMC 금리결정', '한은 금통위 금리결정', '미국 CPI', '미국 고용보고서')
NODE = "var fs=require('fs'),vm=require('vm'),c={};c.window=c;vm.createContext(c);vm.runInContext(fs.readFileSync(process.argv[1],'utf8'),c);console.log(JSON.stringify(c.SF_ECON.all()))"


def lines(day):
    """[글 줄…], [문제…]"""
    out, bad = [], []
    try:
        with open(os.path.join(PRIV, 'data/live/earnings_dates.json'), encoding='utf-8') as f:
            E = [x for x in json.load(f)['items'] if x['date'] == day and x['status'] in ('확정', '예상')]
        for st in ('확정', '예상'):
            for x in E:
                if x['status'] == st:
                    s = '%s %s 실적%s' % (x['name'], x['q'], '(%s)' % x['label'] if x.get('label') else '')
                    out.append('🏢 <b>%s</b> · %s' % (html.escape(s, quote=False), '확정' + (' ' + x['time'] if x.get('time') else '') if st == '확정' else '예상(회사 공시 아직 없음)'))
    except Exception as e:
        bad.append('실적 자료 ' + type(e).__name__)
    try:
        r = subprocess.run(['node', '-e', NODE, os.path.join(HERE, '..', 'sf-econ.js')], capture_output=True, text=True, timeout=30, check=True)
        for x in json.loads(r.stdout):
            if x['date'] == day and x['title'] in ECON:
                out.append('📈 <b>%s</b> · %s' % (html.escape(x['title'], quote=False), html.escape(x['memo'].split(' · 연준')[0].split(' · 한국은행')[0].split(' · 미국 노동')[0], quote=False)))
    except Exception as e:
        bad.append('지표 자료 ' + type(e).__name__)
    return out, bad


def main():
    now = datetime.datetime.now(KST); dry = '--dry' in sys.argv
    today = datetime.date.fromisoformat(sys.argv[sys.argv.index('--dry') + 1]) if dry and len(sys.argv) > sys.argv.index('--dry') + 1 else now.date()
    d = today + datetime.timedelta(days=1); day = d.isoformat(); out, bad = lines(day)
    text = '🗓 <b>내일 일정</b> %d/%d(%s)\n%s' % (d.month, d.day, '월화수목금토일'[d.weekday()], '\n'.join(out))
    if dry:
        print(text if out else '%s 보낼 것 없음' % day, *bad); return
    try:
        with open(FILE, encoding='utf-8') as f: last = json.load(f).get('sent', '')
    except Exception:
        last = ''
    ok = True
    if out and last != day:
        ok = bool(send_dm(text[:4000]))
        if ok: last = day
    os.makedirs(os.path.dirname(FILE), exist_ok=True)
    with open(FILE + '.tmp', 'w', encoding='utf-8') as f: json.dump({'updated': now.strftime('%Y-%m-%d %H:%M'), 'sent': last}, f)
    os.replace(FILE + '.tmp', FILE)
    print('[내일 일정] %s %d건%s%s' % (day, len(out), '' if ok else ' · ❌ 발송 실패', ' · ⚠ ' + ', '.join(bad) if bad else ''))


if __name__ == '__main__':
    main()
