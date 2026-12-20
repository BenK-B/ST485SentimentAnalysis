#!/usr/bin/env python3
"""
Word clouds for the NECEC corpus.
Setup (once):   pip3 install wordcloud matplotlib pandas
Run (after sentiment.py and stance.py):   python3 wordclouds.py
Saves to output/charts/:
  wordcloud_overall.png                 most common words
  wordcloud_anti_vs_pro.png             words that are DISTINCTIVE to anti vs pro documents
  wordcloud_before_after_referendum.png words distinctive to before vs after Nov 2, 2021
The stance and before/after clouds show what's *different* between groups (not just what's common),
which is far more informative. Words used the same by both sides drop out.
Edit EXTRA_STOP to remove more words.
"""
import math
import re
from collections import Counter

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from wordcloud import STOPWORDS, WordCloud

from sentiment import OUT, PROJECT, load, split_sentences

EXTRA_STOP = set("""maine said says say also would could one new will may per cmp necec corridor project line
lines power central england clean energy connect transmission hydro quebec québec avangrid company mr ms state
percent year years like just get got people https http www com amp reddit deleted removed according
including however two three first last told say really think know going much even still
monday tuesday wednesday thursday friday saturday sunday january february march april june july august
september october november december photo photos staff copyright advertisement subscribe read share click comments
newsletter sign login cookies story news reporter reported report mainers mainer""".split())
STOP = set(STOPWORDS) | EXTRA_STOP
REFERENDUM = pd.Timestamp("2021-11-02")
CH = OUT / "charts"
CH.mkdir(parents=True, exist_ok=True)


def project_text(text, source_type):
    sents = split_sentences(text)
    hits = [s for s in sents if PROJECT.search(s)]
    return " ".join(hits or (sents if source_type.startswith("reddit") else []))


TOKEN = re.compile(r"[a-zà-ÿ][a-zà-ÿ'\-]{2,}")


def counts(texts):
    c = Counter()
    for t in texts:
        t = re.sub(r"https?://\S+|www\.\S+", " ", t.lower())
        t = re.sub(r"hydro[- ]?qu[eé]bec", " ", t)        # project name, incl. the accented spelling
        for w in TOKEN.findall(t):
            w = w.strip("-'")
            if w.endswith("'s"):
                w = w[:-2]
            if len(w) >= 3 and w not in STOP:
                c[w] += 1
    return c


def distinctive(cg, co, min_count=4, top=70):
    ng, no = max(sum(cg.values()), 1), max(sum(co.values()), 1)
    out = {}
    for w, c in cg.items():
        if c < min_count:
            continue
        lr = math.log(((c + 1) / ng) / ((co.get(w, 0) + 1) / no))
        if lr > 0:
            out[w] = lr * math.sqrt(c)
    return dict(sorted(out.items(), key=lambda kv: -kv[1])[:top])


PALETTES = {  # dark shades only, so every word is readable on white
    "Reds": ["#7f1d1d", "#991b1b", "#b91c1c", "#dc2626"],
    "Greens": ["#14532d", "#166534", "#15803d", "#16a34a"],
    "Blues": ["#1e3a8a", "#1d4ed8", "#2563eb", "#1e40af"],
    "Oranges": ["#7c2d12", "#9a3412", "#c2410c", "#ea580c"],
    "viridis": ["#1f4e79", "#2b6cb0", "#2f855a", "#b7791f", "#9b2c2c"],
}


def cloud(freqs, colormap):
    pal = PALETTES[colormap]
    pick = lambda *a, random_state=None, **k: pal[random_state.randint(0, len(pal) - 1)]
    return WordCloud(width=1000, height=650, background_color="white", color_func=pick,
                     max_words=70, prefer_horizontal=0.9, random_state=3).generate_from_frequencies(freqs)


def panel(axes, clouds, titles):
    for ax, wc, t in zip(axes, clouds, titles):
        ax.imshow(wc, interpolation="bilinear")
        ax.set_title(t, fontsize=13)
        ax.axis("off")


def main():
    docs = load()
    docs["ptext"] = [project_text(t, s) for t, s in zip(docs["text"], docs["source_type"])]
    docs["doc_id"] = docs.index
    docs["dt"] = pd.to_datetime(docs["date"], errors="coerce")

    allc = counts(docs["ptext"])
    fig, ax = plt.subplots(figsize=(10, 6.5))
    ax.imshow(cloud(dict(allc.most_common(120)), "viridis"), interpolation="bilinear")
    ax.set_title("Most common words in NECEC coverage and posts", fontsize=14)
    ax.axis("off")
    fig.tight_layout(); fig.savefig(CH / "wordcloud_overall.png", dpi=150); plt.close(fig)
    print("Top 15 words:", ", ".join(w for w, _ in allc.most_common(15)))

    sp = OUT / "stance_documents.csv"
    if sp.exists():
        st = pd.read_csv(sp, encoding="utf-8-sig")[["doc_id", "stance"]]
        m = docs.merge(st, on="doc_id")
        ca, cp = counts(m.loc[m["stance"] == "anti", "ptext"]), counts(m.loc[m["stance"] == "pro", "ptext"])
        if ca and cp:
            fa, fp = distinctive(ca, cp), distinctive(cp, ca)
            if fa and fp:
                fig, axes = plt.subplots(1, 2, figsize=(14, 5.5))
                panel(axes, [cloud(fa, "Reds"), cloud(fp, "Greens")],
                      [f"Distinctive of ANTI documents (n={int((m['stance']=='anti').sum())})",
                       f"Distinctive of PRO documents (n={int((m['stance']=='pro').sum())})"])
                fig.tight_layout(); fig.savefig(CH / "wordcloud_anti_vs_pro.png", dpi=150); plt.close(fig)
                print("Anti-distinctive:", ", ".join(list(fa)[:10]))
                print("Pro-distinctive:", ", ".join(list(fp)[:10]))
        else:
            print("Not enough anti AND pro documents for the stance clouds yet.")
    else:
        print("stance_documents.csv not found - run stance.py first for the stance clouds.")

    before = counts(docs.loc[docs["dt"] < REFERENDUM, "ptext"])
    after = counts(docs.loc[docs["dt"] >= REFERENDUM, "ptext"])
    fb, fa2 = distinctive(before, after), distinctive(after, before)
    if fb and fa2:
        fig, axes = plt.subplots(1, 2, figsize=(14, 5.5))
        panel(axes, [cloud(fb, "Blues"), cloud(fa2, "Oranges")],
              ["Distinctive BEFORE the Nov 2021 referendum", "Distinctive AFTER the referendum"])
        fig.tight_layout(); fig.savefig(CH / "wordcloud_before_after_referendum.png", dpi=150); plt.close(fig)
    print("Saved word clouds to", CH)


if __name__ == "__main__":
    main()