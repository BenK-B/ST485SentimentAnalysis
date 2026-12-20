# NECEC News & Posts: Collection and Analysis Toolkit

Collects news articles and Reddit posts about the **New England Clean Energy Connect (NECEC)**, the CMP corridor / Hydro-Québec transmission line through western Maine. It then analyzes them for sentiment, stance, topics and geography, and builds charts, a map and an interactive dashboard.

**The pipeline in one view**

```
necec_scraper.py  →  sentiment.py  →  stance.py  →  charts.py / wordclouds.py / make_map.py  →  dashboard.py
   (collect)         (tone score)     (pro/anti)             (visuals)                         (everything in one page)
```

---

## 1. Setup (once)

You need **Python 3.9 or newer** ([python.org/downloads](https://www.python.org/downloads/)). On Windows, tick **"Add Python to PATH"** during install.

Collection sets itself up the first time you run it. For the analysis scripts, install their packages once. Use the same environment the collection script created:

```
# Mac/Linux                                   # Windows
source .venv/bin/activate                     .venv\Scripts\activate
pip3 install vaderSentiment pandas matplotlib wordcloud folium plotly
```

(`spaCy` is optional. It needs Python 3.10+, and the scripts use a built-in sentence splitter without it.)

---

## 2. Collect the data: `necec_scraper.py`

| | Quick test (~5 min) | Full run (30–90 min) |
|---|---|---|
| **Windows** | `run_windows.bat --quick` | double-click `run_windows.bat` |
| **Mac/Linux** | `bash run_mac_linux.sh --quick` | `bash run_mac_linux.sh` |

**Do the quick test first.** If a run is interrupted, run the same command again and it resumes. Articles already saved are skipped.

**Where it searches**
- **Google News:** 8 search phrases, one quarter at a time from 2017 to today, plus searches limited to 12 Maine outlets (Press Herald, BDN, Maine Public, Sun Journal, Maine Monitor, NRCM and others).
- **GDELT:** a global news database, strongest for the last 3 months.
- **Reddit:** site-wide search plus r/Maine, r/Portland, r/energy, r/RenewableEnergy, r/newengland, r/Quebec and r/massachusetts.

Edit the **SETTINGS** block at the top of `necec_scraper.py` to change search terms, outlets or subreddits.

**Options**
```
--start 2020-01-01 --end 2021-12-31   only this date range
--skip-reddit / --skip-gdelt / --skip-google
--skip-articles                       collect links only, no text download
--max-articles 200                    cap how many new articles to download
--reddit-comments 0                   posts only, no comments
```

**Output (in `output/`)**

| File | What's in it |
|---|---|
| `articles_relevant.csv` | **Start here.** Articles about the project, sorted by date, with full text |
| `articles.csv` / `articles.jsonl` | Every article downloaded, including off-topic ones |
| `reddit_posts.csv` | Reddit posts plus top comments (personal opinions) |
| `found_urls.csv` | Every link found, including ones that couldn't be downloaded |
| `run_log.txt` | Log of the run |

Useful columns: **relevance_score** (how often NECEC terms appear), **is_relevant** (`yes`/`maybe`/`no`), **status** (`ok` = full text; `partial (paywall?)` = only part was readable).

### Optional: Reddit API keys
Without keys, Reddit's public search is used and is often blocked (you may get 0 Reddit rows). Keys make it reliable:
1. Go to <https://www.reddit.com/prefs/apps> and click **create another app**. Choose **script**, set the redirect URI to `http://localhost:8080`.
2. If you get "Max clients have been reached", click the **register to use the API** link on that page, submit the request (describe it as a non-commercial class project using public posts), and wait for approval before creating the app.
3. The **client ID** is the short code under the app name. Set the keys before running:
   - Windows: `set REDDIT_CLIENT_ID=yourid` and `set REDDIT_CLIENT_SECRET=yoursecret`
   - Mac/Linux: `export REDDIT_CLIENT_ID=yourid REDDIT_CLIENT_SECRET=yoursecret`

No keys? Search Reddit by hand for "NECEC" and use the links you find, or work with news only (`--skip-reddit`).

---

## 3. Analyze the data

Run these from this folder, in order. Each reads the previous script's output.

| Script | What it does | Output (in `output/`) |
|---|---|---|
| `sentiment.py` | Splits texts into sentences (spaCy if installed), scores the ones that mention the project with VADER (−1 very negative to +1 very positive) | `sentiment_documents.csv` (**start here**), `sentiment_sentences.csv`, `sentiment_by_year.csv` |
| `stance.py` | Labels each document **pro / anti / mixed / unclear** toward the project. Separates news from opinion pieces and Reddit. Lists words common in unclear documents so you can improve the phrase lists | `stance_documents.csv`, `stance_summary.csv`, `stance_unclear_terms.csv`, `stance_validation_sample.csv`, `charts/5_stance_by_year.png` |
| `charts.py` | Four sentiment charts plus the most negative and most positive sentences | `charts/1_…` to `4_…png`, `charts/example_quotes.txt` |
| `wordclouds.py` | Overall word cloud, plus clouds of words *distinctive* to anti vs pro documents and to before vs after the Nov 2021 referendum | `charts/wordcloud_*.png` |
| `make_map.py` | Map of where outlets are based (circle size = articles, color = sentiment) with a schematic route of the line | `necec_map.html` |
| `dashboard.py` | Everything in one interactive page: sentiment over time with key events, stance by year, topic breakdown, the word clouds, the map, a searchable document table, quotes. **Run it last**, since it embeds the outputs of `wordclouds.py` and `make_map.py`. Run with `--offline` for a single file that works anywhere | `dashboard.html` |

### Check the stance results (important for your write-up)
Stance is keyword-based, so measure how accurate it is:
1. Open `output/stance_validation_sample.csv` (about 60 documents).
2. Read each excerpt (or open the link) and type `anti`, `pro`, `mixed` or `unclear` in the **my_label** column.
3. Run `python3 stance.py` again. It prints your accuracy and a table of where it disagrees with you.

Many documents will be **unclear**. That's expected for news, since reporters avoid taking sides. To reduce it, look at `stance_unclear_terms.csv`, add phrases that clearly signal a side to the `ANTI` / `PRO` lists in `stance.py`, or adjust the **SETTINGS** at its top (`MIN_EVIDENCE`, `ATTRIBUTION_WEIGHT`). Lower values give fewer unclear labels but more mistakes.

### Things you can tune
- `stance.py`: phrase lists and the settings block
- `wordclouds.py`: `EXTRA_STOP` (words to ignore)
- `make_map.py`: `OUTLETS` (add outlets to place them on the map; it prints the most common unplaced ones)
- `dashboard.py`: `EVENTS` (dates to mark) and `TOPICS` (issue categories and their keywords)

---

## 4. Troubleshooting

| Problem | Fix |
|---|---|
| `NotOpenSSLWarning ... LibreSSL` | Harmless. Newer Python from python.org removes it |
| `pip install spacy` fails on Python 3.9 | Skip it. spaCy is optional |
| Map shows "Access blocked" tiles | Use the current `make_map.py` (it uses Esri basemaps). Refresh the page |
| Map background is blank | The map needs internet for its background; markers still show without it |
| `ModuleNotFoundError` | Activate the `.venv` (see Setup) and rerun the `pip3 install` line |
| Reddit returns 0 rows | You need API keys (see above) |
| Many articles show `partial (paywall?)` | Normal for paywalled outlets. The link, title and date are still saved |

---

## 5. Limits to put in your write-up

- **Sentiment ≠ stance.** "Opponents blasted the corridor" scores negative but may be neutral reporting. A supporter angry at opponents also scores negative.
- **News is written neutrally**, so its sentiment sits near zero and much of it is stance-unclear.
- **Keyword stance and topics are approximate.** Report your hand-labeled accuracy.
- **Paywalls** mean some articles have partial text.
- **Reddit skews** young and online, and is not representative of Maine residents. **Facebook groups**, where much of the 2021 referendum debate happened, can't be scraped (their terms forbid it), so they're missing unless you collect posts by hand.
- **Map:** the route is schematic, not survey-accurate, and only outlets listed in `OUTLETS` are placed.
- **Use.** Collect for personal research and analysis. Don't republish full articles, and keep the URL for citation. Event dates in the dashboard come from news headlines, so verify them before citing.
