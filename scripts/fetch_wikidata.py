"""從 Wikidata 大量抓取台灣與英國的古蹟（文化資產）和有座標的歷史／新聞事件，寫成 data/<region>.json。
只用標準函式庫。每筆都保留 Wikidata 與維基百科連結作為出處。"""
import json, time, re, sys, urllib.request, urllib.parse

UA = "EchoesHere/1.0 (https://github.com/kirarafantasia/Echoes-Here)"
EP = "https://query.wikidata.org/sparql"

def sparql(q, tries=4):
    data = urllib.parse.urlencode({"query": q, "format": "json"}).encode()
    for k in range(tries):
        try:
            req = urllib.request.Request(EP, data=data, headers={"User-Agent": UA, "Accept": "application/sparql-results+json"})
            with urllib.request.urlopen(req, timeout=120) as r:
                return [{a: b["value"] for a, b in row.items()} for row in json.load(r)["results"]["bindings"]]
        except Exception as e:
            print("  retry", k + 1, e, file=sys.stderr); time.sleep(10 * (k + 1))
    raise RuntimeError("query failed")

def box(sw, ne):
    return f'''SERVICE wikibase:box {{ ?i wdt:P625 ?c. bd:serviceParam wikibase:cornerSouthWest "Point({sw[0]} {sw[1]})"^^geo:wktLiteral. bd:serviceParam wikibase:cornerNorthEast "Point({ne[0]} {ne[1]})"^^geo:wktLiteral. }}'''

def heritage_q(country, sw, ne, wiki):
    return f'''SELECT ?i ?c ?wt ?zt ?zl ?el ?zd ?ed ?inc WHERE {{
 {box(sw, ne)}
 ?i wdt:P17 wd:{country}; wdt:P1435 ?h.
 ?a schema:about ?i; schema:isPartOf <https://{wiki}.wikipedia.org/>; schema:name ?wt.
 OPTIONAL{{?z schema:about ?i; schema:isPartOf <https://zh.wikipedia.org/>; schema:name ?zt.}}
 OPTIONAL{{?i rdfs:label ?zl FILTER(lang(?zl)="zh-tw")}} OPTIONAL{{?i rdfs:label ?el FILTER(lang(?el)="en")}}
 OPTIONAL{{?i schema:description ?zd FILTER(lang(?zd)="zh-tw")}} OPTIONAL{{?i schema:description ?ed FILTER(lang(?ed)="en")}}
 OPTIONAL{{?i wdt:P571 ?inc}} }}'''

def event_q(country, wiki):
    return f'''SELECT ?i ?c ?wt ?zt ?zl ?el ?zd ?ed ?t ?tyl WHERE {{
 ?i wdt:P17 wd:{country}; wdt:P625 ?c; wdt:P585|wdt:P580 ?t; wdt:P31 ?ty.
 ?a schema:about ?i; schema:isPartOf <https://{wiki}.wikipedia.org/>; schema:name ?wt.
 ?ty rdfs:label ?tyl FILTER(lang(?tyl)="en")
 OPTIONAL{{?z schema:about ?i; schema:isPartOf <https://zh.wikipedia.org/>; schema:name ?zt.}}
 OPTIONAL{{?i rdfs:label ?zl FILTER(lang(?zl)="zh-tw")}} OPTIONAL{{?i rdfs:label ?el FILTER(lang(?el)="en")}}
 OPTIONAL{{?i schema:description ?zd FILTER(lang(?zd)="zh-tw")}} OPTIONAL{{?i schema:description ?ed FILTER(lang(?ed)="en")}} }}'''

# 事件類型：排除運動、節慶、展覽、建築，以及針對個人的凶殺與失蹤
SKIP = re.compile(r"sport|season|tournament|championship|grand prix|olympic|open|cup|festival|exhibition|edition|golf|tennis|rugby|football|race|match|building|station|statue|church|concert|conference|election|murder|disappearance|homicide|kidnapping|trial|wedding|funeral", re.I)
EVENT = re.compile(r"disaster|accident|crash|attack|bomb|explosion|fire|earthquake|cyclone|typhoon|hurricane|storm|flood|shipwreck|sinking|riot|massacre|protest|incident|shooting|collision|derailment|outbreak|epidemic|strike|demonstration|occurrence|landslide|tsunami|eruption|blitz|airstrike|battle|siege|skirmish|\bwar\b|uprising|rebellion|\braid\b|collapse|spill|leak|stampede|crush|hijack", re.I)
OLD_WAR = re.compile(r"battle|siege|skirmish|\bwar\b|uprising|rebellion|\braid\b", re.I)

