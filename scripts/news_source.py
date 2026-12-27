"""
뉴스 가져오기 공통 (182) — 네이버 검색 API가 2027-01-25 16시부터 최신순(sort=date)을 없애고 한 번에 20개까지만 줌.
  naver(검색어, sort, display, start) → (기사들, 오류)
  rss(분야) → (기사들, {주소: 상태})      언론사가 공개한 RSS. 개인·비상업 이용만 허락된 곳이라 사이트·DM을 남에게 뿌리지 않음
기사 = news_alert.py와 같은 모양 {title, link, orig, pubDate(RFC822, KST), source}
표준 모듈만 씀. RSS는 한 번 실행에 주소마다 한 번만 받음(_CACHE).
"""
import os, re, json, html, time, urllib.request, urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime, format_datetime

KST = timezone(timedelta(hours=9))
NAVER_URL = "https://naverapihub.apigw.ntruss.com/search/v1/news"
UA = "Mozilla/5.0 (compatible; personal-rss-reader)"

HK, SE, ET_ = "https://www.hankyung.com/feed/", "https://www.sedaily.com/rss/", "https://rss.etoday.co.kr/eto/"
MK, ED = "https://www.mk.co.kr/rss/", "http://rss.edaily.co.kr/"
DA, SB = "https://rss.donga.com/", "https://news.sbs.co.kr/news/SectionRssFeed.do?sectionId="   # SBS 01 정치 · 02 경제 · 07 국제
NAMES = {"hankyung.com": "한국경제", "sedaily.com": "서울경제", "etoday.co.kr": "이투데이", "mk.co.kr": "매일경제",
         "edaily.co.kr": "이데일리", "newsis.com": "뉴시스", "blockmedia.co.kr": "블록미디어", "tokenpost.kr": "토큰포스트", "etnews.com": "전자신문", "donga.com": "동아일보", "sbs.co.kr": "SBS"}
ALL = [HK + "all-news", SE + "newsall", ET_ + "etoday_news_all.xml", MK + "30000001/", ED + "edaily_news.xml",
       "https://www.newsis.com/RSS/sokbo.xml"]
