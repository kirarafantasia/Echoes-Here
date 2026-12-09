"""從維基百科 GeoData API 大量抓取台灣（中文維基）與英國（英文維基）所有帶座標的條目，
再用 Wikidata 補上國家、年份與類型，寫成 data/wp/<region>/<tile>.json 圖塊。

- 每筆都保留維基百科條目（與 Wikidata 編號）作為出處。
- 已經在 Wikidata 圖層（data/<region>.json）或精選地點（index.html）裡的條目會被去掉。
- 資料量很大，所以切成 TILE 度見方的圖塊，網頁只載入看得到或身邊的圖塊。
只用標準函式庫。"""
import json, math, os, re, sys, time, urllib.parse, urllib.request

UA = "EchoesHere/1.0 (https://github.com/kirarafantasia/Echoes-Here)"
TILE = 0.25
OUT = "data/wp"

REGIONS = {
    # 範圍刻意抓寬一點，再用 Wikidata 的國家（P17）把鄰國條目濾掉
    # label：用中文（繁體優先）標籤當名稱，沒有才用條目標題
    "tw": {"wiki": "zh", "country": "Q865", "label": True, "lang": ["zh-tw", "zh-hant", "zh", "en"],
           "boxes": [(21.85, 119.25, 25.35, 122.05),   # 台灣本島、澎湖、綠島、蘭嶼
                     (24.35, 118.10, 24.55, 118.50),   # 金門
                     (25.90, 119.85, 26.40, 120.55),   # 馬祖
                     (20.65, 116.65, 20.75, 116.80)]}, # 東沙
    "uk": {"wiki": "en", "country": "Q145", "lang": ["en"],
           "boxes": [(49.85, -8.70, 60.90, 1.80)]},
    "jp": {"wiki": "ja", "country": "Q17", "label": True, "lang": ["zh-tw", "zh-hant", "zh", "ja"],
           "boxes": [(41.30, 139.30, 45.60, 145.90),   # 北海道
                     (37.70, 139.40, 41.60, 142.20),   # 東北
                     (34.40, 135.00, 37.90, 141.00),   # 關東、中部、近畿東部
                     (32.70, 131.00, 35.80, 135.50),   # 中國、四國、近畿西部
                     (31.00, 129.10, 34.80, 132.10),   # 九州、壹岐、對馬
                     (30.20, 129.50, 31.00, 131.10),   # 種子島、屋久島、甑島
                     (33.00, 139.10, 34.50, 140.00),   # 伊豆諸島
                     (26.00, 126.60, 28.60, 130.10),   # 沖繩、奄美
                     (24.00, 122.90, 25.00, 125.50),   # 先島諸島
                     (26.50, 142.00, 27.80, 142.30)]}, # 小笠原
    "kr": {"wiki": "ko", "country": "Q884", "label": True, "lang": ["zh-tw", "zh-hant", "zh", "ko"],
           "boxes": [(33.10, 124.60, 38.70, 130.00),   # 本土與濟州
                     (37.20, 130.70, 37.60, 132.00)]}, # 鬱陵島一帶
    "nz": {"wiki": "en", "country": "Q664", "label": True, "lang": ["zh-tw", "zh-hant", "zh", "en"],
           "boxes": [(-41.70, 172.50, -34.30, 178.70),  # 北島
                     (-47.40, 166.30, -40.40, 174.50),  # 南島、斯圖爾特島
                     (-44.40, -177.00, -43.60, -176.10)]}, # 查塔姆群島
}

def get(url, data=None, tries=6, accept="application/json"):
    for k in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers={"User-Agent": UA, "Accept": accept})
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.load(r)
        except Exception as e:
            print("  retry", k + 1, str(e)[:120], file=sys.stderr); time.sleep(5 * (k + 1))
    raise RuntimeError("request failed: " + url[:200])

