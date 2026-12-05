"""抓取桃園各行政區近幾天的新聞（Google 新聞 RSS），寫入 news.json。只用標準函式庫。"""
import json, urllib.request, urllib.parse, xml.etree.ElementTree as ET, email.utils, datetime, time

DISTRICTS = {  # 行政區: (查詢字, 約略中心緯度, 經度)
 "桃園區": ("桃園區", 24.993, 121.301), "中壢區": ("中壢", 24.965, 121.225),
 "平鎮區": ("平鎮", 24.946, 121.218), "八德區": ("八德", 24.928, 121.285),
 "楊梅區": ("楊梅", 24.907, 121.146), "蘆竹區": ("蘆竹", 25.046, 121.292),
 "大溪區": ("大溪", 24.880, 121.287), "龍潭區": ("龍潭", 24.864, 121.216),
 "龜山區": ("龜山", 24.993, 121.338), "大園區": ("大園", 25.064, 121.196),
 "觀音區": ("桃園 觀音區", 25.035, 121.083), "新屋區": ("新屋", 24.972, 121.106),
 "復興區": ("桃園 復興區", 24.820, 121.352),
}

def fetch(q):
    url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
        {"q": f"{q} when:3d", "hl": "zh-TW", "gl": "TW", "ceid": "TW:zh-Hant"})
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (echoes-here news bot)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        root = ET.fromstring(r.read())
    out = []
    for it in root.iter("item"):
        src = it.find("source")
        try:
            ts = email.utils.parsedate_to_datetime(it.findtext("pubDate")).astimezone(datetime.timezone.utc).isoformat()
        except Exception:
            ts = ""
        out.append({"t": (it.findtext("title") or "").strip(), "u": it.findtext("link") or "",
                    "s": src.text if src is not None else "", "at": ts})
    return out

data = {"updated": datetime.datetime.now(datetime.timezone.utc).isoformat(), "districts": []}
for name, (q, lat, lon) in DISTRICTS.items():
    try:
        items = fetch(q)
    except Exception as e:
        print(name, "failed:", e); items = []
    seen, keep = set(), []
    for x in sorted(items, key=lambda x: x["at"], reverse=True):
        if x["t"] and x["t"] not in seen:
            seen.add(x["t"]); keep.append(x)
    data["districts"].append({"n": name, "lat": lat, "lon": lon, "news": keep[:8]})
    print(name, len(keep)); time.sleep(1)

with open("news.json", "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, indent=1)
