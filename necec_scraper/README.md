# NECEC News & Posts Scraper

Collects news articles and Reddit posts about the **New England Clean Energy Connect (NECEC)**. That's the CMP corridor / Hydro-Québec transmission line through western Maine. Results are saved as spreadsheets.

## 1. One-time setup

You need **Python 3.9 or newer** ([python.org/downloads](https://www.python.org/downloads/)). On Windows, tick **"Add Python to PATH"** during install.

## 2. Run it

| | Quick test (~5 min) | Full run (30–90 min) |
|---|---|---|
| **Windows** | open a terminal in this folder → `run_windows.bat --quick` | double-click `run_windows.bat` |
| **Mac/Linux** | `bash run_mac_linux.sh --quick` | `bash run_mac_linux.sh` |

The first run installs everything it needs automatically. **Do the quick test first** to make sure it works.

If the run is interrupted, run the same command again and it will pick up where it stopped. Already-saved articles are skipped.

## 3. What you get (in the `output` folder)

| File | What's in it |
|---|---|
| `articles_relevant.csv` | **Start here.** Articles about the project, sorted by date, with the full text |
| `articles.csv` | Every article it downloaded, including ones judged off-topic |
| `reddit_posts.csv` | Reddit posts plus the top 20 comments on each (personal opinions) |
| `found_urls.csv` | Every link found, including ones it couldn't download |
| `articles.jsonl` | Same as articles.csv, in a format suited to analysis in Python/R |
| `run_log.txt` | Log of the run |

Useful columns in the article files:
- **relevance_score**: how many times NECEC-related terms appear in the article.
- **is_relevant**: `yes`, `maybe` or `no`.
- **status**: `ok` means the full text was captured. `partial (paywall?)` means only part of the article was readable.

## Where it searches

- **Google News**: 8 search phrases, run one quarter at a time from 2017 to today, plus searches limited to 12 Maine outlets. These include the Press Herald, BDN, Maine Public, Sun Journal, Maine Monitor and NRCM. Each quarter is searched separately so results aren't capped at about 100 per search.
- **GDELT**: a global news database, strongest for the last 3 months.
- **Reddit**: site-wide search plus r/Maine, r/Portland, r/energy, r/RenewableEnergy, r/newengland, r/Quebec and r/massachusetts.

To change search terms, outlets or subreddits, edit the **SETTINGS** block at the top of `necec_scraper.py`.

## Optional: Reddit API keys (recommended)

Without keys, the script uses Reddit's public search. Reddit often blocks or limits that. Free API keys make it reliable:

1. Log in to Reddit and go to <https://www.reddit.com/prefs/apps>. Click **"create another app"**.
2. Pick **script**, give it any name, and set the redirect URI to `http://localhost:8080`. Click Create.
3. The **client ID** is the short code under the app name. The **secret** is labeled "secret".
4. Set the keys before running:
   - Windows: `set REDDIT_CLIENT_ID=yourid` and `set REDDIT_CLIENT_SECRET=yoursecret`, then `run_windows.bat`
   - Mac/Linux: `export REDDIT_CLIENT_ID=yourid REDDIT_CLIENT_SECRET=yoursecret`, then `bash run_mac_linux.sh`

## Handy options

```
--start 2020-01-01 --end 2021-12-31   only this date range
--skip-reddit / --skip-gdelt / --skip-google
--skip-articles                       collect links only, no text download
--max-articles 200                    cap how many new articles to download
--reddit-comments 0                   posts only, no comments
```

## Limits to know about

- **Paywalls.** Press Herald, BDN and some others limit free readers, so some articles come back partial. The link, title and date are still saved, so you can open those articles yourself.
- **Facebook groups.** Much of the debate happened there, especially around the 2021 referendum. Facebook prohibits scraping, so collect those posts by hand.
- **Rate limits.** The script pauses between requests on purpose. If Google starts refusing searches, wait an hour and rerun.
- **Use.** Collect for personal research and analysis. Don't republish full articles, and keep the URL for citation.