# ---------- 1. 維基百科 GeoData：用小格子掃，滿 500 筆就切四等分 ----------
def geo_box(wiki, s, w, n, e, pages, depth=0):
    if n - s < 1e-5 or e - w < 1e-5: return   # 寬或高是 0 的格子，GeoData 會當成繞地球一圈
    base = {"action": "query", "format": "json", "formatversion": "2", "generator": "geosearch",
            "ggsbbox": f"{n}|{w}|{s}|{e}", "ggslimit": "500", "ggsnamespace": "0",
            "prop": "coordinates|pageprops|description", "coprimary": "primary", "colimit": "max",
            "ppprop": "wikibase_item|disambiguation", "maxlag": "5"}
    got, cont, busy = {}, {}, 0
    while True:
        time.sleep(0.1)   # 對維基百科客氣一點，也減少 429
        j = get(f"https://{wiki}.wikipedia.org/w/api.php?" + urllib.parse.urlencode({**base, **cont}))
        if "error" in j:
            code = j["error"].get("code", "")
            if code == "maxlag" or "busy" in code or code in ("ratelimited", "internal_api_error_DBQueryError"):
                busy += 1
                if busy > 10: raise RuntimeError(j["error"])
                print("  busy", code, busy, file=sys.stderr); time.sleep(10 * busy); continue
            if j["error"].get("code") == "toobig" and depth >= 4:   # 切到很小還說太大：記下來跳過，不要讓整次更新失敗
                print("  skip toobig", wiki, base["ggsbbox"], file=sys.stderr); return
            if j["error"].get("code") == "toobig":   # 有些維基的面積上限比較小：切四等分再查
                mla, mlo = (s + n) / 2, (w + e) / 2
                for bs, bw, bn, be in ((s, w, mla, mlo), (s, mlo, mla, e), (mla, w, n, mlo), (mla, mlo, n, e)):
                    geo_box(wiki, bs, bw, bn, be, pages, depth + 1)
                return
            raise RuntimeError(j["error"])
        for p in j.get("query", {}).get("pages", []):
            g = got.setdefault(p["pageid"], {})
            for k, v in p.items():
                if v not in (None, [], {}): g[k] = v
        if "continue" not in j: break
        cont = {k: v for k, v in j["continue"].items()}
    if len(got) >= 500 and depth < 12:
        mla, mlo = (s + n) / 2, (w + e) / 2
        for bs, bw, bn, be in ((s, w, mla, mlo), (s, mlo, mla, e), (mla, w, n, mlo), (mla, mlo, n, e)):
            geo_box(wiki, bs, bw, bn, be, pages, depth + 1)
        return
    for pid, p in got.items():
        if p.get("pageprops", {}).get("disambiguation") is not None or not p.get("coordinates"): continue
        c = p["coordinates"][0]
        if not (s <= c["lat"] <= n and w <= c["lon"] <= e): continue
        pages[pid] = {"t": p["title"], "lat": round(c["lat"], 5), "lon": round(c["lon"], 5),
                      "q": p.get("pageprops", {}).get("wikibase_item", ""), "d": p.get("description", "")}

def scan(wiki, box, pages):
    s0, w0, n0, e0 = box
    # 每格約 0.12° × 0.2°（低於 GeoData 的面積上限）。用整數格號算邊界，避免浮點誤差產生寬度 0 的格子
    rows, cols = math.ceil((n0 - s0) / 0.12 - 1e-9), math.ceil((e0 - w0) / 0.2 - 1e-9)
    for i in range(rows):
        la, la1 = round(s0 + i * 0.12, 4), round(min(s0 + (i + 1) * 0.12, n0), 4)
        for k in range(cols):
            lo, lo1 = round(w0 + k * 0.2, 4), round(min(w0 + (k + 1) * 0.2, e0), 4)
            before = len(pages); geo_box(wiki, la, lo, la1, lo1, pages)
            if len(pages) - before: print(f"  {wiki} {la:.2f},{lo:.2f} +{len(pages) - before} = {len(pages)}", flush=True)

