#!/usr/bin/env python3
"""
Stance detection: is each article/post PRO, ANTI, MIXED or UNCLEAR toward the NECEC project?
 
Method (transparent, no model downloads): look at sentences that mention the project and count
phrases typical of each side. STRONG phrases (slogans, "I oppose", "scam") count 1.0; WEAK phrases that
also appear in neutral reporting ("renewable", "jobs", "fragmentation") count 0.5. In news, sentences
that report what someone *said* ("critics argue...") are discounted, since reporters relay both sides.
Maine's 2021 Question 1 asked whether to BAN the project, so "yes on 1" = anti, "no on 1" = pro.
 
Documents are split into content types: "news" vs "opinion" (letters, op-eds, editorials, Reddit).
Stance is explicit in opinion pieces, so those are analyzed separately.
 
Run (after sentiment.py):   python3 stance.py
Outputs in output/:
  stance_documents.csv            one row per document: stance, content_type, triggering phrases
  stance_summary.csv              counts by year and content type
  stance_unclear_terms.csv        words most common in UNCLEAR documents (use to grow the phrase lists)
  charts/5_stance_by_year.png     news vs opinion panels
  stance_validation_sample.csv    ~60 documents for YOU to hand-label (fill my_label), then rerun
Tune the phrase lists and the SETTINGS block below.
"""
import re
from collections import Counter
 
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
 
from sentiment import OUT, PROJECT, load, split_sentences
 
# ---------------- SETTINGS ----------------
MIN_EVIDENCE = 1.0        # total phrase weight needed to call a side (lower = fewer "unclear", more errors)
ATTRIBUTION_WEIGHT = 0.75 # weight of a news sentence that reports what someone said (1.0 = no discount)
SIDE_MARGIN = 0.25        # |pro-anti|/(pro+anti) above this = pro/anti, otherwise mixed
OPINION_URL = re.compile(r"/(opinion|opinions|letters?|editorials?|commentary|viewpoints?|op-?ed|"
                         r"perspectives?|guest-?columns?|my-turn|readers?)(/|-|$)", re.I)
OPINION_TITLE = re.compile(r"^\s*(letters?( to the editor)?|opinion|editorial|commentary|column|viewpoint)\b|"
                           r"\b(letters? to the editor|op-?ed)\b", re.I)
 
# (pattern, weight)
ANTI = [(p, 1.0) for p in [
    r"stop the (cmp )?corridor", r"no cmp corridor", r"\byes on (1|one|q(uestion)? ?1)\b",
    r"clear[- ]?cut\w*", r"greenwash\w*", r"\bscam\b", r"boondoggle", r"rip[- ]?off", r"sell(ing)? out",
    r"foreign (company|corporation|ownership|owned)", r"bad (deal|for maine)",
    r"\b(i|we) (strongly |firmly )?oppose", r"shut (it|this|them) down",
    r"kill (the|this) (project|corridor|line)", r"eyesore", r"no benefit", r"corporate greed", r"corrupt\w*",
    r"\b(liars?|lying|dishonest|misleading)\b", r"hurts? (maine|tourism|the north woods)",
    r"mainers? (get|got|gets) nothing", r"habitat (loss|destruction)",
]] + [(p, 0.5) for p in [
    r"fragment\w+", r"\bruin(s|ed|ing)?\b", r"destro(y|ys|yed|ying)\b", r"devastat\w+",
    r"not (really |actually )?(clean|green)", r"\bopposed?\b", r"wilderness", r"wildlife",
]]
PRO = [(p, 1.0) for p in [
    r"\bno on (1|one|q(uestion)? ?1)\b", r"carbon[- ]free", r"decarboni[sz]\w+",
    r"(reduce|reduces|reduced|reducing|cut|cuts|cutting|lower|lowers) (carbon|co2|emissions|greenhouse)",
    r"lower(s|ing)? (electricity |energy |power )?(rates|prices|costs|bills)",
    r"ratepayer (benefit|relief|savings)", r"\b(i|we) (strongly |firmly )?support", r"good (for|deal)",
    r"great (for|deal)", r"pro[- ]?necec", r"benefits? (for )?(maine|mainers|the state)",
]] + [(p, 0.5) for p in [
    r"clean (energy|power)", r"renewable\w*", r"climate (change|crisis|goals|benefits)", r"\bjobs\b",
    r"economic (benefit|development|boost|impact)", r"tax (revenue|base|benefit)", r"green energy",
    r"reliab\w+", r"emissions",
]]
ATTRIBUTION = re.compile(r"\b(said|says|say|argue[sd]?|claim(s|ed)?|according to|critics|opponents|"
                         r"supporters|proponents|advocates|alleg\w+)\b", re.I)
