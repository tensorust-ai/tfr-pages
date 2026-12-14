"""Drone airspace pages for every US public-use airport (Dec 14 2026): uas.tensorust.com/tfr/airport-<ident>, plus one page per
state (drone-airspace-<st>) and per city with two or more public-use airports (drone-airspace-<st>-<city>).

Data, all public FAA sources read from the FAA's ArcGIS open data (services6.arcgis.com/ssFJjBXIUyZDrSYZ):
  US_Airport                 airport identity, location, elevation, public/private use, operational status
  Class_Airspace             Class B, C, D and surface Class E areas: which ones cover the airport reference point
  FAA_UAS_FacilityMap_Data   UAS facility map (LAANC) grid ceilings around each airport, counted per ceiling
and the live TFR list already loaded by build.py. Standard library only."""
import datetime as dt, gzip, json, math, os, re, time, urllib.error, urllib.parse, urllib.request
import html as H

ARC = "https://services6.arcgis.com/ssFJjBXIUyZDrSYZ/arcgis/rest/services"
SITE = "https://uas.tensorust.com/tfr"
PRO = "https://uas.tensorust.com/?channel=airport-pages&utm_source=airport-pages"
e = H.escape
STATES = {"AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia",
          "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine",
          "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
          "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York", "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon",
          "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia",
          "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming", "PR": "Puerto Rico", "VI": "U.S. Virgin Islands", "GU": "Guam", "AS": "American Samoa",
          "MP": "Northern Mariana Islands", "CQ": "Northern Mariana Islands"}
KIND = {"AD": "airport", "SP": "seaplane base", "HP": "heliport", "GL": "gliderport", "UL": "ultralight flightpark", "BP": "balloonport"}


def query(svc, **kw):
    kw.setdefault("f", "json")
    out, off = [], 0
    while True:
        kw["resultOffset"] = off
        u = f"{ARC}/{svc}/FeatureServer/0/query?" + urllib.parse.urlencode(kw)
        for attempt in range(6):  # the FAA org has a shared per-minute quota: wait it out on 429
            try:
                with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "tfr-pages"}), timeout=180) as r:
                    d = json.loads(r.read().decode("utf-8"))
            except urllib.error.HTTPError as ex:
                if ex.code != 429 or attempt == 5:
                    raise
                d = {"error": {"code": 429}}
            if (d.get("error") or {}).get("code") == 429 and attempt < 5:
                time.sleep(65)
                continue
            break
        if "error" in d:
            raise RuntimeError(f"{svc}: {d['error']}")
        f = d.get("features") or []
        out += f
        off += len(f)
        if not d.get("exceededTransferLimit") or not f:
            return out


CACHE = "state/faa-airspace.json.gz"


def load():
    """FAA data changes on a 28/56-day cycle: fetch at most once a day, keep the last good copy in state/."""
    cached = json.loads(gzip.decompress(open(CACHE, "rb").read())) if os.path.exists(CACHE) else None
    if cached and time.time() - dt.datetime.fromisoformat(cached["at"]).timestamp() < 20 * 3600:
        return tuple(cached["data"])
    try:
        got = fetch()
        os.makedirs("state", exist_ok=True)
        open(CACHE, "wb").write(gzip.compress(json.dumps({"at": dt.datetime.now(dt.timezone.utc).isoformat(), "data": got}, separators=(",", ":")).encode()))
        return got
    except Exception as ex:
        if cached:
            print("FAA open data unavailable, using the cached copy from", cached["at"], ex)
            return tuple(cached["data"])
        raise


def fetch():
    apts = query("US_Airport", where="PRIVATEUSE=0 AND OPERSTATUS='OPERATIONAL' AND COUNTRY='UNITED STATES'", outFields="IDENT,NAME,SERVCITY,STATE,TYPE_CODE,ICAO_ID,ELEVATION,IAPEXISTS,MIL_CODE",
                 returnGeometry="true", outSR="4326", resultRecordCount=1000, orderByFields="OBJECTID")
    cls = query("Class_Airspace", where="CLASS IN ('B','C','D') OR (CLASS='E' AND LOCAL_TYPE LIKE '%E2%')", outFields="IDENT,CLASS,LOCAL_TYPE,NAME,UPPER_VAL,UPPER_UOM,LOWER_VAL,LOWER_UOM,LOWER_CODE,WKHR_CODE",
                returnGeometry="true", outSR="4326", maxAllowableOffset="0.002", geometryPrecision="4", resultRecordCount=2000, orderByFields="OBJECTID")
    stats = json.dumps([{"statisticType": "count", "onStatisticField": "OBJECTID", "outStatisticFieldName": "n"}])
    fm = query("FAA_UAS_FacilityMap_Data", where="1=1", outStatistics=stats, groupByFieldsForStatistics="APT1_FAAID,CEILING,APT1_LAANC", orderByFields="APT1_FAAID,CEILING,APT1_LAANC", resultRecordCount=2000)
    return apts, cls, fm


