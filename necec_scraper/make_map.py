#!/usr/bin/env python3
"""
Interactive map of NECEC coverage.
Setup (once):   pip3 install folium pandas
Run (after sentiment.py, optionally stance.py):   python3 make_map.py
Output:  output/necec_map.html   (double-click to open in your browser; needs internet for the map background)
 
Shows (1) a SCHEMATIC route of the transmission line from the Quebec border to Lewiston, and
(2) where news outlets are based: circle size = number of articles, color = average sentiment
(red negative, green positive). Click a circle for details. Outlets not in OUTLETS below
(national or small outlets) are counted in the legend but not placed. Add your own to OUTLETS.
"""
import html
from pathlib import Path
 
import folium
import pandas as pd
 
OUT = Path(__file__).resolve().parent / "output"
 
# keyword (lowercase, matched against the publisher name or domain) -> (place, lat, lon)
OUTLETS = [
    (("press herald", "pressherald", "portland press"), ("Portland, ME", 43.661, -70.255)),
    (("maine public", "mainepublic"), ("Portland, ME", 43.661, -70.255)),
    (("news center", "newscentermaine"), ("Portland, ME", 43.661, -70.255)),
    (("wgme",), ("Portland, ME", 43.661, -70.255)),
    (("wmtw",), ("Portland, ME", 43.661, -70.255)),
    (("mainebiz",), ("Portland, ME", 43.661, -70.255)),
    (("bangor daily", "bangordailynews"), ("Bangor, ME", 44.801, -68.778)),
    (("kennebec journal", "morning sentinel", "centralmaine"), ("Augusta, ME", 44.311, -69.779)),
    (("maine monitor", "themainemonitor"), ("Augusta, ME", 44.311, -69.779)),
    (("sun journal", "sunjournal"), ("Lewiston, ME", 44.100, -70.215)),
    (("boston globe", "bostonglobe", "wbur", "boston herald"), ("Boston, MA", 42.360, -71.059)),
    (("masslive",), ("Springfield, MA", 42.101, -72.590)),
    (("seacoastonline", "portsmouth herald"), ("Portsmouth, NH", 43.071, -70.763)),
    (("vtdigger", "valley news"), ("Montpelier, VT", 44.260, -72.575)),
    (("new york times", "nytimes"), ("New York, NY", 40.713, -74.006)),
    (("la presse", "radio-canada", "cbc", "montreal gazette"), ("Montreal, QC", 45.502, -73.567)),
]
# Schematic route (approximate - NOT survey-accurate)
ROUTE = [(45.70, -70.35), (45.58, -70.25), (45.23, -69.96), (45.05, -69.88),
         (44.80, -69.90), (44.50, -70.00), (44.30, -70.12), (44.08, -70.22)]
 
 
def locate(source: str):
    s = str(source).lower()
    for keys, place in OUTLETS:
        if any(k in s for k in keys):
            return place
    return None
 
 
def color(x: float) -> str:
    t = max(-0.3, min(0.3, x)) / 0.3          # -1..1
    r, g = (220, int(200 * (1 + t))) if t < 0 else (int(220 * (1 - t)), 190)
    return f"#{r:02x}{g:02x}50"
 
 