ANTI_RX = [(re.compile(p, re.I), w) for p, w in ANTI]
PRO_RX = [(re.compile(p, re.I), w) for p, w in PRO]
NAME = re.compile(r"New England Clean Energy Connect", re.I)   # contains "clean energy": don't count it
LABELS = ["anti", "pro", "mixed", "unclear"]
COLORS = {"anti": "#c53030", "pro": "#2f855a", "mixed": "#d69e2e", "unclear": "#cbd5e0"}
MIN_YEAR_N = 5            # hide chart years with fewer documents than this
 
 
def content_type(url, title, source_type):
    if source_type.startswith("reddit") or OPINION_URL.search(str(url)) or OPINION_TITLE.search(str(title)):
        return "opinion"
    return "news"
 
 
def score_doc(text, ctype):
    is_reddit = False
    sents = [s for s in split_sentences(text) if len(s) > 20]
    hits = [s for s in sents if PROJECT.search(s)] or (sents if ctype == "opinion" else [])
    pro = anti = 0.0
    evidence = []
    for s in hits:
        w_att = ATTRIBUTION_WEIGHT if (ctype == "news" and ATTRIBUTION.search(s)) else 1.0
        t = NAME.sub("NECEC", s)
        for rx, w in ANTI_RX:
            m = rx.search(t)
            if m:
                anti += w * w_att
                evidence.append(("-" if w >= 1 else "~-") + m.group(0).lower())
        for rx, w in PRO_RX:
            m = rx.search(t)
            if m:
                pro += w * w_att
                evidence.append(("+" if w >= 1 else "~+") + m.group(0).lower())
    total = pro + anti
    if total < MIN_EVIDENCE:
        stance, score = "unclear", 0.0
    else:
        score = (pro - anti) / total
        stance = "pro" if score > SIDE_MARGIN else "anti" if score < -SIDE_MARGIN else "mixed"
    return stance, round(score, 3), pro, anti, "; ".join(evidence[:8]), " ".join(hits[:3])[:500]
 
 
BASIC_STOP = set("""the and for that with this was were are has have had not but from they their his her its who
which would will can been than then also into about more over after when what said says one two new""".split())
 
 
def unclear_terms(docs, d, n=60):
    """Words most common in project sentences of UNCLEAR docs: look here for phrases that signal a side."""
    ids = set(d.loc[d["stance"] == "unclear", "doc_id"])
    c, df = Counter(), Counter()
    for i in ids:
        ps = [s for s in split_sentences(docs.at[i, "text"]) if PROJECT.search(s)]
        toks = [w for w in re.findall(r"[a-zà-ÿ][a-zà-ÿ'\-]{3,}", " ".join(ps).lower()) if w not in BASIC_STOP]
        c.update(toks)
        df.update(set(toks))
    out = pd.DataFrame([(w, k, df[w]) for w, k in c.most_common(n)], columns=["word", "count", "documents"])
    out.to_csv(OUT / "stance_unclear_terms.csv", index=False, encoding="utf-8-sig")
    return out
 
 
