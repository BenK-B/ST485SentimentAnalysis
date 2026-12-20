#!/usr/bin/env python3
"""
One-page interactive dashboard for the whole NECEC project.

Run (after sentiment.py and, ideally, stance.py):
    python3 dashboard.py             # small file; needs internet to load the Plotly chart library
    python3 dashboard.py --offline   # fully self-contained (~4 MB, needs: pip3 install plotly); works anywhere
Output: output/dashboard.html  -> double-click to open in your browser.

Contains: headline numbers, word clouds, the map (run wordclouds.py and make_map.py first), sentiment over time with key events marked, stance by year, topic breakdown
(which issues come up, how positive/negative, who is for/against), a searchable list of every document
with links, and the most negative / most positive sentences.
Use the dropdown at the top to switch between all documents, news only, or opinion/Reddit only.

Edit EVENTS to mark more dates, and TOPICS to change the issue categories.
"""
import base64
import html as htmllib
import json
import re
import sys
from pathlib import Path

import pandas as pd

from sentiment import OUT, PROJECT, load, split_sentences

# Dates below come from news headlines (NHPR, WGBH, Boston Globe, Bangor Daily News). Verify before publishing.
EVENTS = [
    ("2021-11-02", "Question 1 referendum"),
    ("2022-08-30", "Maine high court rules on referendum"),
    ("2023-04-20", "Jury verdict for developers"),
    ("2023-05-16", "Construction resumes"),
]
TOPICS = {
    "Forests, wildlife & environment": r"forest|wildlife|habitat|wetland|stream|trout|moose|clear-?cut|woods|wilderness|environmental",
    "Climate & emissions": r"climate|emission|carbon|greenhouse|renewable|clean energy|decarbon",
    "Electricity rates & costs": r"ratepayer|\brates?\b|electric(ity)? (bills?|prices?|costs?)|\bcosts?\b",
    "Jobs & economy": r"\bjobs?\b|economic|economy|workers|\btax|employment|investment",
    "Referendum & politics": r"referendum|ballot|question 1|\bvote|voters|campaign|governor|legislat|lawmakers",
    "Courts & permits": r"\bcourt|judge|justice|lawsuit|ruling|permit|\bDEP\b|\bPUC\b|commission|appeal|jury|\blease",
    "Corporate & foreign ownership": r"avangrid|iberdrola|foreign|corporate|shareholder|profit",
    "Tourism & scenery": r"tourism|scenic|recreation|rafting|hiking|kennebec|appalachian trail|visitors",
    "Massachusetts & the grid": r"massachusetts|boston|\bgrid\b|iso-ne|\bmass\.",
}
TOPIC_RX = {k: re.compile(v, re.I) for k, v in TOPICS.items()}
NAME = re.compile(r"New England Clean Energy Connect", re.I)


def tag_topics(text, is_reddit):
    sents = split_sentences(text)
    hits = [s for s in sents if PROJECT.search(s)] or (sents if is_reddit else [])
    blob = NAME.sub("NECEC", " ".join(hits))
    need = 1 if is_reddit else 2          # news: topic must come up at least twice
    return [k for k, rx in TOPIC_RX.items() if len(rx.findall(blob)) >= need]


