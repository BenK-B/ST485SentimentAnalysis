#!/usr/bin/env python3
"""
Build a shareable copy of the dashboard.

    python3 make_site.py                 # website folder: site/index.html  (+ site.zip for drag-and-drop hosts)
    python3 make_site.py --single-file   # ONE file to email / upload to Canvas: NECEC_dashboard_shareable.html
                                         # (needs: pip3 install plotly)

Run the analysis scripts first (sentiment, stance, wordclouds, make_map). See README section "Share it".
The shareable copy is built in PUBLIC mode: Reddit post titles and Reddit quotes are removed (Reddit rows keep
only date, tone, stance and a link), the page asks search engines not to list it, and no full article text is
included (only titles, links, scores, and short quoted sentences).
"""
import sys
import zipfile

import dashboard
from sentiment import OUT

ROOT = OUT.parent
SITE = ROOT / "site"

GUIDE = """
==============================================================
 DONE. Now put it online (pick ONE):

 A) GitHub Pages  (permanent link, free; ~10 minutes, no command line)
    1. Make a free account at github.com, then click  + > New repository.
       Name it e.g. necec-dashboard, choose Public, click Create.
    2. On the new repo page click "uploading an existing file", drag in
       site/index.html (from the 'site' folder next to this script), click Commit.
    3. Repo Settings > Pages > Source: "Deploy from a branch", Branch: main, folder: / (root), Save.
    4. Wait ~1-2 minutes. Your link will be:
       https://YOUR-USERNAME.github.io/necec-dashboard/
    To update later: open the repo, Add file > Upload files, drop the new index.html.

 B) Netlify Drop  (fastest; ~3 minutes)
    Go to app.netlify.com/drop, sign up free, drag the 'site' folder (or site.zip) onto the page.
    You get a link immediately.

 C) No website: python3 make_site.py --single-file, then email / upload that one file.
==============================================================
"""


def main():
    if "--single-file" in sys.argv:
        out = ROOT / "NECEC_dashboard_shareable.html"
        dashboard.main(offline=True, public=True, out=out, noindex=True)
        print("\nShare this one file. Recipients double-click it (internet needed only for the map background).")
        return
    dashboard.main(offline=False, public=True, out=SITE / "index.html", noindex=True)
    (SITE / ".nojekyll").write_text("")
    z = ROOT / "site.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in SITE.rglob("*"):
            if f.is_file():
                zf.write(f, f.relative_to(SITE))
    print("Wrote", SITE / "index.html", "and", z)
    print(GUIDE)


if __name__ == "__main__":
    main()
