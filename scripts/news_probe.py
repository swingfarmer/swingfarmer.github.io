"""
(182) 뉴스 방식 비교 — 지금(네이버 최신순)과 앞으로 되는 방식(네이버 관련도순·RSS)을 같은 거르기로 돌려 봄. 보내지 않고 기록도 안 바꿈.
fetch_news.py 끝에서 매시간 부름(END 지나면 조용히 안 돎) → ~/logs/news_probe.log. 손으로: python3 scripts/news_probe.py
정하고 나면 이 파일과 fetch_news.py의 부르는 줄을 지움.
"""
import os, sys, time
from datetime import datetime
END = "2026-12-27"
HOURS = {"부동산": 24, "하남 감북": 24, "코인": 12, "정치": 12}


def run(out=print):
    import news_alert as A, news_source as S
    calls = 0
    out(f"\n── 뉴스 방식 비교 {datetime.now(A.KST):%Y-%m-%d %H:%M}")
    for cat, qs in A.CATEGORIES.items():
        h, must, drop = HOURS.get(cat, 2), A.CAT_TITLE_MUST.get(cat), A.CAT_TITLE_DROP.get(cat)

        def cut(items):
            r = A.filter_recent([dict(i, source=A.extract_source(i.get("orig") or i["link"]) or i.get("source") or "") for i in items], hours=h)
            if must: r = [i for i in r if any(m.lower() in i["title"].lower() for m in must)]
            if drop: r = [i for i in r if not any(w in i["title"] for w in drop)]
            return r
        now, sim, err = [], {1: [], 2: [], 5: []}, []
        for q in qs:
            it, e = S.naver(q, "date", A.CAT_DISPLAY.get(cat, 15)); calls += 1; now += it
            if e: err.append(e)
            for p in range(5):
                it, e = S.naver(q, "sim", 20, 1 + 20 * p); calls += 1
                if e: err.append(e); break
                for k in sim:
                    if p < k: sim[k] += it
                time.sleep(0.07)
        rs, st = S.rss(cat)
        ways = {"지금": now, "관련도20": sim[1], "관련도40": sim[2], "관련도100": sim[5], "RSS": rs, "RSS+관련도20": rs + sim[1]}
        base = A.quality_filter(cut(now), cat, A.TOP_N)
        out(f"[{cat}] 최근 {h}시간" + (f" · 오류 {len(err)}: {err[0][:80]}" if err else ""))
        for n, items in ways.items():
            c = cut(items); top = base if n == "지금" else A.quality_filter([dict(i) for i in c], cat, A.TOP_N)
            sc = [i.get("_score", 0) for i in top]
            hit = sum(1 for b in base if A.drop_reason(b, [], c)) if n != "지금" else len(base)
            out(f"   {n}: 받음 {len(items)} → 최근 {len(c)} → 보낼 것 {len(top)} (평균 {sum(sc) / len(sc) if sc else 0:.1f}점) · 지금 보내는 {len(base)}개 중 {hit}개 있음")
            if n in ("지금", "RSS+관련도20"):
                for i in top[:4]: out(f"        · {i['title'][:48]} [{i.get('source', '')}]")
        time.sleep(0.2)
    out("RSS 주소 상태")
    now_ = datetime.now(A.KST)
    for u, (items, s) in sorted(S._CACHE.items()):
        ages = []
        for i in items:
            try: ages.append((now_ - A.parsedate_to_datetime(i["pubDate"])).total_seconds() / 3600)
            except Exception: pass
        out(f"   {s} {len(items)}건 " + (f"{min(ages):.1f}~{max(ages):.1f}시간 전" if ages else "날짜 없음") + f" {u}")
    out(f"✅ 비교 끝 {datetime.now(A.KST):%Y-%m-%d %H:%M} · 네이버 호출 {calls}")


def hourly():
    if datetime.now().strftime("%Y-%m-%d") >= END:
        return
    try:
        p = os.path.expanduser("~/logs/news_probe.log")
        with open(p, "a", encoding="utf-8") as f:
            try:
                run(lambda s: (f.write(s + "\n"), f.flush()))
            except Exception as e:
                f.write(f"❌ 비교 실패 {type(e).__name__}: {str(e)[:200]}\n")
    except Exception as e:
        print("비교 기록 실패", e)


if __name__ == "__main__":
    run()
