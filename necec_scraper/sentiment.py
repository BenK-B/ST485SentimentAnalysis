#!/usr/bin/env python3
"""
NECEC sentiment workflow: spaCy (sentence splitting) + VADER (sentiment).

Setup (once):   .venv/bin/pip install vaderSentiment pandas   (spaCy optional, needs Python 3.10+)
Run:            .venv/bin/python sentiment.py
Input:          output/articles_relevant.csv  (+ output/reddit_posts.csv if present)
Output:         output/sentiment_documents.csv   one row per article/post (start here)
                output/sentiment_sentences.csv   one row per NECEC sentence (for quotes)
                output/sentiment_by_year.csv     average sentiment per year and source type

Only sentences that mention the project are scored, so unrelated text in an article
doesn't dilute the result. VADER compound score: -1 (very negative) to +1 (very positive).
Labels: >= 0.05 positive, <= -0.05 negative, otherwise neutral.
"""
import re
import sys
from pathlib import Path

import pandas as pd
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

OUT = Path(__file__).resolve().parent / "output"
# Sentences are scored only if they match one of these (edit to taste)
PROJECT = re.compile(r"NECEC|Clean Energy Connect|CMP corridor|corridor|Hydro-Qu[eé]bec|"
                     r"Central Maine Power|Avangrid|transmission line", re.I)

try:   # spaCy is optional: it needs Python 3.10+. Without it, a regex splitter is used.
    import spacy
    _nlp = spacy.blank("en")
    _nlp.add_pipe("sentencizer")
    _nlp.max_length = 3_000_000

    def split_sentences(text):
        return [s.text.strip() for s in _nlp(text).sents]
except ImportError:
    print("spaCy not installed - using built-in sentence splitter (fine for this task).")

    def split_sentences(text):
        return [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z\"'(])|\n+", text)]
vader = SentimentIntensityAnalyzer()


def label(x: float) -> str:
    return "positive" if x >= 0.05 else "negative" if x <= -0.05 else "neutral"


def load() -> pd.DataFrame:
    frames = []
    a = OUT / "articles_relevant.csv"
    if a.exists():
        d = pd.read_csv(a, encoding="utf-8-sig").fillna("")
        d = d[d["text"].str.len() > 200]
        frames.append(pd.DataFrame({
            "source_type": "news", "date": d["published"], "source": d["publisher"],
            "title": d["title"], "text": d["text"], "url": d["url"]}))
    r = OUT / "reddit_posts.csv"
    if r.exists():
        d = pd.read_csv(r, encoding="utf-8-sig").fillna("")
        d["text"] = (d["title"] + ". " + d["text"]).where(d["type"] == "post", d["text"])
        d = d[d["text"].str.len() > 20]
        frames.append(pd.DataFrame({
            "source_type": "reddit_" + d["type"], "date": d["created"].str[:10],
            "source": "r/" + d["subreddit"], "title": d["title"], "text": d["text"],
            "url": d["permalink"]}))
    if not frames:
        sys.exit("No input found in output/. Run necec_scraper.py first.")
    return pd.concat(frames, ignore_index=True)


def main():
    docs = load()
    print(f"Scoring {len(docs)} documents...")
    sent_rows, doc_rows = [], []
    for i, row in docs.iterrows():
        sents = [s for s in split_sentences(row["text"]) if len(s) > 20]
        hits = [s for s in sents if PROJECT.search(s)]
        # Short social posts: score the whole thing if no keyword sentence matched
        if not hits and row["source_type"].startswith("reddit"):
            hits = sents
        scores = [vader.polarity_scores(s)["compound"] for s in hits]
        for s, sc in zip(hits, scores):
            sent_rows.append({"doc_id": i, "source_type": row["source_type"], "date": row["date"],
                              "source": row["source"], "sentence": s, "compound": sc,
                              "label": label(sc), "url": row["url"]})
        avg = sum(scores) / len(scores) if scores else None
        doc_rows.append({**row.drop("text").to_dict(), "doc_id": i, "n_sentences": len(hits),
                         "avg_compound": avg, "label": label(avg) if avg is not None else "no_matching_text",
                         "pct_negative": (sum(s <= -0.05 for s in scores) / len(scores)) if scores else None,
                         "pct_positive": (sum(s >= 0.05 for s in scores) / len(scores)) if scores else None})

    d = pd.DataFrame(doc_rows)
    s = pd.DataFrame(sent_rows)
    d.to_csv(OUT / "sentiment_documents.csv", index=False, encoding="utf-8-sig")
    s.to_csv(OUT / "sentiment_sentences.csv", index=False, encoding="utf-8-sig")

    scored = d.dropna(subset=["avg_compound"]).copy()
    scored["year"] = scored["date"].astype(str).str[:4]
    by_year = (scored.groupby(["year", "source_type"])
               .agg(documents=("avg_compound", "size"), mean_sentiment=("avg_compound", "mean"),
                    pct_negative_docs=("label", lambda x: (x == "negative").mean()))
               .round(3).reset_index())
    by_year.to_csv(OUT / "sentiment_by_year.csv", index=False, encoding="utf-8-sig")

    print(f"\nScored {len(scored)} documents, {len(s)} sentences.")
    print("Label counts:", scored["label"].value_counts().to_dict())
    print("\nMean sentiment by year/source:\n", by_year.to_string(index=False))
    print("\nSaved to", OUT)


if __name__ == "__main__":
    main()