def inside(lat, lon, ring):
    c = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1:
            c = not c
    return c


def nm(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lon2 - lon1)
    a = math.sin(math.radians(lat2 - lat1) / 2) ** 2 + math.cos(p1) * math.cos(math.radians(lat2)) * math.sin(p2 / 2) ** 2
    return 3440.065 * 2 * math.asin(math.sqrt(min(1, a)))


def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")


ABBR = {"intl": "Intl", "rgnl": "Rgnl", "muni": "Muni", "co": "Co", "faa": "FAA", "afb": "AFB", "ab": "AB", "nas": "NAS", "ns": "NS", "aaf": "AAF", "afs": "AFS", "usaf": "USAF", "ii": "II", "iii": "III"}


def title_case(s):
    return re.sub(r"[A-Za-z]+", lambda m: ABBR.get(m.group(0).lower(), m.group(0).capitalize()), (s or "").lower())


def ft(v, uom):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v * 100 if uom == "FL" else v / 0.3048 if uom == "M" else v


def build(out, page, faq, now, live_tfrs, tfr_dist, tfr_slug, tfr_place, tfr_kind, near_nm=30):
    """Writes the pages; returns the list of page slugs for the sitemap."""
    apts_raw, cls_raw, fm_raw = load()
    # Class airspace areas with surface floors and a bounding box for a quick reject
    areas = []
    for f in cls_raw:
        a, g = f["attributes"], f.get("geometry") or {}
        rings = [[(float(x), float(y)) for x, y in r] for r in g.get("rings") or [] if len(r) >= 3]
        if not rings:
            continue
        xs = [x for r in rings for x, _ in r]; ys = [y for r in rings for _, y in r]
        floor = 0 if str(a.get("LOWER_CODE") or "").upper() == "SFC" else ft(a.get("LOWER_VAL"), a.get("LOWER_UOM"))
        cl = a["CLASS"] if a["CLASS"] != "E" else "E"
        areas.append({"cls": cl, "name": title_case(a.get("NAME") or ""), "ident": a.get("IDENT"), "floor": floor, "ceil": ft(a.get("UPPER_VAL"), a.get("UPPER_UOM")), "part_time": (a.get("WKHR_CODE") or "") not in ("", "H24"),
                      "rings": rings, "bb": (min(xs), min(ys), max(xs), max(ys))})
    # LAANC grid ceilings per airport
    grid = {}
    for f in fm_raw:
        a = f["attributes"]
        if not a.get("APT1_FAAID"):
            continue
        g = grid.setdefault(a["APT1_FAAID"], {"cells": 0, "laanc": 0, "ceil": {}})
        n = int(a.get("n") or 0)
        g["cells"] += n
        if a.get("APT1_LAANC") == 1:
            g["laanc"] += n
        c = int(a.get("CEILING") or 0)
        g["ceil"][c] = g["ceil"].get(c, 0) + n
    apts = []
    seen = set()
    for f in apts_raw:
        a, g = f["attributes"], f.get("geometry") or {}
        if not a.get("IDENT") or not a.get("STATE") or "x" not in g or a["IDENT"] in seen:
            continue
        seen.add(a["IDENT"])
        lat, lon = float(g["y"]), float(g["x"])
        hits = []
        for ar in areas:
            x0, y0, x1, y1 = ar["bb"]
            if x0 <= lon <= x1 and y0 <= lat <= y1 and any(inside(lat, lon, r) for r in ar["rings"]):
                hits.append(ar)
        uniq = {}
        for h in hits:
            uniq.setdefault((h["cls"], h["name"], h["floor"], h["ceil"]), h)
        hits = list(uniq.values())
        surface = [h for h in hits if (h["floor"] or 0) == 0]
        order = {"B": 0, "C": 1, "D": 2, "E": 3}
        surface.sort(key=lambda h: order[h["cls"]])
        overhead = sorted([h for h in hits if (h["floor"] or 0) > 0], key=lambda h: h["floor"])
        apts.append({"id": a["IDENT"], "icao": a.get("ICAO_ID"), "name": title_case(a["NAME"]), "city": title_case(a.get("SERVCITY") or ""), "st": a["STATE"], "kind": KIND.get(a.get("TYPE_CODE"), "airport"),
                     "elev": a.get("ELEVATION"), "iap": a.get("IAPEXISTS") == 1, "mil": (a.get("MIL_CODE") or "CIVIL") != "CIVIL", "lat": lat, "lon": lon, "surface": surface, "overhead": overhead,
                     "grid": grid.get(a["IDENT"])})
    if len(apts) < 4000:
        raise SystemExit(f"only {len(apts)} public-use airports from the FAA; refusing to publish a truncated build")
    # TFR distances (only live TFRs with a boundary)
    for p in apts:
        ds = []
        for t in live_tfrs:
            d = tfr_dist(p["lat"], p["lon"], t)
            if d is not None:
                ds.append((d, t))
        p["tfrs"] = sorted(ds, key=lambda x: x[0])
    controlled = [p for p in apts if p["surface"]]
    slugs = []

    def cls_line(p):
        if not p["surface"]:
            return "Class G (uncontrolled) at the surface"
        h = p["surface"][0]
        return f"Class {h['cls']}{' surface area' if h['cls'] == 'E' else ''} from the surface{' (part-time)' if h['part_time'] else ''}"

    def grid_line(p):
        g = p["grid"]
        if not g or not g["cells"]:
            return None
        cs = sorted(g["ceil"].items())
        return g, cs

    for p in apts:
        code = p["id"]
        nm_ = p["name"]
        where = f"{p['city']}, {STATES.get(p['st'], p['st'])}" if p["city"] else STATES.get(p["st"], p["st"])
        g = grid_line(p)
        ctrl = bool(p["surface"])
        auth = (f"Yes. {nm_} ({code}) sits in {cls_line(p)}, so Part 107 flights need FAA airspace authorization, and recreational flyers need it too (49 U.S.C. 44809)."
                + (f" LAANC can authorize up to {max(c for c, _ in g[1])} ft above ground in parts of the facility map grid around it; cells marked 0 ft need a manual request through FAADroneZone." if g and max(c for c, _ in g[1]) > 0 else " There is no LAANC ceiling above 0 ft in its facility map, so authorization goes through FAADroneZone." if g else " Request authorization through LAANC or FAADroneZone.")
                ) if ctrl else (f"No airspace authorization is needed at the surface: {nm_} ({code}) is in Class G airspace at its reference point. Part 107 rules still apply: stay at or below 400 ft, give way to manned aircraft and do not interfere with traffic at the airport (14 CFR 107.43).")
        near = [(d, t) for d, t in p["tfrs"] if d <= near_nm]
        tfr_ans = (f"{len(near)} TFR{'s' if len(near) != 1 else ''} within {near_nm} nm as of {now:%b %d %Y %H:%M} UTC: " + "; ".join(f"{t['notam_id']} ({tfr_kind(t)}, {'inside' if d == 0 else f'{d:.0f} nm'})" for d, t in near[:5]) + ".") if near else (f"No TFR with a published boundary is within {near_nm} nm as of {now:%b %d %Y %H:%M} UTC." + (f" The nearest is {p['tfrs'][0][1]['notam_id']} at {p['tfrs'][0][0]:.0f} nm ({tfr_place(p['tfrs'][0][1])})." if p["tfrs"] else ""))
        q = [(f"Can I fly a drone near {nm_} ({code})?", auth), (f"Is there a TFR near {nm_} today?", tfr_ans)]
        if g:
            q.append((f"What is the LAANC ceiling at {code}?", f"The FAA UAS facility map around {code} has {g[0]['cells']} grid cells: " + ", ".join(f"{n} at {c} ft" for c, n in g[1]) + f". {('LAANC is available at this airport.' if g[0]['laanc'] else 'The grid is published, but LAANC is not enabled for these cells; requests go through FAADroneZone.')} Facility map ceilings are the most LAANC can approve automatically, in feet above ground."))
        nearby = sorted(((nm(p["lat"], p["lon"], o["lat"], o["lon"]), o) for o in controlled if o is not p), key=lambda x: x[0])[:6]
        sur = "".join(f"<tr><td>Class {e(h['cls'])}{' surface' if h['cls'] == 'E' else ''}</td><td>{e(h['name'])}</td><td>surface to {int(h['ceil']) if h['ceil'] is not None else '?'} ft MSL</td><td>{'part-time' if h['part_time'] else 'continuous'}</td></tr>" for h in p["surface"] + p["overhead"][:3] if h)
        body = f"""<h1>Drone rules at {e(nm_)} ({e(code)})</h1>
<p class="mut">Public-use {e(p['kind'])}, {e(where)}. FAA ID {e(code)}{f", ICAO {e(p['icao'])}" if p['icao'] else ''}. Elevation {e(str(round(p['elev'])) if p['elev'] is not None else '?')} ft. {f'Instrument approaches published.' if p['iap'] else 'No instrument approach.'}{' Military operations.' if p['mil'] else ''}</p>
<p><span class="tag {'active' if ctrl else ''}">{e(cls_line(p))}</span> {f'<span class="tag">LAANC grid: {g[0]["cells"]} cells</span>' if g else ''}</p>
<h2>Can you fly a drone here?</h2><p><b>{e(auth)}</b></p>
{('<h2>Airspace over the airport</h2><table><thead><tr><th>Class</th><th>Area</th><th>Altitudes</th><th>Hours</th></tr></thead><tbody>' + sur + '</tbody></table><p class="mut">Areas that contain the airport reference point. Class B and C shelves with a floor above the surface start higher up; below the floor is the airspace underneath.</p>') if sur else ''}
{('<h2>UAS facility map (LAANC) ceilings</h2><table><thead><tr><th>Ceiling (ft AGL)</th><th>Grid cells</th></tr></thead><tbody>' + ''.join(f'<tr><td>{c}</td><td>{n}</td></tr>' for c, n in g[1]) + '</tbody></table>') if g else ''}
<h2>Temporary flight restrictions</h2><p>{e(tfr_ans)}</p>
{('<table><thead><tr><th>NOTAM</th><th>Where</th><th>Type</th><th>Distance</th></tr></thead><tbody>' + ''.join(f'<tr><td><a href="/tfr/{tfr_slug(t)}">{e(t["notam_id"])}</a></td><td>{e(tfr_place(t))}</td><td>{e(tfr_kind(t))}</td><td>{"inside" if d == 0 else f"{d:.0f} nm"}</td></tr>' for d, t in p['tfrs'][:5]) + '</tbody></table>') if p['tfrs'] else ''}
{('<h2>Nearest airports with controlled airspace</h2><ul>' + ''.join(f'<li><a href="/tfr/airport-{o["id"].lower()}">{e(o["name"])} ({e(o["id"])})</a>: Class {e(o["surface"][0]["cls"])}{" surface area" if o["surface"][0]["cls"] == "E" else ""}, {d:.0f} nm</li>' for d, o in nearby) + '</ul>') if nearby else ''}
<h2>Questions</h2>{''.join(f'<h3>{e(x)}</h3><p>{e(y)}</p>' for x, y in q)}
<p>More: <a href="/tfr/drone-airspace-{p['st'].lower()}">drone airspace in {e(STATES.get(p['st'], p['st']))}</a> · <a href="/tfr">TFRs today</a></p>
<p class="mut">Sources: FAA airport, Class airspace and UAS facility map data (FAA ArcGIS open data), FAA TFR list. Airspace checked at the airport reference point.</p>"""
        ld = {"@context": "https://schema.org", "@graph": [{"@type": "Airport", "name": nm_, "url": f"{SITE}/airport-{code.lower()}", **({"icaoCode": p["icao"]} if p["icao"] else {}),
                                                              "address": {"@type": "PostalAddress", "addressLocality": p["city"], "addressRegion": p["st"], "addressCountry": "US"},
                                                              "geo": {"@type": "GeoCoordinates", "latitude": p["lat"], "longitude": p["lon"]}}, faq(q)]}
        page(out, f"airport-{code.lower()}", f"Can you fly a drone at {nm_} ({code})? {('Class ' + p['surface'][0]['cls'] + ', authorization needed') if ctrl else 'Class G, no authorization needed'}",
             (auth[:150] + "...") if len(auth) > 155 else auth, body, ld, now, PRO)
        slugs.append(f"airport-{code.lower()}")

    def summary_rows(L):
        return "".join(f'<tr><td><a href="/tfr/airport-{p["id"].lower()}">{e(p["name"])} ({e(p["id"])})</a></td><td>{e(p["city"])}</td><td>{e("Class " + p["surface"][0]["cls"] + (" surface" if p["surface"][0]["cls"] == "E" else "") if p["surface"] else "Class G")}</td><td>{max(p["grid"]["ceil"]) if p["grid"] else "-"}</td><td>{sum(1 for d, _ in p["tfrs"] if d <= near_nm)}</td></tr>' for p in L)
    head = f"<thead><tr><th>Airport</th><th>City</th><th>Surface airspace</th><th>Max LAANC ceiling (ft)</th><th>TFRs within {near_nm} nm</th></tr></thead>"
    by_state, by_city = {}, {}
    for p in apts:
        by_state.setdefault(p["st"], []).append(p)
        if p["city"]:
            by_city.setdefault((p["st"], p["city"]), []).append(p)
    for (st, city), L in sorted(by_city.items()):
        if len(L) < 2:
            continue
        L.sort(key=lambda p: (not p["surface"], p["name"]))
        sname = STATES.get(st, st)
        nctl = sum(1 for p in L if p["surface"])
        s = f"drone-airspace-{st.lower()}-{slugify(city)}"
        q = [(f"Where can I fly a drone in {city}, {sname}?", f"{city} has {len(L)} public-use airports. {nctl} sit in controlled airspace (Class B, C, D or surface E), where flights need FAA authorization through LAANC or FAADroneZone; {len(L) - nctl} are in Class G at the surface. Check the TFR list before every flight.")]
        body = f"""<h1>Drone airspace in {e(city)}, {e(sname)}</h1><p><b>{e(q[0][1])}</b></p>
<table>{head}<tbody>{summary_rows(L)}</tbody></table>
<h2>Questions</h2>{''.join(f'<h3>{e(x)}</h3><p>{e(y)}</p>' for x, y in q)}
<p>More: <a href="/tfr/drone-airspace-{st.lower()}">all of {e(sname)}</a> · <a href="/tfr">TFRs today</a></p>"""
        ld = {"@context": "https://schema.org", "@graph": [{"@type": "ItemList", "name": f"Public-use airports in {city}, {sname}", "itemListElement": [{"@type": "ListItem", "position": i + 1, "url": f"{SITE}/airport-{p['id'].lower()}", "name": p["name"]} for i, p in enumerate(L)]}, faq(q)]}
        page(out, s, f"Drone airspace in {city}, {sname}: {len(L)} airports, {nctl} need authorization", q[0][1][:155], body, ld, now, PRO)
        slugs.append(s)
    for st, L in sorted(by_state.items()):
        L.sort(key=lambda p: (not p["surface"], p["city"], p["name"]))
        sname = STATES.get(st, st)
        nctl = sum(1 for p in L if p["surface"])
        laanc = sum(1 for p in L if p["grid"] and p["grid"]["laanc"])
        cities = sorted(c for (s2, c), LL in by_city.items() if s2 == st and len(LL) >= 2)
        q = [(f"Do I need permission to fly a drone near airports in {sname}?", f"At {nctl} of {sname}'s {len(L)} public-use airports, yes: they sit in Class B, C, D or surface Class E airspace, and flights there need FAA authorization ({laanc} have LAANC grids). The other {len(L) - nctl} are in Class G at the surface, where Part 107 operators need no airspace authorization but must not interfere with airport traffic.")]
        body = f"""<h1>Drone airspace at {e(sname)} airports</h1><p><b>{e(q[0][1])}</b></p>
{('<p>Cities: ' + ' · '.join(f'<a href="/tfr/drone-airspace-{st.lower()}-{slugify(c)}">{e(c)}</a>' for c in cities) + '</p>') if cities else ''}
<table>{head}<tbody>{summary_rows(L)}</tbody></table>
<h2>Questions</h2>{''.join(f'<h3>{e(x)}</h3><p>{e(y)}</p>' for x, y in q)}
<p>Other states: {' · '.join(f'<a href="/tfr/drone-airspace-{s2.lower()}">{e(STATES.get(s2, s2))}</a>' for s2 in sorted(by_state) if s2 != st)}</p>"""
        ld = {"@context": "https://schema.org", "@graph": [{"@type": "ItemList", "name": f"Public-use airports in {sname}", "numberOfItems": len(L)}, faq(q)]}
        page(out, f"drone-airspace-{st.lower()}", f"Drone airspace at {sname} airports: {nctl} of {len(L)} need FAA authorization", q[0][1][:155], body, ld, now, PRO)
        slugs.append(f"drone-airspace-{st.lower()}")
    print(f"{len(apts)} airport pages ({len(controlled)} in controlled airspace), {sum(1 for L in by_city.values() if len(L) >= 2)} city pages, {len(by_state)} state pages")
    return slugs, sorted(by_state)