def main():
    docs = load()
    rows, excerpts = [], {}
    for i, r in docs.iterrows():
        ct = content_type(r["url"], r["title"], r["source_type"])
        st, sc, pro, anti, ev, ex = score_doc(r["text"], ct)
        excerpts[i] = ex
        rows.append({"doc_id": i, "content_type": ct, "source_type": r["source_type"], "date": r["date"],
                     "source": r["source"], "title": r["title"], "url": r["url"], "stance": st,
                     "stance_score": sc, "pro_hits": pro, "anti_hits": anti, "evidence": ev})
    d = pd.DataFrame(rows)
    d.to_csv(OUT / "stance_documents.csv", index=False, encoding="utf-8-sig")
    d["year"] = d["date"].astype(str).str[:4]
    (d.groupby(["year", "content_type", "stance"]).size().unstack(fill_value=0)
      .reindex(columns=LABELS, fill_value=0).reset_index()
      .to_csv(OUT / "stance_summary.csv", index=False, encoding="utf-8-sig"))
 
    print("Stance counts by content type (% of documents):")
    print((pd.crosstab(d["content_type"], d["stance"], normalize="index").reindex(columns=LABELS, fill_value=0) * 100)
          .round(0).astype(int).to_string())
    print(pd.crosstab(d["content_type"], d["stance"], margins=True).reindex(columns=LABELS + ["All"], fill_value=0))
    ut = unclear_terms(docs, d)
    print("\nWords common in UNCLEAR documents (full list: stance_unclear_terms.csv):")
    print(", ".join(ut["word"].head(25)))
 
    # chart: news vs opinion panels
    (OUT / "charts").mkdir(exist_ok=True)
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.4), sharey=True)
    for ax, ct, title in zip(axes, ["news", "opinion"], ["News articles", "Opinion pieces and Reddit"]):
        g = d[(d["content_type"] == ct) & d["year"].str.match(r"^\d{4}$")]
        share = g.groupby(["year", "stance"]).size().unstack(fill_value=0).reindex(columns=LABELS, fill_value=0)
        share = share[share.sum(axis=1) >= MIN_YEAR_N]
        if share.empty:
            ax.set_title(f"{title}: not enough data")
            continue
        n = share.sum(axis=1)
        (share.div(n, axis=0) * 100).plot.bar(stacked=True, ax=ax, color=[COLORS[c] for c in LABELS],
                                              width=0.75, legend=False)
        for k, tot in enumerate(n):
            ax.text(k, 101, f"n={tot}", ha="center", fontsize=8)
        ax.set(title=title, xlabel="")
        ax.set_ylim(0, 108)
        ax.tick_params(axis="x", rotation=0)
    axes[0].set_ylabel("% of documents")
    handles = [plt.Rectangle((0, 0), 1, 1, color=COLORS[c]) for c in LABELS]
    fig.legend(handles, LABELS, ncol=4, loc="lower center", frameon=False)
    fig.suptitle(f"Stance toward NECEC by year (years with fewer than {MIN_YEAR_N} documents hidden)")
    fig.tight_layout(rect=(0, 0.06, 1, 0.95))
    fig.savefig(OUT / "charts" / "5_stance_by_year.png", dpi=150)
 
    # hand-labelling sample (created once; auto labels are always recomputed from the current run)
    vpath = OUT / "stance_validation_sample.csv"
    if not vpath.exists():
        parts = [g2.sample(min(len(g2), 15), random_state=1) for _, g2 in d.groupby("stance")]
        v = pd.concat(parts).sample(frac=1, random_state=1)
        v["excerpt"] = v["doc_id"].map(excerpts)
        v["my_label"] = ""
        v[["doc_id", "source_type", "url", "stance", "evidence", "excerpt", "my_label"]].rename(
            columns={"stance": "auto_stance"}).to_csv(vpath, index=False, encoding="utf-8-sig")
        print(f"\nWrote {vpath.name}: open it, read each excerpt (or the link), and type anti / pro / mixed / "
              f"unclear in my_label. Then rerun this script to see accuracy.")
    else:
        v = pd.read_csv(vpath, encoding="utf-8-sig").fillna("")
        v["auto_stance"] = v["url"].map(d.drop_duplicates("url").set_index("url")["stance"]).fillna("")
        v = v[v["my_label"].str.strip().str.lower().isin(LABELS) & (v["auto_stance"] != "")]
        if len(v):
            v["my_label"] = v["my_label"].str.strip().str.lower()
            print(f"\nValidation on {len(v)} hand-labelled documents: accuracy = {(v['my_label'] == v['auto_stance']).mean():.0%}")
            print("Rows = your label, columns = current automatic label:")
            print(pd.crosstab(v["my_label"], v["auto_stance"]))
            print("(The sample is balanced across the labels of the run that created it; treat accuracy as a rough guide.)")
 
 
if __name__ == "__main__":
    main()
 