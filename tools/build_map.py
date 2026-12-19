#!/usr/bin/env python3
"""Turn real map data for Lakeland Hills (Auburn, WA) into MapData.json for the Roblox game.

Sources:
  * Streets, buildings, parks, water: Overture Maps (open data on Amazon S3, built from
    OpenStreetMap) by default, or OpenStreetMap's Overpass API with --source osm.
  * Ground height: Terrarium elevation tiles (AWS open data, s3.amazonaws.com/elevation-tiles-prod).

Downloads are cached in tools/cache/, so re-running with new settings is fast and offline.

Usage:
  python3 tools/build_map.py                 # default area and scale
  python3 tools/build_map.py --studs-per-meter 2.5 --bbox 47.242,-122.235,47.270,-122.193
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import os
import random
import sys
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, "tools", "cache")
OUT = os.path.join(ROOT, "src", "ServerStorage", "MapData.json")

# south, west, north, east
# About 3 x 3 km around the center of the Lakeland Hills neighborhood.
DEFAULT_BBOX = (47.242, -122.235, 47.270, -122.193)

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
TILE_URL = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"
TILE_ZOOM = 14

# Road widths in meters by OSM highway type.
ROAD_WIDTHS = {
    "motorway": 14, "trunk": 12, "primary": 12, "secondary": 10, "tertiary": 9,
    "motorway_link": 7, "trunk_link": 7, "primary_link": 7, "secondary_link": 7, "tertiary_link": 7,
    "residential": 7, "unclassified": 7, "living_street": 6, "road": 7,
    "service": 4.5, "track": 3,
    "footway": 2, "path": 2, "cycleway": 2.5, "pedestrian": 4, "steps": 2, "bridleway": 2,
}
PATH_KINDS = {"footway", "path", "cycleway", "pedestrian", "steps", "bridleway", "track"}

# Ground material codes (must match MapBuilder.server.luau).
MAT_GRASS, MAT_WOODS, MAT_WATER, MAT_DIRT, MAT_PAVED, MAT_FIELD = "0", "1", "2", "3", "4", "5"
HEIGHT_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz-_"  # 64 symbols


def fetch(url: str, data: bytes | None = None) -> bytes:
    os.makedirs(CACHE, exist_ok=True)
    key = hashlib.sha1(url.encode() + (data or b"")).hexdigest()[:16]
    path = os.path.join(CACHE, key)
    if os.path.exists(path):
        with open(path, "rb") as f:
            return f.read()
    req = urllib.request.Request(url, data=data, headers={"User-Agent": "roblox-map-builder/1.0"})
    with urllib.request.urlopen(req, timeout=300) as resp:
        body = resp.read()
    with open(path, "wb") as f:
        f.write(body)
    return body


# ---------------------------------------------------------------- projection

class Projection:
    def __init__(self, bbox, spm):
        s, w, n, e = bbox
        self.lat0 = (s + n) / 2
        self.lon0 = (w + e) / 2
        self.spm = spm
        self.kx = 111320 * math.cos(math.radians(self.lat0)) * spm
        self.kz = 110540 * spm

    def xz(self, lat, lon):
        # Roblox: +X is east, -Z is north.
        return (lon - self.lon0) * self.kx, -(lat - self.lat0) * self.kz

    def latlon(self, x, z):
        return self.lat0 - z / self.kz, self.lon0 + x / self.kx


# ---------------------------------------------------------------- elevation

def tile_xy(lat, lon, z):
    n = 2 ** z
    x = (lon + 180) / 360 * n
    y = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n
    return x, y


class Elevation:
    def __init__(self):
        from PIL import Image  # pip install pillow
        self.Image = Image
        self.tiles = {}

    def _tile(self, tx, ty):
        if (tx, ty) not in self.tiles:
            raw = fetch(TILE_URL.format(z=TILE_ZOOM, x=tx, y=ty))
            self.tiles[(tx, ty)] = self.Image.open(io.BytesIO(raw)).convert("RGB").load()
        return self.tiles[(tx, ty)]

    def _px(self, gx, gy):
        tx, ty = gx // 256, gy // 256
        r, g, b = self._tile(tx, ty)[gx % 256, gy % 256]
        return r * 256 + g + b / 256 - 32768

    def meters(self, lat, lon):
        fx, fy = tile_xy(lat, lon, TILE_ZOOM)
        fx, fy = fx * 256 - 0.5, fy * 256 - 0.5
        x0, y0 = int(math.floor(fx)), int(math.floor(fy))
        ax, ay = fx - x0, fy - y0
        a = self._px(x0, y0) * (1 - ax) + self._px(x0 + 1, y0) * ax
        b = self._px(x0, y0 + 1) * (1 - ax) + self._px(x0 + 1, y0 + 1) * ax
        return a * (1 - ay) + b * ay


# ---------------------------------------------------------------- geometry helpers

def simplify(pts, tol):
    """Ramer-Douglas-Peucker."""
    if len(pts) < 3:
        return pts
    (x1, z1), (x2, z2) = pts[0], pts[-1]
    dx, dz = x2 - x1, z2 - z1
    L = math.hypot(dx, dz) or 1e-9
    best, idx = -1.0, 0
    for i in range(1, len(pts) - 1):
        px, pz = pts[i]
        d = abs(dz * (px - x1) - dx * (pz - z1)) / L
        if d > best:
            best, idx = d, i
    if best <= tol:
        return [pts[0], pts[-1]]
    return simplify(pts[: idx + 1], tol)[:-1] + simplify(pts[idx:], tol)


def convex_hull(pts):
    pts = sorted(set(pts))
    if len(pts) <= 2:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def min_area_rect(pts):
    """Smallest rotated rectangle around a footprint: (cx, cz, width, depth, angle_degrees)."""
    hull = convex_hull(pts)
    if len(hull) < 3:
        return None
    best = None
    for i in range(len(hull)):
        (x1, z1), (x2, z2) = hull[i], hull[(i + 1) % len(hull)]
        ang = math.atan2(z2 - z1, x2 - x1)
        c, s = math.cos(ang), math.sin(ang)
        us = [x * c + z * s for x, z in hull]
        vs = [-x * s + z * c for x, z in hull]
        area = (max(us) - min(us)) * (max(vs) - min(vs))
        if best is None or area < best[0]:
            best = (area, ang, min(us), max(us), min(vs), max(vs))
    _, ang, u0, u1, v0, v1 = best
    c, s = math.cos(ang), math.sin(ang)
    cu, cv = (u0 + u1) / 2, (v0 + v1) / 2
    return cu * c - cv * s, cu * s + cv * c, u1 - u0, v1 - v0, math.degrees(ang)


def point_in_poly(x, z, poly):
    inside = False
    j = len(poly) - 1
    for i in range(len(poly)):
        xi, zi = poly[i]
        xj, zj = poly[j]
        if (zi > z) != (zj > z) and x < (xj - xi) * (z - zi) / (zj - zi) + xi:
            inside = not inside
        j = i
    return inside


def centroid(poly):
    return sum(p[0] for p in poly) / len(poly), sum(p[1] for p in poly) / len(poly)


def stitch(segments):
    """Join a relation's outer ways into closed rings."""
    rings, segs = [], [list(s) for s in segments if len(s) >= 2]
    while segs:
        ring = segs.pop(0)
        changed = True
        while ring[0] != ring[-1] and changed:
            changed = False
            for i, s in enumerate(segs):
                if s[0] == ring[-1]:
                    ring += s[1:]
                elif s[-1] == ring[-1]:
                    ring += s[::-1][1:]
                elif s[-1] == ring[0]:
                    ring = s[:-1] + ring
                elif s[0] == ring[0]:
                    ring = s[::-1][:-1] + ring
                else:
                    continue
                segs.pop(i)
                changed = True
                break
        if len(ring) >= 4:
            rings.append(ring)
    return rings


