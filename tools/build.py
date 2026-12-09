#!/usr/bin/env python3
"""
History of Borders Atlas: data build.

Turns the Cliopatria GeoJSON (Seshat Global History Databank) into:
  dist/borders.pmtiles   vector tiles: polities, labels, land, lakes, rivers
  dist/index.json        one record per polity (names, links, dates, area history)

Requires: Python 3.10+, shapely (pip install shapely), tippecanoe (brew install tippecanoe)
Usage:    python3 tools/build.py            (downloads sources into tools/cache/)
          python3 tools/build.py --source /path/to/cliopatria.geojson
"""
import argparse, hashlib, json, os, shutil, subprocess, sys, urllib.request, zipfile
from collections import defaultdict
from pathlib import Path

from shapely.geometry import shape, mapping
from shapely.ops import polylabel
from shapely import STRtree

HERE = Path(__file__).resolve().parent
CACHE = HERE / "cache"
DIST = HERE / "dist"

CLIO_ZIP = "https://github.com/Seshat-Global-History-Databank/cliopatria/raw/main/cliopatria.geojson.zip"
NE = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/"
NE_LAYERS = {"land": "ne_50m_land", "lakes": "ne_50m_lakes", "rivers": "ne_50m_rivers_lake_centerlines"}


def fetch(url, dest):
    if dest.exists():
        return dest
    print(f"  downloading {url}")
    tmp = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(url) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f)
    tmp.rename(dest)
    return dest


def load_cliopatria(source):
    if source:
        p = Path(source)
    else:
        z = fetch(CLIO_ZIP, CACHE / "cliopatria.geojson.zip")
        p = CACHE / "cliopatria.geojson"
        if not p.exists():
            with zipfile.ZipFile(z) as zf:
                name = next(n for n in zf.namelist() if n.endswith(".geojson"))
                with zf.open(name) as src, open(p, "wb") as dst:
                    shutil.copyfileobj(src, dst)
    print(f"  reading {p}")
    with open(p) as f:
        return json.load(f)["features"]


def display_name(name):
    return name.strip("()").strip() if name.startswith("(") else name


PALETTE = ["#d4a373", "#c97b7b", "#88b08f", "#8ea7cf", "#d8c26a", "#a98fc4",
           "#6fa9a6", "#e0a17f", "#b5b86a", "#c48fae", "#9bc1d9", "#b39070"]


def assign_colors(feats, geoms, keys):
    """Greedy map coloring: polities that touch while they coexist get different colors.
    keys[i] is the color key of feature i (its empire if it is a member, else itself).
    Bigger polities pick first, so the great empires get the most stable colors."""
    tree = STRtree(geoms)
    years = [(f["properties"]["FromYear"], f["properties"]["ToYear"]) for f in feats]
    nbrs = defaultdict(set)
    for i, g in enumerate(geoms):
        for j in tree.query(g.buffer(0.3)):
            j = int(j)
            if j <= i or keys[i] == keys[j]:
                continue
            if years[i][0] > years[j][1] or years[j][0] > years[i][1]:
                continue
            if g.distance(geoms[j]) < 0.3:
                nbrs[keys[i]].add(keys[j]); nbrs[keys[j]].add(keys[i])
    size = defaultdict(float)
    for f, k in zip(feats, keys):
        size[k] = max(size[k], f["properties"]["Area"] or 0)
    color, used = {}, defaultdict(int)
    for k in sorted(set(keys), key=lambda k: (-size[k], k)):
        taken = {color[n] for n in nbrs[k] if n in color}
        free = [c for c in PALETTE if c not in taken] or PALETTE
        # least used free color, tie broken by a hash so results are stable
        h = int(hashlib.md5(k.encode()).hexdigest(), 16)
        c = min(free, key=lambda c: (used[c], (PALETTE.index(c) + h) % len(PALETTE)))
        color[k] = c; used[c] += 1
    return color


def label_minzoom(area_km2):
    # bigger polities get labels at lower zooms; collisions sort out the rest
    for z, a in ((1, 1_500_000), (2, 400_000), (3, 100_000), (4, 25_000), (5, 6_000)):
        if area_km2 >= a:
            return z
    return 6


