"""
실거래 건물 → 지번 (175) — 큰 지도에 핀을 찍기 위한 주소표
- 실거래 API 응답에는 지번이 들어 있는데 예전엔 안 읽었음. 수집할 때 (종류·구·동·건물명)마다 지번을 모아 Oracle RE_ADDR에 저장.
- 지번 글자만 저장함(공공데이터). 네이버 좌표는 약관상 저장하지 않음 — 화면에서 열 때마다 찾음.
- fetch_realestate.py·fetch_offi_comm.py가 부름. 여기서 나는 오류는 거래 수집을 멈추지 않게 전부 삼키고 한 줄만 찍음.
"""
import xml.etree.ElementTree as ET

NAME_TAGS = ('aptNm', 'offiNm')
DDL = """CREATE TABLE re_addr (
  prop_type VARCHAR2(5) NOT NULL, region VARCHAR2(60) NOT NULL, dong VARCHAR2(100) NOT NULL, name VARCHAR2(300) NOT NULL,
  jibun VARCHAR2(60) NOT NULL, updated DATE DEFAULT SYSDATE,
  CONSTRAINT pk_re_addr PRIMARY KEY (prop_type, region, dong, name))"""


def collect(store, pages, prop, region):
    """store: {(prop, region, dong, name): {지번: 건수}} 에 더함"""
    try:
        for xml in pages or []:
            for it in ET.fromstring(xml).iter('item'):
                g = lambda t: (it.findtext(t) or '').strip()
                name = next((g(t) for t in NAME_TAGS if g(t)), '')
                dong, jb = g('umdNm'), g('jibun')
                if not (name and dong and jb) or '*' in jb:
                    continue
                d = store.setdefault((prop, region, dong, name), {})
                d[jb] = d.get(jb, 0) + 1
    except Exception as e:
        print(f'  ⚠️ 지번 읽기 건너뜀: {e}')


def ensure(cur):
    cur.execute("SELECT COUNT(*) FROM user_tables WHERE table_name='RE_ADDR'")
    if not cur.fetchone()[0]:
        cur.execute(DDL)
        print('  🗄️ RE_ADDR 표 만듦')


def save(conn, store):
    """같은 건물에 지번이 여럿이면 가장 많이 나온 것"""
    if not store:
        return 0
    try:
        cur = conn.cursor()
        ensure(cur)
        rows = [{'p': k[0], 'r': k[1], 'd': k[2], 'n': k[3], 'j': max(sorted(v), key=lambda x: v[x])} for k, v in store.items()]
        cur.executemany("""MERGE INTO re_addr t USING (SELECT :p AS p, :r AS r, :d AS d, :n AS n, :j AS j FROM dual) s
            ON (t.prop_type=s.p AND t.region=s.r AND t.dong=s.d AND t.name=s.n)
            WHEN MATCHED THEN UPDATE SET t.jibun=s.j, t.updated=SYSDATE WHERE t.jibun<>s.j
            WHEN NOT MATCHED THEN INSERT (prop_type, region, dong, name, jibun) VALUES (s.p, s.r, s.d, s.n, s.j)""", rows)
        conn.commit(); cur.close()
        return len(rows)
    except Exception as e:
        try: conn.rollback()
        except Exception: pass
        print(f'  ⚠️ 지번 저장 실패(거래 자료에는 영향 없음): {e}')
        return 0
