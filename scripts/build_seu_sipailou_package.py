# -*- coding: utf-8 -*-
"""构建东南大学四牌楼校区 v0.1 契约空间数据包。

输入
  --strict-dir : 拓扑修复版数据目录（zip 内的 nodes/roads_topology_strict.geojson）
  --buildings-raw : Overpass 建筑原始响应 JSON（way/relation, out geom）
  --boundary   : 校区边界环 GeoJSON（来自 OSM relation「东南大学(四牌楼校区)」）
  --out        : 输出目录（默认 data/campuses/seu_sipailou）

规则（对应任务清单第一阶段）
  1. 不重新采集、不重新编号：节点/道路的 ID、坐标、length_m、speed_kmh、
     one_way、data_origin 与拓扑修复版逐字节一致。
  2. nodes.geojson / roads.geojson 只保留冻结 Schema 声明的属性；
     OSM 属性与拓扑辅助字段全部迁入 side_tables/ 旁表，按原 ID 关联。
  3. buildings.geojson 使用真实 OSM 建筑轮廓（校区边界环内），
     Schema 未声明的高度推算信息同样只进旁表。
"""
import argparse
import csv
import json
import math
import shutil
from pathlib import Path

EARTH_R = 6371008.8


def hav(lon1, lat1, lon2, lat2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 2 * EARTH_R * math.asin(math.sqrt(a))


def ring_area(ring):
    s = 0.0
    for i in range(len(ring) - 1):
        s += ring[i][0] * ring[i + 1][1] - ring[i + 1][0] * ring[i][1]
    return abs(s) / 2


def inside(pt, rings):
    x, y = pt
    c = False
    for ring in rings:
        n = len(ring)
        j = n - 1
        for i in range(n):
            xi, yi = ring[i]
            xj, yj = ring[j]
            if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / ((yj - yi) + 1e-18) + xi):
                c = not c
            j = i
    return c


