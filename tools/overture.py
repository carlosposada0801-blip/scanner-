"""Load map features for a bounding box from Overture Maps (open data on Amazon S3).

Overture is built largely from OpenStreetMap. This module returns features shaped like
OpenStreetMap/Overpass "way" elements ({"type": "way", "tags": {...}, "geometry": [{lat, lon}...]})
so build_map.py can treat both sources the same way.
"""

from __future__ import annotations

import os

RELEASE = "2026-12-16.0"
BUCKET = "overturemaps-us-west-2/release"

# Overture class -> OSM-style tags that build_map.area_kind() understands.
AREA_TAGS = {
    "park": {"leisure": "park"}, "playground": {"leisure": "playground"}, "garden": {"leisure": "garden"},
    "nature_reserve": {"leisure": "nature_reserve"}, "pitch": {"leisure": "pitch"},
    "golf_course": {"leisure": "golf_course"}, "recreation_ground": {"landuse": "recreation_ground"},
    "grass": {"landuse": "grass"}, "meadow": {"landuse": "meadow"}, "farmland": {"landuse": "farmland"},
    "forest": {"natural": "wood"}, "wood": {"natural": "wood"}, "scrub": {"natural": "scrub"},
    "shrub": {"natural": "scrub"}, "wetland": {"natural": "wetland"},
    "parking": {"amenity": "parking"}, "commercial": {"landuse": "commercial"},
    "retail": {"landuse": "retail"}, "industrial": {"landuse": "industrial"},
    "construction": {"landuse": "construction"}, "school": {"amenity": "school"},
    "sand": {"natural": "sand"}, "bare_rock": {"natural": "bare_rock"},
}
WATER_CLASSES = {"lake", "pond", "reservoir", "basin", "water", "lagoon", "river", "canal", "swimming_pool"}


def _read(s3, theme, type_, bbox, columns, cache_dir):
    import pyarrow.compute as pc
    import pyarrow.dataset as ds
    import pyarrow.parquet as pq

    s, w, n, e = bbox
    path = os.path.join(cache_dir, f"overture-{RELEASE}-{type_}-{s}_{w}_{n}_{e}.parquet")
    if os.path.exists(path):
        return pq.read_table(path)
    print(f"  downloading Overture {theme}/{type_}…")
    d = ds.dataset(f"{BUCKET}/{RELEASE}/theme={theme}/type={type_}", filesystem=s3, format="parquet")
    f = ((pc.field("bbox", "xmax") >= w) & (pc.field("bbox", "xmin") <= e)
         & (pc.field("bbox", "ymax") >= s) & (pc.field("bbox", "ymin") <= n))
    cols = [c for c in columns if c in d.schema.names]
    table = d.to_table(filter=f, columns=cols)
    os.makedirs(cache_dir, exist_ok=True)
    pq.write_table(table, path)
    return table


def _rings(geom):
    """Exterior rings of a (multi)polygon as lists of {lat, lon}."""
    polys = getattr(geom, "geoms", [geom])
    return [[{"lat": y, "lon": x} for x, y in p.exterior.coords] for p in polys if p.geom_type == "Polygon"]


def load(bbox, cache_dir):
    import pyarrow.fs as fs
    import shapely

    if "AWS_CA_BUNDLE" not in os.environ and os.environ.get("SSL_CERT_FILE"):
        os.environ["AWS_CA_BUNDLE"] = os.environ["SSL_CERT_FILE"]  # for networks behind a TLS proxy
    s3 = fs.S3FileSystem(anonymous=True, region="us-west-2")
    out = []

    def rows(theme, type_, columns):
        t = _read(s3, theme, type_, bbox, ["geometry", "names", "class", "subtype"] + columns, cache_dir)
        data = t.to_pydict()
        for i, wkb in enumerate(data["geometry"]):
            row = {k: data[k][i] for k in data if k != "geometry"}
            names = row.get("names") or {}
            row["name"] = names.get("primary") or ""
            yield shapely.from_wkb(wkb), row

    for geom, r in rows("transportation", "segment", []):
        if r.get("subtype") != "road" or geom.geom_type != "LineString":
            continue
        cls = r.get("class") or "road"
        tags = {"highway": "road" if cls == "unknown" else cls, "name": r["name"]}
        out.append({"type": "way", "tags": tags, "geometry": [{"lat": y, "lon": x} for x, y in geom.coords]})

    for geom, r in rows("buildings", "building", ["height", "num_floors"]):
        tags = {"building": "yes"}
        if r.get("height"):
            tags["height"] = str(r["height"])
        if r.get("num_floors"):
            tags["building:levels"] = str(r["num_floors"])
        for ring in _rings(geom):
            out.append({"type": "way", "tags": tags, "geometry": ring})

    for type_ in ("land_cover", "land", "land_use", "water"):
        for geom, r in rows("base", type_, []):
            cls = r.get("class") or r.get("subtype") or ""
            if type_ == "land_cover":
                cls = r.get("subtype") or ""
                if cls != "forest":  # satellite cover: only use it to find wooded areas
                    continue
            if type_ == "water":
                if cls not in WATER_CLASSES and r.get("subtype") not in ("lake", "pond", "reservoir"):
                    continue
                tags = {"natural": "water"}
            else:
                tags = dict(AREA_TAGS.get(cls, {}))
                if not tags:
                    continue
            if r["name"]:
                tags["name"] = r["name"]
            for ring in _rings(geom):
                out.append({"type": "way", "tags": tags, "geometry": ring})
    return out