def year(v):
    m = re.match(r"(-?\d{1,4})", v or ""); return int(m.group(1)) if m else None

def pt(c):
    m = re.match(r"Point\(([-\d.eE]+) ([-\d.eE]+)\)", c); return (round(float(m.group(2)), 5), round(float(m.group(1)), 5)) if m else None

def collect(rows, region, wiki, kind, items):
    for r in rows:
        q = r["i"].rsplit("/", 1)[1]; p = pt(r["c"])
        if not p: continue
        it = items.get(q)
        if it is None:
            name = r.get("zl") or r.get("zt") or r.get("el") or r["wt"]
            it = items[q] = {"q": q, "n": name, "en": r.get("el") or r["wt"], "lat": p[0], "lon": p[1], "r": region,
                             "d": r.get("zd") or r.get("ed") or "", "w": [wiki, r["wt"]], "z": r.get("zt") or "", "c": "史", "ty": set()}
        if kind == "h":
            it["h"] = True; y = year(r.get("inc"));  it["y"] = it.get("y") or y
        else:
            it["ev"] = True; y = year(r.get("t")); it["y"] = min(filter(None, [it.get("y"), y]), default=None); it["ty"].add(r.get("tyl", ""))
    return items

def finish(items):
    out = []
    for it in items.values():
        her = it.pop("h", False)
        if it.pop("ev", False):
            ty = it["ty"]
            bad = (any(SKIP.search(t) for t in ty) and not any(OLD_WAR.search(t) for t in ty)) or not any(EVENT.search(t) for t in ty)
            if bad and not her: continue
            if bad: ty.clear()
            if bad: it["c"] = "史"
            else: it["c"] = "史" if (any(OLD_WAR.search(t) for t in ty) or (it.get("y") or 0) < 1900) else "聞"
        it["k"] = sorted(t for t in it.pop("ty") if t)[:2]
        if it.get("y") is None: it.pop("y", None)
        out.append(it)
    return sorted(out, key=lambda x: x["q"])

REGIONS = {
    "tw": {"country": "Q865", "wiki": "zh", "boxes": [((118, 21), (123, 27))]},
    "uk": {"country": "Q145", "wiki": "en", "boxes": [((-9, la), (2.5, la + 1)) for la in range(49, 61)]},
    "jp": {"country": "Q17", "wiki": "ja", "boxes": [((122, la), (154, la + 1)) for la in range(20, 46)]},
    "kr": {"country": "Q884", "wiki": "ko", "boxes": [((124, 33), (132, 35.5)), ((124, 35.5), (132, 39))]},
    "nz": {"country": "Q664", "wiki": "en", "boxes": [((166, -48), (179, -41)), ((166, -41), (179, -34)), ((-177, -45), (-176, -43))]},
}
import os; os.makedirs("data", exist_ok=True)
summary = {}
for reg, cfg in REGIONS.items():
    items = {}
    for sw, ne in cfg["boxes"]:
        rows = sparql(heritage_q(cfg["country"], sw, ne, cfg["wiki"])); print(reg, "heritage", sw, len(rows)); collect(rows, reg, cfg["wiki"], "h", items); time.sleep(2)
    rows = sparql(event_q(cfg["country"], cfg["wiki"])); print(reg, "events", len(rows)); collect(rows, reg, cfg["wiki"], "e", items)
    out = finish(items)
    with open(f"data/{reg}.json", "w", encoding="utf-8") as f:
        f.write("[\n" + ",\n".join(json.dumps(x, ensure_ascii=False, separators=(",", ":")) for x in out) + "\n]\n")
    summary[reg] = {"total": len(out), "history": sum(x["c"] == "史" for x in out), "news": sum(x["c"] == "聞" for x in out)}
    print(reg, summary[reg])
with open("data/summary.json", "w") as f: json.dump(summary, f)