# ---------------------------------------------------------------- main

def area_kind(tags):
    natural, landuse, leisure = tags.get("natural"), tags.get("landuse"), tags.get("leisure")
    if natural == "water" or landuse in ("reservoir", "basin") or tags.get("water"):
        return MAT_WATER
    if natural in ("wood", "scrub", "wetland") or landuse == "forest":
        return MAT_WOODS
    if leisure in ("pitch", "golf_course") or landuse in ("meadow", "farmland", "recreation_ground"):
        return MAT_FIELD
    if leisure in ("park", "playground", "garden", "nature_reserve") or landuse in ("grass", "village_green"):
        return MAT_GRASS
    if tags.get("amenity") == "parking" or landuse in ("commercial", "retail", "industrial"):
        return MAT_PAVED
    if landuse in ("construction", "brownfield", "quarry") or natural in ("sand", "bare_rock"):
        return MAT_DIRT
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bbox", default=",".join(map(str, DEFAULT_BBOX)), help="south,west,north,east")
    ap.add_argument("--studs-per-meter", type=float, default=2.0)
    ap.add_argument("--cell", type=float, default=16, help="terrain grid size in studs")
    ap.add_argument("--max-trees", type=int, default=4000)
    ap.add_argument("--source", choices=["overture", "osm"], default="overture")
    args = ap.parse_args()

    bbox = tuple(float(v) for v in args.bbox.split(","))
    s, w, n, e = bbox
    proj = Projection(bbox, args.studs_per_meter)
    spm = args.studs_per_meter

    print(f"Loading map data from {args.source}…", file=sys.stderr)
    if args.source == "overture":
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import overture
        elements = overture.load(bbox, CACHE)
    else:
        elements = load_osm(bbox)
    convert(args, bbox, proj, elements)


