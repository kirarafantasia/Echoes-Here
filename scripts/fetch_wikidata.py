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
MODE = sys.argv[1] if len(sys.argv) > 1 else "all"   # main＝只更新上面五個地區、world＝只更新其他國家、all＝全部
try: summary = json.load(open("data/summary.json"))
except Exception: summary = {}

def write(reg, out):
    with open(f"data/{reg}.json", "w", encoding="utf-8") as f:
        f.write("[\n" + ",\n".join(json.dumps(x, ensure_ascii=False, separators=(",", ":")) for x in out) + "\n]\n")
    summary[reg] = {"total": len(out), "history": sum(x["c"] == "史" for x in out), "news": sum(x["c"] == "聞" for x in out)}

if MODE in ("main", "all"):
    for reg, cfg in REGIONS.items():
        items = {}
        for sw, ne in cfg["boxes"]:
            rows = sparql(heritage_q(cfg["country"], sw, ne, cfg["wiki"])); print(reg, "heritage", sw, len(rows)); collect(rows, reg, cfg["wiki"], "h", items); time.sleep(2)
        rows = sparql(event_q(cfg["country"], cfg["wiki"])); print(reg, "events", len(rows)); collect(rows, reg, cfg["wiki"], "e", items)
        write(reg, finish(items)); print(reg, summary[reg])

# ---------- 其他所有國家：用經緯度格子掃全世界，再依 Wikidata 的國家（P17）分檔 ----------
# 只收有英文或中文維基百科條目的項目；出處是那篇條目與 Wikidata。
HANDLED = {cfg["country"] for cfg in REGIONS.values()}

def countries():
    rows = sparql("""SELECT ?c ?iso ?zt ?zh ?en WHERE { ?c wdt:P31 wd:Q3624078; wdt:P297 ?iso.
      FILTER NOT EXISTS{?c wdt:P576 ?end}
      OPTIONAL{?c rdfs:label ?zt FILTER(lang(?zt)="zh-tw")} OPTIONAL{?c rdfs:label ?zh FILTER(lang(?zh)="zh-hant")}
      OPTIONAL{?c rdfs:label ?en FILTER(lang(?en)="en")} }""")
    out = {}
    for r in rows:
        q = r["c"].rsplit("/", 1)[1]
        if q in HANDLED or q in out: continue
        out[q] = {"k": r["iso"].lower(), "n": r.get("zt") or r.get("zh") or r.get("en") or r["iso"], "en": r.get("en", "")}
    return out

def world_q(w, s, e, n):
    return f"""SELECT ?i ?c ?cty ?ew ?zw ?zl ?el ?zd ?ed ?inc ?t ?tyl ?h WHERE {{
 {box((w, s), (e, n))}
 ?i wdt:P17 ?cty.
 {{ ?i wdt:P1435 ?h. OPTIONAL{{?i wdt:P571 ?inc}} }} UNION {{ ?i wdt:P585|wdt:P580 ?t; wdt:P31 ?ty. ?ty rdfs:label ?tyl FILTER(lang(?tyl)="en") }}
 OPTIONAL{{?ea schema:about ?i; schema:isPartOf <https://en.wikipedia.org/>; schema:name ?ew.}}
 OPTIONAL{{?za schema:about ?i; schema:isPartOf <https://zh.wikipedia.org/>; schema:name ?zw.}}
 FILTER(BOUND(?ew) || BOUND(?zw))
 OPTIONAL{{?i rdfs:label ?zl FILTER(lang(?zl)="zh-tw")}} OPTIONAL{{?i rdfs:label ?el FILTER(lang(?el)="en")}}
 OPTIONAL{{?i schema:description ?zd FILTER(lang(?zd)="zh-tw")}} OPTIONAL{{?i schema:description ?ed FILTER(lang(?ed)="en")}} }}"""

def world_tile(w, s, e, n, rows, depth=0):
    try:
        got = sparql(world_q(w, s, e, n), tries=2 if depth < 4 else 4)
    except RuntimeError:
        if depth >= 4: print("  give up", w, s, e, n, file=sys.stderr); return
        mw, ms = (w + e) / 2, (s + n) / 2
        for b in ((w, s, mw, ms), (mw, s, e, ms), (w, ms, mw, n), (mw, ms, e, n)): world_tile(*b, rows, depth + 1)
        return
    if got: print(f"  world {w},{s} +{len(got)}", flush=True)
    rows.extend(got); time.sleep(1)

if MODE in ("world", "all"):
    cty = countries(); print("countries", len(cty))
    rows = []
    for la in range(-60, 80, 10):
        for lo in range(-180, 180, 10): world_tile(lo, la, lo + 10, la + 10, rows)
    # 一個項目同時屬於已處理的五國之一（例如 P17 有兩個國家），就不放進其他國家
    owners = {}
    for r in rows: owners.setdefault(r["i"], set()).add(r["cty"].rsplit("/", 1)[1])
    per = {}
    for r in rows:
        q = r["cty"].rsplit("/", 1)[1]
        if q not in cty or owners[r["i"]] & HANDLED: continue
        wiki, wt = ("en", r["ew"]) if r.get("ew") else ("zh", r["zw"])
        r = dict(r, wt=wt, zt=r.get("zw", ""))
        collect([r], cty[q]["k"], wiki, "h" if r.get("h") else "e", per.setdefault(q, {}))
    meta = []
    for q, c in cty.items():
        out = finish(per.get(q, {}))
        if not out: continue
        write(c["k"], out)
        la = sorted(x["lat"] for x in out); lo = sorted(x["lon"] for x in out)
        pc = lambda a, f: a[min(len(a) - 1, int(len(a) * f))]
        meta.append({"k": c["k"], "n": c["n"], "en": c["en"], "total": len(out),
                     "b": [pc(la, .02), pc(lo, .02), pc(la, .98), pc(lo, .98)]})
    meta.sort(key=lambda m: m["en"])
    with open("data/regions.json", "w", encoding="utf-8") as f: json.dump(meta, f, ensure_ascii=False, separators=(",", ":"))
    print("world countries with data", len(meta), "items", sum(m["total"] for m in meta))

with open("data/summary.json", "w") as f: json.dump(summary, f)