FEEDS = {
    "증권": [HK + "finance", SE + "market", ET_ + "market_news.xml", ED + "stock_news.xml", MK + "50200011/"],
    "해외증시": ALL + [HK + "international", HK + "finance", SE + "international", SE + "market", ET_ + "global_news.xml", ET_ + "market_news.xml", ED + "stock_news.xml",
              MK + "50200011/", DA + "international.xml", DA + "economy.xml", SB + "02", SB + "07"],
    "경제": [HK + "economy", SE + "economy", SE + "finance", ET_ + "economy_news.xml", ET_ + "finance_news.xml", ED + "economy_news.xml", MK + "30100041/"],
    "부동산": [HK + "realestate", SE + "realestate", ET_ + "land_news.xml", ED + "realestate_news.xml", MK + "50300009/"],
    "정치": [HK + "politics", SE + "politics", ET_ + "politics_news.xml", DA + "politics.xml", SB + "01"],
    "코인": ["https://www.blockmedia.co.kr/feed"] + ALL + [HK + "finance", SE + "market", SE + "finance"],
    "주요기업": ALL + [HK + "it", HK + "international", HK + "finance", SE + "business", SE + "international", ET_ + "industry_news.xml", ET_ + "global_news.xml",
              DA + "economy.xml", DA + "international.xml", SB + "02", SB + "07"],
    # 사이트 /news/ 전용 분야 (fetch_news.py)
    "속보": ALL,
    "국제": [HK + "international", SE + "international", ET_ + "global_news.xml"],
    "IT": [HK + "it", "https://rss.etnews.com/Section901.xml"],
    "산업": [SE + "business", ET_ + "industry_news.xml"],
    "하남 감북": ALL + [HK + "realestate", SE + "realestate", ET_ + "land_news.xml"],
}
# 섹션 주소만으로 못 거르는 분야: 제목에 이 말이 있어야 함
MUST = {
    "해외증시": ["뉴욕", "미국", "美", "나스닥", "S&P", "다우", "월가", "연준", "Fed", "FOMC", "파월", "서학", "엔비디아", "테슬라", "애플", "빅테크", "국채", "유럽증시", "닛케이", "중국 증시", "항셍", "아시아증시", "PCE", "CPI", "원/달러", "국제유가", "WTI", "일본은행", "ECB", "필라델피아", "반도체지수"],
    "코인": ["비트코인", "이더리움", "가상자산", "가상화폐", "암호화폐", "코인", "스테이블", "업비트", "빗썸", "바이낸스", "리플", "솔라나", "블록체인"],
    "하남 감북": ["감북", "하남", "그린벨트", "개발제한"],
}
# 네이버 관련도순을 몇 쪽(20개씩, 최대 10쪽)까지 받나 — 12/24 14시 비교: 하남 감북은 1쪽이면 0건·2쪽부터 다 잡힘, 주요기업은 2쪽부터 1→3건, 해외증시는 5쪽도 0건(RSS로 채움)
# 하루 호출은 다 합쳐 약 1,500번(한도 5,000)
PAGES = {"하남 감북": 5, "주요기업": 3, "코인": 5, "경제": 2, "정치": 2, "부동산": 3}
# 관련도순엔 오래된 기사가 섞임 → 검색어 앞에 「24일」을 붙이면 오늘 기사가 두 배 넘게 잡힘
# (12/24 15시, 검색어 9개 × 60개: 최근 2시간 13 → 33건, 6시간 82 → 161건. 「속보」를 붙이면 오히려 0건에 가까움)
DATED = {
    "증권": ["코스피", "코스닥 특징주", "외국인 순매수"],
    "해외증시": ["뉴욕증시", "미국 증시", "나스닥"],
    "경제": ["원/달러 환율", "기준금리", "소비자물가"],
    "코인": ["비트코인", "이더리움", "가상자산"],
    "주요기업": ["엔비디아", "마이크론", "테슬라", "스페이스X", "앤트로픽", "구글 AI"],
}
DATED_PAGES = 3
_CACHE = {}


def clean(t):
    return html.unescape(re.sub(r"<[^>]+>", "", html.unescape(t or ""))).strip()


def source_of(url):
    for d, n in NAMES.items():
        if d in (url or ""):
            return n
    return ""


def to_rfc(s):
    """RSS 날짜(RFC822·ISO·'2026-12-24 13:00:00') → RFC822(KST). 시간대가 없으면 한국 시각으로 봄"""
    s = (s or "").strip()
    if not s:
        return ""
    d = None
    try:
        d = parsedate_to_datetime(s)
    except Exception:
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except Exception:
            return ""
    if d is None:
        return ""
    return format_datetime(d.replace(tzinfo=KST) if d.tzinfo is None else d.astimezone(KST))


def parse(raw):
    root = ET.fromstring(raw.strip())
    out = []
    for e in root.iter():
        if e.tag.split('}')[-1] not in ("item", "entry"):
            continue
        v = {}
        for c in e:
            k = c.tag.split('}')[-1]
            v.setdefault(k, (c.text or "").strip() or c.get("href", ""))
        link, title = v.get("link", ""), clean(v.get("title"))
        pub = to_rfc(v.get("pubDate") or v.get("date") or v.get("published") or v.get("updated"))
        if title and link.startswith("http"):
            out.append({"title": title, "link": link, "orig": link, "pubDate": pub, "source": source_of(link)})
    return out


