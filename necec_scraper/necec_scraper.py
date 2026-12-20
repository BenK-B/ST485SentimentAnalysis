#!/usr/bin/env python3
"""
NECEC news & posts scraper
==========================
Collects news articles and public posts about the New England Clean Energy
Connect (NECEC) / CMP corridor / Hydro-Quebec transmission line in Maine.

Pipeline
  1. Find article URLs  -> Google News RSS (searched quarter-by-quarter, 2017 -> today)
                        -> GDELT DOC API (best for the most recent ~3 months)
  2. Download each URL and extract clean text (trafilatura, newspaper4k fallback)
  3. Score relevance (how often NECEC terms appear in the text)
  4. Collect Reddit posts + top comments (PRAW if you add API keys, public JSON otherwise)
  5. Save everything to ./output as CSV (opens in Excel / Google Sheets) and JSONL

Usage
  python necec_scraper.py                 # full run (can take 30-90 min the first time)
  python necec_scraper.py --quick         # small test run (~5 min)
  python necec_scraper.py --start 2020-01-01 --end 2021-12-31
  python necec_scraper.py --skip-reddit --skip-gdelt

The run is resumable: rerun the same command and it skips URLs already saved.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import logging
import os
import re
import sys
import time
import urllib.parse
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests

# --------------------------------------------------------------------------------------
# SETTINGS - edit these to change what gets searched
# --------------------------------------------------------------------------------------

# Search phrases sent to Google News / GDELT / Reddit
SEARCH_QUERIES = [
    '"NECEC"',
    '"New England Clean Energy Connect"',
    '"CMP corridor"',
    '"Central Maine Power" corridor',
    '"Hydro-Quebec" Maine transmission',
    '"Hydro-Québec" Maine transmission line',
    'Avangrid Maine corridor',
    'Question 1 Maine corridor referendum',
]

# Extra searches limited to Maine outlets (catches local coverage that national search misses)
MAINE_SITES = [
    "pressherald.com", "bangordailynews.com", "mainepublic.org", "centralmaine.com",
    "sunjournal.com", "themainemonitor.org", "newscentermaine.com", "wgme.com",
    "wmtw.com", "mainebiz.biz", "spectrumlocalnews.com", "nrcm.org",
]
MAINE_SITE_QUERY_TERMS = ['NECEC', '"CMP corridor"']

# Words used to judge whether a downloaded article is actually about the project
RELEVANCE_TERMS = [
    r"\bNECEC\b", r"New England Clean Energy Connect", r"CMP corridor", r"\bcorridor\b",
    r"Hydro-Qu[eé]bec", r"Central Maine Power", r"Avangrid", r"transmission line",
]

# Reddit communities to search (plus a site-wide search)
SUBREDDITS = ["Maine", "Portland", "energy", "RenewableEnergy", "newengland", "Quebec", "massachusetts"]
REDDIT_QUERIES = ["NECEC", "CMP corridor", "Hydro-Quebec Maine", "New England Clean Energy Connect"]

DEFAULT_START = "2017-01-01"   # project was proposed in 2017
OUTPUT_DIR = Path(__file__).resolve().parent / "output"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)

log = logging.getLogger("necec")


# --------------------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------------------

def setup_logging(verbose: bool) -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s  %(message)s",
        datefmt="%H:%M:%S",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(OUTPUT_DIR / "run_log.txt", encoding="utf-8"),
        ],
    )
    # quiet noisy libraries
    for name in ("trafilatura", "urllib3", "newspaper", "gdeltdoc", "prawcore", "htmldate"):
        logging.getLogger(name).setLevel(logging.ERROR)


def session() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"})
    return s


def normalize_url(url: str) -> str:
    """Strip tracking params / fragments so the same article isn't saved twice."""
    try:
        p = urllib.parse.urlsplit(url.strip())
        q = [(k, v) for k, v in urllib.parse.parse_qsl(p.query)
             if not k.lower().startswith(("utm_", "fbclid", "gclid", "ocid", "cmpid"))]
        netloc = p.netloc.lower().removeprefix("www.")
        path = p.path.rstrip("/") or "/"
        return urllib.parse.urlunsplit((p.scheme.lower() or "https", netloc, path,
                                        urllib.parse.urlencode(q), ""))
    except Exception:
        return url.strip()