def build_data():
    docs = load()
    d = pd.read_csv(OUT / "sentiment_documents.csv", encoding="utf-8-sig").dropna(subset=["avg_compound"])
    d["date"] = pd.to_datetime(d["date"], errors="coerce")
    d = d.dropna(subset=["date"])
    sp = OUT / "stance_documents.csv"
    if sp.exists():
        d = d.merge(pd.read_csv(sp, encoding="utf-8-sig")[["doc_id", "stance", "content_type"]], on="doc_id", how="left")
    else:
        print("stance_documents.csv not found - run stance.py for the stance charts. Continuing without.")
        d["stance"], d["content_type"] = None, None
    d["stance"] = d["stance"].fillna("unclear")
    d["content_type"] = d["content_type"].fillna(
        d["source_type"].map(lambda s: "opinion" if str(s).startswith("reddit") else "news"))
    texts = docs["text"].to_dict()
    recs = []
    for r in d.itertuples():
        recs.append({
            "d": r.date.strftime("%Y-%m-%d"), "q": r.date.to_period("Q").start_time.strftime("%Y-%m-%d"),
            "y": int(r.date.year), "ct": r.content_type, "src": str(r.source)[:60], "t": str(r.title)[:160],
            "u": str(r.url), "s": round(float(r.avg_compound), 3), "l": r.label, "st": r.stance,
            "tp": tag_topics(texts.get(int(r.doc_id), ""), str(r.source_type).startswith("reddit")),
        })
    quotes = {"neg": [], "pos": []}
    sp2 = OUT / "sentiment_sentences.csv"
    if sp2.exists():
        s = pd.read_csv(sp2, encoding="utf-8-sig").dropna(subset=["sentence"])
        s = s[s["sentence"].str.len().between(40, 320)]
        mk = lambda df: [{"x": r.sentence, "c": round(float(r.compound), 2), "src": str(r.source),
                          "d": str(r.date)[:10], "u": str(r.url)} for r in df.itertuples()]
        quotes = {"neg": mk(s.nsmallest(10, "compound")), "pos": mk(s.nlargest(10, "compound"))}
    return {"docs": recs, "events": [{"date": a, "label": b} for a, b in EVENTS],
            "topics": list(TOPICS), "quotes": quotes}


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>NECEC Coverage Dashboard</title>
__PLOTLY__
<style>
:root{--bg:#f7f8fa;--card:#fff;--ink:#1a202c;--mute:#5a6578;--line:#e2e6ec;--accent:#2b6cb0}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,-apple-system,Segoe UI,sans-serif}
.wrap{max-width:1150px;margin:0 auto;padding:20px 16px 60px}
h1{font-size:26px;margin:0 0 4px}h2{font-size:18px;margin:0 0 4px}p.sub{margin:0 0 16px;color:var(--mute)}
.bar{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin:14px 0 18px}
select,input{font:inherit;padding:6px 10px;border:1px solid var(--line);border-radius:8px;background:#fff}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin-bottom:18px}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px 14px}
.kpi b{display:block;font-size:22px}.kpi span{color:var(--mute);font-size:13px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px;margin-bottom:18px}
.card p{margin:0 0 8px;color:var(--mute);font-size:13.5px}
.two{display:grid;grid-template-columns:1fr 1fr;gap:18px}@media(max-width:820px){.two{grid-template-columns:1fr}}
table{width:100%;border-collapse:collapse;font-size:13.5px}th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--mute);font-weight:600;position:sticky;top:0;background:#fff}.scroll{max-height:460px;overflow:auto}
a{color:var(--accent)}.pill{padding:1px 8px;border-radius:999px;font-size:12px;color:#fff;white-space:nowrap}
.q{border-left:3px solid var(--line);padding:4px 10px;margin:8px 0;font-size:13.5px}.q small{color:var(--mute)}
footer{color:var(--mute);font-size:12.5px;margin-top:10px}
</style></head><body><div class="wrap">
<h1>NECEC coverage dashboard</h1>
<p class="sub">News and public posts about the New England Clean Energy Connect transmission line (Maine).</p>
<div class="bar"><label>Show: <select id="f_ct"><option value="all">All documents</option>
<option value="news">News articles only</option><option value="opinion">Opinion pieces &amp; Reddit only</option></select></label></div>
<div class="kpis">
<div class="kpi"><b id="k_n">–</b><span>documents</span></div>
<div class="kpi"><b id="k_range">–</b><span>years covered</span></div>
<div class="kpi"><b id="k_sent">–</b><span>average sentiment (-1 to +1)</span></div>
<div class="kpi"><b id="k_clear">–</b><span>take a clear side</span></div>
<div class="kpi"><b id="k_split" style="font-size:17px">–</b><span>of those that do</span></div></div>
<div class="card"><h2>Sentiment over time</h2><p>Quarterly average (quarters with 3+ documents). Dotted lines mark key events. Bars show volume.</p><div id="c_time" style="height:430px"></div></div>
<div class="card"><h2>Stance by year</h2><p>Share of documents that are anti, pro, mixed, or take no clear side. Years with fewer than 5 documents hidden.</p><div id="c_stance" style="height:340px"></div></div>
<div class="two">
<div class="card"><h2>What gets discussed</h2><p>Documents mentioning each issue. Color = average sentiment (red negative, green positive).</p><div id="c_topics" style="height:380px"></div></div>
<div class="card"><h2>Who says what, by issue</h2><p>Among documents with a clear side: share anti / pro / mixed. Same topic order as the chart on the left.</p><div id="c_topicstance" style="height:380px"></div></div></div>
__EXTRA__
<div class="card"><h2>Explore the documents</h2>
<div class="bar" style="margin-top:6px"><input id="f_q" placeholder="Search title or outlet…" style="min-width:230px">
<select id="f_st"><option value="all">Any stance</option><option>anti</option><option>pro</option><option>mixed</option><option>unclear</option></select>
<select id="f_tn"><option value="all">Any tone</option><option>negative</option><option>neutral</option><option>positive</option></select>
<span id="t_count" style="color:var(--mute);font-size:13px"></span></div>
<div class="scroll"><table><thead><tr><th>Date</th><th>Source</th><th>Title</th><th>Tone</th><th>Stance</th></tr></thead><tbody id="t_body"></tbody></table></div></div>
<div class="two"><div class="card"><h2>Most negative sentences</h2><div id="q_neg"></div></div>
<div class="card"><h2>Most positive sentences</h2><div id="q_pos"></div></div></div>
<footer>Sentiment: VADER (rough; news is written neutrally, so scores cluster near zero). Stance: keyword-based, check accuracy against your hand-labeled sample.
Topics: keyword matches. Event dates taken from news headlines; verify before citing.</footer></div>
<script>
const DATA=__DATA__;
const D=DATA.docs,EV=DATA.events,TOP=DATA.topics;
const COL={anti:'#c53030',pro:'#2f855a',mixed:'#d69e2e',unclear:'#cbd5e0'};
const TONE={negative:'#c53030',neutral:'#718096',positive:'#2f855a'};
const $=id=>document.getElementById(id), CFG={responsive:true,displaylogo:false};
let ct='all';
const sel=()=>D.filter(x=>ct==='all'||x.ct===ct);
const mean=a=>a.length?a.reduce((s,v)=>s+v,0)/a.length:null;
const BASE={margin:{l:55,r:20,t:20,b:45},paper_bgcolor:'rgba(0,0,0,0)',plot_bgcolor:'rgba(0,0,0,0)',font:{family:'system-ui,sans-serif',size:12}};
function kpis(){const a=sel(),c=a.filter(x=>x.st!=='unclear'),an=c.filter(x=>x.st==='anti').length,pr=c.filter(x=>x.st==='pro').length,ds=a.map(x=>x.d).sort(),m=mean(a.map(x=>x.s));
 $('k_n').textContent=a.length.toLocaleString();
 $('k_range').textContent=a.length?ds[0].slice(0,4)+'–'+ds[ds.length-1].slice(0,4):'–';
 $('k_sent').textContent=m===null?'–':(m>=0?'+':'')+m.toFixed(2);
 $('k_clear').textContent=a.length?Math.round(100*c.length/a.length)+'%':'–';
 $('k_split').textContent=c.length?Math.round(100*an/c.length)+'% anti / '+Math.round(100*pr/c.length)+'% pro':'–';}
function renderTime(){const a=sel(),by={};a.forEach(x=>{(by[x.q]=by[x.q]||[]).push(x.s)});
 const qs=Object.keys(by).sort();
 const tr=[{x:qs,y:qs.map(q=>by[q].length),type:'bar',xaxis:'x',yaxis:'y2',name:'documents',marker:{color:'rgba(113,128,150,.45)'},hovertemplate:'%{y} documents<extra></extra>'},
  {x:qs,y:qs.map(q=>by[q].length>=3?mean(by[q]):null),type:'scatter',mode:'lines+markers',connectgaps:true,name:'mean sentiment',line:{color:'#2b6cb0'},hovertemplate:'%{y:.2f}<extra></extra>'}];
 Plotly.react('c_time',tr,{...BASE,margin:{l:55,r:20,t:30,b:40},showlegend:false,
  yaxis:{domain:[0.3,1],title:'mean sentiment',zeroline:true,zerolinecolor:'#333'},yaxis2:{domain:[0,0.22],title:'docs',anchor:'x'},xaxis:{anchor:'y2'},
  shapes:EV.map(e=>({type:'line',x0:e.date,x1:e.date,xref:'x',yref:'paper',y0:0,y1:1,line:{color:'#718096',dash:'dot',width:1}})),
  annotations:EV.map(e=>({x:e.date,xref:'x',y:1,yref:'paper',text:e.label,showarrow:false,textangle:-90,xanchor:'right',yanchor:'top',font:{size:10,color:'#4a5568'}}))},CFG);}
function renderStance(){const a=sel(),by={};a.forEach(x=>{(by[x.y]=by[x.y]||[]).push(x.st)});
 const ys=Object.keys(by).filter(y=>by[y].length>=5).sort(),lab=ys.map(y=>y+' (n='+by[y].length+')');
 Plotly.react('c_stance',['anti','pro','mixed','unclear'].map(k=>({x:lab,y:ys.map(y=>100*by[y].filter(s=>s===k).length/by[y].length),type:'bar',name:k,marker:{color:COL[k]},
  customdata:ys.map(y=>by[y].filter(s=>s===k).length),hovertemplate:k+': %{y:.0f}% (%{customdata} docs)<extra></extra>'})),
  {...BASE,barmode:'stack',yaxis:{title:'% of documents',range:[0,100]},xaxis:{type:'category'},legend:{orientation:'h',y:-0.2}},CFG);}
function renderTopics(){const a=sel();
 const rows=TOP.map(t=>{const g=a.filter(x=>x.tp.includes(t)),c=g.filter(x=>x.st!=='unclear');
  return{t,n:g.length,m:mean(g.map(x=>x.s)),anti:c.filter(x=>x.st==='anti').length,pro:c.filter(x=>x.st==='pro').length,mixed:c.filter(x=>x.st==='mixed').length,nc:c.length}})
  .filter(r=>r.n>0).sort((p,q)=>p.n-q.n);
 Plotly.react('c_topics',[{type:'bar',orientation:'h',y:rows.map(r=>r.t),x:rows.map(r=>r.n),
  marker:{color:rows.map(r=>r.m),colorscale:[[0,'#c53030'],[0.5,'#e2e8f0'],[1,'#2f855a']],cmin:-0.3,cmax:0.3,colorbar:{title:'sentiment',thickness:10,len:0.7}},
  customdata:rows.map(r=>r.m.toFixed(2)),hovertemplate:'%{y}: %{x} documents<br>mean sentiment %{customdata}<extra></extra>'}],
  {...BASE,margin:{l:190,r:10,t:10,b:40},xaxis:{title:'documents'}},CFG);
 Plotly.react('c_topicstance',['anti','pro','mixed'].map(k=>({type:'bar',orientation:'h',name:k,y:rows.map(r=>r.t),x:rows.map(r=>r.nc?100*r[k]/r.nc:0),
  marker:{color:COL[k]},customdata:rows.map(r=>r[k]+' of '+r.nc),hovertemplate:k+': %{x:.0f}% (%{customdata} clear-stance docs)<extra></extra>'})),
  {...BASE,barmode:'stack',margin:{l:10,r:10,t:10,b:40},xaxis:{title:'% of clear-stance documents',range:[0,100]},yaxis:{showticklabels:false},legend:{orientation:'h',y:-0.18}},CFG);}
function td(tr,txt){const c=document.createElement('td');c.textContent=txt;tr.appendChild(c);return c;}
function pill(c,txt,color){const s=document.createElement('span');s.className='pill';s.textContent=txt;s.style.background=color;c.appendChild(s);}
function renderTable(){const q=$('f_q').value.toLowerCase(),st=$('f_st').value,tn=$('f_tn').value;
 const a=sel().filter(x=>(!q||(x.t+' '+x.src).toLowerCase().includes(q))&&(st==='all'||x.st===st)&&(tn==='all'||x.l===tn)).sort((p,r)=>r.d.localeCompare(p.d));
 $('t_count').textContent=a.length.toLocaleString()+' documents match (showing up to 200)';
 const tb=$('t_body');tb.textContent='';
 a.slice(0,200).forEach(x=>{const tr=document.createElement('tr');td(tr,x.d);td(tr,x.src);
  const c=document.createElement('td');if(/^https?:/.test(x.u)){const l=document.createElement('a');l.href=x.u;l.target='_blank';l.rel='noopener';l.textContent=x.t||x.u;c.appendChild(l);}else c.textContent=x.t;tr.appendChild(c);
  pill(td(tr,''),x.l+' '+(x.s>=0?'+':'')+x.s.toFixed(2),TONE[x.l]||'#718096');pill(td(tr,''),x.st,COL[x.st]==='#cbd5e0'?'#8a97a8':COL[x.st]);tb.appendChild(tr);});}
function renderQuotes(id,arr){const e=$(id);e.textContent='';arr.forEach(x=>{const d=document.createElement('div');d.className='q';
 d.appendChild(document.createTextNode('“'+x.x+'” '));const s=document.createElement('small');s.textContent='['+(x.c>=0?'+':'')+x.c+'] '+x.src+', '+x.d+' ';d.appendChild(s);
 if(/^https?:/.test(x.u)){const l=document.createElement('a');l.href=x.u;l.target='_blank';l.rel='noopener';l.textContent='source';d.appendChild(l);}e.appendChild(d);});}
function renderAll(){kpis();renderTime();renderStance();renderTopics();renderTable();}
$('f_ct').onchange=()=>{ct=$('f_ct').value;renderAll();};
['f_q','f_st','f_tn'].forEach(i=>{$(i).oninput=renderTable;});
renderQuotes('q_neg',DATA.quotes.neg);renderQuotes('q_pos',DATA.quotes.pos);renderAll();
</script></body></html>
"""


def extra_sections():
    """Embed the word clouds (images) and the map (its own page) so the dashboard is complete."""
    caps = [("wordcloud_overall.png", "Most common words"),
            ("wordcloud_anti_vs_pro.png", "Words distinctive to anti vs pro documents"),
            ("wordcloud_before_after_referendum.png", "Words distinctive before vs after the Nov 2021 referendum")]
    tags = []
    for fn, cap in caps:
        f = OUT / "charts" / fn
        if f.exists():
            b64 = base64.b64encode(f.read_bytes()).decode()
            tags.append(f'<h3 style="margin:14px 0 6px;font-size:15px">{cap}</h3><img alt="{cap}" '
                        f'style="width:100%;border:1px solid var(--line);border-radius:8px" src="data:image/png;base64,{b64}">')
        else:
            print("Missing", fn, "- run wordclouds.py, then rerun dashboard.py")
    clouds = "".join(tags) or "<p>Word clouds not found. Run wordclouds.py, then rerun dashboard.py.</p>"
    m = OUT / "necec_map.html"
    if m.exists():
        frame = ('<iframe style="width:100%;height:580px;border:1px solid var(--line);border-radius:8px" srcdoc="'
                 + htmllib.escape(m.read_text(encoding="utf-8"), quote=True) + '"></iframe>')
    else:
        frame = "<p>Map not found. Run make_map.py, then rerun dashboard.py.</p>"
        print("Missing necec_map.html - run make_map.py, then rerun dashboard.py")
    return ('<div class="card"><h2>Word clouds</h2><p>Words that stand out for each group, not just the most common ones.</p>'
            + clouds + '</div>\n<div class="card"><h2>Where the coverage comes from</h2>'
            '<p>Circle size = articles from outlets based there; color = average sentiment. Red dashed line = schematic route. '
            'The map background needs internet.</p>' + frame + '</div>')


def make_public(data):
    """Public-site privacy: no Reddit text. Reddit rows keep date, tone, stance and a link only."""
    for r in data["docs"]:
        if r["src"].startswith("r/"):
            r["t"] = "Reddit post"
    data["quotes"] = {k: [q for q in v if not q["src"].startswith("r/")] for k, v in data["quotes"].items()}


def main(offline=None, public=None, out=None, noindex=None):
    offline = ("--offline" in sys.argv) if offline is None else offline
    public = ("--public" in sys.argv) if public is None else public
    noindex = ("--noindex" in sys.argv) if noindex is None else noindex
    out = out or OUT / "dashboard.html"
    data = build_data()
    if public:
        make_public(data)
    print(f"{len(data['docs'])} documents in dashboard" + (" (public mode: Reddit text removed)" if public else ""))
    if offline:
        from plotly.offline import get_plotlyjs
        plotly_tag = "<script>" + get_plotlyjs() + "</script>"
    else:
        plotly_tag = '<script src="https://cdnjs.cloudflare.com/ajax/libs/plotly.js/2.35.2/plotly.min.js"></script>'
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    html = PAGE.replace("__PLOTLY__", plotly_tag).replace("__EXTRA__", extra_sections()).replace("__DATA__", payload)
    if noindex:   # ask search engines not to list the page
        html = html.replace("<title>", '<meta name="robots" content="noindex"><title>', 1)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    print("Saved", out, f"({len(html)/1e6:.1f} MB)")


if __name__ == "__main__":
    main()
