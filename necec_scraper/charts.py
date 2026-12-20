#!/usr/bin/env python3
"""
Charts from sentiment.py output.
Setup (once):  pip3 install matplotlib pandas
Run:           python3 charts.py        (after sentiment.py)
Saves 4 PNGs to output/charts/
"""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

OUT = Path(__file__).resolve().parent / "output"
CH = OUT / "charts"
CH.mkdir(exist_ok=True)
COLORS = {"news": "#2b6cb0", "reddit_post": "#dd6b20", "reddit_comment": "#38a169"}
LABEL_COLORS = {"negative": "#c53030", "neutral": "#a0aec0", "positive": "#2f855a"}
REFERENDUM = pd.Timestamp("2021-11-02")   # Maine Question 1 vote on the corridor

plt.rcParams.update({"figure.dpi": 150, "axes.spines.top": False, "axes.spines.right": False,
                     "font.size": 10, "axes.grid": True, "grid.alpha": 0.25})

d = pd.read_csv(OUT / "sentiment_documents.csv", encoding="utf-8-sig")
d = d.dropna(subset=["avg_compound"]).copy()
d["date"] = pd.to_datetime(d["date"], errors="coerce")
d = d.dropna(subset=["date"])
d["quarter"] = d["date"].dt.to_period("Q").dt.start_time
print(f"{len(d)} scored documents with dates")


def save(fig, name):
    fig.tight_layout()
    fig.savefig(CH / name)
    plt.close(fig)
    print("saved", name)


# 1. Sentiment over time, by source type (quarterly mean; quarters with <3 docs hidden)
fig, ax = plt.subplots(figsize=(10, 4.8))
for st, g in d.groupby("source_type"):
    q = g.groupby("quarter")["avg_compound"].agg(["mean", "size"])
    q = q[q["size"] >= 3]
    if len(q):
        ax.plot(q.index, q["mean"], marker="o", label=f"{st} (n={len(g)})", color=COLORS.get(st))
ax.axhline(0, color="black", lw=0.8)
ax.axvline(REFERENDUM, color="gray", ls="--")
ax.text(REFERENDUM, ax.get_ylim()[1], " Nov 2021 referendum", va="top", fontsize=8, color="gray")
ax.set(title="Average sentiment about NECEC over time", ylabel="Mean VADER score (-1 to +1)")
ax.legend(title="Quarters with 3+ documents shown", loc="upper center",
          bbox_to_anchor=(0.5, -0.1), ncol=3, frameon=False)
save(fig, "1_sentiment_over_time.png")

# 2. Share of negative / neutral / positive, by source type
share = pd.crosstab(d["source_type"], d["label"], normalize="index").reindex(
    columns=["negative", "neutral", "positive"]).fillna(0) * 100
fig, ax = plt.subplots(figsize=(7, 3.6))
share.plot.barh(stacked=True, ax=ax, color=[LABEL_COLORS[c] for c in share.columns], width=0.6)
ax.set(title="Tone of documents by source type", xlabel="% of documents", ylabel="")
ax.grid(axis="y", alpha=0)
for i, st in enumerate(share.index):
    ax.text(101, i, f"n={int((d['source_type'] == st).sum())}", va="center", fontsize=8)
ax.legend(ncol=3, loc="lower center", bbox_to_anchor=(0.5, -0.4), frameon=False)
save(fig, "2_tone_by_source.png")

# 3. Volume of coverage per quarter (stacked by tone)
vol = d.groupby(["quarter", "label"]).size().unstack(fill_value=0).reindex(
    columns=["negative", "neutral", "positive"]).fillna(0)
fig, ax = plt.subplots(figsize=(10, 4))
ax.bar(vol.index, vol.sum(axis=1), width=70, color="white")   # sets x scale
bottom = None
for c in vol.columns:
    ax.bar(vol.index, vol[c], width=70, bottom=bottom, label=c, color=LABEL_COLORS[c])
    bottom = vol[c] if bottom is None else bottom + vol[c]
ax.axvline(REFERENDUM, color="gray", ls="--")
ax.set(title="Volume of coverage and posts per quarter", ylabel="Documents")
ax.legend()
save(fig, "3_volume_over_time.png")

# 4. Distribution of document scores
fig, ax = plt.subplots(figsize=(8, 4))
for st, g in d.groupby("source_type"):
    ax.hist(g["avg_compound"], bins=20, alpha=0.55, label=st, color=COLORS.get(st), range=(-1, 1))
ax.axvline(0, color="black", lw=0.8)
ax.set(title="Distribution of document sentiment scores", xlabel="Mean VADER score", ylabel="Documents")
ax.legend()
save(fig, "4_score_distribution.png")

# Bonus: most negative / positive sentences as a text file, for quotes
s_path = OUT / "sentiment_sentences.csv"
if s_path.exists():
    s = pd.read_csv(s_path, encoding="utf-8-sig")
    with open(CH / "example_quotes.txt", "w", encoding="utf-8") as f:
        for title, sub in (("MOST NEGATIVE", s.nsmallest(15, "compound")),
                           ("MOST POSITIVE", s.nlargest(15, "compound"))):
            f.write(f"=== {title} ===\n")
            for _, r in sub.iterrows():
                f.write(f"[{r['compound']:+.2f}] ({r['source']}, {str(r['date'])[:10]}) {r['sentence']}\n  {r['url']}\n\n")
    print("saved example_quotes.txt")
print("Charts are in", CH)