# ---------- 2. Wikidata：國家、年份、類型 ----------
SPARQL = "https://query.wikidata.org/sparql"
def sparql(q):
    j = get(SPARQL, urllib.parse.urlencode({"query": q, "format": "json"}).encode(), accept="application/sparql-results+json")
    return [{a: b["value"] for a, b in row.items()} for row in j["results"]["bindings"]]

def year(v):
    m = re.match(r"(-?\d{1,4})", v or ""); return int(m.group(1)) if m else None

def enrich(qids, langs):
    info = {}
    qs = sorted(qids)
    lab = " ".join(f'OPTIONAL{{?i rdfs:label ?l{n} FILTER(lang(?l{n})="{l}")}}' for n, l in enumerate(langs[:-1]))
    for k in range(0, len(qs), 800):
        vals = " ".join("wd:" + q for q in qs[k:k + 800])
        rows = sparql(f"""SELECT ?i ?cty ?pt ?st ?inc ?op ?ty {" ".join(f"?l{n}" for n in range(len(langs) - 1))} WHERE {{ VALUES ?i {{ {vals} }}
          OPTIONAL{{?i wdt:P17 ?cty}} OPTIONAL{{?i wdt:P585 ?pt}} OPTIONAL{{?i wdt:P580 ?st}}
          OPTIONAL{{?i wdt:P571 ?inc}} OPTIONAL{{?i wdt:P1619 ?op}} OPTIONAL{{?i wdt:P31 ?ty}} {lab} }}""")
        for r in rows:
            q = r["i"].rsplit("/", 1)[1]; it = info.setdefault(q, {"cty": set(), "ty": set(), "y": {}, "l": None})
            if "cty" in r: it["cty"].add(r["cty"].rsplit("/", 1)[1])
            if "ty" in r: it["ty"].add(r["ty"].rsplit("/", 1)[1])
            for key in ("pt", "st", "inc", "op"):
                y = year(r.get(key))
                if y is not None: it["y"][key] = min(y, it["y"].get(key, y))
            if not it["l"]:
                it["l"] = next((r[f"l{n}"] for n in range(len(langs) - 1) if r.get(f"l{n}")), None)
        print(f"  wikidata {min(k + 800, len(qs))}/{len(qs)}", flush=True); time.sleep(1)
    return info

def type_labels(tys, langs):
    out = {}
    tys = sorted(tys)
    for k in range(0, len(tys), 1000):
        vals = " ".join("wd:" + q for q in tys[k:k + 1000])
        opt = " ".join(f'OPTIONAL{{?i rdfs:label ?l{n} FILTER(lang(?l{n})="{l}")}}' for n, l in enumerate(langs))
        for r in sparql(f"SELECT ?i ?en {' '.join(f'?l{n}' for n in range(len(langs)))} WHERE {{ VALUES ?i {{ {vals} }} OPTIONAL{{?i rdfs:label ?en FILTER(lang(?en)=\"en\")}} {opt} }}"):
            q = r["i"].rsplit("/", 1)[1]
            out[q] = (r.get("en", ""), next((r[f"l{n}"] for n in range(len(langs)) if r.get(f"l{n}")), r.get("en", "")))
        time.sleep(1)
    return out

# 跟 fetch_wikidata.py 一樣的事件判斷：近代的災難、意外、攻擊算「新聞事件」
EVENT = re.compile(r"disaster|accident|crash|attack|bomb|explosion|fire\b|earthquake|cyclone|typhoon|hurricane|storm|flood|shipwreck|sinking|riot|massacre|protest|incident|shooting|collision|derailment|outbreak|epidemic|demonstration|landslide|tsunami|eruption|airstrike|collapse|spill|stampede|crush|hijack", re.I)
SKIP = re.compile(r"sport|season|tournament|championship|festival|exhibition|station|fire station|building", re.I)