def load_osm(bbox):
    s, w, n, e = bbox
    b = f"{s},{w},{n},{e}"
    query = f"""[out:json][timeout:180];
(
  way["highway"]({b});
  way["building"]({b});
  way["landuse"]({b});
  way["leisure"]({b});
  way["natural"]({b});
  way["amenity"~"^(parking|school)$"]({b});
  relation["natural"="water"]({b});
  relation["landuse"]({b});
  relation["leisure"]({b});
);
out geom;"""
    return json.loads(fetch(OVERPASS_URL, urllib.parse.urlencode({"data": query}).encode()))["elements"]


def convert(args, bbox, proj, elements):
    s, w, n, e = bbox
    spm = args.studs_per_meter
    roads, buildings, areas, places = [], [], [], []
    for el in elements:
        tags = el.get("tags", {})
        if el["type"] == "way":
            geom = [proj.xz(p["lat"], p["lon"]) for p in el.get("geometry", [])]
            rings = [geom]
        else:
            outers = [[proj.xz(p["lat"], p["lon"]) for p in m.get("geometry", [])]
                      for m in el.get("members", []) if m.get("role") == "outer"]
            rings = stitch(outers)
            geom = None
        hw = tags.get("highway")
        if hw and geom and hw in ROAD_WIDTHS and tags.get("area") != "yes":
            pts = simplify(geom, 0.6 * spm)
            roads.append({
                "name": tags.get("name", ""),
                "kind": "path" if hw in PATH_KINDS else "road",
                "width": round(ROAD_WIDTHS[hw] * spm, 1),
                "pts": [[round(x, 1), round(z, 1)] for x, z in pts],
            })
            continue
        if "building" in tags and geom and len(geom) >= 4:
            r = min_area_rect(geom)
            if not r or r[2] < 1 or r[3] < 1:
                continue
            try:
                h = float(str(tags.get("height", "")).replace("m", "").strip())
            except ValueError:
                levels = tags.get("building:levels")
                h = float(levels) * 3.2 if levels and levels.replace(".", "").isdigit() else 7.0
            cx, cz, bw, bd, ang = r
            buildings.append([round(cx, 1), round(cz, 1), round(bw, 1), round(bd, 1), round(ang, 1), round(h * spm, 1)])
            continue
        kind = area_kind(tags)
        for ring in rings:
            if len(ring) >= 4 and ring[0] == ring[-1]:
                if kind is not None:
                    areas.append((kind, ring))
                name = tags.get("name")
                if name and (tags.get("leisure") == "park" or tags.get("amenity") == "school"):
                    cx, cz = centroid(ring)
                    places.append({"name": name, "x": round(cx, 1), "z": round(cz, 1)})

    # Terrain grid (cell centers), covering the whole box.
    x_min, z_max = proj.xz(s, w)
    x_max, z_min = proj.xz(n, e)
    cell = args.cell
    cols = int((x_max - x_min) // cell) + 1
    rows = int((z_max - z_min) // cell) + 1

    print(f"Sampling elevation for {cols}x{rows} cells…", file=sys.stderr)
    elev = Elevation()
    meters = []
    for r in range(rows):
        for c in range(cols):
            lat, lon = proj.latlon(x_min + c * cell, z_min + r * cell)
            meters.append(elev.meters(lat, lon))
    base_m = min(meters)
    heights_studs = [(m - base_m) * spm for m in meters]

    print(f"Painting ground for {len(areas)} areas…", file=sys.stderr)
    mats = [MAT_GRASS] * (cols * rows)
    # Paint big areas first so smaller ones (a park inside a residential zone) win.
    for kind, ring in sorted(areas, key=lambda a: -abs(sum(
            a[1][i][0] * a[1][i + 1][1] - a[1][i + 1][0] * a[1][i][1] for i in range(len(a[1]) - 1)))):
        xs, zs = [p[0] for p in ring], [p[1] for p in ring]
        c0, c1 = max(0, int((min(xs) - x_min) // cell)), min(cols - 1, int((max(xs) - x_min) // cell) + 1)
        r0, r1 = max(0, int((min(zs) - z_min) // cell)), min(rows - 1, int((max(zs) - z_min) // cell) + 1)
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                if point_in_poly(x_min + c * cell, z_min + r * cell, ring):
                    mats[r * cols + c] = kind

    # Satellite forest cover is coarse: keep woods (and trees) out of streets and yards.
    developed = bytearray(cols * rows)

    def mark(x, z, radius):
        c0, r0 = int(round((x - x_min) / cell)), int(round((z - z_min) / cell))
        for r in range(max(0, r0 - radius), min(rows, r0 + radius + 1)):
            for c in range(max(0, c0 - radius), min(cols, c0 + radius + 1)):
                developed[r * cols + c] = 1

    for road in roads:
        pts = road["pts"]
        for (ax, az), (bx, bz) in zip(pts, pts[1:]):
            steps = max(1, int(math.hypot(bx - ax, bz - az) / (cell / 2)))
            for k in range(steps + 1):
                mark(ax + (bx - ax) * k / steps, az + (bz - az) * k / steps, 1)
    for bx, bz, *_ in buildings:
        mark(bx, bz, 2)
    for i, m in enumerate(mats):
        if m == MAT_WOODS and developed[i]:
            mats[i] = MAT_GRASS

    # Encode heights in half-stud steps, two base-64 symbols each (max 2047.5 studs).
    enc = []
    for h in heights_studs:
        v = max(0, min(4095, int(round(h * 2))))
        enc.append(HEIGHT_ALPHABET[v // 64] + HEIGHT_ALPHABET[v % 64])

    # Pacific Northwest woods: scatter evergreens in wooded cells, away from roads.
    rng = random.Random(7)
    woods = [i for i, m in enumerate(mats) if m == MAT_WOODS]
    rng.shuffle(woods)
    trees = []
    for i in woods[: args.max_trees]:
        r, c = divmod(i, cols)
        trees.append([round(x_min + c * cell + rng.uniform(-cell / 2, cell / 2), 1),
                      round(z_min + r * cell + rng.uniform(-cell / 2, cell / 2), 1),
                      round(rng.uniform(0.8, 1.4), 2)])

    data = {
        "meta": {"bbox": list(bbox), "studsPerMeter": spm, "baseElevationMeters": round(base_m, 1),
                 "source": "© OpenStreetMap contributors (ODbL); elevation: Terrarium tiles (AWS Open Data)"},
        "terrain": {"x0": round(x_min, 1), "z0": round(z_min, 1), "cell": cell, "cols": cols, "rows": rows,
                    "heights": "".join(enc), "materials": "".join(mats)},
        "roads": roads,
        "buildings": buildings,
        "places": places,
        "trees": trees,
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as f:
        json.dump(data, f, separators=(",", ":"))
    named = sorted({r["name"] for r in roads if r["name"]})
    print(f"Wrote {OUT}: {len(roads)} roads ({len(named)} named), {len(buildings)} buildings, "
          f"{len(places)} places, {len(trees)} trees, elevation {base_m:.0f}–{max(meters):.0f} m",
          file=sys.stderr)


if __name__ == "__main__":
    main()
