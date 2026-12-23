"""
스크리너 텔레그램 요약 알림
==========================
매일 20:55 실행 — fetch_screener.py 결과를 읽어서 텔레그램 발송.

환경변수: TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
"""

import os, sys, json, glob
import urllib.request
from datetime import date

from telegram_helper import send_dm as _send_dm

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR   = os.path.dirname(SCRIPT_DIR)
SCR_DIR    = os.path.join(ROOT_DIR, 'data', 'kr', 'screener')


def send_telegram(text):
    return _send_dm(text)


def alert_codes():
    """(145) 알림 종목 = 코스피 1조↑ + 코스닥 5천억↑ (지금 기준 그대로).
    스크리너는 코스피 5천억~1조(kospi_mid_list.csv)까지 모으지만 그 종목은 알림에서 뺌.
    목록을 못 읽으면 None → 거르지 않음."""
    codes = set()
    for fn in ('kospi200_list.csv', 'kosdaq_list.csv'):
        fp = os.path.join(SCRIPT_DIR, fn)
        if not os.path.exists(fp):
            return None
        with open(fp, encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#'):
                    codes.add(line.split(',')[0].strip())
    return codes or None


def only_alert(signals, summary, codes):
    if not codes:
        return signals, summary
    sig2 = {k: ([x for x in v if not isinstance(x, dict) or x.get('code') in codes] if isinstance(v, list) else v)
            for k, v in signals.items()}
    sum2 = dict(summary)
    for k, v in sig2.items():
        if isinstance(v, list) and isinstance(summary.get(k), int):
            sum2[k] = len(v)
    return sig2, sum2


def main():
    today = date.today().strftime('%Y-%m-%d')
    path = os.path.join(SCR_DIR, f'{today}.json')

    if not os.path.exists(path):
        print(f'  {today} 스크리너 파일 없음 — 알림 생략')
        return

    with open(path, 'r', encoding='utf-8') as f:
        data = json.load(f)

    signals = data.get('signals', {})
    summary = data.get('summary', {})
    signals, summary = only_alert(signals, summary, alert_codes())

    lines = [f'<b>📊 스크리너 요약 — {today}</b>\n']

    # 50일선 돌파
    ma50 = signals.get('ma50_breakout', [])
    if ma50:
        names = ', '.join(s['name'] for s in ma50[:8])
        lines.append(f'🟢 <b>50일선 돌파 ({len(ma50)})</b>\n  {names}')

    # 골든크로스
    gc = signals.get('golden_cross', [])
    if gc:
        names = ', '.join(s['name'] for s in gc[:8])
        lines.append(f'✨ <b>골든크로스 ({len(gc)})</b>\n  {names}')

    # 데드크로스
    dc = signals.get('dead_cross', [])
    if dc:
        names = ', '.join(s['name'] for s in dc[:8])
        lines.append(f'💀 <b>데드크로스 ({len(dc)})</b>\n  {names}')

    # 52주 신고가
    hi = signals.get('new_high_52w', [])
    if hi:
        names = ', '.join(s['name'] for s in hi[:8])
        lines.append(f'🔺 <b>52주 신고가 ({len(hi)})</b>\n  {names}')

    # 52주 신저가
    lo = signals.get('new_low_52w', [])
    if lo:
        names = ', '.join(s['name'] for s in lo[:8])
        lines.append(f'🔽 <b>52주 신저가 ({len(lo)})</b>\n  {names}')

    # RSI 과매도
    rsi_lo = signals.get('rsi_oversold', [])
    if rsi_lo:
        top5 = sorted(rsi_lo, key=lambda x: x.get('rsi', 99))[:5]
        items = ', '.join(f"{s['name']}({s['rsi']:.0f})" for s in top5)
        lines.append(f'📉 <b>RSI 과매도 ({len(rsi_lo)})</b>\n  {items}')

    # 거래량 급등
    vs = signals.get('volume_spike', [])
    if vs:
        top5 = sorted(vs, key=lambda x: -x.get('ratio', 0))[:5]
        items = ', '.join(f"{s['name']}({s['ratio']:.1f}x)" for s in top5)
        lines.append(f'📊 <b>거래량 급등 ({len(vs)})</b>\n  {items}')

    # 외인 순매수 Top5
    fb = signals.get('foreign_top15_buy', [])
    if fb:
        top5 = fb[:5]
        items = ', '.join(s['name'] for s in top5)
        lines.append(f'🏦 <b>외인 매수 Top5</b>\n  {items}')

    # 외인 순매도 Top5
    fs = signals.get('foreign_top15_sell', [])
    if fs:
        top5 = fs[:5]
        items = ', '.join(s['name'] for s in top5)
        lines.append(f'🏦 <b>외인 매도 Top5</b>\n  {items}')

    # 기관 순매수 Top5
    ib = signals.get('institution_top15_buy', [])
    if ib:
        top5 = ib[:5]
        items = ', '.join(s['name'] for s in top5)
        lines.append(f'🏛 <b>기관 매수 Top5</b>\n  {items}')

    # 프매 흡수
    pab = signals.get('program_absorb_bull', [])
    if pab:
        names = ', '.join(s['name'] for s in pab[:5])
        lines.append(f'🤖 <b>프매 흡수(강세) ({len(pab)})</b>\n  {names}')

    # 수치 요약
    lines.append(f'\n<b>요약</b>: 정배열 {summary.get("aligned_bull",0)} | '
                 f'BB돌파 {summary.get("bb_upper_close",0)}+{summary.get("bb_upper_intra",0)} | '
                 f'MACD골든 {summary.get("macd_golden",0)}')

    msg = '\n'.join(lines)

    # 텔레그램 메시지 4096자 제한
    if len(msg) > 4000:
        msg = msg[:4000] + '\n...(생략)'

    if send_telegram(msg):
        print(f'✅ 텔레그램 발송 완료: {today}')
    else:
        print(f'❌ 텔레그램 발송 실패: {today}')


if __name__ == '__main__':
    import krx_day; krx_day.stop_if_closed('스크리너 알림')   # (181) 휴장일엔 전날 값을 새 날짜로 저장·발송하지 않게
    main()
