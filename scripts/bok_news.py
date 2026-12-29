"""
(187) [봇2] 한은 논란 — 뉴스에서 말이 나오는 횟수 추적 (환율·금리 경보 bok_watch.py보다 먼저 알아채려고)
=================================================================================================
갈래(제목 기준)
  사람 총재·금통위원 사퇴·교체·거취, 금통위 구성·추천권        ← 가장 센 신호
  돈   한은 이익금·적립금·발권력·서민금융 출연
  신뢰 한은 독립성·대외신인도, 신용평가사·외신 언급
  이전 세종·본점 이전 (이미 기사가 많아 주간 요약에만)
세는 법: VM 뉴스 보관함(~/news_data/archive/날짜.json, fetch_news.py가 매시간 같은 방법으로 모음 → 날짜끼리 비교됨)에서
  제목이 맞는 기사를 처음 나온 날에 한 번만 셈. 드문 「사람」·「돈」은 네이버 검색으로 최근 24시간 것을 더 찾아 보여 줌(횟수엔 안 넣음)
알림: 평일 18:10 export_ktb.py 끝에서 불림(크론 따로 없음)
  · 사람 = 최근 24시간 서로 다른 소식 2건 이상
  · 돈·신뢰 = 오늘이나 어제 5건 이상이고 앞 28일 하루 평균의 3배 이상
  · 같은 갈래는 7일에 한 번만(건수가 지난 알림의 2배면 다시)   · 월요일엔 지난 7일 요약 1통
상태 ~/sf_state/bok_news.json · 첫 실행 때 보관된 전체 날짜의 횟수를 로그(export_ktb)에 찍음 · 옵션 --dry(화면만) --history
"""
import glob, html, json, os, re, sys
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
KST = timezone(timedelta(hours=9))
STATE = os.path.join(os.path.expanduser(os.environ.get('SF_STATE_DIR', '~/sf_state')), 'bok_news.json')
ARCH = os.path.expanduser(os.environ.get('SF_NEWS_ARCHIVE', '~/news_data/archive'))
BOK = r'(한은|한국은행|금통위|금융통화위|신현송)'
FOREIGN = re.compile(r'(연준|Fed|파월|ECB|일본은행|일은|BOJ|인민은행|튀르키예|인도네시아|영란은행)')
KINDS = {
    '사람': [r'(총재|금통위원|금융통화위원|신현송).{0,18}(사퇴|사임|경질|해임|교체|거취|물러나|자진)', r'(사퇴|사임|경질|해임|거취).{0,12}(총재|금통위원|신현송)',
           r'(금통위|금융통화위).{0,12}(개편|추천권|구성 ?변경|정원|확대 개편)'],
    '돈': [r'(이익금|적립금|적립률|잉여금|발권력|출연|출자)', r'서민금융'],
    '신뢰': [r'(독립성|신인도|신용등급|자주성|중립성)', r'(무디스|피치|S&P|외신|블룸버그|로이터|IMF)'],
    '이전': [r'(세종|이전|본점|지방행)'],
}
QUERIES = {'사람': ['한은 총재 사퇴', '신현송 거취', '금통위 개편 추천권'], '돈': ['한은 이익금 출연', '한은 발권력']}
ALERT = {'돈': (5, 3), '신뢰': (5, 3)}
ORDER = ['사람', '돈', '신뢰', '이전']


def log(m):
    print(f'{datetime.now(KST):%H:%M:%S} [한은 언급] {m}', flush=True)


def kind(title):
    """제목 → 갈래(센 것부터 하나) 또는 None"""
    if not re.search(BOK, title) or (FOREIGN.search(title) and not re.search(r'(한은|한국은행|신현송)', title)):
        return None
    return next((k for k in ORDER if any(re.search(p, title) for p in KINDS[k])), None)


def norm(t):
    return re.sub(r'[^0-9A-Za-z가-힣]', '', re.sub(r'[\[\(【〈<][^\]\)】〉>]*[\]\)】〉>]', '', t)).lower()[:40]


def load(days):
    """최근 days개 보관 파일 → (날짜들, {날짜: {갈래: [기사]}})"""
    fs = sorted(glob.glob(os.path.join(ARCH, '20??-??-??.json')))[-days:]
    seen, out = set(), {}
    for p in fs:
        d = os.path.basename(p)[:10]
        out[d] = {k: [] for k in ORDER}
        try:
            with open(p, encoding='utf-8') as f:
                cats = json.load(f).get('categories', {})
        except Exception as e:
            log(f'⚠ {d} 못 읽음 {type(e).__name__}'); continue
        for c in cats.values():
            for it in c.get('items', []):
                t = html.unescape(it.get('title', ''))
                k = kind(t)
                if k and norm(t) not in seen:
                    seen.add(norm(t)); out[d][k].append({'title': t, 'link': it.get('link', ''), 'source': it.get('source', '')})
    return sorted(out), out


def distinct(items):
    """같은 사건을 하나로 묶음"""
    from news_alert import same_story
    out = []
    for it in items:
        if not any(same_story(it['title'], o['title']) for o in out):
            out.append(it)
    return out