def centroid_of_ring(ring):
    pts = ring[:-1] if ring[0] == ring[-1] else ring
    return (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--strict-dir", required=True)
    ap.add_argument("--buildings-raw", required=True)
    ap.add_argument("--boundary", required=True)
    ap.add_argument("--out", default="data/campuses/seu_sipailou")
    args = ap.parse_args()

    strict = Path(args.strict_dir)
    out = Path(args.out)
    side = out / "side_tables"
    src = out / "source"
    for d in (out, side, src):
        d.mkdir(parents=True, exist_ok=True)

    # ---------- 1. 节点：只留 node_id + position ----------
    nodes_doc = json.loads((strict / "nodes_topology_strict.geojson").read_text(encoding="utf-8-sig"))
    out_nodes = []
    node_side_rows = []
    for f in nodes_doc["features"]:
        p = f["properties"]
        out_nodes.append({
            "type": "Feature",
            "properties": {"node_id": p["node_id"]},
            "geometry": f["geometry"],
        })
        node_side_rows.append({
            "node_id": p["node_id"],
            "osm_node_id": p["osm_node_id"],
            "data_origin": p["data_origin"],
        })
    json.dump({"type": "FeatureCollection", "features": out_nodes},
              (out / "nodes.geojson").open("w", encoding="utf-8"), ensure_ascii=False, indent=1)

    # ---------- 2. 道路：保留 Schema 声明字段，其余进旁表 ----------
    roads_doc = json.loads((strict / "roads_topology_strict.geojson").read_text(encoding="utf-8-sig"))
    schema_road_fields = ["road_id", "from_node", "to_node", "length_m",
                          "speed_kmh", "one_way", "data_origin"]
    side_road_fields = ["osm_way_id", "name", "highway", "surface", "access",
                        "source_road_id", "topology_method",
                        "topology_verified_osm_node_id",
                        "osm_from_node_id", "osm_to_node_id"]
    out_roads, road_side_rows = [], []
    for f in roads_doc["features"]:
        p = f["properties"]
        rec = {"type": "Feature",
               "properties": {k: p[k] for k in schema_road_fields},
               "geometry": f["geometry"]}
        out_roads.append(rec)
        row = {"road_id": p["road_id"],
               "access_review_status": "待现场核查" if p.get("access") else "",
               "access_review_note": ""}
        row.update({k: p.get(k, "") for k in side_road_fields})
        road_side_rows.append(row)
    json.dump({"type": "FeatureCollection", "features": out_roads},
              (out / "roads.geojson").open("w", encoding="utf-8"), ensure_ascii=False, indent=1)

    # 构建期硬校验：端点引用与坐标必须与节点完全一致（后端 load_campus 同款检查）
    node_pos = {f["properties"]["node_id"]: f["geometry"]["coordinates"] for f in out_nodes}
    for f in out_roads:
        p = f["properties"]
        assert p["from_node"] in node_pos and p["to_node"] in node_pos, "悬空端点: %s" % p["road_id"]
        c = f["geometry"]["coordinates"]
        assert c[0] == node_pos[p["from_node"]] and c[-1] == node_pos[p["to_node"]], \
            "端点坐标不一致: %s" % p["road_id"]
        assert isinstance(p["one_way"], bool) and p["length_m"] > 0 and p["speed_kmh"] > 0, \
            "字段类型非法: %s" % p["road_id"]

    # ---------- 3. 建筑：真实 OSM 轮廓，校区边界环内 ----------
    rings = []
    bnd = json.loads(Path(args.boundary).read_text(encoding="utf-8-sig"))
    for f in bnd["features"]:
        if f["properties"].get("name") != "东南大学(四牌楼校区)":
            continue
        g = f["geometry"]
        polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
        for poly in polys:
            rings.append(poly[0])
    assert len(rings) == 5, "预期 5 个校区外环，实际 %d" % len(rings)
    # 边界环本身作为可复现的源数据存档
    shutil.copy(Path(args.boundary), src / "campus_boundary_rings.geojson")
    shutil.copy(Path(args.buildings_raw), src / "overpass_buildings_raw_2026-12-07.json")

    def close_ring(coords):
        if len(coords) < 3:  # 退化：单点/两点无法构成面
            return None
        return coords if coords[0] == coords[-1] else coords + [coords[0]]

    def ring_of_geom(g):
        if g["type"] == "Polygon":
            return [g["coordinates"][0]]
        if g["type"] == "MultiPolygon":
            return [p[0] for p in g["coordinates"]]
        return None

    raw = json.loads(Path(args.buildings_raw).read_text(encoding="utf-8-sig"))
    cands = []
    seen_cent = []
    for el in raw.get("elements", []):
        tags = el.get("tags", {})
        if "building" not in tags and tags.get("building:part") is None:
            continue
        if el["type"] == "way" and el.get("geometry"):
            coords = [[q["lon"], q["lat"]] for q in el["geometry"]]
            if len(coords) < 3:  # 退化要素（如标注在单点上的 building tag）
                continue
            coords = close_ring(coords)
            geom = {"type": "Polygon", "coordinates": [coords]}
        elif el["type"] == "relation":
            outers = []
            for m in el.get("members", []):
                if m.get("role") == "outer" and m.get("geometry"):
                    r = close_ring([[q["lon"], q["lat"]] for q in m["geometry"]])
                    if r:
                        outers.append(r)
            if not outers:
                continue
            geom = ({"type": "Polygon", "coordinates": [outers[0]]} if len(outers) == 1
                    else {"type": "MultiPolygon", "coordinates": [[r] for r in outers]})
        else:
            continue
        ring = geom["coordinates"][0]
        if ring is None or len(ring) < 4:
            continue
        cx, cy = centroid_of_ring(ring)
        if not inside((cx, cy), rings):
            continue
        key = (round(cx, 5), round(cy, 5))
        if key in seen_cent:  # way 与 relation 重复表达同一建筑
            continue
        seen_cent.append(key)
        cands.append({"el_id": el.get("id"), "tags": tags, "geom": geom,
                      "centroid": (cx, cy), "ring": ring})

    cands.sort(key=lambda c: (c["centroid"][1], c["centroid"][0]))
    out_blds, bld_side_rows = [], []
    for i, c in enumerate(cands, 1):
        bid = "SEU-SPL-B%05d" % i
        tags = c["tags"]
        name = tags.get("name") or "未命名建筑"
        height, hsrc, hest = None, "none", False
        if tags.get("height"):
            try:
                h = float(str(tags["height"]).split(";")[0])
                if h > 0:
                    height, hsrc, hest = h, "osm_height", False
            except ValueError:
                pass
        if height is None and tags.get("building:levels"):
            try:
                lv = float(tags["building:levels"])
                if lv > 0:
                    height, hsrc, hest = lv * 3.2, "osm_levels_x_3_2", True
            except ValueError:
                pass
        out_blds.append({"type": "Feature",
                         "properties": {"building_id": bid, "name": name,
                                        "data_origin": "real", "height_m": height},
                         "geometry": c["geom"]})
        bld_side_rows.append({
            "building_id": bid,
            "osm_id": c["el_id"],
            "osm_type": "way" if "way" in str(c["el_id"]) or isinstance(c["el_id"], int) else "relation",
            "osm_name": tags.get("name", ""),
            "building": tags.get("building", ""),
            "height_source": hsrc,
            "height_estimated": 1 if hest else 0,
            "height_m_value": "" if height is None else round(height, 2),
            "verified_on_site": 0,
            "osm_tags_json": json.dumps(tags, ensure_ascii=False),
        })
    json.dump({"type": "FeatureCollection", "features": out_blds},
              (out / "buildings.geojson").open("w", encoding="utf-8"), ensure_ascii=False, indent=1)

    # ---------- 4. campus.json ----------
    campus = {
        "campus_id": "SEU-SPL-01",
        "name": "东南大学四牌楼校区",
        "coordinate_system": "WGS84",
        "data_origin": "real",
        "data_source": "OpenStreetMap / Overpass API（道路与节点抓取时间 2026-11-25T06:07:15Z；建筑轮廓抓取时间 2026-12-07），ODbL 1.0，© OpenStreetMap contributors",
        "verified": False,
    }
    (out / "campus.json").write_text(json.dumps(campus, ensure_ascii=False, indent=1),
                                     encoding="utf-8")

    # ---------- 5. 旁表 ----------
    with (side / "nodes_osm_attributes.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["node_id", "osm_node_id", "data_origin"])
        w.writeheader()
        w.writerows(node_side_rows)

    road_cols = (["road_id", "access_review_status", "access_review_note"]
                 + side_road_fields)
    with (side / "roads_osm_topology_attributes.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=road_cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(road_side_rows)

    with (side / "buildings_osm_attributes.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(bld_side_rows[0].keys()))
        w.writeheader()
        w.writerows(bld_side_rows)

    print("节点 %d / 道路 %d / 建筑 %d" % (len(out_nodes), len(out_roads), len(out_blds)))
    print("命名建筑 %d，未命名 %d" % (
        sum(1 for f in out_blds if f["properties"]["name"] != "未命名建筑"),
        sum(1 for f in out_blds if f["properties"]["name"] == "未命名建筑")))
    print("有高度标签 %d，层数推算 %d，无高度 %d" % (
        sum(1 for r in bld_side_rows if r["height_source"] == "osm_height"),
        sum(1 for r in bld_side_rows if r["height_source"] == "osm_levels_x_3_2"),
        sum(1 for r in bld_side_rows if r["height_source"] == "none")))
    print("输出目录:", out)


if __name__ == "__main__":
    main()
