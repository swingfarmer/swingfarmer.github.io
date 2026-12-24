#!/usr/bin/env python3
"""(173) VM 살아 있음 신호 — 5분마다 healthchecks.io로 보냄. 신호가 끊기면 그쪽이 텔레그램·메일로 알려 줌.

왜: VM이 통째로 굳으면(2026-11-22) VM 안 헬스체크도 같이 멈춰 알림이 안 온다 → 밖에서 봐야 함.
  · VM이 굳음·꺼짐·인터넷 끊김·크론 멈춤 → 신호가 안 감 → 정해 둔 시간(5분 + 여유 10분) 뒤 알림
  · VM은 살아 있는데 사이트 API가 죽음 → 여기서 확인하고 /fail을 보냄 → 바로 알림
확인하는 것: 이 VM의 https(nginx + 인증서) → API 한 번. 20초 간격 3번 다 안 되면 실패(배포 때 재시작 몇 초는 넘어감).
  인증서가 만료되거나 이름이 안 맞아도 실패로 잡힘. 응답이 500 미만이면 API는 살아 있는 것으로 봄.

신호 주소는 비밀(아는 사람이 가짜 신호를 보낼 수 있음) → 레포에 안 두고 ~/.env_secrets 의 HC_PING_URL.
  python3 scripts/heartbeat.py           # 크론
  python3 scripts/heartbeat.py --test    # 확인 결과만 화면에(신호 안 보냄)
  python3 scripts/heartbeat.py --fail    # 알림이 오는지 시험용 실패 신호(다음 정상 신호 때 「복구」 알림)
로그: 실패·못 보냄일 때만 한 줄(조용함 = 정상).
"""
import os, sys, ssl, time, socket, http.client, urllib.request

HOST = os.environ.get('SF_HB_HOST', 'swingfarmer.duckdns.org')
ADDR = (os.environ.get('SF_HB_ADDR', '127.0.0.1'), int(os.environ.get('SF_HB_PORT', '443')))
PATH = '/api/health'            # (183) 로그인 없이 열린 유일한 확인용 주소(DB 안 씀)
TRIES, WAIT = 3, float(os.environ.get('SF_HB_WAIT', '20'))


def api_once():
    """VM 안에서 https로 한 번 — 정상이면 '', 아니면 이유."""
    try:
        raw = socket.create_connection(ADDR, timeout=10)
        with ssl.create_default_context().wrap_socket(raw, server_hostname=HOST) as s:
            c = http.client.HTTPConnection(HOST, timeout=10)
            c.sock = s
            c.request('GET', PATH, headers={'Host': HOST, 'User-Agent': 'sf-heartbeat'})
            r = c.getresponse(); r.read()
            return '' if r.status < 500 else 'API 응답 %d' % r.status
    except ssl.SSLCertVerificationError as e:
        return '인증서 문제: %s' % e.verify_message
    except Exception as e:
        return 'API 연결 안 됨: %s' % type(e).__name__


def check():
    why = ''
    for i in range(TRIES):
        why = api_once()
        if not why:
            return ''
        if i < TRIES - 1:
            time.sleep(WAIT)
    return why


def send(url, body=''):
    last = ''
    for i in range(3):
        try:
            urllib.request.urlopen(urllib.request.Request(url, data=body.encode('utf-8'), headers={'User-Agent': 'sf-heartbeat'}), timeout=10).read()
            return ''
        except Exception as e:
            last = type(e).__name__ + (' %s' % e.code if hasattr(e, 'code') else '')     # 주소가 로그에 안 남게 이름만
            time.sleep(min(WAIT, 5))
    return last


def main():
    now = time.strftime('%m/%d %H:%M')
    if '--test' in sys.argv:
        t = time.time(); why = check()
        print('%s 사이트 API: %s (%.1f초) · 신호 주소 %s' % (now, why or '✅ 정상', time.time() - t, '있음' if os.environ.get('HC_PING_URL') else '없음'))
        return
    url = os.environ.get('HC_PING_URL', '').strip().rstrip('/')
    if not url.startswith('https://') and not os.environ.get('SF_HB_ADDR'):
        if '--fail' in sys.argv:
            print('HC_PING_URL 없음 — ~/.env_secrets에 넣고 . ~/.env_secrets 다시')
        return
    why = '시험 신호 — 실제 문제 아님' if '--fail' in sys.argv else check()
    err = send(url + ('/fail' if why else ''), why)
    if why:
        print('%s ❌ %s%s' % (now, why, '' if not err else ' · 신호도 못 보냄 ' + err))
    elif err:
        print('%s ⚠ 신호 못 보냄: %s' % (now, err))


if __name__ == '__main__':
    main()
