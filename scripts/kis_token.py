"""(153) 한국투자증권(KIS) 접근 토큰 발급 — 저녁·장마감 수집 스크립트 공통.

왜: 12/4 20:15 fetch_sector_prices가 토큰 서버 응답 시간 초과(15초) 한 번에 그대로 죽어
    업종 일봉 하루치가 빠짐. 같은 모양의 사본이 7개 스크립트에 있었고 다시 시도는 모멘텀만 했음.
어떻게: 실패하면 65초 쉬고 최대 3번(KIS 토큰 발급은 1분에 1번만 됨 — 145 규칙).
        3번 다 실패하면 sys.exit(1) — 예전과 같은 끝(헬스체크가 다음 날 「오래됨」으로 알림).
쓰는 곳: fetch_daily_prices · fetch_prices · fetch_screener · fetch_momentum · fetch_ma_signal ·
        fetch_weekly_ma · fetch_sector_prices (각 파일의 get_access_token()이 이걸 부름).
안 쓰는 곳: fetch_live_prices(매분 — 캐시 + 70초 간격 자체 처리, 실패하면 다음 분에 다시).
"""
import json
import sys
import time
import urllib.request

TRIES = 3
WAIT = 65  # 초 — 1분 1회 제한보다 조금 길게


def issue_token(base, app_key, app_secret, tries=TRIES, wait=WAIT, timeout=15):
    """토큰 문자열을 돌려줌. 끝내 실패하면 sys.exit(1)."""
    body = json.dumps({
        'grant_type': 'client_credentials',
        'appkey': app_key,
        'appsecret': app_secret,
    }).encode('utf-8')
    err = None
    for i in range(tries):
        req = urllib.request.Request(f'{base}/oauth2/tokenP', data=body, headers={
            'Content-Type': 'application/json; charset=UTF-8',
        })
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode('utf-8'))
            token = data.get('access_token', '')
            if token:
                print('🔑 토큰 발급 완료' + (f' ({i + 1}번째 시도)' if i else ''), flush=True)
                return token
            err = str(data)[:200]          # 응답에 키 값은 없음(오류 코드·문구만)
        except Exception as e:
            err = str(e)
            if hasattr(e, 'read'):
                try:
                    err = f'{e} {e.read().decode("utf-8")[:200]}'
                except Exception:
                    pass
        print(f'⚠ 토큰 발급 실패 {i + 1}/{tries}: {err}', flush=True)
        if i < tries - 1:
            time.sleep(wait)
    print(f'❌ 토큰 발급 실패 ({tries}번)', flush=True)
    sys.exit(1)