# ---------- 3. 去重 ----------
def known(reg):
    q, titles = set(), set()
    try:
        for x in json.load(open(f"data/{reg}.json", encoding="utf-8")):
            q.add(x["q"]); titles.add((x["w"][0], x["w"][1]))
            if x.get("z"): titles.add(("zh", x["z"]))
    except FileNotFoundError: pass
    html = open("index.html", encoding="utf-8").read()
    for lang, t in re.findall(r"https://(zh|en)\.wikipedia\.org/wiki/([^\"'\s)]+)", html):
        titles.add((lang, urllib.parse.unquote(t).replace("_", " ")))
    return q, titles

def tile(lat, lon): return f"{math.floor(lat / TILE)}_{math.floor(lon / TILE)}"

def main(regs):
    summary = {}; os.makedirs(OUT, exist_ok=True)
    for reg in regs:
        cfg = REGIONS[reg]; wiki = cfg["wiki"]; pages = {}
        for box in cfg["boxes"]: scan(wiki, box, pages)
        print(reg, "geotagged pages", len(pages), flush=True)
        kq, kt = known(reg)
        info = enrich({p["q"] for p in pages.values() if p["q"]}, cfg["lang"])
        tl = type_labels({t for i in info.values() for t in i["ty"]}, cfg["lang"])
        tiles, drop = {}, {"dup": 0, "country": 0}
        for pid, p in pages.items():
            if p["q"] in kq or (wiki, p["t"]) in kt: drop["dup"] += 1; continue
            i = info.get(p["q"], {"cty": set(), "ty": set(), "y": {}, "l": None})
            if i["cty"] and cfg["country"] not in i["cty"]: drop["country"] += 1; continue
            y = next((i["y"][k] for k in ("pt", "st", "inc", "op") if k in i["y"]), None)
            en = [tl.get(t, ("", ""))[0] for t in i["ty"]]
            ev = any(EVENT.search(t) for t in en) and not any(SKIP.search(t) for t in en)
            x = {"i": f"{wiki}{pid}", "n": i["l"] if cfg.get("label") and i["l"] else p["t"], "lat": p["lat"], "lon": p["lon"],
                 "c": "聞" if ev and (y or 0) >= 1900 else "史"}
            if x["n"] != p["t"]: x["t"] = p["t"]
            if p["q"]: x["q"] = p["q"]
            if y is not None: x["y"] = y
            if p["d"]: x["d"] = p["d"]
            k = sorted({tl[t][1] for t in i["ty"] if t in tl and tl[t][1]})[:2]
            if k: x["k"] = k
            tiles.setdefault(tile(p["lat"], p["lon"]), []).append(x)
        d = f"{OUT}/{reg}"; os.makedirs(d, exist_ok=True)
        for f in os.listdir(d):
            if f.endswith(".json"): os.remove(os.path.join(d, f))
        for key, a in tiles.items():
            a.sort(key=lambda x: int(x["i"][2:]))
            with open(f"{d}/{key}.json", "w", encoding="utf-8") as f:
                f.write("[\n" + ",\n".join(json.dumps(x, ensure_ascii=False, separators=(",", ":")) for x in a) + "\n]\n")
        n = sum(map(len, tiles.values()))
        idx = {"tile": TILE, "wiki": wiki, "total": n, "news": sum(x["c"] == "聞" for a in tiles.values() for x in a),
               "tiles": {k: len(v) for k, v in sorted(tiles.items())}}
        with open(f"{d}/index.json", "w", encoding="utf-8") as f: json.dump(idx, f, separators=(",", ":"))
        summary[reg] = {"pages": len(pages), "kept": n, "tiles": len(tiles), **drop}
        print(reg, summary[reg], flush=True)
    try: old = json.load(open(f"{OUT}/summary.json"))
    except FileNotFoundError: old = {}
    with open(f"{OUT}/summary.json", "w") as f: json.dump({**old, **summary}, f)

if __name__ == "__main__":
    main(sys.argv[1:] or list(REGIONS))
