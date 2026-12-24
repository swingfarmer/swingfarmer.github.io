#!/usr/bin/env python3
"""
스윙파머 API 서버 (Flask + Oracle Autonomous DB)
(183) 읽기·쓰기 전부 관리자 Firebase 토큰 필요 — 예외는 OPEN_PATHS 두 곳뿐
"""
import os, uuid
from datetime import datetime
from functools import wraps
from flask import Flask, request, jsonify
from flask_cors import CORS
import oracledb

# Firebase 토큰 검증용
import json, time, hashlib
import urllib.request
import ssl

def load_env():
    f = os.path.expanduser('~/.env_secrets')
    if os.path.exists(f):
        for line in open(f):
            line = line.strip()
            if not line or line.startswith('#'): continue
            if line.startswith('export '): line = line[7:]
            if '=' in line:
                k, v = line.split('=', 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
load_env()

app = Flask(__name__)
CORS(app, origins=['https://swingfarmer.github.io'], max_age=7200)   # (183) 미리 묻기(OPTIONS) 결과를 2시간 기억

# ── Rate Limiting ──
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
def client_ip():
    """(183) 진짜 접속 주소. 앞단 nginx를 거치면 전부 127.0.0.1로 보여 모두가 한도를 같이 쓰게 되므로 nginx가 적어 준 값을 씀."""
    ra = get_remote_address()
    if ra in ('127.0.0.1', '::1'):
        xff = [x.strip() for x in request.headers.get('X-Forwarded-For', '').split(',') if x.strip()]
        return (request.headers.get('X-Real-IP', '').strip() or (xff[-1] if xff else '') or ra)[:64]
    return ra
limiter = Limiter(client_ip, app=app,
    default_limits=["60/minute"],   # GET 기본: 60회/분
    storage_uri="memory://")

@limiter.request_filter
def _skip_preflight():          # (183) 브라우저가 미리 묻는 OPTIONS는 횟수에서 뺌
    return request.method == 'OPTIONS'

app.config['MAX_CONTENT_LENGTH'] = 10 * 1024 * 1024  # 10MB

@app.errorhandler(413)
def too_large(e):
    return jsonify({'error': '파일 크기가 10MB를 초과합니다.'}), 413

@app.errorhandler(429)
def rate_limit_handler(e):
    return jsonify({'error': '요청이 너무 많습니다. 잠시 후 다시 시도해주세요.'}), 429

WALLET_DIR = os.path.expanduser('~/wallet')
DB_USER = 'ADMIN'
DB_PASSWORD = os.environ.get('ORACLE_DB_PASSWORD', '')
DSN = 'db1007_tp'

# ── Firebase 토큰 검증 ──
FIREBASE_PROJECT_ID = 'swingfarmer-board01'
# 관리자 UID: 레포 common.js 의 window.SF_ADMIN_UIDS 한 줄을 읽음 (사이트 전체 단일 출처)
# api_server.py 는 ~/api_server.py 로 복사돼 돌기 때문에 레포 경로를 직접 지정함.
# 파일이 바뀌면(git pull) 다음 요청 때 다시 읽음 → UID만 바꿀 때는 재시작 불필요.
# 못 읽으면 빈 목록 = 쓰기 요청 전부 403 (잠금 쪽으로 실패).
ADMIN_UIDS_SOURCE = os.path.expanduser('~/swingfarmer.github.io/common.js')
_admin_cache = {'mtime': None, 'uids': ()}

def get_admin_uids():
    import re
    try:
        mtime = os.path.getmtime(ADMIN_UIDS_SOURCE)
        if mtime != _admin_cache['mtime']:
            with open(ADMIN_UIDS_SOURCE, encoding='utf-8') as fp:
                src = fp.read()
            m = re.search(r"window\.SF_ADMIN_UIDS\s*=\s*Object\.freeze\(\s*\[([^\]]*)\]", src)
            uids = tuple(re.findall(r"['\"]([A-Za-z0-9]{20,})['\"]", m.group(1))) if m else ()
            if not uids:
                print(f'⚠ 관리자 UID를 못 읽음: {ADMIN_UIDS_SOURCE}', flush=True)
            else:
                print(f'관리자 UID {len(uids)}개 로드 ({ADMIN_UIDS_SOURCE})', flush=True)
            _admin_cache['mtime'] = mtime
            _admin_cache['uids'] = uids
    except Exception as e:
        print(f'⚠ 관리자 UID 읽기 실패: {e}', flush=True)
        if _admin_cache['mtime'] is None:
            _admin_cache['uids'] = ()
    return _admin_cache['uids']

get_admin_uids()  # 시작할 때 한 번 읽어서 로그에 개수 남김
GOOGLE_CERTS_URL = 'https://www.googleapis.com/robot/v1/metadata/x509/securetoken@system.gserviceaccount.com'
_certs_cache = {'certs': None, 'expires': 0}

def _fetch_google_certs():
    """Google 공개 인증서 (캐시 1시간)."""
    now = time.time()
    if _certs_cache['certs'] and now < _certs_cache['expires']:
        return _certs_cache['certs']
    try:
        req = urllib.request.Request(GOOGLE_CERTS_URL)
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode('utf-8'))
        _certs_cache['certs'] = data
        _certs_cache['expires'] = now + 3600
        return data
    except Exception as e:
        print(f'⚠ Google certs fetch 실패: {e}', flush=True)
        return _certs_cache['certs']  # 기존 캐시 반환

_token_cache = {}      # (183) 확인 끝난 토큰(해시) → (uid, 만료 시각). 실시간 화면이 자주 부르므로 매번 구글에 묻지 않게

def verify_firebase_token(id_token):
    """Firebase ID Token 검증 → uid 또는 None."""
    key = hashlib.sha256(id_token.encode('utf-8', 'replace')).hexdigest()
    hit = _token_cache.get(key)
    if hit and time.time() < hit[1]:
        return hit[0]
    try:
        from google.oauth2 import id_token as google_id_token
        from google.auth.transport import requests as google_requests
        claims = google_id_token.verify_firebase_token(
            id_token, google_requests.Request(), audience=FIREBASE_PROJECT_ID)
        uid = claims.get('sub')
        if uid:
            if len(_token_cache) > 200: _token_cache.clear()
            _token_cache[key] = (uid, float(claims.get('exp', 0)))
        return uid
    except Exception as e:
        print(f'⚠ 토큰 검증 실패: {e}', flush=True)
        return None

# ── (183) 서버 전체 잠금 — 아래 두 주소만 빼고 전부 관리자 토큰이 있어야 함(없는 주소도 401이라 목록이 안 보임) ──
# 새 주소를 만들면 저절로 잠긴다. 열어야 하면 여기에 넣는다.
OPEN_PATHS = {'/api/health', '/api/tg/hook'}     # 살아 있나 확인 / 텔레그램(자체 비밀값으로 확인)

@app.before_request
def lock_everything():
    if request.method == 'OPTIONS' or request.path in OPEN_PATHS:
        return None
    h = request.headers.get('Authorization', '')
    uid = verify_firebase_token(h[7:]) if h.startswith('Bearer ') else None
    if not uid:
        return jsonify({'error': '로그인이 필요합니다.'}), 401
    if uid not in get_admin_uids():
        return jsonify({'error': '관리자 권한이 필요합니다.'}), 403
    return None

@app.after_request
def safe_headers(resp):
    resp.headers.setdefault('X-Content-Type-Options', 'nosniff')
    resp.headers.setdefault('X-Frame-Options', 'DENY')
    resp.headers.setdefault('Cache-Control', 'private, no-cache')
    return resp

def require_auth(f):
    """POST/PUT/DELETE 인증 + Rate Limit 데코레이터."""
    @wraps(f)
    @limiter.limit("10/minute")  # 쓰기: 10회/분
    def decorated(*args, **kwargs):
        auth_header = request.headers.get('Authorization', '')
        if not auth_header.startswith('Bearer '):
            return jsonify({'error': '인증 토큰이 필요합니다.'}), 401
        token = auth_header[7:]
        uid = verify_firebase_token(token)
        if not uid:
            return jsonify({'error': '유효하지 않은 토큰입니다.'}), 401
        if uid not in get_admin_uids():
            return jsonify({'error': '관리자 권한이 필요합니다.'}), 403
        return f(*args, **kwargs)
    return decorated

def require_admin_read(f):
    """(109) 관리자만 읽기 — 개인 문서·메모. 읽기라 Rate Limit은 60회/분."""
    @wraps(f)
    @limiter.limit("60/minute")
    def decorated(*args, **kwargs):
        auth_header = request.headers.get('Authorization', '')
        if not auth_header.startswith('Bearer '):
            return jsonify({'error': '인증 토큰이 필요합니다.'}), 401
        uid = verify_firebase_token(auth_header[7:])
        if not uid:
            return jsonify({'error': '유효하지 않은 토큰입니다.'}), 401
        if uid not in get_admin_uids():
            return jsonify({'error': '관리자 권한이 필요합니다.'}), 403
        return f(*args, **kwargs)
    return decorated

def get_conn():
    return oracledb.connect(user=DB_USER, password=DB_PASSWORD, dsn=DSN,
        config_dir=WALLET_DIR, wallet_location=WALLET_DIR,
        wallet_password=os.environ.get('ORACLE_WALLET_PASSWORD', ''))

def _convert(val):
    """Oracle 타입 → Python 기본 타입 변환"""
    if val is None: return None
    if isinstance(val, datetime): return val.strftime('%Y-%m-%d %H:%M:%S')
    if hasattr(val, 'read'): return val.read()  # LOB → str
    return val

def rows_to_list(cur, rows):
    cols = [c[0].lower() for c in cur.description]
    return [dict(zip(cols, [_convert(v) for v in r])) for r in rows]

def row_to_dict(cur, row):
    cols = [c[0].lower() for c in cur.description]
    return dict(zip(cols, [_convert(v) for v in row]))

def dt_str(val):
    if val is None: return None
    if isinstance(val, datetime): return val.strftime('%Y-%m-%d %H:%M:%S')
    return str(val)

# ── (109) 개인 문서: 비공개 레포 sf-private(VM ~/sf-private, 크론 git pull) → 관리자만 ──
PRIVATE_DIR = os.path.realpath(os.path.expanduser('~/sf-private'))
PRIVATE_EXT = {'.html': 'text/html; charset=utf-8', '.json': 'application/json; charset=utf-8',
               '.js': 'text/javascript; charset=utf-8',   # (112) 비공개 공통 스크립트(asset-notes/alloc-rule.js)
               '.csv': 'text/csv; charset=utf-8'}         # (139) 종목 숫자 원본 data/<종목>/*.csv (/hd-enc/ 등)

@app.route('/api/private')
@require_admin_read
def private_file():
    p = (request.args.get('path') or '').lstrip('/')
    if p == '' or p.endswith('/'):
        p += 'index.html'
    full = os.path.realpath(os.path.join(PRIVATE_DIR, p))
    ext = os.path.splitext(full)[1].lower()
    if (not full.startswith(PRIVATE_DIR + os.sep) or '/.git' in full[len(PRIVATE_DIR):]
            or ext not in PRIVATE_EXT or not os.path.isfile(full)):
        return jsonify({'error': '문서를 찾을 수 없습니다.'}), 404
    with open(full, 'rb') as fp:
        body = fp.read()
    resp = app.response_class(body, mimetype=PRIVATE_EXT[ext].split(';')[0])
    resp.headers['Content-Type'] = PRIVATE_EXT[ext]
    resp.headers['Cache-Control'] = 'no-store'
    return resp

# ── health ──
@app.route('/api/health')
def health():
    # (183) 누구나 부를 수 있는 주소라 DB를 안 건드리고 살아 있다고만 답함
    return jsonify({'status': 'ok'})

# ══ realestate ══

@app.route('/api/realestate/regions')
def re_regions():
    prop = request.args.get('prop_type', 'APT')
    conn = get_conn(); cur = conn.cursor()
    cur.execute("SELECT region, COUNT(*) cnt FROM real_estate WHERE prop_type=:1 GROUP BY region ORDER BY region", [prop])
    data = [{'region': r[0], 'count': r[1]} for r in cur.fetchall()]
    cur.close(); conn.close()
    return jsonify(data)

@app.route('/api/realestate/dongs')
def re_dongs():
    region = request.args.get('region', '')
    prop = request.args.get('prop_type', 'APT')
    conn = get_conn(); cur = conn.cursor()
    # 다중 지역 지원 (쉼표 구분)
    regions = [r.strip() for r in region.split(',') if r.strip()]
    if len(regions) == 1:
        cur.execute("SELECT DISTINCT dong FROM real_estate WHERE region=:1 AND prop_type=:2 ORDER BY dong", [regions[0], prop])
    elif len(regions) > 1:
        ph = ','.join([f':r{i}' for i in range(len(regions))])
        p = {f'r{i}': regions[i] for i in range(len(regions))}
        p['prop'] = prop
        cur.execute(f"SELECT DISTINCT dong FROM real_estate WHERE region IN ({ph}) AND prop_type=:prop ORDER BY dong", p)
    else:
        cur.execute("SELECT DISTINCT dong FROM real_estate WHERE prop_type=:1 ORDER BY dong", [prop])
    data = [r[0] for r in cur.fetchall()]; cur.close(); conn.close()
    return jsonify(data)

@app.route('/api/realestate/search')
def re_search():
    prop = request.args.get('prop_type', 'APT')
    region = request.args.get('region', '')
    dong = request.args.get('dong', '')
    deal_type_str = request.args.get('deal_type', '')  # 쉼표 구분 문자열
    year_from = request.args.get('year_from', '')
    year_to = request.args.get('year_to', '')
    area_min = request.args.get('area_min', '')
    area_max = request.args.get('area_max', '')
    area_range = request.args.get('area', '')  # "60-85" 형태 호환
    price_min = request.args.get('price_min', '')
    price_max = request.args.get('price_max', '')
    build_year_from = request.args.get('build_year_from', '')
    build_year_to = request.args.get('build_year_to', '')
    name = request.args.get('name', '')
    limit = int(request.args.get('limit', request.args.get('per_page', 500)))
    offset = int(request.args.get('offset', 0))
    # page 파라미터 호환
    page = request.args.get('page', '')
    if page and not request.args.get('offset', ''):
        offset = (int(page) - 1) * limit

    where = ['prop_type=:prop']; params = {'prop': prop}

    # 다중 지역 (쉼표 구분)
    if region:
        regions = [r.strip() for r in region.split(',') if r.strip()]
        if len(regions) == 1:
            where.append('region=:region'); params['region'] = regions[0]
        else:
            ph = ','.join([f':rg{i}' for i in range(len(regions))])
            where.append(f'region IN ({ph})')
            for i, r in enumerate(regions): params[f'rg{i}'] = r
    if dong: where.append('dong=:dong'); params['dong'] = dong

    # 거래유형 (쉼표 구분)
    if deal_type_str:
        dts = [d.strip() for d in deal_type_str.split(',') if d.strip()]
        if dts and len(dts) < 3:
            ph = ','.join([f':dt{i}' for i in range(len(dts))])
            where.append(f'deal_type IN ({ph})')
            for i, dt in enumerate(dts): params[f'dt{i}'] = dt

    if year_from: where.append('deal_year>=:yf'); params['yf'] = int(year_from)
    if year_to: where.append('deal_year<=:yt'); params['yt'] = int(year_to)

    # 면적: 직접 입력 우선, area 파라미터 호환
    if area_min:
        where.append('area_m2>=:amin'); params['amin'] = float(area_min)
    if area_max:
        where.append('area_m2<=:amax'); params['amax'] = float(area_max)
    if area_range and not area_min and not area_max:
        if '-' in area_range:
            parts = area_range.split('-')
            if parts[0]: where.append('area_m2>=:amin'); params['amin'] = float(parts[0])
            if parts[1]: where.append('area_m2<=:amax'); params['amax'] = float(parts[1])

    # 금액 범위 (매매=price, 전세/월세=deposit)
    if price_min:
        where.append("(CASE WHEN deal_type='S' THEN price ELSE NVL(deposit,0) END)>=:pmin")
        params['pmin'] = int(price_min)
    if price_max:
        where.append("(CASE WHEN deal_type='S' THEN price ELSE NVL(deposit,0) END)<=:pmax")
        params['pmax'] = int(price_max)

    # 건물명 검색 (쉼표로 여러 개 OR 검색)
    if name:
        names = [n.strip() for n in name.split(',') if n.strip()]
        if len(names) == 1:
            where.append("UPPER(name) LIKE '%'||UPPER(:name)||'%'")
            params['name'] = names[0]
        elif names:
            or_parts = []
            for i, n in enumerate(names):
                or_parts.append(f"UPPER(name) LIKE '%'||UPPER(:nm{i})||'%'")
                params[f'nm{i}'] = n
            where.append('(' + ' OR '.join(or_parts) + ')')

    # 준공년도
    if build_year_from:
        where.append('build_year>=:byf'); params['byf'] = int(build_year_from)
    if build_year_to:
        where.append('build_year<=:byt'); params['byt'] = int(build_year_to)

    w = ' AND '.join(where)
    conn = get_conn(); cur = conn.cursor()
    cur.execute(f"""SELECT COUNT(*) FROM (
        SELECT DISTINCT region, name, dong, area_m2, floor_no, deal_type, price, deposit, monthly_rent,
               deal_year, deal_month, deal_day, build_year
        FROM real_estate WHERE {w})""", params)
    total = cur.fetchone()[0]
    cur.execute(f"""SELECT * FROM (SELECT a.*, ROWNUM rn FROM (
        SELECT DISTINCT region, name, dong, area_m2 AS area, floor_no AS floor, deal_type, price, deposit, monthly_rent,
               deal_year, deal_month, deal_day, build_year
        FROM real_estate WHERE {w}
        ORDER BY TO_NUMBER(deal_year) DESC, TO_NUMBER(deal_month) DESC, TO_NUMBER(deal_day) DESC
    ) a WHERE ROWNUM <= :maxrow) WHERE rn > :minrow""",
        {**params, 'maxrow': offset + limit, 'minrow': offset})
    data = rows_to_list(cur, cur.fetchall())
    cur.close(); conn.close()
    return jsonify({'total': total, 'data': data})