def label_point(geom):
    poly = max(getattr(geom, "geoms", [geom]), key=lambda g: g.area)
    try:
        return polylabel(poly, tolerance=0.05)
    except Exception:
        return poly.representative_point()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", help="path to an unzipped cliopatria.geojson (default: download)")
    ap.add_argument("--maxzoom", type=int, default=7)
    args = ap.parse_args()

    if not shutil.which("tippecanoe"):
        sys.exit("tippecanoe not found. Install it with: brew install tippecanoe")

    CACHE.mkdir(exist_ok=True)
    DIST.mkdir(exist_ok=True)
    work = CACHE / "work"
    work.mkdir(exist_ok=True)

    print("1/4 Loading Cliopatria")
    feats = [f for f in load_cliopatria(args.source) if f.get("geometry")]

    # One id per polity name, sorted so ids are stable for a given release
    names = sorted({f["properties"]["Name"] for f in feats})
    pid = {n: i for i, n in enumerate(names)}

    print("2/4 Coloring and writing tile inputs")
    first_parent = lambda p: (p.get("MemberOf") or "").split(";")[0].strip()
    keys = [first_parent(f["properties"]) or f["properties"]["Name"] for f in feats]
    # buffer(0) repairs overlapping or self-intersecting parts, which break click hit-testing
    geoms = [shape(f["geometry"]).buffer(0) for f in feats]
    colors = assign_colors(feats, geoms, keys)
    rows = defaultdict(list)
    meta = {}
    with open(work / "polities.ndjson", "w") as fp, open(work / "labels.ndjson", "w") as fl:
        for f, geom, key in zip(feats, geoms, keys):
            p = f["properties"]
            name = p["Name"]
            parent = first_parent(p)
            if p["Type"] == "RELATION":
                kind = "rel"
            elif p.get("Components"):
                kind = "group"
            else:
                kind = "leaf"
            # members wear their empire's color so the whole empire reads as one
            color = colors[key]
            a = round(p["Area"] or 0)
            props = {"id": pid[name], "f": p["FromYear"], "t": p["ToYear"], "k": kind, "c": color}
            if parent in pid:
                props["p"] = pid[parent]
            fp.write(json.dumps({"type": "Feature", "properties": props, "geometry": mapping(geom)}) + "\n")

            # skip relations, and members named like their empire (its label already covers them)
            if kind != "rel" and not (parent and display_name(parent) == display_name(name)):
                pt = label_point(geom)
                lp = {"id": pid[name], "f": p["FromYear"], "t": p["ToYear"], "k": kind,
                      "n": display_name(name), "a": a, "sub": 1 if parent else 0}
                fl.write(json.dumps({"type": "Feature", "properties": lp,
                                     "tippecanoe": {"minzoom": label_minzoom(a)},
                                     "geometry": mapping(pt)}) + "\n")

            b = geom.bounds
            rows[name].append([p["FromYear"], p["ToYear"], a, [round(v, 2) for v in b], pid.get(parent, -1)])
            m = meta.setdefault(name, {"k": kind, "w": p.get("Wikipedia") or "", "q": p.get("Wikidata") or "",
                                       "s": set(), "parents": set(), "comp": set(), "c": color})
            if p.get("SeshatID"):
                m["s"].update(x for x in p["SeshatID"].split(";") if x)
            if parent:
                m["parents"].add(parent)
            if p.get("Components"):
                m["comp"].update(x for x in p["Components"].split(";") if x)

    print("3/4 Writing index.json")
    index = []
    for name in names:
        r = sorted(rows[name])
        m = meta[name]
        peak = max(r, key=lambda x: x[2])
        index.append({
            "id": pid[name], "n": display_name(name), "raw": name, "k": m["k"], "c": m["c"],
            "w": m["w"], "q": m["q"], "s": sorted(m["s"]),
            "f": r[0][0], "t": max(x[1] for x in r),
            "parents": [pid[x] for x in sorted(m["parents"]) if x in pid],
            "comp": [pid[x] for x in sorted(m["comp"]) if x in pid],
            "peak": {"f": peak[0], "t": peak[1], "a": peak[2], "b": peak[3]},
            "rows": [[x[0], x[1], x[2], x[4]] for x in r],  # from, to, km2, parent id or -1
        })
    with open(DIST / "index.json", "w") as f:
        json.dump({"source": "Cliopatria (Seshat Global History Databank), CC BY 4.0",
                   "polities": index}, f, separators=(",", ":"), ensure_ascii=False)

    print("4/4 Running tippecanoe")
    for layer, stem in NE_LAYERS.items():
        fetch(NE + stem + ".geojson", CACHE / f"{stem}.geojson")
    out = DIST / "borders.pmtiles"
    if out.exists():
        out.unlink()
    cmd = ["tippecanoe", "-o", str(out), "-Z0", f"-z{args.maxzoom}",
           "--no-feature-limit", "--no-tile-size-limit", "-r1",
           "--simplification=4", "--quiet",
           "-n", "History of Borders", "-A", "Cliopatria (Seshat) CC BY 4.0; Natural Earth",
           "-L", json.dumps({"layer": "polities", "file": str(work / "polities.ndjson")}),
           "-L", json.dumps({"layer": "labels", "file": str(work / "labels.ndjson")})]
    for layer, stem in NE_LAYERS.items():
        cmd += ["-L", json.dumps({"layer": layer, "file": str(CACHE / f"{stem}.geojson")})]
    subprocess.run(cmd, check=True)

    for f in (out, DIST / "index.json"):
        print(f"  {f.relative_to(HERE.parent)}  {f.stat().st_size / 1e6:.1f} MB")
    print(f"Done: {len(names)} polities, {len(feats)} rows")


if __name__ == "__main__":
    main()
