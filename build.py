"""Static TFR pages for uas.tensorust.com/tfr from the free FAA TFR feed (github.com/Mattbusel/faa-tfr-geojson).
python build.py [--tfr tfr.json] [--airports airports.csv] [--out site]. Standard library only."""
import airspace_pages
import argparse, csv, datetime as dt, html, json, math, re, urllib.request
from pathlib import Path

FEED = "https://github.com/Mattbusel/faa-tfr-geojson/releases/latest/download/tfr.json"
AIRPORTS = "https://davidmegginson.github.io/ourairports-data/airports.csv"
SITE = "https://uas.tensorust.com/tfr"
PRO = "https://uas.tensorust.com/?channel=tfr-pages&utm_source=tfr-pages"
NEAR_NM = 30
KEEP_DAYS = 30
e = html.escape

def fetch(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "tfr-pages"}), timeout=60) as r:
        return r.read().decode("utf-8")

def nm(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 3440.065 * 2 * math.asin(math.sqrt(a))

def inside(lat, lon, ring):
    c = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1:
            c = not c
    return c

def seg_nm(lat, lon, a, b):
    # distance to a segment on a local equirectangular projection (fine at these scales)
    k = math.cos(math.radians(lat))
    ax, ay, bx, by = (a[0] - lon) * k * 60, (a[1] - lat) * 60, (b[0] - lon) * k * 60, (b[1] - lat) * 60
    dx, dy = bx - ax, by - ay
    t = 0 if dx == dy == 0 else max(0, min(1, -(ax * dx + ay * dy) / (dx * dx + dy * dy)))
    return math.hypot(ax + t * dx, ay + t * dy)

def rings(area):
    out = []
    for poly in area.get("polygons") or []:
        for ring in poly[:1]:
            if len(ring) >= 3: out.append([(float(x), float(y)) for x, y in ring])
    return out

def dist(lat, lon, area):
    best = None
    for r in rings(area):
        if inside(lat, lon, r): return 0.0
        d = min(seg_nm(lat, lon, a, b) for a, b in zip(r, r[1:] + r[:1]))
        best = d if best is None else min(best, d)
    return best

def when(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None

def status(area, now):
    a, b = when(area.get("effective_utc")), when(area.get("expires_utc"))
    if b and b < now: return "expired"
    if a and a > now: return "upcoming"
    return "active"

def tstat(t, now):
    s = {status(a, now) for a in t["areas"]} or {"active"}
    return "active" if "active" in s else "upcoming" if "upcoming" in s else "expired"

def fmt(s):
    d = when(s)
    return d.strftime("%b %d %Y %H:%M UTC") if d else "until further notice"

def alt(a):
    f = "surface" if str(a.get("floor_ft")) in ("0", "None") else f"{a['floor_ft']} ft {a.get('floor_ref') or ''}".strip()
    return f"{f} to {a.get('ceiling_ft')} ft {a.get('ceiling_ref') or ''}".strip()

def kind(t):
    k = t["type"].title()
    return {"Vip": "VIP"}.get(k, k)

def slug(t): return "notam-" + t["notam_id"].replace("/", "-")
def place(t):
    c = (t.get("city") or "").strip().title()
    s = (t.get("state_name") or "").strip().title()
    return ", ".join(x for x in (c, s) if x) or "United States"

def text(t):
    raw = html.unescape(html.unescape(t.get("text") or "")).replace("\xa0", " ")
    raw = re.sub(r"<[^>]*>", " ", raw)
    raw = re.sub(r"<[^>]*$", "", raw)  # the feed cuts the text at 4,000 characters, sometimes inside a tag
    raw = re.sub(r"\s+", " ", raw).strip()
    return re.sub(r"\s*Jump To:.*$", "", raw)

def svg(t):
    rs = [r for a in t["areas"] for r in rings(a)]
    if not rs: return ""
    xs = [x for r in rs for x, _ in r]; ys = [y for r in rs for _, y in r]
    k = math.cos(math.radians(sum(ys) / len(ys)))
    w, h = (max(xs) - min(xs)) * k or 1e-3, (max(ys) - min(ys)) or 1e-3
    s = 300 / max(w, h)
    P = lambda x, y: f"{10 + (x - min(xs)) * k * s:.1f},{10 + (max(ys) - y) * s:.1f}"
    paths = "".join(f'<polygon points="{" ".join(P(x, y) for x, y in r)}" />' for r in rs)
    return f'<svg viewBox="0 0 {20 + w * s:.0f} {20 + h * s:.0f}" class="shape" role="img" aria-label="TFR boundary">{paths}</svg><p class="mut">Boundary, north up. Span {max(xs) - min(xs):.2f} deg longitude by {max(ys) - min(ys):.2f} deg latitude.</p>'

CSS = """:root{color-scheme:light;--bg:#fff;--fg:#191919;--mut:#666;--line:#e6e6e6;--acc:#257de0;--warn:#b54708}
@media (prefers-color-scheme:dark){:root{color-scheme:dark;--bg:#191919;--fg:#efefef;--mut:#9c9c9c;--line:#333;--acc:#338ced;--warn:#f79009}}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.55 system-ui,-apple-system,Segoe UI,sans-serif}main{max-width:860px;margin:0 auto;padding:26px 18px 60px}
a{color:var(--acc)}.mut{color:var(--mut)}table{border-collapse:collapse;width:100%;font-size:14px}td,th{border-bottom:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}
.tag{display:inline-block;border:1px solid var(--line);border-radius:4px;padding:0 6px;font-size:13px}.active{color:var(--warn);border-color:var(--warn)}
.box{border:1px solid var(--line);border-radius:8px;padding:14px 16px;margin:24px 0}.shape{width:100%;max-width:420px;height:auto}.shape polygon{fill:rgba(181,71,8,.12);stroke:var(--warn);stroke-width:2}
pre{white-space:pre-wrap;font:13px/1.5 ui-monospace,Consolas,monospace;border:1px solid var(--line);padding:12px;border-radius:8px}"""

def page(out, name, title, desc, body, ld, now, pro=PRO):
    (out / f"{name}.html").write_text(f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(title)}</title><meta name="description" content="{e(desc)}"><link rel="canonical" href="{SITE}{'' if name == 'index' else '/' + name}">
<script type="application/ld+json">{json.dumps(ld)}</script><style>{CSS}</style></head><body><main>
<p class="mut"><a href="/">UAS Pro</a> / <a href="/tfr">TFRs today</a></p>{body}
<div class="box"><b>Flying near restricted airspace?</b> UAS Pro checks your planned and live drone tracks against every TFR and pushes an alert to your webhook, Slack or Teams when one is issued over your sites. <a href="{pro}">See UAS Pro</a>.</div>
<p class="mut">Data: FAA tfr.faa.gov via the free <a href="https://github.com/Mattbusel/faa-tfr-geojson">faa-tfr-geojson</a> feed (CC BY 4.0 compilation), rebuilt every 3 hours; this page built {now:%b %d %Y %H:%M} UTC. Not an official FAA product: confirm with the FAA and the NOTAM text before flight.</p>
</main></body></html>""", encoding="utf-8")

def faq(pairs):
    return {"@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in pairs]}

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--tfr"); ap.add_argument("--airports"); ap.add_argument("--out", default="site"); ap.add_argument("--state", default="state/seen.json")
    a = ap.parse_args()
    feed = json.loads(Path(a.tfr).read_text(encoding="utf-8") if a.tfr else fetch(FEED))
    apt_csv = Path(a.airports).read_text(encoding="utf-8") if a.airports else fetch(AIRPORTS)
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.html"): f.unlink()
    # Last-known record of every TFR seen in the last KEEP_DAYS, so a page does not vanish the hour the FAA drops it.
    sp = Path(a.state); seen = json.loads(sp.read_text(encoding="utf-8")) if sp.exists() else {}
    cur = {t["notam_id"]: t for t in feed["tfrs"]}
    for k, t in cur.items(): seen[k] = {"tfr": {**t, "text": text(t)}, "last_seen": now.isoformat()}
    seen = {k: v for k, v in seen.items() if k in cur or (now - when(v["last_seen"])).days < KEEP_DAYS}
    sp.parent.mkdir(parents=True, exist_ok=True); sp.write_text(json.dumps(seen), encoding="utf-8")
    airports = [r for r in csv.DictReader(apt_csv.splitlines()) if r["iso_country"] == "US" and r["type"] == "large_airport" and r["scheduled_service"] == "yes" and r["iata_code"]]
    tfrs = [v["tfr"] for v in seen.values()]
    for t in tfrs:
        t["_live"] = t["notam_id"] in cur
        t["_status"] = tstat(t, now) if t["_live"] else "removed"
    geo = [t for t in tfrs if any(rings(x) for x in t["areas"])]
    # Distances airport x TFR
    near = {}
    for p in airports:
        la, lo = float(p["latitude_deg"]), float(p["longitude_deg"])
        ds = []
        for t in geo:
            if not t["_live"]: continue
            d = min(x for x in (dist(la, lo, ar) for ar in t["areas"]) if x is not None)
            ds.append((d, t))
        near[p["iata_code"]] = sorted(ds, key=lambda x: x[0])
    urls = []
    # One page per TFR (live or removed in the last KEEP_DAYS)
    for t in tfrs:
        s = slug(t); pl = place(t)
        nearby = sorted(((min(x for x in (dist(float(p["latitude_deg"]), float(p["longitude_deg"]), ar) for ar in t["areas"]) if x is not None), p) for p in airports) if any(rings(x) for x in t["areas"]) else [], key=lambda x: x[0])[:5]
        st = t["_status"]
        areas = "".join(f"<tr><td>{e(ar.get('area') or 'Area')}</td><td>{e(alt(ar))}</td><td>{fmt(ar.get('effective_utc'))}</td><td>{fmt(ar.get('expires_utc'))}</td><td>{status(ar, now)}</td></tr>" for ar in t["areas"])
        a0 = t["areas"][0] if t["areas"] else {}
        stline = {"active": "in effect now", "upcoming": "scheduled, not yet in effect", "expired": "past its listed end time", "removed": "no longer on the FAA list"}[st]
        q = [(f"Is there a TFR in {pl} today?", f"FAA NOTAM {t['notam_id']} ({kind(t)} TFR, 14 CFR {t.get('far_part') or ''}) is {stline} as of {now:%b %d %Y %H:%M} UTC" + (f", from {alt(a0)}, {fmt(a0.get('effective_utc'))} until {fmt(a0.get('expires_utc'))}." if a0 else ".")),
             ("Can I fly a drone inside it?", "Only as the NOTAM allows. The full NOTAM on the FAA detail page lists the operating restrictions, who may enter and how to request access.")]
        body = f"""<h1>TFR {e(t['notam_id'])}: {e(pl)}</h1>
<p><span class="tag {'active' if st == 'active' else ''}">{e(stline)}</span> <span class="tag">{e(kind(t))}</span> <span class="tag">14 CFR {e(t.get('far_part') or '')}</span></p>
<p>{e((t.get('description') or '').strip())}</p>
<table><thead><tr><th>Area</th><th>Altitudes</th><th>From</th><th>Until</th><th>Now</th></tr></thead><tbody>{areas}</tbody></table>
{svg(t)}
{'<h2>Nearest major airports</h2><table><tbody>' + ''.join(f'<tr><td><a href="/tfr/near-{p["iata_code"].lower()}">{e(p["name"])} ({p["iata_code"]})</a></td><td>{"inside" if d == 0 else f"{d:.0f} nm"}</td></tr>' for d, p in nearby) + '</tbody></table>' if nearby else '<p class="mut">The FAA publishes no boundary for this TFR; read the NOTAM text.</p>'}
<h2>Questions</h2>{''.join(f'<h3>{e(x)}</h3><p>{e(y)}</p>' for x, y in q)}
<h2>NOTAM summary</h2><p class="mut">The header of the NOTAM. The operating restrictions are on the FAA detail page.</p><pre>{e(t.get('text') or '')}</pre>
<p><a href="{e(t.get('faa_url') or 'https://tfr.faa.gov')}" rel="nofollow">FAA detail page</a></p>"""
        ld = {"@context": "https://schema.org", "@graph": [{"@type": "Place", "name": f"TFR {t['notam_id']} {pl}", "address": pl, "url": f"{SITE}/{s}", **({"geo": {"@type": "GeoShape", "polygon": " ".join(f"{y} {x}" for x, y in rings(t['areas'][0])[0])}} if t["areas"] and rings(t["areas"][0]) else {})}, faq(q)]}
        page(out, s, f"TFR {t['notam_id']} {pl}: {kind(t)} flight restriction, {stline}", f"FAA TFR {t['notam_id']} over {pl}: {alt(a0) if a0 else ''}, {fmt(a0.get('effective_utc')) if a0 else ''} to {fmt(a0.get('expires_utc')) if a0 else ''}. Boundary, altitudes and the NOTAM text.", body, ld, now)
        urls.append(s)
    # One page per major airport
    for p in airports:
        code = p["iata_code"]; ds = near[code]
        within = [(d, t) for d, t in ds if d <= NEAR_NM and t["_status"] in ("active", "upcoming")]
        rows = lambda L: "".join(f'<tr><td><a href="/tfr/{slug(t)}">{e(t["notam_id"])}</a></td><td>{e(place(t))}</td><td>{e(kind(t))}</td><td>{"inside" if d == 0 else f"{d:.0f} nm"}</td><td>{e(t["_status"])}</td><td>{e(alt(t["areas"][0]))}</td><td>{fmt(t["areas"][0].get("expires_utc"))}</td></tr>' for d, t in L)
        head = "<thead><tr><th>NOTAM</th><th>Where</th><th>Type</th><th>Distance</th><th>Status</th><th>Altitudes</th><th>Until</th></tr></thead>"
        city = p["municipality"]; nm_ = p["name"]
        ans = (f"Yes: {len(within)} TFR{'s' if len(within) != 1 else ''} within {NEAR_NM} nm of {nm_} ({code}) are active or scheduled as of {now:%b %d %Y %H:%M} UTC: " + "; ".join(f"{t['notam_id']} ({kind(t)}, {'inside' if d == 0 else f'{d:.0f} nm'}, {t['_status']})" for d, t in within[:5]) + ".") if within else (f"No. No active or scheduled TFR is within {NEAR_NM} nm of {nm_} ({code}) as of {now:%b %d %Y %H:%M} UTC. The nearest is {ds[0][1]['notam_id']} at {ds[0][0]:.0f} nm ({place(ds[0][1])})." if ds else f"No TFR boundary is published near {code} as of {now:%b %d %Y %H:%M} UTC.")
        q = [(f"Is there a TFR near {city} ({code}) today?", ans)]
        body = f"""<h1>TFRs near {e(city)} ({e(code)}) today</h1>
<p class="mut">{e(nm_)}, {e(p['iso_region'].replace('US-', ''))}. Distances are from the airport reference point to the nearest TFR boundary.</p>
<p><b>{e(ans)}</b></p>
{'<h2>Within ' + str(NEAR_NM) + ' nm</h2><table>' + head + '<tbody>' + rows(within) + '</tbody></table>' if within else ''}
<h2>Nearest TFRs</h2><table>{head}<tbody>{rows(ds[:5])}</tbody></table>
<p class="mut">Airport data: OurAirports (public domain). Only TFRs with a published boundary can be measured; the <a href="/tfr">full list</a> includes the rest.</p>"""
        ld = {"@context": "https://schema.org", "@graph": [{"@type": "Airport", "name": nm_, "iataCode": code, "geo": {"@type": "GeoCoordinates", "latitude": float(p["latitude_deg"]), "longitude": float(p["longitude_deg"])}}, faq(q)]}
        page(out, f"near-{code.lower()}", f"TFRs near {city} ({code}) today: {len(within)} within {NEAR_NM} nm", ans[:155], body, ld, now)
        urls.append(f"near-{code.lower()}")
    # Drone airspace pages for every US public-use airport, city and state (airspace_pages.py)
    tdist = lambda la, lo, t: min((x for x in (dist(la, lo, ar) for ar in t["areas"]) if x is not None), default=None)
    try:
        aslugs, states = airspace_pages.build(out, page, faq, now, [t for t in geo if t["_live"]], tdist, slug, place, kind, NEAR_NM)
        urls += aslugs
    except Exception as ex:  # FAA open data down: keep publishing the TFR pages; the airport pages return on the next run
        print("airspace pages skipped:", ex); states = []
    # Index
    live = [t for t in tfrs if t["_live"]]
    order = {"active": 0, "upcoming": 1, "expired": 2}
    live.sort(key=lambda t: (order.get(t["_status"], 3), place(t)))
    by_type = {}
    for t in live: by_type[kind(t)] = by_type.get(kind(t), 0) + 1
    rows = "".join(f'<tr><td><a href="/tfr/{slug(t)}">{e(t["notam_id"])}</a></td><td>{e(place(t))}</td><td>{e(kind(t))}</td><td>{e(t["_status"])}</td><td>{e(alt(t["areas"][0])) if t["areas"] else ""}</td><td>{fmt(t["areas"][0].get("expires_utc")) if t["areas"] else ""}</td></tr>' for t in live)
    act = sum(t["_status"] == "active" for t in live)
    body = f"""<h1>Temporary flight restrictions (TFRs) today</h1>
<p><b>{act}</b> TFRs in effect and {sum(t['_status'] == 'upcoming' for t in live)} scheduled, of {len(live)} on the FAA list as of {now:%b %d %Y %H:%M} UTC ({', '.join(f'{v} {k}' for k, v in sorted(by_type.items(), key=lambda x: -x[1]))}).</p>
<table><thead><tr><th>NOTAM</th><th>Where</th><th>Type</th><th>Status</th><th>Altitudes</th><th>Until</th></tr></thead><tbody>{rows}</tbody></table>
{('<h2>Drone airspace by state</h2><p>' + ' · '.join(f'<a href="/tfr/drone-airspace-{x.lower()}">{airspace_pages.STATES.get(x, x)}</a>' for x in states) + '</p>') if states else ''}
<h2>TFRs near major airports</h2><p>{' · '.join(f'<a href="/tfr/near-{p["iata_code"].lower()}">{e(p["municipality"])} ({p["iata_code"]})</a>' for p in sorted(airports, key=lambda p: p['municipality']))}</p>"""
    ld = {"@context": "https://schema.org", "@type": "Dataset", "name": "FAA temporary flight restrictions today", "url": SITE, "dateModified": now.isoformat(), "isAccessibleForFree": True, "license": "https://creativecommons.org/licenses/by/4.0/", "creator": {"@type": "Organization", "name": "Tensorust LLC"},
          "distribution": [{"@type": "DataDownload", "encodingFormat": "application/geo+json", "contentUrl": "https://github.com/Mattbusel/faa-tfr-geojson/releases/latest/download/tfr.geojson"}]}
    page(out, "index", f"TFRs today: {act} temporary flight restrictions in effect ({now:%b %d %Y})", f"Every FAA temporary flight restriction in effect or scheduled, with boundaries, altitudes and times, and TFRs near {len(airports)} major US airports. Rebuilt every 3 hours.", body, ld, now)
    (out / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + f"<url><loc>{SITE}</loc><lastmod>{now.date()}</lastmod></url>" + "".join(f"<url><loc>{SITE}/{u}</loc><lastmod>{now.date()}</lastmod></url>" for u in urls) + "</urlset>\n", encoding="utf-8")
    (out / ".nojekyll").write_text("")
    print(f"{len(tfrs)} TFR pages ({len(live)} live), {len(airports)} airport pages, {act} active")

if __name__ == "__main__":
    main()