def feed(url, timeout=10):
    if url not in _CACHE:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/rss+xml, application/xml, text/xml, */*"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                items = parse(r.read(3_000_000))
            _CACHE[url] = (items, "ok" if items else "0건")
        except Exception as e:
            _CACHE[url] = ([], f"{type(e).__name__} {str(e)[:60]}")
    return _CACHE[url]


def rss(cat):
    must, out, st = MUST.get(cat), [], {}
    for u in FEEDS.get(cat, []):
        items, st[u] = feed(u)
        out += [dict(i) for i in items if not must or any(m.lower() in i["title"].lower() for m in must)]
    return out, st


def collect(cat, queries, pause=0.1, pages=None):
    """RSS + 네이버 관련도순(PAGES쪽) → (기사들, 잘 된 곳, 안 된 곳). 뉴스 두 스크립트가 같이 씀"""
    out, st = rss(cat)
    ok = sorted({source_of(u) for u, s in st.items() if s == "ok"})
    bad = [f"{source_of(u)} {u.rsplit('/', 2)[-1] or u.rsplit('/', 2)[-2]}: {s}" for u, s in st.items() if s != "ok"]
    plan = [(q, PAGES.get(cat, 1) if pages is None else pages) for q in queries]
    if pages is None:      # 봇2만. 새벽 2시 전엔 어제 날짜로(최근 기사가 아직 어제 것)
        day = (datetime.now(KST) - timedelta(hours=2)).day
        plan += [(f"{day}일 {q}", DATED_PAGES) for q in DATED.get(cat, [])]
    for q, n in plan:
        for p in range(n):
            items, err = naver(q, start=1 + 20 * p)
            time.sleep(pause)
            if err:
                bad.append(f"네이버 {q}: {err}")
                break
            out += items
            if p == 0:
                ok.append(f"네이버 {q}")
            if len(items) < 20:
                break
    return out, ok, bad


def is_naver(url):
    return "n.news.naver.com/" in (url or "")


_BR = re.compile(r"[\[\(【《<〈][^\]\)】》>〉]*[\]\)】》>〉]")


def find_naver(it, same, calls):
    """(184) 같은 기사의 네이버뉴스 판을 제목으로 찾음 — 언론사 사이트는 광고·틀이 어지러워 읽기 불편하다고 함.
    same(제목, 제목) = 같은 사건인지, calls = [남은 호출 수]. → 기사 | None(네이버에 없음) | False(확인 못 함: 오류·호출 다 씀)"""
    t = re.sub(r"\s+", " ", re.sub(r"[^0-9A-Za-z가-힣.%&]", " ", _BR.sub(" ", it["title"]))).strip()
    words = t.split()
    fresh = datetime.now(KST) - timedelta(hours=30)
    for q in dict.fromkeys([t, " ".join(words[:5])]):      # 제목 통째 → 안 나오면 앞 다섯 낱말
        if not q:
            continue
        if calls[0] <= 0:
            return False
        calls[0] -= 1
        got, err = naver(q, display=20)
        time.sleep(0.1)
        if err:
            return False
        cand = []
        for g in got:
            try:
                if is_naver(g["link"]) and parsedate_to_datetime(g["pubDate"]) >= fresh:
                    cand.append(g)
            except Exception:
                pass
        key = lambda u: re.sub(r"^https?://(www\.|m\.)?", "", (u or "").split("?utm")[0]).rstrip("/")
        hit = next((g for g in cand if key(g["orig"]) == key(it.get("orig") or it["link"])), None) \
            or next((g for g in cand if same(it["title"], g["title"])), None)
        if hit:
            return hit
    return None


def naver(query, sort="sim", display=20, start=1):
    q = urllib.parse.urlencode({"query": query, "display": display, "start": start, "sort": sort})
    req = urllib.request.Request(NAVER_URL + "?" + q, headers={
        "X-NCP-APIGW-API-KEY-ID": os.environ.get("NAVER_CLIENT_ID", ""), "X-NCP-APIGW-API-KEY": os.environ.get("NAVER_CLIENT_SECRET", "")})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            d = json.loads(r.read().decode("utf-8"))
    except Exception as e:
        return [], str(e)[:100]
    out = []
    for it in d.get("items", []):
        t, l = clean(it.get("title")), it.get("link") or it.get("originallink")
        if t and l:
            out.append({"title": t, "link": l, "orig": it.get("originallink") or "", "pubDate": it.get("pubDate", "")})
    return out, None