def main():
    d = pd.read_csv(OUT / "sentiment_documents.csv", encoding="utf-8-sig")
    d = d[d["source_type"] == "news"].dropna(subset=["avg_compound"]).copy()
    sp = OUT / "stance_documents.csv"
    if sp.exists():
        d = d.merge(pd.read_csv(sp, encoding="utf-8-sig")[["doc_id", "stance"]], on="doc_id", how="left")
    else:
        d["stance"] = None
    loc = d["source"].map(locate)
    placed = d[loc.notna()].copy()
    placed["place"] = [p[0] for p in loc[loc.notna()]]
    placed["lat"] = [p[1] for p in loc[loc.notna()]]
    placed["lon"] = [p[2] for p in loc[loc.notna()]]
    unplaced = len(d) - len(placed)
 
    m = folium.Map(location=[44.6, -70.5], zoom_start=6, tiles=None)
    # Esri basemaps work when the HTML is opened as a local file (OpenStreetMap blocks that with a 403).
    esri = "https://server.arcgisonline.com/ArcGIS/rest/services/{}/MapServer/tile/{{z}}/{{y}}/{{x}}"
    attr = "Tiles &copy; Esri"
    folium.TileLayer(esri.format("Canvas/World_Light_Gray_Base"), attr=attr, name="Light gray",
                     max_zoom=16).add_to(m)
    folium.TileLayer(esri.format("World_Topo_Map"), attr=attr, name="Topographic (terrain, forests)",
                     max_zoom=18, show=False).add_to(m)
    folium.TileLayer(esri.format("World_Street_Map"), attr=attr, name="Streets",
                     max_zoom=18, show=False).add_to(m)
    folium.PolyLine(ROUTE, color="#c53030", weight=4, dash_array="8",
                    tooltip="NECEC route (schematic, approximate)").add_to(m)
    folium.Marker(ROUTE[0], tooltip="Quebec border (Hydro-Québec power enters Maine)",
                  icon=folium.Icon(color="red", icon="flag")).add_to(m)
    folium.Marker(ROUTE[-1], tooltip="Lewiston converter station (connects to New England grid)",
                  icon=folium.Icon(color="darkred", icon="bolt", prefix="fa")).add_to(m)
 
    for (place, lat, lon), g in placed.groupby(["place", "lat", "lon"]):
        n, mean = len(g), g["avg_compound"].mean()
        outlets = "<br>".join(f"{html.escape(str(k))}: {v}" for k, v in g["source"].value_counts().head(5).items())
        ss = g["stance"].dropna()
        ss = ss[ss != "unclear"]
        stance_line = (f"<br>Stance (where clear, n={len(ss)}): {int((ss=='anti').mean()*100)}% anti, "
                       f"{int((ss=='pro').mean()*100)}% pro, {int((ss=='mixed').mean()*100)}% mixed") if len(ss) else ""
        popup = (f"<b>{place}</b><br>{n} articles<br>Mean sentiment: {mean:+.2f}{stance_line}<br><br>{outlets}")
        folium.CircleMarker([lat, lon], radius=6 + 4 * n ** 0.5, color="#333", weight=1, fill=True,
                            fill_color=color(mean), fill_opacity=0.8,
                            popup=folium.Popup(popup, max_width=320),
                            tooltip=f"{place}: {n} articles, sentiment {mean:+.2f}").add_to(m)
 
    legend = f"""
    <div style="position:fixed;bottom:20px;left:20px;z-index:9999;background:white;padding:10px 14px;
    border:1px solid #888;border-radius:6px;font:13px sans-serif;max-width:290px">
    <b>NECEC coverage by outlet location</b><br>
    Circle size = number of articles<br>
    Color: <span style="color:#dc3c50">&#9632;</span> negative &nbsp;
    <span style="color:#d6c850">&#9632;</span> neutral &nbsp;
    <span style="color:#3cbe50">&#9632;</span> positive<br>
    Red dashed line = schematic route, not survey-accurate.<br>
    <i>{unplaced} of {len(d)} news documents come from outlets not placed on the map
    (national or small outlets). Reddit is not mapped.</i></div>"""
    folium.LayerControl(collapsed=False).add_to(m)
    m.get_root().html.add_child(folium.Element(legend))
    out = OUT / "necec_map.html"
    m.save(str(out))
    print(f"Placed {len(placed)} of {len(d)} news documents in {placed['place'].nunique()} locations.")
    print("Saved", out)
    if unplaced:
        top = d[loc.isna()]["source"].value_counts().head(10)
        print("Most common outlets NOT placed (add them to OUTLETS in this script):")
        print(top.to_string())
 
 
if __name__ == "__main__":
    main()
