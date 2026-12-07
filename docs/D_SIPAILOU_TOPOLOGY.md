# D03 四牌楼路网层级与调度拓扑核验

核验对象为 A 的四牌楼正式包 `SEU-SPL-01` 和同一批道路的原始 Overpass 快照（2026-11-25T06:07:15Z）。以 `road_id` 关联道路旁表，再以 `osm_way_id` 关联原始 way。正式包旁表未保留 `bridge`、`tunnel` 和 `layer`，这三类标记从原始快照读取。公开地图数据 © OpenStreetMap contributors，ODbL 1.0。[正式包 aa8ae31](https://github.com/mitarai-toilet/cityrescue/blob/aa8ae31/data/campuses/seu_sipailou/VALIDATION_REPORT.md) · [原始快照所在提交 938c59b](https://github.com/mitarai-toilet/cityrescue/commit/938c59b)

## 道路端点与二维交叉

- 1,616 个节点的坐标均与旁表所指向的原始 OSM 节点一致。717 段道路的首尾几何点与 `from_node`、`to_node` 对应，两个端点的 OSM ID 均属于来源 way。353 条来源 way 均在原始 Overpass 快照中找到。
- 原始 OSM 标记中，`bridge` 覆盖 11 条 way、14 段道路，`tunnel` 覆盖 14 条 way、15 段道路，`layer` 覆盖 23 条 way、26 段道路。三项有重叠，去重后覆盖 26 条 way、30 段道路。
- 所有道路要素两两进行二维线段相交检查。发现 26 对折线边的内部交叉及四对无共享端点 ID 的点接触，均没有在交点处建立换路连接。26 对内部交叉中，24 对至少有一条路带上述 OSM 标记，四对两侧均有显式且不同的 `layer`。两侧均缺少这三类标记的两对交叉，现场层级待核实。
- 代表案例是鼓楼地下立交 `SEU-SPL-R00021` 与鼓楼医院地下通道 `SEU-SPL-R00085`。两条来源 way 分别为 `89545544` 和 `156209625`，均标注隧道，`layer` 分别为 `-1`、`-2`。投影交点约为东经 118.778899°、北纬 32.059084°，端点 ID 无交集。D 的图按端点 ID 加边，在该处无法换路。
- 将两侧显式层级不同的四对道路分别交给 `NetworkXDispatchProvider`，每次只保留这两段且都设为通行。以立交段起点发车、另一段终点为任务点，四次均返回 `unreachable`。这项检查验证投影交叉处无法直接换路。

## 演练路线

按 [D 联调步骤](D_FORMAL_INTEGRATION.md#复跑步骤) 在 E 的 `24709f6` 接口复跑洪涝和地震。逐段沿正式包的端点 ID 回放两种场景的 14 条成功分配，覆盖五条不同路线及 12 个道路 ID。各段均符合方向和端点连接，均到达所提交任务节点。12 段道路未涉及上述 30 对交叉或接触，原始快照均无 `bridge`、`tunnel` 或 `layer` 标记。

本次核验覆盖冻结路网的拓扑与教学演练路线。原始标记缺失的道路层级、桥隧通行条件、道路限高及现场应急车辆通行情况仍待现场核实。

## 复核命令

在 D 仓库根目录执行。设置 `CITYRESCUE_A_DATA` 为 A 正式包目录。以下脚本以 WGS84 原始小数精度复核折线边的内部交叉和无共享道路端点的点接触。判断内部交叉时，要求两条边的端点分别在对方所在直线的两侧。共线重叠独立处理，这批数据的重叠对数为 0。

```powershell
$env:CITYRESCUE_A_DATA = '<A 的 data/campuses/seu_sipailou 目录>'
@'
from decimal import Decimal
from itertools import combinations
from pathlib import Path
import json
import os

directory = Path(os.environ['CITYRESCUE_A_DATA'])
features = json.loads((directory / 'roads.geojson').read_text(encoding='utf-8-sig'),
                      parse_float=Decimal)['features']

def cross(a, b, p):
    return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])

def inside_box(a, b, p):
    return all(min(x, y) <= z <= max(x, y) for x, y, z in zip(a, b, p))

roads = []
for feature in features:
    points = [tuple(p) for p in feature['geometry']['coordinates']]
    attrs = feature['properties']
    ends = {points[0]: attrs['from_node'], points[-1]: attrs['to_node']}
    roads.append((list(zip(points, points[1:])), ends))

proper = set()
touches = set()
overlap = set()
for (i, (left, ends_left)), (j, (right, ends_right)) in combinations(enumerate(roads), 2):
    for a, b in left:
        for c, d in right:
            if any(max(min(a[k], b[k]), min(c[k], d[k])) >
                   min(max(a[k], b[k]), max(c[k], d[k])) for k in range(2)):
                continue
            s, t, u, v = cross(a, b, c), cross(a, b, d), cross(c, d, a), cross(c, d, b)
            if s * t < 0 and u * v < 0:
                proper.add((i, j))
                continue
            contacts = {p for sign, p, x, y in ((s,c,a,b), (t,d,a,b), (u,a,c,d), (v,b,c,d))
                        if sign == 0 and inside_box(x, y, p)}
            if len(contacts) > 1:
                overlap.add((i, j))
            elif contacts:
                p = contacts.pop()
                if p not in ends_left or ends_left[p] != ends_right.get(p):
                    touches.add((i, j))
print(len(proper), len(touches), len(overlap))  # 26 4 0
'@ | python -
```
