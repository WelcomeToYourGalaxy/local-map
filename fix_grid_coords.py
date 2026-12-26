#!/usr/bin/env python3
"""
fix_grid_coords.py -- one-off repair of rows in projects.json.gz whose location
was saved in map-grid metres or feet instead of degrees.

Why this exists: harvest_projects.py now converts these at the source (see its
"grid-fix" notes), but rows saved by earlier runs stay in the file until their
feed is read again. This converts the saved rows in place.

Nothing is guessed. Each rule below names one dataset and the coordinate system
that dataset's own file or service declares (checked 26 December 2026):

  Ireland, "Planning Application Points"           GeoJSON crs EPSG:3857
  Ireland, three Roscommon County Council files     GeoJSON crs EPSG:2157 (ITM)
  Montreal, "Programmes particuliers d'urbanisme"   GeoJSON crs EPSG:32188 (MTM zone 8)
  Angers, base adresse locale                       x, y are Lambert-93 (EPSG:2154);
                                                    the same rows carry long, lat and
                                                    the two agree to 7 decimals
  Eure-et-Loir, rpls                                its own "epsg" column says 2154
  Seattle, residential permits (services.arcgis.com) layer system EPSG:2926; its
                                                    LATITUDE / LONGITUDE columns hold
                                                    state-plane feet (within 2 m of
                                                    the feature's geometry)
  Morgantown WV, demolition permits (ArcGIS Hub)    layer system 102100 (Web Mercator)
  Global Energy Monitor, four Russian fields        latitude and longitude swapped

A converted point is kept only if it lands inside the box given for its dataset.
Rows that match no rule are left exactly as they are.

USAGE
  python3 fix_grid_coords.py            # report only
  python3 fix_grid_coords.py --write    # rewrite projects.json.gz
Needs: pip install pyproj
"""
import gzip
import json
import sys
from collections import Counter

import pyproj

GZ = "projects.json.gz"

# (label, test(row), system or "swap", box = (south, west, north, east))
RULES = [
    ("Ireland, Planning Application Points",
     lambda p: p.get("source") == "ckan_ie"
     and (p.get("desc") or "").endswith("\u00b7 Planning Application Points."),
     "EPSG:3857", (51.3, -10.8, 55.5, -5.3)),
    ("Ireland, Roscommon files",
     lambda p: p.get("source") == "ckan_ie" and "Roscommon" in (p.get("desc") or ""),
     "EPSG:2157", (53.2, -8.9, 54.2, -7.7)),
    ("Montreal, special urban planning programs",
     lambda p: p.get("source") == "ckan_ca"
     and "Special urban planning programs" in (p.get("desc") or ""),
     "EPSG:32188", (45.38, -74.0, 45.72, -73.45)),
    ("Angers, base adresse locale",
     lambda p: p.get("source") == "ods_fr" and p.get("url") == "https://data.angers.fr"
     and "bal_244900015" in (p.get("desc") or ""),
     "EPSG:2154", (47.2, -0.95, 47.75, -0.15)),
    ("Eure-et-Loir, rpls",
     lambda p: p.get("source") == "ods_fr" and p.get("url") == "https://data.eurelien.fr"
     and "rpls" in (p.get("desc") or ""),
     "EPSG:2154", (47.9, 0.7, 48.95, 2.0)),
    ("Seattle, residential permits",
     lambda p: p.get("source") == "arcgis_discovered:services.arcgis.com"
     and (p.get("name") or "").startswith("Residential Building Permits Issued and Final"),
     "EPSG:2926", (47.48, -122.46, 47.75, -122.22)),
    ("Morgantown WV, demolition permits",
     lambda p: p.get("source") == "arcgis_hub"
     and (p.get("url") or "").endswith("3de726f1a2b34a89a6e61d3b7df4f4a5_29"),
     "EPSG:3857", (39.55, -80.05, 39.70, -79.88)),
    ("Global Energy Monitor, Russia (swapped)",
     lambda p: str(p.get("source") or "").startswith("gem_") and p.get("state") == "Russia",
     "swap", (41.0, 19.0, 82.0, 180.0)),
]


def bad(p):
    la, lo = p.get("lat"), p.get("lng")
    return la is None or lo is None or abs(la) > 90 or abs(lo) > 180


def main():
    write = "--write" in sys.argv
    with gzip.open(GZ, "rt", encoding="utf-8") as f:
        data = json.load(f)
    rows = data["projects"] if isinstance(data, dict) else data
    tf = {}
    fixed, outside, nomatch = Counter(), Counter(), Counter()
    for p in rows:
        if not bad(p):
            continue
        for label, test, system, box in RULES:
            if not test(p):
                continue
            if system == "swap":
                lat, lng = p["lng"], p["lat"]
            else:
                if system not in tf:
                    tf[system] = pyproj.Transformer.from_crs(system, "EPSG:4326", always_xy=True)
                # the harvester stored northing as "lat" and easting as "lng"
                lng, lat = tf[system].transform(p["lng"], p["lat"])
            s, w, n, e = box
            if s <= lat <= n and w <= lng <= e:
                p["lat"], p["lng"] = round(lat, 5), round(lng, 5)
                fixed[label] += 1
            else:
                outside[label] += 1
            break
        else:
            nomatch[str(p.get("source"))] += 1
    print("converted:")
    for k, v in fixed.items():
        print("  %5d  %s" % (v, k))
    print("  %5d  in all" % sum(fixed.values()))
    if outside:
        print("landed outside its box, left as it was:", dict(outside))
    if nomatch:
        print("no rule, left as it was:", dict(nomatch))
    print("still out of range:", sum(1 for p in rows if bad(p)))
    if write:
        with gzip.open(GZ, "wt", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        print("wrote", GZ)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