# (175) 큰 지도 — 동 단위로 건물별·면적별 최근 거래 + 바로 앞 거래. 공공 실거래 자료라 다른 조회처럼 로그인 없이
def _re_areas():
    """?area=영등포구:여의도동,송파구:잠실동 (동을 비우면 구 전체) → [(구, 동)] 최대 20"""
    out = []
    for a in request.args.get('area', '').split(','):
        rg, _, dg = a.strip().partition(':')
        if rg: out.append((rg, dg))
    return out[:20]

def _re_area_sql(areas):
    w, p = [], {}
    for i, (rg, dg) in enumerate(areas):
        p[f'r{i}'] = rg
        if dg: p[f'g{i}'] = dg; w.append(f'(region=:r{i} AND dong=:g{i})')
        else: w.append(f'region=:r{i}')
    return '(' + ' OR '.join(w) + ')', p

@app.route('/api/realestate/map')
def re_map():
    """건물마다 지번 + 거래: rows=[종류,구,동,건물,준공,거래유형,전용㎡,금액(만원),월세,층,계약일,직전금액,직전월세,직전계약일,1년건수]"""
    areas = _re_areas()
    if not areas: return jsonify({'error': 'area 필요'}), 400
    years = max(1, min(int(request.args.get('years', 3)), 10))
    props = [x for x in request.args.get('prop', 'APT,OFT').split(',') if x in ('APT', 'OFT')] or ['APT']
    aw, p = _re_area_sql(areas)
    now = datetime.now()
    q = dict(p, yf=now.year - years, cut=(now.year - 1) * 10000 + now.month * 100 + now.day)
    q.update({f'p{i}': x for i, x in enumerate(props)})
    conn = get_conn(); cur = conn.cursor()
    try:
        cur.arraysize = 1000
        cur.execute(f"""SELECT prop_type, region, dong, name, build_year, deal_type, area_m2, amt, mr, floor_no, ymd, p_amt, p_mr, p_ymd, n1 FROM (
            SELECT t.*, ROW_NUMBER() OVER (PARTITION BY prop_type, region, dong, name, deal_type, ag ORDER BY ymd DESC, amt DESC) rn,
              LEAD(amt) OVER (PARTITION BY prop_type, region, dong, name, deal_type, ag ORDER BY ymd DESC, amt DESC) p_amt,
              LEAD(mr) OVER (PARTITION BY prop_type, region, dong, name, deal_type, ag ORDER BY ymd DESC, amt DESC) p_mr,
              LEAD(ymd) OVER (PARTITION BY prop_type, region, dong, name, deal_type, ag ORDER BY ymd DESC, amt DESC) p_ymd,
              SUM(CASE WHEN ymd>=:cut THEN 1 ELSE 0 END) OVER (PARTITION BY prop_type, region, dong, name, deal_type, ag) n1
            FROM (SELECT DISTINCT prop_type, region, dong, name, build_year, deal_type, area_m2, ROUND(area_m2) ag,
                    CASE WHEN deal_type='S' THEN price ELSE deposit END amt, NVL(monthly_rent,0) mr, floor_no,
                    TO_NUMBER(deal_year)*10000+TO_NUMBER(deal_month)*100+TO_NUMBER(deal_day) ymd
                  FROM real_estate WHERE {aw} AND prop_type IN ({','.join(f':p{i}' for i in range(len(props)))}) AND deal_year>=:yf) t
            WHERE amt IS NOT NULL AND name IS NOT NULL) WHERE rn=1""", q)
        rows = [list(r) for r in cur.fetchall()]
        addr = {}
        try:
            cur.execute(f"SELECT prop_type, region, dong, name, jibun FROM re_addr WHERE {aw}", p)
            addr = {'|'.join(r[:4]): r[4] for r in cur.fetchall()}
        except Exception as e:
            print(f'⚠️ re_addr 못 읽음: {e}')
        return jsonify({'rows': rows, 'addr': addr, 'years': years})
    finally:
        cur.close(); conn.close()

# 토지 LND·단독다가구 DET·상업업무용 COM (scripts/fetch_re_extra.py → RE_EXTRA)
_X_CLS = {   # 갈래: 토지 = 대지·농지·임야·그 밖 / 상업 = 사무실·상가(그 밖 포함) / 단독 = 단독·다가구
    'LND': "CASE WHEN kind='대' THEN '대지' WHEN kind IN ('전','답','과수원') THEN '농지' WHEN kind='임야' THEN '임야' ELSE '그 밖' END",
    'COM': "CASE WHEN kind LIKE '업무%' THEN 'OFC' ELSE 'SHP' END",
    'DET': "NVL(kind,'-')"}

def _x_where(prop):
    """공통 조건 → (안쪽 SELECT, 바인드). jb = 지번이 다 나온 것만(별표가 있거나 없으면 NULL), u = 평당 계산용 면적"""
    areas = _re_areas()
    aw, p = _re_area_sql(areas)
    years = max(1, min(int(request.args.get('years', 3)), 10))
    ts = [t for t in request.args.get('t', 'S,J,W').split(',') if t in ('S', 'J', 'W')] or ['S']
    p.update(prop=prop, yf=datetime.now().year - years)
    p.update({f't{i}': t for i, t in enumerate(ts)})
    w = f"prop_type=:prop AND {aw} AND deal_year>=:yf AND deal_type IN ({','.join(f':t{i}' for i in range(len(ts)))})"
    amt = "CASE WHEN deal_type='S' THEN price ELSE deposit END"
    for k, col, op in (('pmin', amt, '>='), ('pmax', amt, '<='), ('amin', 'bldg_m2', '>='), ('amax', 'bldg_m2', '<=')):
        v = request.args.get(k)
        if v and not (prop == 'LND' and k[0] == 'a'):
            w += f' AND {col}{op}:{k}'; p[k] = float(v)
    return f"""SELECT region, dong, CASE WHEN jibun IS NULL OR jibun LIKE '%*%' THEN NULL ELSE jibun END jb, jibun, kind, {_X_CLS[prop]} cls, zoning,
        deal_type, land_m2, bldg_m2, floor_no, {amt} amt, NVL(monthly_rent,0) mr, deal_year*10000+deal_month*100+deal_day ymd, build_year, is_share,
        {'bldg_m2' if prop == 'COM' else 'land_m2'} u FROM re_extra WHERE {w}""", p

@app.route('/api/realestate/xsum')
def re_xsum():
    """묶음 요약(건수 제한 없음): rows=[구,동,지번(가려졌으면 null),갈래,거래유형,건수,1년건수,최근계약일,최근금액,최근월세,최근면적,㎡당 가운데값(만원, 지분 뺌),준공] + names={구|동|지번: 건물이름}"""
    prop = request.args.get('prop', 'LND')
    if prop not in _X_CLS or not _re_areas(): return jsonify({'error': 'area·prop 필요'}), 400
    sql, p = _x_where(prop)
    now = datetime.now()
    conn = get_conn(); cur = conn.cursor()
    try:
        cur.arraysize = 1000
        cur.execute(f"""SELECT region, dong, jb, cls, deal_type, COUNT(*), SUM(CASE WHEN ymd>=:cut THEN 1 ELSE 0 END), MAX(ymd),
              MAX(CASE WHEN rn=1 THEN amt END), MAX(CASE WHEN rn=1 THEN mr END), MAX(CASE WHEN rn=1 THEN u END),
              MEDIAN(CASE WHEN deal_type='S' AND is_share IS NULL AND u>0 THEN amt/u END), MAX(build_year)
            FROM (SELECT q.*, ROW_NUMBER() OVER (PARTITION BY region, dong, jb, cls, deal_type ORDER BY ymd DESC, amt DESC) rn FROM ({sql}) q)
            GROUP BY region, dong, jb, cls, deal_type""", dict(p, cut=(now.year - 1) * 10000 + now.month * 100 + now.day))
        rows = [list(r) for r in cur.fetchall()]
        names = {}
        if prop == 'COM':
            aw, ap = _re_area_sql(_re_areas())
            try:
                cur.execute(f"SELECT region, dong, jibun, name FROM re_addr WHERE {aw}", ap)
                names = {'|'.join(r[:3]): r[3] for r in cur.fetchall()}
            except Exception as e:
                print(f'⚠️ re_addr 못 읽음: {e}')
        return jsonify({'rows': rows, 'names': names})
    finally:
        cur.close(); conn.close()

@app.route('/api/realestate/xlist')
def re_xlist():
    """한 묶음의 거래 목록(최신 1,000건): area=구:동 하나 + jb=지번(없으면 지번이 가려진 것만)"""
    prop = request.args.get('prop', 'LND')
    if prop not in _X_CLS or not _re_areas(): return jsonify({'error': 'area·prop 필요'}), 400
    sql, p = _x_where(prop); jb = request.args.get('jb', '')
    if jb: p['jb'] = jb
    conn = get_conn(); cur = conn.cursor()
    try:
        cur.arraysize = 1000
        cur.execute(f"SELECT * FROM (SELECT q.*, COUNT(*) OVER () tot FROM ({sql}) q WHERE {'jb=:jb' if jb else 'jb IS NULL'} ORDER BY ymd DESC, amt DESC) WHERE ROWNUM<=1000", p)
        d = rows_to_list(cur, cur.fetchall())
        return jsonify({'total': d[0]['tot'] if d else 0, 'data': d})
    finally:
        cur.close(); conn.close()

@app.route('/api/realestate/stats')
def re_stats():
    prop = request.args.get('prop_type', 'APT')
    region = request.args.get('region', '')
    where = ['prop_type=:prop']; params = {'prop': prop}
    if region:
        regions = [r.strip() for r in region.split(',') if r.strip()]
        if len(regions) == 1:
            where.append('region=:region'); params['region'] = regions[0]
        else:
            ph = ','.join([f':rg{i}' for i in range(len(regions))])
            where.append(f'region IN ({ph})')
            for i, r in enumerate(regions): params[f'rg{i}'] = r
    w = ' AND '.join(where)
    conn = get_conn(); cur = conn.cursor()

    # summary (매매 기준)
    cur.execute(f"""SELECT COUNT(*), ROUND(AVG(price)), MAX(price), MIN(price)
        FROM real_estate WHERE {w} AND deal_type='S' AND price>0""", params)
    row = cur.fetchone()
    summary = {'count': row[0] or 0, 'avg_price': row[1] or 0, 'max_price': row[2] or 0, 'min_price': row[3] or 0}

    # top 아파트
    cur.execute(f"""SELECT * FROM (
        SELECT name, COUNT(*) cnt FROM real_estate WHERE {w} AND name IS NOT NULL
        GROUP BY name ORDER BY cnt DESC
    ) WHERE ROWNUM <= 5""", params)
    top_apts = [{'name': r[0], 'count': r[1]} for r in cur.fetchall()]

    # 연도별
    cur.execute(f"""SELECT deal_year AS year, ROUND(AVG(price)) avg_price, COUNT(*) count
        FROM real_estate WHERE {w} AND deal_type='S' AND price>0
        GROUP BY deal_year ORDER BY deal_year""", params)
    yearly = rows_to_list(cur, cur.fetchall())

    cur.close(); conn.close()
    return jsonify({'summary': summary, 'top_apts': top_apts, 'yearly': yearly})

# ══ categories ══
@app.route('/api/categories', methods=['GET'])
@require_admin_read  # (141) 로그인 없이 열려 있던 옛 게시판 읽기 — 관리자만
def list_categories():
    conn = get_conn(); cur = conn.cursor()
    cur.execute("SELECT id, name, sort_order FROM categories ORDER BY sort_order, id")
    data = rows_to_list(cur, cur.fetchall()); cur.close(); conn.close()
    return jsonify(data)

@app.route('/api/categories', methods=['POST'])
@require_auth
def add_category():
    d = request.get_json()
    if not d: return jsonify({'error': 'JSON 필요'}), 400
    name = (d.get('name') or '').strip()
    if not name: return jsonify({'error': '카테고리명을 입력하세요.'}), 400
    if len(name) > 20: return jsonify({'error': '20자 이내로 입력하세요.'}), 400
    conn = get_conn(); cur = conn.cursor()
    cur.execute("SELECT MAX(sort_order) FROM categories")
    mx = cur.fetchone()[0] or 0
    cur.execute("INSERT INTO categories (name, sort_order) VALUES (:n, :s)", {'n': name, 's': mx + 1})
    conn.commit(); cur.close(); conn.close()
    return jsonify({'ok': True}), 201

@app.route('/api/categories/<int:cat_id>', methods=['PUT'])
@require_auth
def update_category(cat_id):
    d = request.get_json()
    if not d: return jsonify({'error': 'JSON 필요'}), 400
    name = (d.get('name') or '').strip()
    if not name: return jsonify({'error': '카테고리명을 입력하세요.'}), 400
    conn = get_conn(); cur = conn.cursor()
    cur.execute("UPDATE categories SET name=:n WHERE id=:id", {'n': name, 'id': cat_id})
    conn.commit(); cur.close(); conn.close()
    return jsonify({'ok': True})

@app.route('/api/categories/<int:cat_id>', methods=['DELETE'])
@require_auth
def delete_category(cat_id):
    conn = get_conn(); cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM posts WHERE category=:c", {'c': str(cat_id)})
    cnt = cur.fetchone()[0]
    if cnt > 0:
        cur.close(); conn.close()
        return jsonify({'error': f'글 {cnt}건이 있어 삭제 불가. 글을 먼저 이동하세요.'}), 400
    cur.execute("DELETE FROM categories WHERE id=:id", {'id': cat_id})
    conn.commit(); cur.close(); conn.close()
    return jsonify({'ok': True})

