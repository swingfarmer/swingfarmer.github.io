"""
텔레그램 발송 공용 모듈
======================
봇1 (TELEGRAM_BOT_TOKEN)  — 기술 알림: 스크리너·시그널·수급·마켓 브리핑
봇2 (TELEGRAM_BOT2_TOKEN) — 뉴스 알림
봇3 (TELEGRAM_BOT3_TOKEN) — 관리 알림(184): 헬스체크·날짜 걸린 확인·정기 갱신·수집/백업 실패. 못 보내면 봇1로 대신 보냄

- DM: TELEGRAM_CHAT_ID (봇 주인만)
- 채널: TELEGRAM_CHANNEL_ID (@swingfarmer) — 현재 미사용
"""
import os, re, json, html, urllib.request, urllib.error

BOT_TOKEN  = os.environ.get('TELEGRAM_BOT_TOKEN', '')
BOT2_TOKEN = os.environ.get('TELEGRAM_BOT2_TOKEN', '')
BOT3_TOKEN = os.environ.get('TELEGRAM_BOT3_TOKEN', '')
CHAT_ID    = os.environ.get('TELEGRAM_CHAT_ID', '')        # DM (주인)
CHANNEL_ID = os.environ.get('TELEGRAM_CHANNEL_ID', '')     # 채널

# 봇 DM 화이트리스트 (이 chat_id만 봇 응답)
ALLOWED_CHAT_IDS = {int(CHAT_ID)} if CHAT_ID else set()


def _send(chat_id, text, parse_mode='HTML', bot_token=None):
    """단일 대상 발송. bot_token 지정 시 해당 봇으로 발송."""
    token = bot_token or BOT_TOKEN
    if not token or not chat_id:
        return False
    url = f'https://api.telegram.org/bot{token}/sendMessage'
    data = {'chat_id': chat_id, 'text': text, 'disable_web_page_preview': True}
    if parse_mode:
        data['parse_mode'] = parse_mode
    body = json.dumps(data).encode('utf-8')
    req = urllib.request.Request(url, data=body, headers={
        'Content-Type': 'application/json',
    })
    try:
        urllib.request.urlopen(req, timeout=10)
        return True
    except urllib.error.HTTPError as e:
        try:
            why = str(json.loads(e.read().decode('utf-8')).get('description', ''))[:200]
        except Exception:
            why = ''
        print(f'  ⚠ 텔레그램 전송 실패 ({chat_id}): {e} {why}')
        if e.code == 400 and parse_mode:      # (174) 서식 오류·너무 긴 글 → 서식 빼고(4천 자까지) 한 번 더, 알림이 통째로 사라지지 않게
            plain = html.unescape(re.sub(r'</?(?:b|strong|i|em|u|s|code|pre|a)(?:\s[^<>]*)?>', '', text))
            ok = _send(chat_id, plain if len(plain) <= 4000 else plain[:3990] + '\n… (잘림)', None, token)
            print('  ↪ 서식 빼고 다시 보냄: ' + ('성공' if ok else '실패'))
            return ok
        return False
    except Exception as e:
        print(f'  ⚠ 텔레그램 전송 실패 ({chat_id}): {e}')
        return False


# ── 봇1 (기술 알림) ──

def send_dm(text, parse_mode='HTML'):
    """봇1 → 봇 주인 DM으로만 발송."""
    return _send(CHAT_ID, text, parse_mode)


def send_channel(text, parse_mode='HTML'):
    """봇1 → 채널로만 발송."""
    return _send(CHANNEL_ID, text, parse_mode)


def send_all(text, parse_mode='HTML'):
    """봇1 → DM + 채널 둘 다 발송."""
    r1 = _send(CHAT_ID, text, parse_mode)
    r2 = _send(CHANNEL_ID, text, parse_mode)
    return r1 or r2


# ── 봇2 (뉴스) ──

def send_dm_bot2(text, parse_mode='HTML'):
    """봇2 → 봇 주인 DM으로만 발송."""
    return _send(CHAT_ID, text, parse_mode, bot_token=BOT2_TOKEN)


# ── 봇3 (관리 알림, 184) ──

def send_dm_admin(text, parse_mode='HTML'):
    """봇3 → 주인 DM. 토큰이 없거나 전송이 안 되면 봇1로 — 고장 알림이 사라지면 안 됨."""
    if BOT3_TOKEN:
        if _send(CHAT_ID, text, parse_mode, bot_token=BOT3_TOKEN):
            return True
        print('  ↪ 봇3 전송 실패 — 봇1로 대신 보냄')
    return _send(CHAT_ID, text, parse_mode)


# ── 공통 ──

def is_allowed(chat_id):
    """봇 DM 화이트리스트 체크."""
    return int(chat_id) in ALLOWED_CHAT_IDS