def date_windows(start: dt.date, end: dt.date, months: int):
    """Yield (window_start, window_end) chunks so each search returns < Google's ~100 cap."""
    cur = start
    while cur < end:
        m = cur.month - 1 + months
        nxt = dt.date(cur.year + m // 12, m % 12 + 1, 1)
        yield cur, min(nxt, end)
        cur = nxt


def relevance(text: str, title: str = "") -> int:
    blob = f"{title}\n{text}"
    return sum(len(re.findall(p, blob, flags=re.I)) for p in RELEVANCE_TERMS)


def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    csv.field_size_limit(sys.maxsize)   # article text can be long
    with path.open(newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", newline="", encoding="utf-8-sig") as f:   # utf-8-sig = Excel-friendly
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    tmp.replace(path)


def append_csv(path: Path, row: dict, fields: list[str]) -> None:
    new = not path.exists()
    with path.open("a", newline="", encoding="utf-8-sig" if new else "utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        if new:
            w.writeheader()
        w.writerow(row)


# --------------------------------------------------------------------------------------
# 1a. Google News RSS
# --------------------------------------------------------------------------------------

GNEWS_RSS = "https://news.google.com/rss/search"


def parse_gnews_rss(xml_text: str) -> list[dict]:
    out = []
    root = ET.fromstring(xml_text)
    for item in root.iter("item"):
        src = item.find("source")
        title = (item.findtext("title") or "").strip()
        publisher = src.text.strip() if src is not None and src.text else ""
        # Google appends " - Publisher" to titles
        if publisher and title.endswith(f" - {publisher}"):
            title = title[: -len(publisher) - 3]
        pub = item.findtext("pubDate") or ""
        try:
            pub = dt.datetime.strptime(pub, "%a, %d %b %Y %H:%M:%S %Z").date().isoformat()
        except ValueError:
            pass
        out.append({
            "google_link": (item.findtext("link") or "").strip(),
            "title": title,
            "publisher": publisher,
            "publisher_site": src.get("url", "") if src is not None else "",
            "published": pub,
        })
    return out


def google_news_search(s: requests.Session, query: str, start: dt.date, end: dt.date) -> list[dict]:
    q = f"{query} after:{start.isoformat()} before:{end.isoformat()}"
    params = {"q": q, "hl": "en-US", "gl": "US", "ceid": "US:en"}
    for attempt in range(3):
        try:
            r = s.get(GNEWS_RSS, params=params, timeout=20)
            if r.status_code == 429:
                time.sleep(30 * (attempt + 1))
                continue
            r.raise_for_status()
            return parse_gnews_rss(r.text)
        except Exception as e:
            log.debug("Google News error %s: %s", q, e)
            time.sleep(5)
    return []


def _load_gnewsdecoder():
    """Import googlenewsdecoder, working around selectolax versions that removed the old parser."""
    try:
        from googlenewsdecoder import gnewsdecoder
        return gnewsdecoder
    except ImportError:
        pass
    try:
        # Older googlenewsdecoder imports selectolax.parser (removed in selectolax 1.0).
        # The newer lexbor parser has the same API, so point the old name at it.
        import types
        from selectolax.lexbor import LexborHTMLParser
        shim = types.ModuleType("selectolax.parser")
        shim.HTMLParser = LexborHTMLParser
        sys.modules["selectolax.parser"] = shim
        for k in [k for k in sys.modules if k.startswith("googlenewsdecoder")]:
            del sys.modules[k]
        from googlenewsdecoder import gnewsdecoder
        return gnewsdecoder
    except Exception as e:
        log.debug("gnewsdecoder load failed: %s", e)
        return None


def resolve_google_links(items: list[dict], workers: int) -> None:
    """Google News RSS links are redirects; decode them to the real publisher URL."""
    gnewsdecoder = _load_gnewsdecoder()
    if gnewsdecoder is None:
        log.warning("Could not load the Google News link decoder; skipping link resolution. "
                    "Google News results will be missing article text.")
        return

    todo = [it for it in items if not it.get("url")]
    if not todo:
        return
    log.info("Resolving %d Google News links to publisher URLs...", len(todo))

    def work(it):
        for attempt in range(3):
            try:
                res = gnewsdecoder(it["google_link"], interval=1)
                if res.get("status"):
                    return it, res["decoded_url"]
            except Exception:
                pass
            time.sleep(3 * (attempt + 1))
        return it, ""

    done = 0
    with ThreadPoolExecutor(max_workers=min(workers, 4)) as ex:
        for fut in as_completed([ex.submit(work, it) for it in todo]):
            it, url = fut.result()
            it["url"] = url
            done += 1
            if done % 50 == 0:
                log.info("  resolved %d/%d", done, len(todo))


def collect_google_news(start: dt.date, end: dt.date, quick: bool) -> list[dict]:
    s = session()
    queries = list(SEARCH_QUERIES)
    for site in MAINE_SITES:
        for term in MAINE_SITE_QUERY_TERMS:
            queries.append(f"{term} site:{site}")
    if quick:
        queries = queries[:2]
        start = max(start, end - dt.timedelta(days=365))

    windows = list(date_windows(start, end, months=3))
    total = len(queries) * len(windows)
    log.info("Google News: %d queries x %d quarterly windows = %d searches", len(queries), len(windows), total)

    found: dict[str, dict] = {}
    n = 0
    for q in queries:
        for ws, we in windows:
            n += 1
            for it in google_news_search(s, q, ws, we):
                it["found_via"] = f"google_news: {q}"
                found.setdefault(it["google_link"], it)
            if n % 25 == 0:
                log.info("  %d/%d searches done, %d unique results so far", n, total, len(found))
            time.sleep(1.0)   # be polite; Google rate-limits aggressive clients
    log.info("Google News: %d unique results", len(found))
    return list(found.values())


# --------------------------------------------------------------------------------------
# 1b. GDELT
# --------------------------------------------------------------------------------------

def collect_gdelt(start: dt.date, end: dt.date, quick: bool) -> list[dict]:
    try:
        from gdeltdoc import Filters, GdeltDoc
    except ImportError:
        log.warning("gdeltdoc not installed; skipping GDELT")
        return []

    gd = GdeltDoc()
    keywords = ["NECEC", "New England Clean Energy Connect", "CMP corridor", "Central Maine Power corridor"]
    # GDELT officially covers ~3 months, but older windows sometimes return data, so try them.
    gstart = max(start, dt.date(2017, 1, 1))
    windows = list(date_windows(gstart, end, months=6))
    if quick:
        windows = windows[-1:]
    out: dict[str, dict] = {}
    for kw in keywords:
        for ws, we in windows:
            try:
                f = Filters(keyword=kw, start_date=ws.isoformat(), end_date=we.isoformat(), num_records=250)
                df = gd.article_search(f)
            except Exception as e:
                log.debug("GDELT error %s %s: %s", kw, ws, e)
                df = None
            if df is not None and not df.empty:
                for _, r in df.iterrows():
                    if str(r.get("language", "English")) not in ("English", "French"):
                        continue
                    sd = str(r.get("seendate", ""))
                    out.setdefault(r["url"], {
                        "url": r["url"],
                        "title": r.get("title", ""),
                        "publisher": r.get("domain", ""),
                        "publisher_site": r.get("domain", ""),
                        "published": f"{sd[:4]}-{sd[4:6]}-{sd[6:8]}" if len(sd) >= 8 else "",
                        "found_via": f"gdelt: {kw}",
                    })
            time.sleep(5)   # GDELT asks for ~1 request per 5 seconds
    log.info("GDELT: %d unique results", len(out))
    return list(out.values())


# --------------------------------------------------------------------------------------
# 2. Article text extraction
# --------------------------------------------------------------------------------------

def extract_article(url: str) -> dict:
    """Download a page and pull out title / author / date / body text."""
    import trafilatura

    res = {"text": "", "author": "", "extracted_date": "", "extracted_title": "", "status": ""}
    try:
        r = session().get(url, timeout=25)
        if r.status_code >= 400:
            res["status"] = f"http_{r.status_code}"
            return res
        html = r.text
    except Exception as e:
        res["status"] = f"download_error: {type(e).__name__}"
        return res

    try:
        data = trafilatura.extract(html, url=url, output_format="json", with_metadata=True,
                                   include_comments=False, include_tables=False, favor_recall=True)
        if data:
            d = json.loads(data)
            res.update(text=d.get("text") or "", author=d.get("author") or "",
                       extracted_date=d.get("date") or "", extracted_title=d.get("title") or "")
    except Exception:
        pass

    if len(res["text"]) < 400:   # fallback extractor
        try:
            from newspaper import Article
            a = Article(url)
            a.download(input_html=html)
            a.parse()
            if len(a.text or "") > len(res["text"]):
                res["text"] = a.text
                res["author"] = res["author"] or ", ".join(a.authors)
                res["extracted_title"] = res["extracted_title"] or a.title
                if a.publish_date:
                    res["extracted_date"] = res["extracted_date"] or a.publish_date.date().isoformat()
        except Exception:
            pass

    n = len(res["text"])
    res["status"] = "ok" if n >= 800 else ("partial (paywall?)" if n > 0 else "no_text")
    return res


ARTICLE_FIELDS = [
    "published", "title", "publisher", "author", "url", "relevance_score", "is_relevant",
    "word_count", "status", "found_via", "text",
]


def scrape_articles(candidates: list[dict], workers: int, max_articles: int | None) -> None:
    out_csv = OUTPUT_DIR / "articles.csv"
    out_jsonl = OUTPUT_DIR / "articles.jsonl"
    done = {normalize_url(r["url"]) for r in read_csv(out_csv)}

    todo, seen = [], set(done)
    for c in candidates:
        u = c.get("url")
        if not u or "news.google.com" in u:
            continue
        nu = normalize_url(u)
        if nu in seen:
            continue
        seen.add(nu)
        todo.append(c)
    if max_articles:
        todo = todo[:max_articles]
    log.info("Articles: %d already saved, %d new to download", len(done), len(todo))
    if not todo:
        return

    def work(c):
        info = extract_article(c["url"])
        title = c.get("title") or info["extracted_title"]
        score = relevance(info["text"], title)
        return {
            "published": c.get("published") or info["extracted_date"],
            "title": title,
            "publisher": c.get("publisher", ""),
            "author": info["author"],
            "url": c["url"],
            "relevance_score": score,
            # If we couldn't get text (paywall), trust the search hit and keep it
            "is_relevant": "yes" if score >= 2 or (not info["text"] and relevance("", title) > 0) else
                           ("maybe" if score == 1 or not info["text"] else "no"),
            "word_count": len(info["text"].split()),
            "status": info["status"],
            "found_via": c.get("found_via", ""),
            "text": info["text"],
        }

    n = 0
    with ThreadPoolExecutor(max_workers=workers) as ex, out_jsonl.open("a", encoding="utf-8") as jf:
        for fut in as_completed([ex.submit(work, c) for c in todo]):
            try:
                row = fut.result()
            except Exception as e:
                log.debug("article worker error: %s", e)
                continue
            append_csv(out_csv, row, ARTICLE_FIELDS)
            jf.write(json.dumps(row, ensure_ascii=False) + "\n")
            jf.flush()
            n += 1
            if n % 25 == 0:
                log.info("  %d/%d articles processed", n, len(todo))


# --------------------------------------------------------------------------------------
# 3. Reddit
# --------------------------------------------------------------------------------------

REDDIT_FIELDS = [
    "created", "type", "subreddit", "author", "title", "text", "score",
    "num_comments", "permalink", "external_url", "query",
]


def _utc(ts) -> str:
    return dt.datetime.fromtimestamp(float(ts), dt.timezone.utc).strftime("%Y-%m-%d %H:%M")


def reddit_with_praw(max_comments: int) -> list[dict] | None:
    cid, secret = os.getenv("REDDIT_CLIENT_ID"), os.getenv("REDDIT_CLIENT_SECRET")
    if not (cid and secret):
        return None
    import praw

    reddit = praw.Reddit(client_id=cid, client_secret=secret,
                         user_agent="necec-research-scraper/1.0 (personal research)")
    rows, seen = [], set()
    targets = ["all"] + SUBREDDITS
    for sub in targets:
        for q in REDDIT_QUERIES:
            try:
                for p in reddit.subreddit(sub).search(q, sort="relevance", time_filter="all", limit=250):
                    if p.id in seen:
                        continue
                    seen.add(p.id)
                    rows.append({
                        "created": _utc(p.created_utc), "type": "post", "subreddit": str(p.subreddit),
                        "author": str(p.author) if p.author else "[deleted]", "title": p.title,
                        "text": p.selftext, "score": p.score, "num_comments": p.num_comments,
                        "permalink": f"https://www.reddit.com{p.permalink}",
                        "external_url": "" if p.is_self else p.url, "query": q,
                    })
                    if max_comments and p.num_comments:
                        p.comment_sort = "top"
                        p.comments.replace_more(limit=0)
                        for c in p.comments.list()[:max_comments]:
                            rows.append({
                                "created": _utc(c.created_utc), "type": "comment",
                                "subreddit": str(p.subreddit),
                                "author": str(c.author) if c.author else "[deleted]",
                                "title": f"RE: {p.title}", "text": c.body, "score": c.score,
                                "num_comments": "", "permalink": f"https://www.reddit.com{c.permalink}",
                                "external_url": "", "query": q,
                            })
            except Exception as e:
                log.debug("PRAW error r/%s %s: %s", sub, q, e)
        log.info("  r/%s done (%d rows so far)", sub, len(rows))
    return rows


def reddit_public_json(max_comments: int) -> list[dict]:
    """No-key fallback. Reddit may rate-limit or block this; PRAW is more reliable."""
    s = session()
    s.headers["User-Agent"] = "necec-research-scraper/1.0 (personal research)"
    rows, seen = [], set()

    def get(url, params):
        for attempt in range(3):
            try:
                r = s.get(url, params=params, timeout=20)
                if r.status_code == 429:
                    time.sleep(20 * (attempt + 1))
                    continue
                if r.status_code != 200:
                    return None
                return r.json()
            except Exception:
                time.sleep(5)
        return None

    for sub in [None] + SUBREDDITS:
        for q in REDDIT_QUERIES:
            url = "https://www.reddit.com/search.json" if sub is None else f"https://www.reddit.com/r/{sub}/search.json"
            params = {"q": q, "limit": 100, "sort": "relevance", "t": "all"}
            if sub:
                params["restrict_sr"] = "on"
            data = get(url, params)
            time.sleep(2)
            if not data:
                continue
            for ch in data.get("data", {}).get("children", []):
                p = ch.get("data", {})
                if p.get("id") in seen:
                    continue
                seen.add(p.get("id"))
                permalink = f"https://www.reddit.com{p.get('permalink', '')}"
                rows.append({
                    "created": _utc(p.get("created_utc", 0)), "type": "post",
                    "subreddit": p.get("subreddit", ""), "author": p.get("author", ""),
                    "title": p.get("title", ""), "text": p.get("selftext", ""),
                    "score": p.get("score", ""), "num_comments": p.get("num_comments", ""),
                    "permalink": permalink,
                    "external_url": "" if p.get("is_self") else p.get("url", ""), "query": q,
                })
                if max_comments and p.get("num_comments"):
                    cdata = get(permalink.rstrip("/") + ".json", {"limit": max_comments, "sort": "top"})
                    time.sleep(2)
                    if isinstance(cdata, list) and len(cdata) > 1:
                        for c in cdata[1].get("data", {}).get("children", [])[:max_comments]:
                            cd = c.get("data", {})
                            if c.get("kind") != "t1":
                                continue
                            rows.append({
                                "created": _utc(cd.get("created_utc", 0)), "type": "comment",
                                "subreddit": p.get("subreddit", ""), "author": cd.get("author", ""),
                                "title": f"RE: {p.get('title', '')}", "text": cd.get("body", ""),
                                "score": cd.get("score", ""), "num_comments": "",
                                "permalink": f"https://www.reddit.com{cd.get('permalink', '')}",
                                "external_url": "", "query": q,
                            })
        log.info("  r/%s done (%d rows so far)", sub or "all", len(rows))
    return rows


def collect_reddit(max_comments: int, quick: bool) -> None:
    global SUBREDDITS, REDDIT_QUERIES
    if quick:
        SUBREDDITS, REDDIT_QUERIES = SUBREDDITS[:1], REDDIT_QUERIES[:1]
    rows = reddit_with_praw(max_comments)
    if rows is None:
        log.info("Reddit: no API keys found (see README) - using public search instead")
        rows = reddit_public_json(max_comments)
    else:
        log.info("Reddit: using official API (PRAW)")
    path = OUTPUT_DIR / "reddit_posts.csv"
    existing = read_csv(path)
    merged = {r["permalink"]: r for r in existing}
    for r in rows:
        merged[r["permalink"]] = r
    final = sorted(merged.values(), key=lambda r: r.get("created", ""))
    write_csv(path, final, REDDIT_FIELDS)
    log.info("Reddit: %d posts/comments saved -> %s", len(final), path.name)
    if not final:
        log.info("  (Reddit returned nothing - it often blocks keyless access. Add API keys; see README.)")


# --------------------------------------------------------------------------------------
# 4. Wrap-up
# --------------------------------------------------------------------------------------

def finalize() -> None:
    """Sort articles by date, write a relevant-only file, and print a summary."""
    path = OUTPUT_DIR / "articles.csv"
    rows = read_csv(path)
    if not rows:
        log.info("No articles saved.")
        return
    seen, uniq = set(), []
    for r in rows:
        k = normalize_url(r["url"])
        if k not in seen:
            seen.add(k)
            uniq.append(r)
    uniq.sort(key=lambda r: r.get("published") or "")
    write_csv(path, uniq, ARTICLE_FIELDS)
    relevant = [r for r in uniq if r.get("is_relevant") in ("yes", "maybe")]
    write_csv(OUTPUT_DIR / "articles_relevant.csv", relevant, ARTICLE_FIELDS)

    by_year: dict[str, int] = {}
    for r in relevant:
        y = (r.get("published") or "unknown")[:4]
        by_year[y] = by_year.get(y, 0) + 1
    ok = sum(1 for r in uniq if r.get("status") == "ok")
    log.info("=" * 60)
    log.info("DONE. %d articles total, %d relevant, %d with full text", len(uniq), len(relevant), ok)
    log.info("Relevant articles by year: %s", ", ".join(f"{k}: {v}" for k, v in sorted(by_year.items())))
    log.info("Files are in: %s", OUTPUT_DIR)
    log.info("=" * 60)


def main() -> None:
    ap = argparse.ArgumentParser(description="Scrape news + Reddit posts about the NECEC / CMP corridor project.")
    ap.add_argument("--start", default=DEFAULT_START, help="start date YYYY-MM-DD (default 2017-01-01)")
    ap.add_argument("--end", default=dt.date.today().isoformat(), help="end date YYYY-MM-DD (default today)")
    ap.add_argument("--quick", action="store_true", help="small test run")
    ap.add_argument("--skip-google", action="store_true")
    ap.add_argument("--skip-gdelt", action="store_true")
    ap.add_argument("--skip-reddit", action="store_true")
    ap.add_argument("--skip-articles", action="store_true", help="only collect URLs, don't download text")
    ap.add_argument("--max-articles", type=int, default=None, help="cap on new articles to download")
    ap.add_argument("--reddit-comments", type=int, default=20, help="top comments per Reddit post (0 = none)")
    ap.add_argument("--workers", type=int, default=6, help="parallel downloads")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args()

    setup_logging(a.verbose)
    start, end = dt.date.fromisoformat(a.start), dt.date.fromisoformat(a.end)
    if a.quick and a.max_articles is None:
        a.max_articles = 30
    log.info("NECEC scraper: %s to %s%s", start, end, "  (quick test)" if a.quick else "")

    url_file = OUTPUT_DIR / "found_urls.csv"
    url_fields = ["published", "title", "publisher", "url", "found_via", "google_link", "publisher_site"]
    known = {(r.get("google_link") or r["url"]): r for r in read_csv(url_file)}

    if not a.skip_google:
        for it in collect_google_news(start, end, a.quick):
            known.setdefault(it["google_link"], it)
        resolve_google_links(list(known.values()), a.workers)
        write_csv(url_file, list(known.values()), url_fields)
    if not a.skip_gdelt:
        for it in collect_gdelt(start, end, a.quick):
            known.setdefault(it["url"], it)
        write_csv(url_file, list(known.values()), url_fields)
    log.info("URL list: %d candidates saved -> %s", len(known), url_file.name)

    if not a.skip_articles:
        scrape_articles(list(known.values()), a.workers, a.max_articles)
    if not a.skip_reddit:
        collect_reddit(a.reddit_comments, a.quick)
    finalize()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped. Progress is saved - rerun the same command to continue.")