# ══ posts ══
@app.route('/api/posts', methods=['GET'])
@require_admin_read  # (141) 로그인 없이 열려 있던 옛 게시판 읽기 — 관리자만
def list_posts():
    page = int(request.args.get('page', 1))
    per = int(request.args.get('per_page', 20))
    category = request.args.get('category', '')
    search = request.args.get('q', '')
    where = ['1=1']; params = {}
    if category: where.append('category=:cat'); params['cat'] = category
    if search:
        where.append("(UPPER(title) LIKE '%'||UPPER(:q)||'%' OR UPPER(CAST(content AS VARCHAR2(4000))) LIKE '%'||UPPER(:q2)||'%')")
        params['q'] = search
        params['q2'] = search
    w = ' AND '.join(where)
    conn = get_conn(); cur = conn.cursor()
    cur.execute(f"SELECT COUNT(*) FROM posts WHERE {w}", params)
    total = cur.fetchone()[0]
    offset = (page - 1) * per
    cur.execute(f"""SELECT * FROM (SELECT a.*, ROWNUM rn FROM (
        SELECT id, category, title, author, is_pinned, views, created_at, updated_at
        FROM posts WHERE {w} ORDER BY is_pinned DESC NULLS LAST, created_at DESC
    ) a WHERE ROWNUM <= :maxrow) WHERE rn > :minrow""",
        {**params, 'maxrow': offset + per, 'minrow': offset})
    posts = rows_to_list(cur, cur.fetchall())
    if posts:
        ids = [p['id'] for p in posts]
        ph = ','.join([f':cid{i}' for i in range(len(ids))])
        cp = {f'cid{i}': ids[i] for i in range(len(ids))}
        cur.execute(f"SELECT post_id, COUNT(*) cnt FROM comments WHERE post_id IN ({ph}) GROUP BY post_id", cp)
        cc = {r[0]: r[1] for r in cur.fetchall()}
        for p in posts:
            p['comment_count'] = cc.get(p['id'], 0)
            p['created_at'] = dt_str(p.get('created_at'))
            p['updated_at'] = dt_str(p.get('updated_at'))
    cur.close(); conn.close()
    return jsonify({'total': total, 'page': page, 'per_page': per, 'pages': (total+per-1)//per, 'data': posts})

@app.route('/api/posts/<int:post_id>', methods=['GET'])
@require_admin_read  # (141) 로그인 없이 열려 있던 옛 게시판 읽기 — 관리자만
def get_post(post_id):
    conn = get_conn(); cur = conn.cursor()
    cur.execute("UPDATE posts SET views=NVL(views,0)+1 WHERE id=:id", {'id': post_id})
    conn.commit()
    cur.execute("SELECT * FROM posts WHERE id=:id", {'id': post_id})
    row = cur.fetchone()
    if not row: cur.close(); conn.close(); return jsonify({'error': '글을 찾을 수 없습니다.'}), 404
    post = row_to_dict(cur, row)
    post['created_at'] = dt_str(post.get('created_at'))
    post['updated_at'] = dt_str(post.get('updated_at'))
    cur.execute("SELECT id,post_id,author,content,created_at FROM comments WHERE post_id=:pid ORDER BY created_at", {'pid': post_id})
    comments = rows_to_list(cur, cur.fetchall())
    for c in comments: c['created_at'] = dt_str(c.get('created_at'))
    post['comments'] = comments; cur.close(); conn.close()
    return jsonify(post)

@app.route('/api/posts', methods=['POST'])
@require_auth
def create_post():
    d = request.get_json()
    if not d: return jsonify({'error': 'JSON 필요'}), 400
    title = (d.get('title') or '').strip()
    content = (d.get('content') or '').strip()
    author = (d.get('author') or '').strip() or '익명'
    category = d.get('category', '')
    pinned = 1 if d.get('pinned') else 0
    if not title: return jsonify({'error': '제목을 입력하세요.'}), 400
    if not content: return jsonify({'error': '내용을 입력하세요.'}), 400
    conn = get_conn(); cur = conn.cursor()
    cur.execute("""INSERT INTO posts (category, title, author, content, is_pinned, views, created_at)
        VALUES (:cat, :title, :author, :content, :pinned, 0, SYSTIMESTAMP)""",
        {'cat': category, 'title': title, 'author': author, 'content': content, 'pinned': pinned})
    conn.commit()
    cur.execute("SELECT MAX(id) FROM posts"); new_id = cur.fetchone()[0]
    cur.close(); conn.close()
    return jsonify({'ok': True, 'id': new_id}), 201

@app.route('/api/posts/<int:post_id>', methods=['PUT'])
@require_auth
def update_post(post_id):
    d = request.get_json()
    if not d: return jsonify({'error': 'JSON 필요'}), 400
    conn = get_conn(); cur = conn.cursor()
    cur.execute("SELECT id FROM posts WHERE id=:id", {'id': post_id})
    if not cur.fetchone(): cur.close(); conn.close(); return jsonify({'error': '글을 찾을 수 없습니다.'}), 404
    title = (d.get('title') or '').strip()
    content = (d.get('content') or '').strip()
    author = (d.get('author') or '').strip() or '익명'
    category = d.get('category', '')
    pinned = 1 if d.get('pinned') else 0
    if not title or not content: cur.close(); conn.close(); return jsonify({'error': '제목과 내용을 입력하세요.'}), 400
    cur.execute("""UPDATE posts SET title=:title, author=:author, content=:content,
        category=:cat, is_pinned=:pinned, updated_at=SYSTIMESTAMP WHERE id=:id""",
        {'title': title, 'author': author, 'content': content, 'cat': category, 'pinned': pinned, 'id': post_id})
    conn.commit(); cur.close(); conn.close()
    return jsonify({'ok': True})

@app.route('/api/posts/<int:post_id>', methods=['DELETE'])
@require_auth
def delete_post(post_id):
    conn = get_conn(); cur = conn.cursor()
    cur.execute("SELECT id FROM posts WHERE id=:id", {'id': post_id})
    if not cur.fetchone(): cur.close(); conn.close(); return jsonify({'error': '글을 찾을 수 없습니다.'}), 404
    cur.execute("DELETE FROM comments WHERE post_id=:id", {'id': post_id})
    cur.execute("DELETE FROM posts WHERE id=:id", {'id': post_id})
    conn.commit(); cur.close(); conn.close()
    return jsonify({'ok': True})

# ══ notes (투자메모·일지) ══
@app.route('/api/note-categories', methods=['GET'])
@require_admin_read  # (141) 로그인 없이 열려 있던 옛 게시판 읽기 — 관리자만
def list_note_categories():
    conn = get_conn(); cur = conn.cursor()
    cur.execute("SELECT id, name, sort_order FROM note_categories ORDER BY sort_order, id")
    data = rows_to_list(cur, cur.fetchall()); cur.close(); conn.close()
    return jsonify(data)

@app.route('/api/note-categories', methods=['POST'])
@require_auth
def add_note_category():
    d = request.get_json()
    if not d: return jsonify({'error': 'JSON 필요'}), 400
    name = (d.get('name') or '').strip()
    if not name or len(name) > 20: return jsonify({'error': '1~20자 카테고리명을 입력하세요.'}), 400
    conn = get_conn(); cur = conn.cursor()
    cur.execute("SELECT MAX(sort_order) FROM note_categories"); mx = cur.fetchone()[0] or 0
    cur.execute("INSERT INTO note_categories (name, sort_order) VALUES (:n, :s)", {'n': name, 's': mx + 1})
    conn.commit(); cur.close(); conn.close()
    return jsonify({'ok': True}), 201

@app.route('/api/note-categories/<int:cat_id>', methods=['DELETE'])
@require_auth
def delete_note_category(cat_id):
    conn = get_conn(); cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM notes WHERE category=:c", {'c': str(cat_id)})
    cnt = cur.fetchone()[0]
    if cnt > 0: cur.close(); conn.close(); return jsonify({'error': f'글 {cnt}건이 있어 삭제 불가.'}), 400
    cur.execute("DELETE FROM note_categories WHERE id=:id", {'id': cat_id})
    conn.commit(); cur.close(); conn.close()
    return jsonify({'ok': True})

@app.route('/api/notes', methods=['GET'])
@require_admin_read
def list_notes():
    page = int(request.args.get('page', 1))
    per = int(request.args.get('per_page', 30))
    category = request.args.get('category', '')
    search = request.args.get('q', '')
    where = ['1=1']; params = {}
    if category: where.append('category=:cat'); params['cat'] = category
    if search:
        where.append("(UPPER(NVL(title,'')) LIKE '%'||UPPER(:q)||'%' OR UPPER(CAST(content AS VARCHAR2(4000))) LIKE '%'||UPPER(:q2)||'%')")
        params['q'] = search; params['q2'] = search
    w = ' AND '.join(where)
    conn = get_conn(); cur = conn.cursor()
    cur.execute(f"SELECT COUNT(*) FROM notes WHERE {w}", params)
    total = cur.fetchone()[0]
    offset = (page - 1) * per
    cur.execute(f"""SELECT * FROM (SELECT a.*, ROWNUM rn FROM (
        SELECT id, category, title, author, is_pinned, views, created_at, updated_at
        FROM notes WHERE {w} ORDER BY is_pinned DESC NULLS LAST, created_at DESC
    ) a WHERE ROWNUM <= :maxrow) WHERE rn > :minrow""",
        {**params, 'maxrow': offset + per, 'minrow': offset})
    notes = rows_to_list(cur, cur.fetchall())
    for n in notes:
        n['created_at'] = dt_str(n.get('created_at'))
        n['updated_at'] = dt_str(n.get('updated_at'))
    cur.close(); conn.close()
    return jsonify({'total': total, 'page': page, 'per_page': per, 'pages': (total+per-1)//per, 'data': notes})

@app.route('/api/notes/<int:note_id>', methods=['GET'])
@require_admin_read
def get_note(note_id):
    conn = get_conn(); cur = conn.cursor()
    cur.execute("UPDATE notes SET views=NVL(views,0)+1 WHERE id=:id", {'id': note_id})
    conn.commit()
    cur.execute("SELECT * FROM notes WHERE id=:id", {'id': note_id})
    row = cur.fetchone()
    if not row: cur.close(); conn.close(); return jsonify({'error': '글을 찾을 수 없습니다.'}), 404
    note = row_to_dict(cur, row)
    note['created_at'] = dt_str(note.get('created_at'))
    note['updated_at'] = dt_str(note.get('updated_at'))
    cur.close(); conn.close()
    return jsonify(note)

@app.route('/api/notes', methods=['POST'])
@require_auth
def create_note():
    d = request.get_json()
    if not d: return jsonify({'error': 'JSON 필요'}), 400
    title = (d.get('title') or '').strip()
    content = (d.get('content') or '').strip()
    author = (d.get('author') or '').strip() or '스윙파머'
    category = d.get('category', '')
    is_pinned = 1 if d.get('pinned') else 0
    if not content: return jsonify({'error': '내용을 입력하세요.'}), 400
    conn = get_conn(); cur = conn.cursor()
    cur.execute("""INSERT INTO notes (category, title, content, author, is_pinned, views, created_at)
        VALUES (:cat, :title, :content, :author, :pinned, 0, SYSTIMESTAMP)""",
        {'cat': category, 'title': title, 'content': content, 'author': author, 'pinned': is_pinned})
    conn.commit()
    cur.execute("SELECT MAX(id) FROM notes"); new_id = cur.fetchone()[0]
    cur.close(); conn.close()
    return jsonify({'ok': True, 'id': new_id}), 201

@app.route('/api/notes/<int:note_id>', methods=['PUT'])
@require_auth
def update_note(note_id):
    d = request.get_json()
    if not d: return jsonify({'error': 'JSON 필요'}), 400
    conn = get_conn(); cur = conn.cursor()
    cur.execute("SELECT id FROM notes WHERE id=:id", {'id': note_id})
    if not cur.fetchone(): cur.close(); conn.close(); return jsonify({'error': '글을 찾을 수 없습니다.'}), 404
    title = (d.get('title') or '').strip()
    content = (d.get('content') or '').strip()
    author = (d.get('author') or '').strip() or '스윙파머'
    category = d.get('category', '')
    is_pinned = 1 if d.get('pinned') else 0
    if not content: cur.close(); conn.close(); return jsonify({'error': '내용을 입력하세요.'}), 400
    cur.execute("""UPDATE notes SET title=:title, author=:author, content=:content,
        category=:cat, is_pinned=:pinned, updated_at=SYSTIMESTAMP WHERE id=:id""",
        {'title': title, 'author': author, 'content': content, 'cat': category, 'pinned': is_pinned, 'id': note_id})
    conn.commit(); cur.close(); conn.close()
    return jsonify({'ok': True})

@app.route('/api/notes/<int:note_id>', methods=['DELETE'])
@require_auth
def delete_note(note_id):
    conn = get_conn(); cur = conn.cursor()
    cur.execute("SELECT id FROM notes WHERE id=:id", {'id': note_id})
    if not cur.fetchone(): cur.close(); conn.close(); return jsonify({'error': '글을 찾을 수 없습니다.'}), 404
    cur.execute("DELETE FROM notes WHERE id=:id", {'id': note_id})
    conn.commit(); cur.close(); conn.close()
    return jsonify({'ok': True})

# ══ exchange rates (수출입은행) ══
@app.route('/api/rates/exchange')
def rates_exchange():
    """환율 조회. ?cur=USD,JPY,EUR &days=90 &from=2026-01-01 &to=2026-09-29"""
    cur_filter = request.args.get('cur', '')  # 쉼표 구분 통화코드
    days = request.args.get('days', '')
    date_from = request.args.get('from', '')
    date_to = request.args.get('to', '')
    latest = request.args.get('latest', '')  # latest=1 → 최신 1일

    where = []; params = {}
    if cur_filter:
        curs = [c.strip() for c in cur_filter.split(',') if c.strip()]
        if curs:
            ph = ','.join([f':c{i}' for i in range(len(curs))])
            where.append(f'cur_unit IN ({ph})')
            for i, c in enumerate(curs): params[f'c{i}'] = c

    if latest == '1':
        where.append('rate_date = (SELECT MAX(rate_date) FROM exchange_rates)')
    else:
        if days:
            where.append(f"rate_date >= TRUNC(SYSDATE) - :days")
            params['days'] = int(days)
        if date_from:
            where.append("rate_date >= TO_DATE(:df, 'YYYY-MM-DD')")
            params['df'] = date_from
        if date_to:
            where.append("rate_date <= TO_DATE(:dt, 'YYYY-MM-DD')")
            params['dt'] = date_to

    w = ' AND '.join(where) if where else '1=1'
    conn = get_conn(); cur = conn.cursor()
    cur.execute(f"""SELECT TO_CHAR(rate_date,'YYYY-MM-DD') AS rate_date, cur_unit, cur_nm,
        deal_bas_r, ttb, tts, bkpr, kftc_deal_bas_r, kftc_bkpr,
        yy_efee_r, ten_dd_efee_r
        FROM exchange_rates WHERE {w} ORDER BY rate_date DESC, cur_unit""", params)
    data = rows_to_list(cur, cur.fetchall())
    cur.close(); conn.close()
    return jsonify({'count': len(data), 'data': data})

@app.route('/api/rates/exchange/currencies')
def rates_currencies():
    """DB에 있는 통화 목록."""
    conn = get_conn(); cur = conn.cursor()
    cur.execute("""SELECT cur_unit, cur_nm, COUNT(*) cnt,
        TO_CHAR(MIN(rate_date),'YYYY-MM-DD') first_date,
        TO_CHAR(MAX(rate_date),'YYYY-MM-DD') last_date
        FROM exchange_rates GROUP BY cur_unit, cur_nm ORDER BY cnt DESC""")
    data = rows_to_list(cur, cur.fetchall())
    cur.close(); conn.close()
    return jsonify(data)

@app.route('/api/rates/interest')
def rates_interest():
    """금리 조회. ?type=AP02,AP03 &days=90 &item=한국은행 기준금리"""
    dtype = request.args.get('type', '')
    days = request.args.get('days', '')
    date_from = request.args.get('from', '')
    date_to = request.args.get('to', '')
    item = request.args.get('item', '')
    latest = request.args.get('latest', '')

    where = []; params = {}
    if dtype:
        types = [t.strip() for t in dtype.split(',') if t.strip()]
        if types:
            ph = ','.join([f':t{i}' for i in range(len(types))])
            where.append(f'data_type IN ({ph})')
            for i, t in enumerate(types): params[f't{i}'] = t
    if item:
        where.append("item_nm LIKE '%'||:item||'%'")
        params['item'] = item
    if latest == '1':
        where.append('rate_date = (SELECT MAX(rate_date) FROM interest_rates)')
    else:
        if days:
            where.append(f"rate_date >= TRUNC(SYSDATE) - :days")
            params['days'] = int(days)
        if date_from:
            where.append("rate_date >= TO_DATE(:df, 'YYYY-MM-DD')")
            params['df'] = date_from
        if date_to:
            where.append("rate_date <= TO_DATE(:dt, 'YYYY-MM-DD')")
            params['dt'] = date_to

    w = ' AND '.join(where) if where else '1=1'
    conn = get_conn(); cur = conn.cursor()
    cur.execute(f"""SELECT TO_CHAR(rate_date,'YYYY-MM-DD') AS rate_date,
        data_type, item_code, item_nm, rate
        FROM interest_rates WHERE {w} ORDER BY rate_date DESC, data_type, item_code""", params)
    data = rows_to_list(cur, cur.fetchall())
    cur.close(); conn.close()
    return jsonify({'count': len(data), 'data': data})

@app.route('/api/rates/interest/items')
def rates_interest_items():
    """DB에 있는 금리 항목 목록."""
    conn = get_conn(); cur = conn.cursor()
    cur.execute("""SELECT data_type, item_code, item_nm, COUNT(*) cnt,
        TO_CHAR(MIN(rate_date),'YYYY-MM-DD') first_date,
        TO_CHAR(MAX(rate_date),'YYYY-MM-DD') last_date
        FROM interest_rates GROUP BY data_type, item_code, item_nm
        ORDER BY data_type, cnt DESC""")
    data = rows_to_list(cur, cur.fetchall())
    cur.close(); conn.close()
    return jsonify(data)

# ══ gold prices (금시세) ══
@app.route('/api/rates/gold')
def rates_gold():
    """금시세 조회. ?days=365 &from=2020-01-01 &to=2026-09-29 &latest=1 &unit=usd|krw"""
    days = request.args.get('days', '')
    date_from = request.args.get('from', '')
    date_to = request.args.get('to', '')
    latest = request.args.get('latest', '')
    unit = request.args.get('unit', '')  # usd or krw

    where = []; params = {}
    if latest == '1':
        where.append('price_date = (SELECT MAX(price_date) FROM gold_prices)')
    else:
        if days:
            where.append("price_date >= TRUNC(SYSDATE) - :days")
            params['days'] = int(days)
        if date_from:
            where.append("price_date >= TO_DATE(:df, 'YYYY-MM-DD')")
            params['df'] = date_from
        if date_to:
            where.append("price_date <= TO_DATE(:dt, 'YYYY-MM-DD')")
            params['dt'] = date_to

    w = ' AND '.join(where) if where else '1=1'
    conn = get_conn(); cur = conn.cursor()
    cur.execute(f"""SELECT TO_CHAR(price_date,'YYYY-MM-DD') AS price_date,
        price_usd, price_krw_g, usd_krw, source
        FROM gold_prices WHERE {w} ORDER BY price_date DESC""", params)
    data = rows_to_list(cur, cur.fetchall())
    cur.close(); conn.close()
    return jsonify({'count': len(data), 'data': data})

@app.route('/api/rates/gold/summary')
def rates_gold_summary():
    """금시세 요약 (총 건수, 범위, KRW 변환 건수)."""
    conn = get_conn(); cur = conn.cursor()
    cur.execute("""SELECT COUNT(*) total,
        COUNT(price_krw_g) krw_count,
        TO_CHAR(MIN(price_date),'YYYY-MM-DD') first_date,
        TO_CHAR(MAX(price_date),'YYYY-MM-DD') last_date
        FROM gold_prices""")
    data = rows_to_list(cur, cur.fetchall())
    cur.close(); conn.close()
    return jsonify(data[0] if data else {})

# ══ file upload ══
UPLOAD_DIR = os.path.expanduser('~/uploads')
ALLOWED_MIME = {'image/jpeg', 'image/png', 'image/gif', 'image/webp'}
ALLOWED_EXT = {'.jpg', '.jpeg', '.png', '.gif', '.webp'}

@app.route('/api/upload', methods=['POST'])
@require_auth
def upload_file():
    if 'file' not in request.files:
        return jsonify({'error': '파일이 없습니다.'}), 400
    f = request.files['file']
    if not f.filename:
        return jsonify({'error': '파일이 없습니다.'}), 400
    if f.content_type not in ALLOWED_MIME:
        return jsonify({'error': '이미지 파일만 가능합니다. (jpg, png, gif, webp)'}), 400
    ext = os.path.splitext(f.filename)[1].lower()
    if ext not in ALLOWED_EXT:
        ext = '.jpg'
    now = datetime.now()
    subdir = now.strftime('%Y/%m')
    upload_dir = os.path.join(UPLOAD_DIR, subdir)
    os.makedirs(upload_dir, exist_ok=True)
    stored_name = uuid.uuid4().hex[:12] + ext
    stored_path = f'{subdir}/{stored_name}'
    full_path = os.path.join(upload_dir, stored_name)
    f.save(full_path)
    file_size = os.path.getsize(full_path)
    conn = get_conn(); cur = conn.cursor()
    cur.execute("""INSERT INTO attachments (original_name, stored_path, file_size, mime_type, created_at)
        VALUES (:orig, :path, :fsize, :mtype, SYSTIMESTAMP)""",
        {'orig': f.filename, 'path': stored_path, 'fsize': file_size, 'mtype': f.content_type})
    conn.commit()
    cur.execute("SELECT MAX(id) FROM attachments"); file_id = cur.fetchone()[0]
    cur.close(); conn.close()
    url = f'https://swingfarmer.duckdns.org/uploads/{stored_path}'
    return jsonify({'ok': True, 'id': file_id, 'url': url, 'name': f.filename, 'size': file_size}), 201

@app.route('/api/files/<int:file_id>', methods=['DELETE'])
@require_auth
def delete_file(file_id):
    conn = get_conn(); cur = conn.cursor()
    cur.execute("SELECT stored_path FROM attachments WHERE id=:id", {'id': file_id})
    row = cur.fetchone()
    if not row: cur.close(); conn.close(); return jsonify({'error': '파일을 찾을 수 없습니다.'}), 404
    full_path = os.path.join(UPLOAD_DIR, row[0])
    if os.path.exists(full_path):
        os.remove(full_path)
    cur.execute("DELETE FROM attachments WHERE id=:id", {'id': file_id})
    conn.commit(); cur.close(); conn.close()
    return jsonify({'ok': True})

@app.route('/api/files', methods=['GET'])
@require_admin_read  # (141) 로그인 없이 열려 있던 옛 게시판 읽기 — 관리자만
def list_files():
    conn = get_conn(); cur = conn.cursor()
    cur.execute("""SELECT id, original_name, stored_path, file_size, mime_type, created_at
        FROM attachments ORDER BY created_at DESC FETCH FIRST 100 ROWS ONLY""")
    data = rows_to_list(cur, cur.fetchall())
    for d in data:
        d['url'] = f"https://swingfarmer.duckdns.org/uploads/{d['stored_path']}"
        d['created_at'] = dt_str(d.get('created_at'))
    cur.close(); conn.close()
    return jsonify({'data': data})

# ══ comments ══
@app.route('/api/posts/<int:post_id>/comments', methods=['POST'])
@require_auth
def add_comment(post_id):
    d = request.get_json()
    if not d: return jsonify({'error': 'JSON 필요'}), 400
    author = (d.get('author') or '').strip() or '익명'
    content = (d.get('content') or '').strip()
    if not content: return jsonify({'error': '댓글 내용을 입력하세요.'}), 400
    conn = get_conn(); cur = conn.cursor()
    cur.execute("SELECT id FROM posts WHERE id=:id", {'id': post_id})
    if not cur.fetchone(): cur.close(); conn.close(); return jsonify({'error': '글을 찾을 수 없습니다.'}), 404
    cur.execute("INSERT INTO comments (post_id,author,content,created_at) VALUES (:pid,:a,:c,SYSTIMESTAMP)",
        {'pid': post_id, 'a': author, 'c': content})
    conn.commit(); cur.close(); conn.close()
    return jsonify({'ok': True}), 201

@app.route('/api/comments/<int:comment_id>', methods=['DELETE'])
@require_auth
def delete_comment(comment_id):
    conn = get_conn(); cur = conn.cursor()
    cur.execute("DELETE FROM comments WHERE id=:id", {'id': comment_id})
    conn.commit(); cur.close(); conn.close()
    return jsonify({'ok': True})

# ══ DAILY_PRICES (종가 히스토리) ══

@app.route('/api/prices/daily')
def prices_daily():
    """
    종가 히스토리 조회.
    필수: ?codes=005930,000660  (쉼표 구분, 최대 20개)
    선택: &from=2026-07-01 &to=2026-10-13 &days=30
    반환: {count, data: [{stock_code, trade_date, open, high, low, close, volume}, ...]}
    """
    codes_raw = request.args.get('codes', '')
    if not codes_raw:
        return jsonify({'error': 'codes 파라미터 필요 (예: ?codes=005930,000660)'}), 400

    codes = [c.strip() for c in codes_raw.split(',') if c.strip()][:20]
    if not codes:
        return jsonify({'error': '유효한 종목코드 없음'}), 400

    days = request.args.get('days', '')
    date_from = request.args.get('from', '')
    date_to = request.args.get('to', '')

    where = []
    params = {}

    # 종목코드 IN 조건
    code_binds = []
    for i, c in enumerate(codes):
        key = f'c{i}'
        code_binds.append(f':{key}')
        params[key] = c
    where.append(f'stock_code IN ({",".join(code_binds)})')

    if days:
        where.append("trade_date >= TRUNC(SYSDATE) - :days")
        params['days'] = int(days)
    if date_from:
        where.append("trade_date >= TO_DATE(:df, 'YYYY-MM-DD')")
        params['df'] = date_from
    if date_to:
        where.append("trade_date <= TO_DATE(:dt, 'YYYY-MM-DD')")
        params['dt'] = date_to

    w = ' AND '.join(where)
    conn = get_conn(); cur = conn.cursor()
    cur.execute(f"""SELECT stock_code,
        TO_CHAR(trade_date,'YYYY-MM-DD') AS trade_date,
        open_price, high_price, low_price, close_price, volume,
        NVL(trade_amount, 0) AS trade_amount
        FROM daily_prices WHERE {w}
        ORDER BY stock_code, trade_date""", params)
    data = rows_to_list(cur, cur.fetchall())
    cur.close(); conn.close()
    return jsonify({'count': len(data), 'data': data})


@app.route('/api/prices/period')
def prices_period():
    """
    (145) 주봉·월봉 긴 기간 — /stock-tools/chart/ 용 (scripts/fetch_period_prices.py가 채움, KRX·수정주가).
    필수: ?code=003490&p=W|M
    반환: {count, data: [{trade_date, open_price, high_price, low_price, close_price, volume}, ...]} (날짜 오름차순)
    표가 아직 없으면 count 0.
    """
    code = (request.args.get('code', '') or '').strip().upper()
    p = (request.args.get('p', '') or '').strip().upper()
    if not _re.match(r'^[0-9A-Z]{6}$', code) or p not in ('W', 'M'):
        return jsonify({'error': 'code(6자리)·p(W 또는 M) 필요'}), 400
    conn = get_conn(); cur = conn.cursor()
    try:
        cur.execute("""SELECT TO_CHAR(trade_date,'YYYY-MM-DD') AS trade_date,
            open_price, high_price, low_price, close_price, volume
            FROM period_prices WHERE period = :p AND stock_code = :c
            ORDER BY trade_date""", {'p': p, 'c': code})
        data = rows_to_list(cur, cur.fetchall())
    except Exception as e:
        if 'ORA-00942' in str(e):
            data = []
        else:
            raise
    finally:
        cur.close(); conn.close()
    return jsonify({'count': len(data), 'data': data})


@app.route('/api/prices/daily/changes')
def prices_daily_changes():
    """
    기간별 등락률 비교.
    선택: &from=2026-07-01 &to=2026-10-13 (기본: 최근 vs 30일전)
    반환: [{stock_code, start_date, start_price, end_date, end_price, change_pct}, ...]
    """
    date_from = request.args.get('from', '')
    date_to = request.args.get('to', '')

    conn = get_conn(); cur = conn.cursor()

    # 기준일 결정
    if date_to:
        end_sql = "TO_DATE(:dt, 'YYYY-MM-DD')"
        params_end = {'dt': date_to}
    else:
        end_sql = "(SELECT MAX(trade_date) FROM daily_prices)"
        params_end = {}

    if date_from:
        start_sql = "TO_DATE(:df, 'YYYY-MM-DD')"
        params_start = {'df': date_from}
    else:
        start_sql = f"({end_sql} - 30)"
        params_start = dict(params_end)

    params = {**params_start, **params_end}

    # avg_trade_amount용 바인드 변수 (from/to 재사용 — 접두사 분리)
    avg_params = {}
    if date_from:
        avg_start_sql = "TO_DATE(:af, 'YYYY-MM-DD')"
        avg_params['af'] = date_from
    else:
        if date_to:
            avg_start_sql = f"(TO_DATE(:at2, 'YYYY-MM-DD') - 30)"
            avg_params['at2'] = date_to
        else:
            avg_start_sql = "((SELECT MAX(trade_date) FROM daily_prices) - 30)"
    if date_to:
        avg_end_sql = "TO_DATE(:at, 'YYYY-MM-DD')"
        avg_params['at'] = date_to
    else:
        avg_end_sql = "(SELECT MAX(trade_date) FROM daily_prices)"

    params = {**params_start, **params_end, **avg_params}

    cur.execute(f"""
    WITH end_prices AS (
        SELECT stock_code, close_price, trade_date,
            ROW_NUMBER() OVER (PARTITION BY stock_code ORDER BY trade_date DESC) rn
        FROM daily_prices WHERE trade_date <= {end_sql}
    ),
    start_prices AS (
        SELECT stock_code, close_price, trade_date,
            ROW_NUMBER() OVER (PARTITION BY stock_code ORDER BY trade_date ASC) rn
        FROM daily_prices WHERE trade_date >= {start_sql}
    ),
    avg_vol AS (
        SELECT stock_code,
            ROUND(AVG(NVL(trade_amount, 0))) AS avg_trade_amount
        FROM daily_prices
        WHERE trade_date >= {avg_start_sql} AND trade_date <= {avg_end_sql}
        GROUP BY stock_code
    )
    SELECT e.stock_code,
        TO_CHAR(s.trade_date,'YYYY-MM-DD') AS start_date,
        s.close_price AS start_price,
        TO_CHAR(e.trade_date,'YYYY-MM-DD') AS end_date,
        e.close_price AS end_price,
        ROUND((e.close_price - s.close_price) / s.close_price * 100, 2) AS change_pct,
        NVL(v.avg_trade_amount, 0) AS avg_trade_amount
    FROM end_prices e
    JOIN start_prices s ON e.stock_code = s.stock_code
    LEFT JOIN avg_vol v ON e.stock_code = v.stock_code
    WHERE e.rn = 1 AND s.rn = 1 AND s.close_price > 0
    ORDER BY change_pct DESC
    """, params)

    data = rows_to_list(cur, cur.fetchall())
    cur.close(); conn.close()
    return jsonify({'count': len(data), 'data': data})


@app.route('/api/prices/daily/sparklines')
def prices_daily_sparklines():
    """
    카드용 미니 스파크라인 — 종목별 일별 거래대금 배열.
    ?from=2026-07-31&to=2026-10-15
    반환: {"005930": [5400, 5200, ...], ...}  (백만원 단위)
    """
    date_from = request.args.get('from', '')
    date_to = request.args.get('to', '')
    if not date_from or not date_to:
        return jsonify({'error': 'from, to 필수'}), 400

    conn = get_conn(); cur = conn.cursor()
    cur.execute("""SELECT stock_code, NVL(trade_amount, 0) AS trade_amount
        FROM daily_prices
        WHERE trade_date >= TO_DATE(:df, 'YYYY-MM-DD')
          AND trade_date <= TO_DATE(:dt, 'YYYY-MM-DD')
          AND stock_code NOT IN ('KS11', 'KQ11')
        ORDER BY stock_code, trade_date""",
        {'df': date_from, 'dt': date_to})

    result = {}
    for row in cur:
        code = row[0]
        amt = round((row[1] or 0) / 1_000_000)  # 백만원 단위
        if code not in result:
            result[code] = []
        result[code].append(amt)

    cur.close(); conn.close()
    return jsonify(result)


@app.route('/api/prices/daily/summary')
def prices_daily_summary():
    """DB 현황 요약."""
    conn = get_conn(); cur = conn.cursor()
    cur.execute("""SELECT COUNT(*) total_rows,
        COUNT(DISTINCT stock_code) stock_count,
        TO_CHAR(MIN(trade_date),'YYYY-MM-DD') first_date,
        TO_CHAR(MAX(trade_date),'YYYY-MM-DD') last_date
        FROM daily_prices""")
    data = rows_to_list(cur, cur.fetchall())
    cur.close(); conn.close()
    return jsonify(data[0] if data else {})


# ══ user settings (키-값 저장) ══

@app.route('/api/settings/<key>')
@require_admin_read  # (141) 로그인 없이 열려 있던 옛 게시판 읽기 — 관리자만
def get_setting(key):
    """설정값 조회 — (141) 관리자만 (예전엔 인증 불필요)."""
    conn = get_conn(); cur = conn.cursor()
    try:
        cur.execute("SELECT setting_value FROM user_settings WHERE setting_key = :k", {'k': key})
        row = cur.fetchone()
        if not row:
            return jsonify({'key': key, 'value': None})
        val = row[0]
        if hasattr(val, 'read'):
            val = val.read()
        return jsonify({'key': key, 'value': val})
    finally:
        cur.close(); conn.close()

@app.route('/api/settings/<key>', methods=['POST'])
@require_auth
def save_setting(key):
    """설정값 저장 (인증 필요)."""
    data = request.get_json(force=True) or {}
    value = data.get('value', '')
    if not value:
        return jsonify({'error': 'value 필요'}), 400
    if len(value) > 50000:
        return jsonify({'error': '값이 너무 큼 (50KB 제한)'}), 400
    conn = get_conn(); cur = conn.cursor()
    try:
        cur.execute("""MERGE INTO user_settings t
            USING (SELECT :k AS setting_key FROM dual) s
            ON (t.setting_key = s.setting_key)
            WHEN MATCHED THEN UPDATE SET setting_value = :v, updated_at = SYSTIMESTAMP
            WHEN NOT MATCHED THEN INSERT (setting_key, setting_value) VALUES (:k, :v)""",
            {'k': key, 'v': value})
        conn.commit()
        return jsonify({'ok': True, 'key': key})
    finally:
        cur.close(); conn.close()


# ══ sector prices (업종지수) ══

@app.route('/api/sector-prices')
def sector_prices():
    """
    업종지수 일봉 데이터.
    ?days=60  (기본: 60)
    ?sectors=0001,0008  (선택: 특정 업종만)
    반환: {sectors: [{code, name}], data: [{sector_code, trade_date, open, high, low, close, volume}]}
    """
    days = int(request.args.get('days', 60))
    sectors_raw = request.args.get('sectors', '')

    conn = get_conn(); cur = conn.cursor()

    where = ["trade_date >= TRUNC(SYSDATE) - :days"]
    params = {'days': days}

    if sectors_raw:
        codes = [c.strip() for c in sectors_raw.split(',') if c.strip()][:30]
        binds = []
        for i, c in enumerate(codes):
            key = f's{i}'
            binds.append(f':{key}')
            params[key] = c
        where.append(f'sector_code IN ({",".join(binds)})')

    w = ' AND '.join(where)

    # 업종 목록
    cur.execute(f"SELECT DISTINCT sector_code, sector_name FROM sector_prices WHERE {w} ORDER BY sector_code", params)
    sector_list = [{'code': r[0], 'name': r[1]} for r in cur.fetchall()]

    # 일봉 데이터
    cur.execute(f"""SELECT sector_code,
        TO_CHAR(trade_date,'YYYY-MM-DD') AS trade_date,
        open_price, high_price, low_price, close_price, volume, trade_amount
        FROM sector_prices WHERE {w}
        ORDER BY sector_code, trade_date""", params)
    data = rows_to_list(cur, cur.fetchall())
    cur.close(); conn.close()
    return jsonify({'sectors': sector_list, 'count': len(data), 'data': data})


# ══ 국제유가·석유제품 (오피넷, 107) ══
# 오피넷 약관(복제·유통·제3자 이용 금지) 때문에 공개 JSON으로 두지 않고 관리자 로그인일 때만 줌

@app.route('/api/oil-intl')
@require_auth
def oil_intl():
    """?days=30 → {count, data:[{price_date, dubai, brent, wti, kero(=항공유), ...}]} 날짜 오름차순."""
    days = max(1, min(int(request.args.get('days', 30)), 6000))
    conn = get_conn(); cur = conn.cursor()
    try:
        cur.execute("""SELECT TO_CHAR(price_date,'YYYY-MM-DD') AS price_date,
            dubai, brent, wti, gas95, gas92, kero, diesel001, diesel005, hsfo, naphtha
            FROM oil_intl_prices WHERE price_date >= TRUNC(SYSDATE) - :days
            ORDER BY price_date""", {'days': days})
        data = rows_to_list(cur, cur.fetchall())
    finally:
        cur.close(); conn.close()
    return jsonify({'count': len(data), 'source': '오피넷(한국석유공사)', 'data': data})


def _futures_expiry_dates(start_year=2024, end_year=2028):
    """KOSPI200 선물 만기일 목록 (3/6/9/12월 둘째 목요일)."""
    from datetime import date, timedelta
    expiries = []
    for year in range(start_year, end_year + 1):
        for month in [3, 6, 9, 12]:
            first_day = date(year, month, 1)
            days_to_thu = (3 - first_day.weekday()) % 7
            second_thu = first_day + timedelta(days=days_to_thu + 7)
            expiries.append(second_thu)
    return sorted(expiries)

def _get_expiry_key(dt_str, expiry_dates):
    """날짜 문자열(YYYY-MM-DD) → 해당 만기 키(YYYY-MM) 반환."""
    from datetime import date
    d = date.fromisoformat(dt_str)
    for exp in expiry_dates:
        if d <= exp:
            return f"{exp.year}-{exp.month:02d}"
    return f"{expiry_dates[-1].year}-{expiry_dates[-1].month:02d}"

def _build_expiry_periods(expiry_dates, data_start, data_end):
    """사용 가능한 만기 기간 목록 반환."""
    from datetime import date, timedelta
    periods = []
    for i, exp in enumerate(expiry_dates):
        prev_exp = expiry_dates[i - 1] if i > 0 else date(2020, 1, 1)
        period_start = prev_exp + timedelta(days=1)
        period_end = exp
        if period_end < data_start or period_start > data_end:
            continue
        ym = f"{exp.year}-{exp.month:02d}"
        label = f"{exp.year % 100}.{exp.month:02d}월물"
        periods.append({
            'key': ym, 'label': label,
            'start': str(max(period_start, data_start)),
            'end': str(min(period_end, data_end)),
            'expiry_date': str(exp)
        })
    return periods

@app.route('/api/futures-investor')
def futures_investor():
    """
    선물 투자자별 매매동향 (만기별 누적 리셋).
    ?days=999 (기본 999: 전체), ?expiry=current|all|YYYY-MM
    반환: {expiries[], current_expiry, data[]}
    data 각 행: dt, ..., expiry_key, exp_cum_qty, exp_cum_amt, exp_equiv_idx,
                total_cum_qty, total_cum_amt, total_equiv_idx
    """
    from datetime import date
    days = int(request.args.get('days', 999))

    conn = get_conn(); cur = conn.cursor()
    cur.execute("""SELECT TO_CHAR(trade_date,'YYYY-MM-DD') AS dt,
        institution_qty, corp_other_qty, individual_qty, foreign_qty,
        institution_amt, corp_other_amt, individual_amt, foreign_amt,
        kospi200_close, kospi_close
        FROM futures_investor
        WHERE trade_date >= TRUNC(SYSDATE) - :days
        ORDER BY trade_date""", {'days': days})
    data = rows_to_list(cur, cur.fetchall())
    cur.close(); conn.close()

    if not data:
        return jsonify({'count': 0, 'expiries': [], 'current_expiry': None, 'data': []})

    # 만기일 목록 생성
    expiry_dates = _futures_expiry_dates()
    data_start = date.fromisoformat(data[0]['dt'])
    data_end = date.fromisoformat(data[-1]['dt'])

    # 만기별 기간 목록
    periods = _build_expiry_periods(expiry_dates, data_start, data_end)

    # 현재 만기 키
    today = date.today()
    current_expiry = _get_expiry_key(str(today), expiry_dates)

    # 누적 계산: 만기별 + 전체
    total_cum_qty = 0
    total_cum_amt = 0
    exp_cums = {}  # {expiry_key: {'qty': 0, 'amt': 0}}

    for row in data:
        fq = row.get('foreign_qty') or 0
        fa = row.get('foreign_amt') or 0
        ek = _get_expiry_key(row['dt'], expiry_dates)
        row['expiry_key'] = ek

        # 만기별 누적
        if ek not in exp_cums:
            exp_cums[ek] = {'qty': 0, 'amt': 0}
        exp_cums[ek]['qty'] += fq
        exp_cums[ek]['amt'] += fa
        row['exp_cum_qty'] = exp_cums[ek]['qty']
        row['exp_cum_amt'] = exp_cums[ek]['amt']
        if exp_cums[ek]['qty'] != 0:
            row['exp_equiv_idx'] = round(exp_cums[ek]['amt'] / (exp_cums[ek]['qty'] * 250000), 2)
        else:
            row['exp_equiv_idx'] = 0

        # 전체 누적 (하위호환)
        total_cum_qty += fq
        total_cum_amt += fa
        row['foreign_cum_qty'] = total_cum_qty
        row['foreign_cum_amt'] = total_cum_amt
        if total_cum_qty != 0:
            row['equiv_idx'] = round(total_cum_amt / (total_cum_qty * 250000), 2)
        else:
            row['equiv_idx'] = 0

    return jsonify({
        'count': len(data),
        'expiries': periods,
        'current_expiry': current_expiry,
        'data': data
    })


# ── 뉴스 API (VM 로컬 ~/news_data/) ──
NEWS_DATA_DIR = os.path.expanduser('~/news_data')

@app.route('/api/news')
@require_admin_read   # (182) RSS는 개인 이용만 허락 — 관리자만
def api_news():
    """최신 뉴스 (news.json)."""
    path = os.path.join(NEWS_DATA_DIR, 'news.json')
    if not os.path.exists(path):
        return jsonify({'error': 'news.json 없음'}), 404
    with open(path, 'r', encoding='utf-8') as f:
        return jsonify(json.load(f))

@app.route('/api/news/archive')
@require_admin_read   # (182) RSS는 개인 이용만 허락 — 관리자만
def api_news_archive_index():
    """뉴스 아카이브 인덱스."""
    path = os.path.join(NEWS_DATA_DIR, 'archive', 'index.json')
    if not os.path.exists(path):
        return jsonify({'dates': [], 'latest': None})
    with open(path, 'r', encoding='utf-8') as f:
        return jsonify(json.load(f))

@app.route('/api/news/archive/<date>')
@require_admin_read   # (182) RSS는 개인 이용만 허락 — 관리자만
def api_news_archive_date(date):
    """특정 날짜 뉴스 아카이브."""
    import re as _re
    if not _re.match(r'^\d{4}-\d{2}-\d{2}$', date):
        return jsonify({'error': '날짜 형식 오류 (YYYY-MM-DD)'}), 400
    path = os.path.join(NEWS_DATA_DIR, 'archive', f'{date}.json')
    if not os.path.exists(path):
        return jsonify({'error': f'{date} 아카이브 없음'}), 404
    with open(path, 'r', encoding='utf-8') as f:
        return jsonify(json.load(f))


# ── 장중 준실시간 시세 (VM 로컬 ~/sf_live/prices_live.json) ──
# scripts/fetch_live_prices.py 가 평일 장중 1분마다 갱신. 여기서는 파일만 읽어서 내려줌 (KIS 호출 없음).
LIVE_PRICE_FILE = os.path.join(os.path.expanduser(os.environ.get('SF_LIVE_DIR', '~/sf_live')), 'prices_live.json')
_live_cache = {'mtime': 0, 'data': None}

@app.route('/api/prices/live')
@limiter.limit("120/minute")
def api_prices_live():
    """준실시간 시세. age_sec = 마지막 수집 후 경과 초."""
    try:
        mtime = os.path.getmtime(LIVE_PRICE_FILE)
    except OSError:
        return jsonify({'error': '실시간 시세 파일 없음 (수집기 미실행)'}), 404
    if _live_cache['data'] is None or mtime != _live_cache['mtime']:
        try:
            with open(LIVE_PRICE_FILE, 'r', encoding='utf-8') as f:
                _live_cache['data'] = json.load(f)
            _live_cache['mtime'] = mtime
        except Exception:
            if _live_cache['data'] is None:
                return jsonify({'error': '실시간 시세 파일 읽기 실패'}), 503
    data = dict(_live_cache['data'])
    data['age_sec'] = int(time.time() - _live_cache['mtime'])
    # 수집이 5분 넘게 멈췄으면 장중 표시를 내림 (멈춘 값을 실시간처럼 보이지 않게)
    if data['age_sec'] > 300:
        data['market_open'] = False
        data['stale'] = True
    resp = jsonify(data)
    resp.headers['Cache-Control'] = 'no-store'
    return resp


# ── 국내 ETF 장중 준실시간 (VM 로컬 ~/sf_live/etf_live.json, 083) ──
# scripts/fetch_live_etf.py 가 평일 장중 1분마다 갱신 (주식과 30초 엇갈림). KIS 호출 없음, 파일만 읽음.
LIVE_ETF_FILE = os.path.join(os.path.expanduser(os.environ.get('SF_LIVE_DIR', '~/sf_live')), 'etf_live.json')
_live_etf_cache = {'mtime': 0, 'data': None}

@app.route('/api/etf/live')
@limiter.limit("120/minute")
def api_etf_live():
    """ETF 준실시간 시세 {etfs:{code:{p,r,v}}}. age_sec = 마지막 수집 후 경과 초."""
    try:
        mtime = os.path.getmtime(LIVE_ETF_FILE)
    except OSError:
        return jsonify({'error': 'ETF 실시간 파일 없음 (수집기 미실행)'}), 404
    if _live_etf_cache['data'] is None or mtime != _live_etf_cache['mtime']:
        try:
            with open(LIVE_ETF_FILE, 'r', encoding='utf-8') as f:
                _live_etf_cache['data'] = json.load(f)
            _live_etf_cache['mtime'] = mtime
        except Exception:
            if _live_etf_cache['data'] is None:
                return jsonify({'error': 'ETF 실시간 파일 읽기 실패'}), 503
    data = dict(_live_etf_cache['data'])
    data['age_sec'] = int(time.time() - _live_etf_cache['mtime'])
    if data['age_sec'] > 300:          # 5분 넘게 멈췄으면 장중 표시 내림
        data['market_open'] = False
        data['stale'] = True
    resp = jsonify(data)
    resp.headers['Cache-Control'] = 'no-store'
    return resp


# ── 장 마감 뒤 해외 추정가 (VM 로컬 ~/sf_live/perp_est.json, 118) ──
# scripts/fetch_perp_est.py 가 1분마다 갱신 (바이낸스 무기한 선물). 여기서는 파일만 읽음.
PERP_EST_FILE = os.path.join(os.path.expanduser(os.environ.get('SF_LIVE_DIR', '~/sf_live')), 'perp_est.json')
_perp_cache = {'mtime': 0, 'data': None}

@app.route('/api/perp/est')
@limiter.limit("120/minute")
def api_perp_est():
    """해외 추정가 {session, base_date, items:[{code,name,close,est,chg,pct,usd,qv,tt}], hist}. age_sec = 마지막 수집 후 경과 초."""
    try:
        mtime = os.path.getmtime(PERP_EST_FILE)
    except OSError:
        return jsonify({'error': '해외 추정가 파일 없음 (수집기 미실행)'}), 404
    if _perp_cache['data'] is None or mtime != _perp_cache['mtime']:
        try:
            with open(PERP_EST_FILE, 'r', encoding='utf-8') as f:
                _perp_cache['data'] = json.load(f)
            _perp_cache['mtime'] = mtime
        except Exception:
            if _perp_cache['data'] is None:
                return jsonify({'error': '해외 추정가 파일 읽기 실패'}), 503
    data = dict(_perp_cache['data'])
    data['age_sec'] = int(time.time() - _perp_cache['mtime'])
    if data['age_sec'] > 600 and not data.get('session'):   # 10분 넘게 멈춤
        data['stale'] = True
    resp = jsonify(data)
    resp.headers['Cache-Control'] = 'no-store'
    return resp



# ── (136) /today/ ⭐ 매수 관심 종목 — 관리자만 (관심 목록은 개인 정보라 공개 API에 안 둠) ──
# 목록: VM 로컬 ~/sf_live/today_watch.json [{c:코드·티커, n:이름, m:'kr'|'us'}] — 페이지 ✎ 편집에서 저장
# 시세: 국내 = prices_live.json(1분 수집, 시총 코스피 1조↑·코스닥 5천억↑만) / 미국 = fetch_perp_est.py가 야후 5분에 같이 받아 쓰는 watch_us.json
SF_LIVE = os.path.expanduser(os.environ.get('SF_LIVE_DIR', '~/sf_live'))
WATCH_FILE = os.path.join(SF_LIVE, 'today_watch.json')
WATCH_US_FILE = os.path.join(SF_LIVE, 'watch_us.json')
WATCH_DEFAULT = [{'c': 'DAL', 'n': '델타항공', 'm': 'us'}]
WATCH_MAX = 20
import re as _re
_WATCH_KR = _re.compile(r'^[0-9][0-9A-Z]{5}$')
_WATCH_US = _re.compile(r'^[A-Z][A-Z0-9.\-]{0,9}$')


def _read_json(path, default):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return default


def _watch_list():
    v = _read_json(WATCH_FILE, None)
    return v if isinstance(v, list) else list(WATCH_DEFAULT)


@app.route('/api/watch')
@require_admin_read
def api_watch():
    lst = _watch_list()
    pl = _read_json(LIVE_PRICE_FILE, {}) or {}
    stocks = pl.get('stocks') or {}
    kr = {}
    for x in lst:
        if x.get('m') == 'kr' and x.get('c') in stocks:
            s_ = stocks[x['c']]
            kr[x['c']] = {k: s_.get(k) for k in ('n', 'p', 'c', 'r', 'pc') if s_.get(k) is not None}
    us = _read_json(WATCH_US_FILE, {}) or {}
    age = None
    try:
        age = int(time.time() - os.path.getmtime(LIVE_PRICE_FILE))
    except OSError:
        pass
    resp = jsonify({'list': lst, 'kr': kr, 'kr_date': pl.get('date'), 'kr_time': pl.get('time'),
                    'kr_open': bool(pl.get('market_open')) and (age is not None and age <= 300),
                    'us': us.get('items') or {}, 'us_t': us.get('t')})
    resp.headers['Cache-Control'] = 'no-store'
    return resp


@app.route('/api/watch', methods=['POST'])
@require_auth
def api_watch_save():
    data = request.get_json(force=True) or {}
    raw = data.get('list')
    if not isinstance(raw, list) or len(raw) > WATCH_MAX:
        return jsonify({'error': f'목록은 {WATCH_MAX}개까지'}), 400
    out, seen = [], set()
    for x in raw:
        c = str((x or {}).get('c', '')).strip().upper()
        n = str((x or {}).get('n', '')).strip()[:20]
        if _WATCH_KR.match(c):
            m = 'kr'
        elif _WATCH_US.match(c):
            m = 'us'
        else:
            return jsonify({'error': f'코드 형식이 아님: {c[:12]} (국내 6자리, 미국 티커)'}), 400
        if c in seen:
            continue
        seen.add(c)
        out.append({'c': c, 'n': n, 'm': m})
    os.makedirs(SF_LIVE, exist_ok=True)
    tmp = WATCH_FILE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False)
    os.replace(tmp, WATCH_FILE)
    return jsonify({'ok': True, 'list': out})

# ══ (160) 미국 주식 일봉 — 차트(/stock-tools/chart/)에서 보는 종목만. 수집 scripts/fetch_us_daily.py → US_DAILY_PRICES ══
#   GET  /api/us/daily?symbol=AAPL&days=4000   일봉(공개, 국내 /api/prices/daily와 같은 칸 이름) + 그 종목 받은 상태(state)
#   GET  /api/us/chart-list                    목록(관리자) / POST {add:티커, n:이름} 또는 {remove:티커} (관리자) — 새 종목은 10분 안에 과거까지 받음
US_CHART_FILE = os.path.join(SF_LIVE, 'us_chart.json')
US_CHART_STATE = os.path.join(SF_LIVE, 'us_chart_state.json')
US_CHART_DEFAULT = [{'s': 'SPY', 'n': 'SPDR S&P 500 ETF'}, {'s': 'QQQ', 'n': 'Invesco QQQ'}, {'s': 'DAL', 'n': 'Delta Air Lines'}]
US_CHART_MAX = 100
_US_SYM = _re.compile(r'^[A-Z][A-Z0-9.\-]{0,9}$')


def _us_chart_list():
    v = _read_json(US_CHART_FILE, None)
    return v if isinstance(v, list) else list(US_CHART_DEFAULT)


@app.route('/api/us/daily')
def us_daily():
    sym = (request.args.get('symbol') or '').strip().upper()
    if not _US_SYM.match(sym):
        return jsonify({'error': '티커 형식이 아님'}), 400
    days = max(1, min(int(request.args.get('days', 4000) or 4000), 6000))
    conn = get_conn(); cur = conn.cursor()
    try:
        cur.execute("""SELECT TO_CHAR(trade_date,'YYYY-MM-DD') AS trade_date, open_price, high_price, low_price, close_price, volume
            FROM us_daily_prices WHERE symbol = :s AND trade_date >= TRUNC(SYSDATE) - :d ORDER BY trade_date""", {'s': sym, 'd': days})
        data = rows_to_list(cur, cur.fetchall())
    except Exception as e:
        data = [] if 'ORA-00942' in str(e) else None      # 테이블 아직 없음 = 빈 자료
        if data is None:
            cur.close(); conn.close()
            return jsonify({'error': 'DB 오류'}), 500
    cur.close(); conn.close()
    st = (_read_json(US_CHART_STATE, {}) or {}).get(sym) or {}
    on = any(x.get('s') == sym for x in _us_chart_list())
    resp = jsonify({'symbol': sym, 'count': len(data), 'data': data, 'listed': on,
                    'state': {k: st.get(k) for k in ('x', 'first', 'last', 'err', 'at')}})
    resp.headers['Cache-Control'] = 'no-store'
    return resp


@app.route('/api/us/chart-list')
@require_admin_read
def us_chart_list():
    return jsonify({'list': _us_chart_list(), 'state': _read_json(US_CHART_STATE, {}) or {}})


@app.route('/api/us/chart-list', methods=['POST'])
@require_auth
def us_chart_list_save():
    d = request.get_json(force=True) or {}
    lst = _us_chart_list()
    if d.get('add'):
        s = str(d['add']).strip().upper()
        if not _US_SYM.match(s):
            return jsonify({'error': '티커 형식이 아님 (예: AAPL, BRK-B)'}), 400
        if not any(x.get('s') == s for x in lst):
            if len(lst) >= US_CHART_MAX:
                return jsonify({'error': f'{US_CHART_MAX}개까지'}), 400
            lst.append({'s': s, 'n': str(d.get('n') or '')[:40]})
    elif d.get('remove'):
        s = str(d['remove']).strip().upper()
        lst = [x for x in lst if x.get('s') != s]
    else:
        return jsonify({'error': 'add 또는 remove'}), 400
    os.makedirs(SF_LIVE, exist_ok=True)
    tmp = US_CHART_FILE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(lst, f, ensure_ascii=False)
    os.replace(tmp, US_CHART_FILE)
    return jsonify({'ok': True, 'list': lst})

# ══ (155) VM 로그 읽기 전용 — 관리자만. Claude가 내장 브라우저로 로그를 직접 보려고 (사용자에게 「쳐서 붙여 줘」 줄이기) ══
# 읽기만: 정해진 로그 파일 끝부분·크론/배포 일치 확인·메모리 요약. 명령 실행·파일 쓰기 없음. 모든 줄 비밀값 가림.
#   GET /api/vm/log?name=list                     ~/logs/*.log + ~/cron.log 목록(크기·수정 시각)
#   GET /api/vm/log?name=<로그 이름>&lines=60&q=찾는말&A=6   ~/logs/<이름>.log (cron = ~/cron.log) 끝 N줄. q = 그 글자가 든 줄만(+ 뒤 A줄)
#   GET /api/vm/log?name=sys                      메모리·swap·디스크·가동 시간
#   GET /api/vm/log?name=check                    crontab = vm/crontab.txt 인가, ~/api_server.py = 레포판 인가, 두 레포 최근 커밋
VM_HOME = os.path.expanduser('~')
VM_LOGS = os.path.join(VM_HOME, 'logs')
_VM_LOG_NAME = _re.compile(r'^[A-Za-z0-9_.-]{1,60}$')
_VM_LOG_DENY = ('backup', 'asset', 'balance', 'account', 'secret')   # 개인 자산·계정 쪽 로그는 열지 않음

def _vm_mask(t):
    t = _re.sub(r'(https?://[^:/\s@]+:)[^@\s]+@', r'\1***@', t)
    t = _re.sub(r'(ghp_|github_pat_|gho_|ghs_)[A-Za-z0-9_]+', r'\1***', t)
    t = _re.sub(r'(?i)(bearer\s+)[A-Za-z0-9._\-]+', r'\1***', t)
    t = _re.sub(r'(?i)((?:app_?key|app_?secret|secret|token|password|passwd|api_?key|serviceKey|crtfc_key|authorization)["\']?\s*[:=]\s*["\']?)[^\s"\'&,}]+', r'\1***', t)
    t = _re.sub(r'\b[A-Za-z0-9+/_\-]{40,}\b', '***', t)
    return t

def _vm_tail(path, nbytes=3 * 1024 * 1024):
    size = os.path.getsize(path)
    with open(path, 'rb') as fp:
        if size > nbytes:
            fp.seek(size - nbytes)
        data = fp.read()
    lines = data.decode('utf-8', errors='replace').splitlines()
    return lines[1:] if size > nbytes else lines

def _vm_run(args):
    import subprocess
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=10).stdout
    except Exception as e:
        return f'(실행 실패: {e})'

@app.route('/api/vm/log')
@require_admin_read
def vm_log():
    name = (request.args.get('name') or 'list').strip()
    out = {'name': name, 'at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
    if name == 'list':
        files = []
        for p in [os.path.join(VM_HOME, 'cron.log')] + sorted(
                os.path.join(VM_LOGS, f) for f in (os.listdir(VM_LOGS) if os.path.isdir(VM_LOGS) else []) if f.endswith('.log')):
            if os.path.isfile(p) and not any(w in os.path.basename(p).lower() for w in _VM_LOG_DENY):
                st = os.stat(p)
                files.append({'name': 'cron' if p.endswith('/cron.log') and os.path.dirname(p) == VM_HOME else os.path.basename(p)[:-4],
                              'kb': round(st.st_size / 1024), 'mtime': datetime.fromtimestamp(st.st_mtime).strftime('%Y-%m-%d %H:%M')})
        out['files'] = files
    elif name == 'sys':
        mi = {}
        with open('/proc/meminfo') as f:
            for line in f:
                k, v = line.split(':', 1); mi[k] = int(v.split()[0]) // 1024
        import shutil
        du = shutil.disk_usage(VM_HOME)
        with open('/proc/uptime') as f:
            up = float(f.read().split()[0])
        with open('/proc/loadavg') as f:
            load = ' '.join(f.read().split()[:3])
        out.update({'mem_total_mb': mi.get('MemTotal'), 'mem_avail_mb': mi.get('MemAvailable'),
                    'swap_total_mb': mi.get('SwapTotal'), 'swap_used_mb': mi.get('SwapTotal', 0) - mi.get('SwapFree', 0),
                    'disk_used_pct': round(du.used / du.total * 100, 1), 'disk_free_gb': round(du.free / 1e9, 1),
                    'uptime_h': round(up / 3600, 1), 'load': load})
    elif name == 'check':
        import difflib
        pub = os.path.join(VM_HOME, 'swingfarmer.github.io')
        cur_tab = _vm_run(['crontab', '-l']).splitlines()
        try:
            file_tab = open(os.path.join(pub, 'vm', 'crontab.txt'), encoding='utf-8').read().splitlines()
        except Exception:
            file_tab = []
        d = [_vm_mask(x) for x in difflib.unified_diff(file_tab, cur_tab, 'vm/crontab.txt', 'crontab -l', lineterm='', n=0)][:60]
        def same(a, b):
            try:
                return open(a, 'rb').read() == open(b, 'rb').read()
            except Exception:
                return None
        out.update({'crontab_same': not d, 'crontab_diff': d,
                    'crontab_lines': len([x for x in cur_tab if x.strip() and not x.startswith('#')]),
                    'api_server_same': same(os.path.join(VM_HOME, 'api_server.py'), os.path.join(pub, 'api_server.py')),
                    'git_public': _vm_run(['git', '-C', pub, 'log', '--oneline', '-5']).splitlines(),
                    'git_private': _vm_run(['git', '-C', os.path.join(VM_HOME, 'sf-private'), 'log', '--oneline', '-5']).splitlines()})
    else:
        if not _VM_LOG_NAME.match(name) or '..' in name or any(w in name.lower() for w in _VM_LOG_DENY):
            return jsonify({'error': '열 수 없는 이름'}), 400
        path = os.path.join(VM_HOME, 'cron.log') if name == 'cron' else os.path.join(VM_LOGS, name + '.log')
        if not os.path.isfile(path):
            return jsonify({'error': '로그 없음: ' + name}), 404
        try:
            n = max(1, min(400, int(request.args.get('lines', 60))))
            a = max(0, min(10, int(request.args.get('A', 0))))
        except ValueError:
            return jsonify({'error': 'lines·A는 숫자'}), 400
        q = request.args.get('q') or ''
        lines = _vm_tail(path)
        if q:
            keep, left = [], 0
            for line in lines:
                if q in line:
                    keep.append(line); left = a
                elif left > 0:
                    keep.append(line); left -= 1
            lines = keep
        st = os.stat(path)
        out.update({'mtime': datetime.fromtimestamp(st.st_mtime).strftime('%Y-%m-%d %H:%M:%S'),
                    'lines': [_vm_mask(x)[:400] for x in lines[-n:]]})
    resp = jsonify(out)
    resp.headers['Cache-Control'] = 'no-store'
    return resp

# ══ (171) DB·자료 한눈에 — /status/ 「🗃 DB·자료」 탭. 관리자만, 읽기만(SELECT 전용, 이름은 DB 목록에 있는 것만, 한 번에 100줄) ══
#   GET /api/db                                   표 목록(통계 줄 수·용량·칸 이름) + 한도 대비 용량
#   GET /api/db?t=표&what=last                     그 표의 마지막 날짜 (10분 기억)
#   GET /api/db?t=표&col=칸&q=값&from=&to=&page=0   최근 줄부터 100줄. q: 글자는 「들어 있음」, 숫자·날짜는 「같음」
#   GET /api/db?what=files / &dir=폴더             VM에 파일로 쌓는 자료(공개 data · sf-private data · 준실시간) 폴더별 요약 / 파일 목록
#   GET /api/db?what=file&dir=폴더&f=파일           csv 끝 60줄
DB_NAME_OK = _re.compile(r'^[A-Z][A-Z0-9_]{1,60}$')
DB_DATE_FIRST = ('TRADE_DATE', 'PRICE_DATE', 'RATE_DATE', 'SIGNAL_DATE', 'BASE_DATE', 'GOLD_DATE', 'DEAL_DATE', 'UPDATED_AT', 'CREATED_AT')
DB_PAGE = 100
_db_cache = {}


def _db_schema(cur):
    """{표: [(칸, 형식)…]} — 10분 기억. 여기 있는 이름만 SQL에 들어감"""
    c = _db_cache.get('schema')
    if c and time.time() - c[0] < 600:
        return c[1]
    cur.execute("""SELECT c.table_name, c.column_name, c.data_type FROM user_tab_columns c
                   JOIN user_tables t ON t.table_name = c.table_name ORDER BY c.table_name, c.column_id""")
    d = {}
    for t, col, ty in cur.fetchall():
        if DB_NAME_OK.match(t) and _re.match(r'^[A-Z][A-Z0-9_$#]*$', col) and not t.startswith(('DBTOOLS', 'SYS_')):
            d.setdefault(t, []).append((col, ty.split('(')[0]))
    _db_cache['schema'] = (time.time(), d)
    return d


def _db_datecol(cols):
    """줄을 최근 순으로 세울 칸 (표현식, 이름, 형식)"""
    names = {c: ty for c, ty in cols}
    if 'DEAL_YEAR' in names and 'DEAL_MONTH' in names and 'DEAL_DAY' in names:      # 실거래가 — 연·월·일이 나뉘어 있음
        return 'TO_NUMBER(deal_year)*10000+TO_NUMBER(deal_month)*100+TO_NUMBER(deal_day)', '거래일', 'YMD'
    for c in DB_DATE_FIRST:
        if c in names:
            return c, c, names[c]
    for c, ty in cols:
        if ty in ('DATE', 'TIMESTAMP') or c.endswith('_DATE'):
            return c, c, ty
    return None


def _db_cell(v):
    if v is None:
        return None
    if hasattr(v, 'read'):
        v = v.read(1, 300) if not isinstance(v, bytes) else v
    if isinstance(v, bytes):
        return '(파일)'
    if isinstance(v, datetime):
        return v.strftime('%Y-%m-%d') if (v.hour, v.minute, v.second) == (0, 0, 0) else v.strftime('%Y-%m-%d %H:%M')
    if isinstance(v, (int, float)):
        return v
    v = str(v)
    return v if len(v) <= 300 else v[:300] + '…'


def _db_ymd(v):
    return f'{v // 10000}-{v // 100 % 100:02d}-{v % 100:02d}'


def _data_dirs():
    h = os.path.expanduser('~')
    return {'공개': os.path.join(h, 'swingfarmer.github.io', 'data'), '비공개': os.path.join(h, 'sf-private', 'data'), '준실시간': SF_LIVE}


def _data_dir(key):
    """'비공개/flow' → 실제 폴더 (정해진 세 곳 밖이면 None)"""
    top, _, sub = key.partition('/')
    base = _data_dirs().get(top)
    if not base:
        return None
    base = os.path.realpath(base); full = os.path.realpath(os.path.join(base, sub))
    return full if (full == base or full.startswith(base + os.sep)) and os.path.isdir(full) else None


@app.route('/api/db')
@require_admin_read
def db_view():
    what = request.args.get('what') or ''
    if what in ('files', 'file'):
        out = _db_files(what)
    else:
        try:
            out = _db_tables(what)
        except oracledb.Error as e:
            m = str(e)
            slow = 'DPY-4024' in m or 'DPI-1067' in m or 'ORA-03136' in m
            out = ({'error': '시간이 너무 걸려 멈췄음 — 조건을 넣어 좁혀 주세요.' if slow else 'DB 오류: ' + m.split(chr(10))[0][:200]}, 504 if slow else 500)
    if isinstance(out, tuple):
        return jsonify(out[0]), out[1]
    resp = jsonify(out)
    resp.headers['Cache-Control'] = 'no-store'
    return resp


def _db_tables(what):
    conn = get_conn()
    try:
        conn.call_timeout = 20000                     # 한 번 물을 때 20초까지 — 큰 표를 통째로 읽다 VM이 묶이지 않게
        cur = conn.cursor()
        sch = _db_schema(cur)
        t = (request.args.get('t') or '').upper()
        if not t:
            cur.execute("""SELECT t.table_name, t.num_rows, TO_CHAR(t.last_analyzed, 'YYYY-MM-DD') FROM user_tables t""")
            st = {r[0]: r for r in cur.fetchall()}
            mb = {}
            cur.execute("""SELECT NVL(i.table_name, s.segment_name), SUM(s.bytes)/1048576 FROM user_segments s
                           LEFT JOIN user_indexes i ON i.index_name = s.segment_name GROUP BY NVL(i.table_name, s.segment_name)""")
            for n, v in cur.fetchall():
                mb[n] = float(v or 0)
            cap = None
            try:
                cur.execute("SELECT SUM(bytes)/1048576 FROM dba_data_files WHERE tablespace_name <> 'SAMPLESCHEMA'")
                cap = float(cur.fetchone()[0] or 0)
            except oracledb.Error:
                pass
            return {'tables': [{'t': n, 'rows': st.get(n, (n, None, None))[1], 'stat': st.get(n, (n, None, None))[2], 'mb': round(mb.get(n, 0), 1),
                                'cols': [c for c, _ in cols], 'date': (_db_datecol(cols) or (None, None))[1]} for n, cols in sch.items()],
                    'cap_mb': round(cap) if cap else None, 'limit_mb': 20480}
        if t not in sch:
            return {'error': '없는 표'}, 404
        cols = sch[t]; types = dict(cols); dc = _db_datecol(cols)
        if what == 'last':
            c = _db_cache.get('last:' + t)
            if c and time.time() - c[0] < 600:
                return {'t': t, 'last': c[1]}
            last = None
            if dc:
                cur.execute(f'SELECT MAX({dc[0]}) FROM "{t}"')
                v = cur.fetchone()[0]
                last = _db_ymd(int(v)) if v is not None and dc[2] == 'YMD' else _db_cell(v)
            _db_cache['last:' + t] = (time.time(), last)
            return {'t': t, 'last': last}
        where, bind = [], {}
        col = (request.args.get('col') or '').upper(); q = (request.args.get('q') or '').strip()[:60]
        if q:
            if col not in types:
                return {'error': '없는 칸'}, 400
            ty = types[col]
            if ty in ('NUMBER', 'FLOAT'):
                try:
                    bind['q'] = float(q.replace(',', ''))
                except ValueError:
                    return {'error': f'{col}은 숫자 칸 — 숫자를 넣어 주세요.'}, 400
                where.append(f'{col} = :q')
            elif ty in ('DATE', 'TIMESTAMP'):
                try:
                    bind['q'] = datetime.strptime(q[:10], '%Y-%m-%d')
                except ValueError:
                    return {'error': '날짜는 2026-12-22처럼 넣어 주세요.'}, 400
                where.append(f'TRUNC({col}) = :q')
            elif ty in ('BLOB', 'RAW', 'LONG'):
                return {'error': '찾을 수 없는 칸'}, 400
            else:
                bind['q'] = q
                where.append(f"UPPER({col}) LIKE '%'||UPPER(:q)||'%'")
        for k, op in (('from', '>='), ('to', '<=')):
            v = (request.args.get(k) or '').strip()
            if v and dc:
                try:
                    d = datetime.strptime(v[:10], '%Y-%m-%d')
                except ValueError:
                    return {'error': '날짜는 2026-12-22처럼 넣어 주세요.'}, 400
                b = 'd_' + k
                if dc[2] == 'YMD':
                    bind[b] = d.year * 10000 + d.month * 100 + d.day; where.append(f'{dc[0]} {op} :{b}')
                elif dc[2] in ('DATE', 'TIMESTAMP'):
                    bind[b] = d; where.append(f'{dc[0]} >= :{b}' if k == 'from' else f'{dc[0]} < :{b} + 1')
                else:
                    bind[b] = v[:10]; where.append(f'{dc[0]} {op} :{b}')
        try:
            page = max(0, min(1000, int(request.args.get('page', 0))))
        except ValueError:
            page = 0
        sel = ', '.join(c for c, ty in cols if ty not in ('BLOB', 'RAW', 'LONG'))
        sql = f'SELECT {sel} FROM "{t}"' + (' WHERE ' + ' AND '.join(where) if where else '') + (f' ORDER BY {dc[0]} DESC NULLS LAST' if dc else '') + \
              f' OFFSET {page * DB_PAGE} ROWS FETCH NEXT {DB_PAGE + 1} ROWS ONLY'
        cur.execute(sql, bind)
        head = [c[0] for c in cur.description]
        rows = [[_db_cell(v) for v in r] for r in cur.fetchall()]
        return {'t': t, 'cols': head, 'types': [types.get(c) for c in head], 'rows': rows[:DB_PAGE], 'more': len(rows) > DB_PAGE, 'page': page}
    finally:
        conn.close()


def _db_files(what):
    key = request.args.get('dir') or ''
    if not key:                                       # 폴더별 요약
        out = []
        for top, base in _data_dirs().items():
            base = os.path.realpath(base)
            for root, ds, fs in os.walk(base):
                ds[:] = sorted(d for d in ds if not d.startswith('.'))
                fs = [f for f in fs if not f.startswith('.') and not f.endswith('.tmp')]
                if not fs:
                    continue
                sts = [os.stat(os.path.join(root, f)) for f in fs if os.path.isfile(os.path.join(root, f))]
                if not sts:
                    continue
                rel = os.path.relpath(root, base)
                title = ''
                try:
                    with open(os.path.join(root, 'README.md'), encoding='utf-8') as fp:
                        title = _re.sub(r'^#+\s*(data/\S+\s*[—-]+\s*)?', '', fp.readline().strip())[:60]
                except OSError:
                    pass
                out.append({'dir': top + ('' if rel == '.' else '/' + rel), 'title': title, 'n': len(sts), 'kb': round(sum(x.st_size for x in sts) / 1024),
                            'mtime': datetime.fromtimestamp(max(x.st_mtime for x in sts)).strftime('%Y-%m-%d %H:%M')})
        return {'dirs': out}
    full = _data_dir(key)
    if not full:
        return {'error': '없는 폴더'}, 404
    if what == 'files':
        fs = []
        for f in sorted(os.listdir(full)):
            p = os.path.join(full, f)
            if os.path.isfile(p) and not f.startswith('.') and not f.endswith('.tmp'):
                st = os.stat(p)
                fs.append({'f': f, 'kb': round(st.st_size / 1024, 1), 'mtime': datetime.fromtimestamp(st.st_mtime).strftime('%Y-%m-%d %H:%M')})
        return {'dir': key, 'files': fs[:3000]}
    f = request.args.get('f') or ''
    p = os.path.realpath(os.path.join(full, f))
    if os.path.dirname(p) != full or not os.path.isfile(p) or not p.endswith('.csv'):
        return {'error': 'csv만 볼 수 있음'}, 404
    import csv as _csv, collections
    with open(p, encoding='utf-8-sig', errors='replace', newline='') as fp:
        rd = _csv.reader(fp)
        head = next(rd, [])
        tail, n = collections.deque(maxlen=60), 0
        for r in rd:
            tail.append([c[:200] for c in r]); n += 1
    return {'dir': key, 'f': f, 'cols': head, 'rows': list(tail)[::-1], 'n': n}


# ══ (181) 돈의 흐름 메모 — 봇1 대화창에 한 줄 보내면 저장(「왜 움직였나」). 금액은 적었을 때만 ══
#   POST /api/tg/hook     텔레그램이 부름(웹훅). 비밀 머리글 + 주인 대화방만. 연결·확인·끊기 = scripts/tg_hook.py
#   GET/POST /api/flow/notes   관리자만 — 비공개 포트폴리오 「💸 돈의 흐름」 칸
#   표 MONEY_NOTES(처음 쓸 때 만듦). 지우기는 dead=1(되돌리기 가능). 메모 글은 로그에 찍지 않음.
#   분류 낱말 = sf-private data/money_note/words.json (고치면 재시작 없이 바로 반영), 없으면 아래 기본값
FLOW_KINDS = (('S2C', '주식 → 현금'), ('C2S', '현금 → 주식'), ('IN', '추가입금'), ('OUT', '출금'), ('MEMO', '그냥 메모'))
FLOW_NAME = dict(FLOW_KINDS)
FLOW_WORDS_FILE = os.path.join(PRIVATE_DIR, 'data', 'money_note', 'words.json')
FLOW_WORDS = {'S2C': ['매도', '팔았', '팔아', '팔고', '익절', '손절', '현금화'], 'C2S': ['매수', '샀', '담았', '추매', '물타기'],
              'IN': ['입금', '넣었', '넣음'], 'OUT': ['출금', '인출', '뺐'], 'skip': ['공매도', '순매도', '순매수']}
FLOW_DDL = """CREATE TABLE IF NOT EXISTS money_notes (
  id VARCHAR2(32) PRIMARY KEY, at_kst VARCHAR2(16) NOT NULL, kind VARCHAR2(8), memo VARCHAR2(4000) NOT NULL,
  amount NUMBER(16), src VARCHAR2(8), upd_id NUMBER(20) UNIQUE, msg_id NUMBER(20), dead NUMBER(1) DEFAULT 0 NOT NULL)"""
_flow_state = {'table': False}


def _flow_conn():
    conn = get_conn()
    if not _flow_state['table']:
        cur = conn.cursor(); cur.execute(FLOW_DDL); cur.close(); _flow_state['table'] = True
    return conn


def flow_kind(text):
    """낱말로 분류. 딱 한 가지에만 걸릴 때만 정함 — 둘 이상이거나 없으면 None(버튼으로 물음)"""
    try:
        with open(FLOW_WORDS_FILE, encoding='utf-8') as fp: w = json.load(fp)
    except Exception:
        w = FLOW_WORDS
    if _re.match(r'^\s*메모(?:\s|:|$)', text): return 'MEMO'
    t = _re.sub(r'\s+', '', text)
    for s in w.get('skip', []): t = t.replace(s, '')
    hit = [k for k in ('S2C', 'C2S', 'IN', 'OUT') if any(x in t for x in w.get(k, []))]
    return hit[0] if len(hit) == 1 else None


def flow_amount(text):
    """「300만」「1억 2천만원」「3,000,000원」 → 원. 없으면 None. 주식 수(3만주)는 금액으로 안 봄"""
    unit = {'억': 10 ** 8, '천만': 10 ** 7, '백만': 10 ** 6, '만': 10 ** 4}
    one = r'\d[\d,]*(?:\.\d+)?\s*(?:억|천만|백만|만)'
    for m in _re.finditer(one + r'(?:\s*' + one + r')*(?:\s*원)?(?!\s*(?:주(?!식)|명|대|개|배|km))', text):
        v = sum(float(a.replace(',', '')) * unit[u] for a, u in _re.findall(r'(\d[\d,]*(?:\.\d+)?)\s*(억|천만|백만|만)', m.group(0)))
        if 0 < v < 10 ** 13: return int(round(v))
    m = _re.search(r'(\d{1,3}(?:,\d{3})+|\d{4,12})\s*원', text)
    return int(m.group(1).replace(',', '')) if m else None


def flow_date(text, when):
    """글 맨 앞이나 맨 끝의 날짜 말(어제·그제·3일 전·12/23·12월 23일) → (날짜 말을 뺀 글, 그 날짜의 when). 없으면 그대로.
    연도 없이는 12/23처럼 빗금만(7.5 같은 숫자를 날짜로 읽지 않게). 가운데 있는 날짜·반년 넘게 지난 날짜는 안 봄. when = 보낸 시각 "2026-12-24 01:25" """
    from datetime import timedelta, date as _d
    base = datetime.strptime(when[:10], '%Y-%m-%d').date()
    word = r'(?P<w>오늘|어제|그저께|그제|엊그제)|(?P<n>\d{1,2})\s*일\s*전|(?P<y>20\d\d)[-./](?P<m>\d{1,2})[-./](?P<d>\d{1,2})|(?P<m3>\d{1,2})/(?P<d3>\d{1,2})|(?P<m2>\d{1,2})월\s*(?P<d2>\d{1,2})일'
    m = _re.match(r'^\s*(?:' + word + r')(?:자로|날짜로|에|자|날)?(?:[\s:,)]+(?=\S))', text) or _re.search(r'\s(?:' + word + r')(?:자로|날짜로|에|자|날)?\s*$', text)
    if not m: return text, when
    g = m.groupdict()
    if g['w']: day = base - timedelta(days={'오늘': 0, '어제': 1}.get(g['w'], 2))
    elif g['n']: day = base - timedelta(days=int(g['n']))
    else:
        mm, dd = int(g['m'] or g['m2'] or g['m3']), int(g['d'] or g['d2'] or g['d3'])
        try:
            day = _d(int(g['y'] or base.year), mm, dd)
            if day > base and not g['y']: day = _d(base.year - 1, mm, dd)      # 1월에 12/30이라고 쓰면 지난해
        except ValueError: return text, when
    if day > base or (base - day).days > 183: return text, when
    rest = (text[:m.start()] + ' ' + text[m.end():]).strip()
    return (rest, day.isoformat() + when[10:]) if rest else (text, when)


def flow_won(n):
    if not n: return ''
    n = int(n)
    if n % 10000: return '{:,}원'.format(n)
    e, m = divmod(n // 10000, 10000)
    return ' '.join(x for x in ('{:,}억'.format(e) if e else '', '{:,}만'.format(m) if m else '') if x) + '원'


def _flow_get(cur, where, p, by_time=True):
    """by_time=False = 텔레그램에 보낸 순서(같은 분에 여러 건이어도 맞음)"""
    cur.execute('SELECT id, at_kst, kind, memo, amount, src, dead FROM money_notes WHERE ' + where + ' ORDER BY ' + ('' if by_time else 'COALESCE(upd_id, 0) DESC, ') + 'at_kst DESC, COALESCE(upd_id, 0) DESC, id DESC', p)
    return [dict(zip(('id', 'at', 'kind', 'memo', 'amount', 'src', 'dead'), [_convert(v) for v in r])) for r in cur.fetchall()]


def _flow_line(x):
    import html as _h
    return '%s · <b>%s</b>\n   %s' % (x['at'][5:10].replace('-', '/'), FLOW_NAME.get(x['kind'], '미분류'), _h.escape(x['memo'][:200], quote=False))


def _flow_card(x, ask=False, sent=None):
    """저장한 한 건을 보여 주는 글 + 버튼. sent = 보낸 날(다른 날짜로 저장했을 때만 「오늘 날짜로」 버튼)"""
    import html as _h
    past = bool(sent) and x['at'][:10] != sent
    today = [[{'text': '오늘 날짜로', 'callback_data': 't:%s:%s' % (x['id'], sent)}]] if past else []
    note = '\n(%s 날짜로 저장)' % x['at'][5:10].replace('-', '/') if past else ''
    if x['dead']:
        return '🗑 지웠어요\n<s>%s</s>' % _h.escape(x['memo'][:500], quote=False), [[{'text': '되돌리기', 'callback_data': 'u:' + x['id']}]]
    kinds = [[{'text': n, 'callback_data': 'k:%s:%s' % (x['id'], k)} for k, n in FLOW_KINDS[a:b]] for a, b in ((0, 2), (2, 5))]
    body = _h.escape(x['memo'][:500], quote=False) + ('\n금액 ' + flow_won(x['amount']) if x['amount'] else '')
    if ask or not x['kind']:
        return '%s\n%s' % ('❓ 저장했어요. 어떤 돈인가요?' if not x['kind'] else '어떤 분류로 바꿀까요?', body + note), kinds + today + [[{'text': '지우기', 'callback_data': 'd:' + x['id']}]]
    return '✅ 저장 · %s · <b>%s</b>\n%s' % (x['at'][5:10].replace('-', '/'), FLOW_NAME.get(x['kind'], x['kind']), body + note), \
        today + [[{'text': '분류 바꾸기', 'callback_data': 'm:' + x['id']}, {'text': '지우기', 'callback_data': 'd:' + x['id']}]]


FLOW_HELP = ('💸 <b>돈의 흐름 메모</b>\n돈이 왜 움직였는지 한 줄로 보내면 저장돼요. 금액은 안 적어도 됩니다.\n\n'
             '예) 신용이자 때문에 현금주식 매도\n예) 담보비율 낮아서 추가입금\n예) 어제 생활비 출금 · 12/23 대한항공 매도 (지난 날짜)\n\n'
             '<b>최근</b> 마지막 5건 (최근 20)\n<b>찾기 신용이자</b> 그 말이 든 기록\n<b>미분류</b> 아직 분류 안 한 것\n<b>취소</b> 방금 보낸 것 지우기\n'
             '보낸 글을 고치면 기록도 같이 고쳐져요.')


def flow_secret():
    """웹훅 비밀 머리글 — 봇 토큰에서 만들어 따로 보관할 값이 없음. scripts/tg_hook.py와 같은 식"""
    import hmac, hashlib
    tok = os.environ.get('TELEGRAM_BOT_TOKEN', '')
    return hmac.new(tok.encode(), b'sf-tg-hook-181', hashlib.sha256).hexdigest() if tok else ''


def _flow_say(cur, conn, text, upd, msg, when):
    """글 한 줄 → (답 글, 버튼)"""
    t = text.strip()
    if _re.match(r'^(/start|/help|도움말?|\?)$', t): return FLOW_HELP, None
    m = _re.match(r'^최근\s*(\d{1,2})?\s*(?:건|개)?$', t)
    if m or t == '미분류' or _re.match(r'^찾기\s+\S', t):
        rows = _flow_get(cur, 'dead = 0', {})
        if t == '미분류':
            rows = [x for x in rows if not x['kind']]; n = 5; name = '미분류'
        elif m: n = max(1, min(int(m.group(1) or 5), 30)); name = '최근'
        else:
            q = _re.sub(r'\s+', '', t[2:]).lower(); n = 15; name = '찾기'
            rows = [x for x in rows if q in _re.sub(r'\s+', '', x['memo'] + FLOW_NAME.get(x['kind'], '')).lower()]
        if not rows: return '%s: 기록이 없어요' % name, None
        out = '<b>%s</b> %d건%s' % (name, len(rows[:n]), ' (전체 %d건)' % len(rows) if len(rows) > n else '')
        for x in rows[:n]:
            l = '\n' + _flow_line(x)
            if len(out) + len(l) > 3900: break
            out += l
        kb = [[{'text': '분류: ' + x['memo'][:24], 'callback_data': 'm:' + x['id']}] for x in rows[:n]] if t == '미분류' else None
        return out, kb
    if t == '취소':
        rows = _flow_get(cur, "dead = 0 AND src = 'tg'", {}, by_time=False)
        if not rows: return '지울 기록이 없어요', None
        cur.execute('UPDATE money_notes SET dead = 1 WHERE id = :v_id', {'v_id': rows[0]['id']}); conn.commit()
        return _flow_card(dict(rows[0], dead=1))
    memo, at = flow_date(t[:1000], when)
    old = _flow_get(cur, 'upd_id = :v_u', {'v_u': upd})           # 텔레그램이 같은 글을 다시 보낸 것 — 두 번 저장하지 않음
    if old: return _flow_card(old[0], sent=when[:10])
    x = {'id': uuid.uuid4().hex[:12], 'at': at, 'kind': flow_kind(memo), 'memo': memo, 'amount': flow_amount(memo), 'src': 'tg', 'dead': 0}
    cur.execute("INSERT INTO money_notes (id, at_kst, kind, memo, amount, src, upd_id, msg_id, dead) VALUES (:v_id, :v_at, :v_kind, :v_memo, :v_amt, 'tg', :v_u, :v_m, 0)",
                {'v_id': x['id'], 'v_at': at, 'v_kind': x['kind'], 'v_memo': memo, 'v_amt': x['amount'], 'v_u': upd, 'v_m': msg})
    conn.commit()
    return _flow_card(x, sent=when[:10])


@app.route('/api/tg/hook', methods=['POST'])
@limiter.exempt
def tg_hook():
    import hmac
    from datetime import timezone, timedelta
    sec = flow_secret()
    if not sec or not hmac.compare_digest(request.headers.get('X-Telegram-Bot-Api-Secret-Token', '').encode(), sec.encode()):
        return jsonify({'error': '권한 없음'}), 403
    d = request.get_json(silent=True) or {}
    cb = d.get('callback_query'); ed = d.get('edited_message'); msg = (cb or {}).get('message') or d.get('message') or ed or {}
    chat = msg.get('chat') or {}; who = ((cb or msg).get('from') or {}).get('id')
    me = os.environ.get('TELEGRAM_CHAT_ID', '').strip()
    if not me or str(chat.get('id')) != me or str(who) != me or chat.get('type') != 'private':
        return jsonify({'ok': True})                          # 남이 보낸 글 — 답하지 않고 버림
    def reply(text, kb=None, edit=False):
        r = {'method': 'editMessageText' if edit else 'sendMessage', 'chat_id': chat['id'], 'text': text, 'parse_mode': 'HTML'}
        if edit: r['message_id'] = msg.get('message_id')
        if kb: r['reply_markup'] = {'inline_keyboard': kb}
        return jsonify(r)
    if cb:                                                    # 버튼의 돌아가는 표시 멈추기(실패해도 상관없음)
        try:
            urllib.request.urlopen(urllib.request.Request('https://api.telegram.org/bot%s/answerCallbackQuery' % os.environ['TELEGRAM_BOT_TOKEN'],
                data=json.dumps({'callback_query_id': cb.get('id')}).encode(), headers={'Content-Type': 'application/json'}), timeout=4).close()
        except Exception as e:
            print('⚠ tg answer:', type(e).__name__, flush=True)
    text = msg.get('text') or msg.get('caption') or ''
    if not cb and not text.strip():
        return jsonify({'ok': True}) if ed else reply('글만 저장할 수 있어요. 사진은 저장하지 않았습니다.')
    conn = None
    try:
        conn = _flow_conn(); cur = conn.cursor()
        if cb:
            p = str(cb.get('data') or '').split(':')
            rows = _flow_get(cur, 'id = :v_id', {'v_id': p[1]}) if len(p) > 1 else []
            if not rows: return reply('그 기록을 찾지 못했어요', edit=True)
            x = rows[0]
            if p[0] == 'k' and len(p) == 3 and p[2] in FLOW_NAME:
                cur.execute('UPDATE money_notes SET kind = :v_k WHERE id = :v_id', {'v_k': p[2], 'v_id': x['id']}); x['kind'] = p[2]
            elif p[0] in 'du':
                x['dead'] = 1 if p[0] == 'd' else 0
                cur.execute('UPDATE money_notes SET dead = :v_d WHERE id = :v_id', {'v_d': x['dead'], 'v_id': x['id']})
            elif p[0] == 't' and len(p) == 3 and _re.match(r'^20\d\d-\d\d-\d\d$', p[2]):
                x['at'] = p[2] + x['at'][10:]
                cur.execute('UPDATE money_notes SET at_kst = :v_at WHERE id = :v_id', {'v_at': x['at'], 'v_id': x['id']})
            conn.commit()
            return reply(*_flow_card(x, ask=p[0] == 'm'), edit=True)
        when = datetime.fromtimestamp(msg.get('date') or time.time(), timezone(timedelta(hours=9))).strftime('%Y-%m-%d %H:%M')
        if ed:                                                # 보낸 글을 고침 → 기록도 고침(직접 고른 분류는 그대로)
            rows = _flow_get(cur, "msg_id = :v_m AND src = 'tg' AND dead = 0", {'v_m': msg.get('message_id')})
            if not rows: return jsonify({'ok': True})
            x = rows[0]; x['memo'], at = flow_date(text.strip()[:1000], when); x['at'] = at if at != when else x['at']; x['amount'] = flow_amount(x['memo']); x['kind'] = x['kind'] or flow_kind(x['memo'])
            cur.execute('UPDATE money_notes SET memo = :v_memo, amount = :v_a, kind = :v_k, at_kst = :v_at WHERE id = :v_id', {'v_memo': x['memo'], 'v_a': x['amount'], 'v_k': x['kind'], 'v_at': x['at'], 'v_id': x['id']}); conn.commit()
            t, kb = _flow_card(x, sent=when[:10]); return reply(t.replace('✅ 저장', '✏️ 고침', 1), kb)
        t, kb = _flow_say(cur, conn, text, d.get('update_id'), msg.get('message_id'), when)
        return reply(t + ('\n(사진은 저장하지 않았어요)' if msg.get('caption') else ''), kb)
    except Exception as e:
        print('⚠ 돈의 흐름 저장 실패:', type(e).__name__, str(e)[:120], flush=True)
        return reply('❌ 저장하지 못했어요. 잠시 뒤 다시 보내 주세요. (%s)' % type(e).__name__)
    finally:
        if conn:
            try: conn.close()
            except Exception: pass


@app.route('/api/flow/notes')
@require_admin_read
def flow_notes():
    conn = _flow_conn()
    try: rows = _flow_get(conn.cursor(), 'dead = 0', {})
    finally: conn.close()
    resp = jsonify({'kinds': [list(k) for k in FLOW_KINDS], 'list': rows}); resp.headers['Cache-Control'] = 'no-store'
    return resp


@app.route('/api/flow/notes', methods=['POST'])
@require_auth
def flow_notes_save():
    d = request.get_json(force=True, silent=True) or {}
    act, i = d.get('action'), str(d.get('id') or '')
    if act not in ('add', 'edit', 'del'): return jsonify({'error': 'action'}), 400
    v = None
    if act != 'del':
        memo = str(d.get('memo') or '').strip()[:1000]; kind = d.get('kind') or None; at = str(d.get('at') or '')
        try: datetime.strptime(at, '%Y-%m-%d %H:%M')
        except ValueError: return jsonify({'error': '날짜 형식'}), 400
        try: amt = int(d['amount']) if d.get('amount') not in (None, '') else None
        except (TypeError, ValueError): return jsonify({'error': '금액 형식'}), 400
        if not memo or (kind and kind not in FLOW_NAME) or (amt is not None and not 0 <= amt < 10 ** 13): return jsonify({'error': '내용 확인'}), 400
        v = {'v_at': at, 'v_kind': kind, 'v_memo': memo, 'v_amt': amt}
    conn = _flow_conn()
    try:
        cur = conn.cursor()
        if act == 'add':
            i = uuid.uuid4().hex[:12]
            cur.execute("INSERT INTO money_notes (id, at_kst, kind, memo, amount, src, dead) VALUES (:v_id, :v_at, :v_kind, :v_memo, :v_amt, 'web', 0)", dict(v, v_id=i))
        elif act == 'edit':
            cur.execute('UPDATE money_notes SET at_kst = :v_at, kind = :v_kind, memo = :v_memo, amount = :v_amt WHERE id = :v_id AND dead = 0', dict(v, v_id=i))
        else:
            cur.execute('UPDATE money_notes SET dead = 1 WHERE id = :v_id AND dead = 0', {'v_id': i})
        if cur.rowcount != 1: conn.rollback(); return jsonify({'error': '기록 없음'}), 404
        conn.commit(); return jsonify({'ok': True, 'id': i})
    finally: conn.close()


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=False)
