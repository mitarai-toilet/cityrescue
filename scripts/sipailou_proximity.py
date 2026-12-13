"""四牌楼教学情景的建筑外环与道路中心线近邻。

输入来自 A 的 WGS84 空间包（© OpenStreetMap contributors，ODbL 1.0）。
以大礼堂附近为原点，用局部等距圆柱投影估算平面距离，适用于校区尺度。
距离只描述图上邻近性，无法确定建筑入口、真实汇水方向和车辆准入。
"""
from math import cos, hypot, isfinite, radians


_METRES_PER_DEGREE = radians(1) * 6_371_008.8
_LONGITUDE_SCALE = _METRES_PER_DEGREE * cos(radians(32.058))


def _project(coordinates):
    return [((lon - 118.789) * _LONGITUDE_SCALE, (lat - 32.058) * _METRES_PER_DEGREE)
            for lon, lat, *_ in coordinates]


def _point_distance(point, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    x, y = point[0] - a[0], point[1] - a[1]
    length_sq = dx * dx + dy * dy
    if not length_sq:
        return hypot(x, y)
    t = min(1, max(0, (x * dx + y * dy) / length_sq))
    return hypot(x - t * dx, y - t * dy)


def _side(a, b, point):
    return (b[0] - a[0]) * (point[1] - a[1]) - (b[1] - a[1]) * (point[0] - a[0])


def _segment_distance(a, b, c, d):
    # 真交叉时四个端点都可能离另一条线段很远。相切或共线由端点投影处理。
    if _side(a, b, c) * _side(a, b, d) < 0 and _side(c, d, a) * _side(c, d, b) < 0:
        return 0.0
    return min(_point_distance(a, c, d), _point_distance(b, c, d),
               _point_distance(c, a, b), _point_distance(d, a, b))


def nearest_roads(spatial, eligible_ids, max_distance_m=20.0) -> dict[str, tuple[str, float]]:
    """返回范围内的最近道路与距离，未匹配建筑留给模型标记 unknown。

    使用每个多边形的外环及道路全部线段。相交或相距不足一毫米记为零，
    距离相同按道路 ID 取最小值。零距离可供人工核查，不能推断可达。
    """
    if not isfinite(max_distance_m) or max_distance_m < 0:
        raise ValueError("max_distance_m must be finite and nonnegative")
    segments = []
    for road in spatial["roads"]:
        if road["road_id"] in eligible_ids:
            line = _project(road["geometry"]["coordinates"])
            segments.extend((road["road_id"], a, b) for a, b in zip(line, line[1:]))

    matches = {}
    for building in spatial["buildings"]:
        geometry = building["geometry"]
        polygons = geometry["coordinates"]
        if geometry["type"] == "Polygon":
            polygons = [polygons]
        best = None
        for polygon in polygons:
            ring = _project(polygon[0])
            xs, ys = zip(*ring)
            # 先用扩张后的外环包围盒排除远处路段，再计算候选线段的精确平面距离。
            left, right = min(xs) - max_distance_m, max(xs) + max_distance_m
            bottom, top = min(ys) - max_distance_m, max(ys) + max_distance_m
            for road_id, a, b in segments:
                if (max(a[0], b[0]) < left or min(a[0], b[0]) > right
                        or max(a[1], b[1]) < bottom or min(a[1], b[1]) > top):
                    continue
                distance = min(_segment_distance(a, b, c, d) for c, d in zip(ring, ring[1:]))
                if distance <= max_distance_m:
                    candidate = (0.0 if distance < 0.001 else distance, road_id)
                    if best is None or candidate < best:
                        best = candidate
        if best is not None:
            matches[building["building_id"]] = (best[1], best[0])
    return matches