def search(k):
    """네이버에서 최근 24시간 그 갈래 기사"""
    import news_source
    cut, out = datetime.now(KST) - timedelta(hours=24), []
    for q in QUERIES.get(k, []):
        for qq in (q, f'{datetime.now(KST).day}일 {q}'):
            got, err = news_source.naver(qq)
            if err:
                log(f'⚠ 네이버 {q}: {err[:60]}'); continue
            for g in got:
                try:
                    if kind(g['title']) == k and parsedate_to_datetime(g['pubDate']) >= cut:
                        out.append(g)
                except Exception:
                    pass
    return out


def lines(items, n):
    return '\n'.join(f"• {html.escape(i['title'], quote=False)}\n{html.escape(i['link'], quote=False)}" for i in items[:n])


def cool(st, k, n, today):
    """7일 안에 이미 알렸고 그때의 2배가 안 되면 쉼"""
    a = st.get('sent', {}).get(k)
    return bool(a) and (today - datetime.fromisoformat(a[0]).date()).days < 7 and n < a[1] * 2


def main(dry=False, hist=False):
    now = datetime.now(KST); today = now.date()
    print(f'── {now:%Y-%m-%d %H:%M} 한은 언급', flush=True)
    try:
        with open(STATE, encoding='utf-8') as f:
            st = json.load(f)
    except Exception:
        st = {}
    first = not st.get('history_at')
    days, D = load(400 if first or hist else 36)
    if not days:
        log('❌ 뉴스 보관함이 비었음'); return
    if first or hist:
        for d in days:
            if any(D[d].values()):
                print(f'  {d} ' + ' '.join(f'{k}{len(D[d][k])}' for k in ORDER) + next((f" · {k}: {D[d][k][0]['title'][:45]}" for k in ORDER if D[d][k]), ''))
        log(f'보관 {len(days)}일({days[0]} ~ {days[-1]}) 셈')
    cur = days[-1]; prev = days[:-2][-28:]
    out, sent = [], dict(st.get('sent', {}))
    p = distinct(D[cur]['사람'] + (D[days[-2]]['사람'] if len(days) > 1 else []) + search('사람'))
    if len(p) >= 2 and not cool(st, '사람', len(p), today):
        out.append(f'<b>🚨 한은 총재·금통위 인사 관련 언급</b>\n최근 하루 서로 다른 소식 {len(p)}건\n\n{lines(p, 4)}'); sent['사람'] = [today.isoformat(), len(p)]
    for k, (least, times) in ALERT.items():
        dd = max(days[-2:], key=lambda d: len(D[d][k]))      # 어제 저녁 6시 뒤 기사도 보게 이틀 중 많은 날
        n, avg = len(D[dd][k]), sum(len(D[d][k]) for d in prev) / max(1, len(prev))
        if n >= least and n >= avg * times and not cool(st, k, n, today):
            it = distinct(D[dd][k])
            out.append(f'<b>⚠ 한은 「{k}」 기사 급증</b>\n{dd[5:]} {n}건 (앞 {len(prev)}일 하루 평균 {avg:.1f}건)\n\n{lines(it, 4)}'); sent[k] = [today.isoformat(), n]
    weekly = st.get('weekly')
    if today.weekday() == 0 and weekly != today.isoformat():
        cnt = lambda a, b, k: sum(len(D[d][k]) for d in days if (today - timedelta(a)).isoformat() <= d <= (today - timedelta(b)).isoformat())
        L = []
        for k in ORDER:
            a, b = cnt(6, 0, k), cnt(13, 7, k)
            L.append(f"{k} {a}건 (앞 주 {b}건{' 🔺' if a > b else ' 🔽' if a < b else ''})")
        recent = [i for k in ('사람', '돈', '신뢰') for i in distinct([x for d in reversed(days[-7:]) for x in D[d][k]])[:2]]
        out.append('<b>🏛 한은 논란 — 지난 7일 언급</b>\n' + '\n'.join(L) + ('\n\n' + lines(recent, 6) if recent else '')); weekly = today.isoformat()
    log(f'{cur} ' + ' · '.join(f'{k} {len(D[cur][k])}' for k in ORDER) + f' · 사람(24시간, 검색 포함) {len(p)} · 보낼 것 {len(out)}')
    if dry:
        print('\n\n'.join(out)); return
    if out:
        from telegram_helper import send_dm_bot2
        if not all([send_dm_bot2(m) for m in out]):
            log('❌ DM 실패 — 다음 실행 때 다시'); return
        log(f'봇2 DM: 성공 {len(out)}통')
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE + '.tmp', 'w', encoding='utf-8') as f:
        json.dump({'sent': sent, 'weekly': weekly, 'history_at': st.get('history_at') or today.isoformat(), 'at': f'{now:%Y-%m-%d %H:%M}'}, f, ensure_ascii=False)
    os.replace(STATE + '.tmp', STATE)


if __name__ == '__main__':
    main('--dry' in sys.argv, '--history' in sys.argv)
