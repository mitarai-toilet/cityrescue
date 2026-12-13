# A｜空间数据展演说明（来源·方法·局限）

面向答辩/展演，回答三个问题：**数据哪来的、怎么加工的、哪些话不能说**。配套事实依据：`DATA_SOURCE.md`（包内）、`VALIDATION_REPORT.md`、`docs/DATA_SOURCE_AND_LICENSE.md` 第 7 节。

---

## 1. 数据来源

| 数据项 | 来源 | 获取时间 | 许可 |
|---|---|---|---|
| 道路 + 节点（353 原始 way / 1616 节点） | OpenStreetMap，经 Overpass API | 2026-11-25T06:07:15Z | ODbL 1.0 |
| 建筑轮廓（113 栋） | OpenStreetMap way + relation，`out geom` | 2026-12-07 | ODbL 1.0 |
| 校区边界（5 块外环） | OSM relation「东南大学(四牌楼校区)」 | 2026-12-07 | ODbL 1.0 |

**必须署名的口径**：对外展示任何地图/截图/页面，页脚或说明里写 `© OpenStreetMap contributors`，并注明"基于 ODbL 许可，衍生数据同许可共享"。这是硬性要求，不是可选项。

## 2. 获取方法（可复现）

### 2.1 从 OSM 拿到原始数据

用 Overpass Turbo（或 Overpass API）按校区经纬度框抓取：

```text
[out:json][timeout:120];
(
  way["highway"](32.0505,118.7795,32.0625,118.7985);
  way["building"](32.0505,118.7795,32.0625,118.7985);
  relation["building"](32.0505,118.7795,32.0625,118.7985);
  relation["name"~"东南大学|四牌楼"](...);
);
out geom;
```

原始响应存档在包内 `source/overpass_buildings_raw_2026-12-07.json`，边界存档在 `source/campus_boundary_rings.geojson`——**答辩时有人质疑数据，直接打开这两个文件就能自证**。

### 2.2 拓扑修复（这是"技术含量"所在，要能讲清）

原始 OSM 的 way 在路口处**不一定共享节点**：两条路"看着交叉"，但 OSM 里可能是两条独立的 way，端点没接上。若直接用几何相交判断路口，会产生假连接。修复方法：

1. 读 Overpass 原始响应里每条 way 的 `nodes` 序列（真实 OSM node ID）。
2. **只在被至少两条所选 way 共同引用的 OSM node ID 处切分道路**——即真实共享节点才算路口，不以坐标重合推断。
3. 每个新路段的 `from_node` / `to_node` 是真实 OSM node ID 映射来的项目 `node_id`。
4. 按原始节点序列重建几何、重算 `length_m`；`one_way` / `speed_kmh` 沿用原标注，不擅自改。

结果（原始 `拓扑修复报告.txt`）：353 条原始 way → **717 段**（162 条被拆分），节点仍是 1616 个（未增删），共享节点 419 个，端点引用缺失 0，重复 ID 0；以端点建无向图为 557 节点、19 连通分量、最大分量 515 节点。

> 一句话讲法："我们没有用'线看起来交叉就算路口'的偷懒做法，而是回到 OSM 的 way.nodes 序列，只在真实共享节点处切分——这样算法里的'可达'才有几何依据。"

### 2.3 转成冻结 v0.1 契约包

`scripts/build_seu_sipailou_package.py` 做三件事，全部可复现：

1. **不重新采集、不重新编号**：节点/道路的 `node_id`/`road_id`/坐标/`length_m`/`speed_kmh`/`one_way`/`data_origin` 与拓扑修复版**逐字段 0 差异**，总长 71,402.31 米一致。
2. **主文件只留 Schema 声明字段**：`nodes.geojson` / `roads.geojson` 里的 OSM 属性、拓扑辅助字段全部迁到 `side_tables/*.csv`，按原 ID 关联——这是为了满足冻结 Schema 的 `additionalProperties: false`。
3. **建筑补真轮廓**：从 Overpass 抓 358 个要素，按校区 5 个边界环筛选质心在环内的 113 栋；高度信息（估算与否）只进旁表 `buildings_osm_attributes.csv`。

复现命令（本机，需先备好 zip 解压目录与两份 raw 存档）：

```bash
python scripts/build_seu_sipailou_package.py --strict-dir <拓扑修复版目录> \
  --buildings-raw scripts_audit/seu_bldg_wide_raw.json \
  --boundary data/campuses/seu_sipailou/source/campus_boundary_rings.geojson \
  --out data/campuses/seu_sipailou
python scripts/validate_seu_sipailou.py
```

## 3. 校验结论（数据可信度）

- v0.1 Schema：node 1616 / road 717 / building 113 / campus 1，**违规 0**。
- ID 唯一性：重复 ID 0、悬空端点 0、端点坐标不一致 0、无效几何 0。
- 后端加载：`load_campus()` 成功，五个接口（campus/nodes/roads/buildings/graph）可返回。
- 逐字段比对核心路网与拓扑修复版 0 差异。
- 详见包内 `VALIDATION_REPORT.md`。

## 4. 数据局限（**这些话必须如实说，不能含糊**）

1. **未现场核验**：`campus.verified=false`，1616 个节点坐标未经实地控制点核验；精度声称只能说"来自 OSM 众包测绘"，不能说"实测精度 X 米"。
2. **高度多为估算**：113 栋建筑中 106 栋无高度，7 栋按层数×3.2 m 估算（旁表 `height_estimated=1`）。**说"建筑轮廓来自 OSM，高度多为估算/2.5D 展示"，不说"倾斜摄影实景""实测三维模型"。**
3. **速度是推定值**：`speed_kmh` 20/5 是 OSM 默认推定，非实测车速。
4. **access / private / permit 待核实**：99 条特殊通行道路的放行需现场/保卫处确认（见 `docs/A_ACCESS_通行限制建议.md`）。
5. **天津路门（西门）未接校内路网**：见 `VALIDATION_REPORT.md` 5.1——门内侧道路未进入所选 353 条 way，图上要到最近校内路需绕行 8 段城市道路；**正式演练不依赖西门**，且本轮按分工要求不补该连接。
   - **同名不同路陷阱**："中央大道/南高路"在校区内外都有同名路，判定必须靠 `road_id` 和坐标，不能靠路名字符串。
6. **拓扑 ≠ 通行**：OSM 节点共享只证明几何网络连通，不证明当前开放、可通行或适合救援车；门禁、施工、单行方向牌需要现场核对。
7. **不是全量校园道路**：本包只含所选 353 条 way 覆盖范围，未纳入的 OSM way 不在统计内；连通分量统计不代表"校园全部道路只有这些连接"。
8. **路网为 2026-11-25 快照**：现场可能已有施工/变化。

## 5. 三个答辩问题的标准回答

**Q：数据准不准？怎么证明？**
"坐标来自 OSM 实测 node，系统内做了三查：Schema 0 违规、ID 0 重复、端点 0 悬空，报告在 VALIDATION_REPORT.md。但我们**没有做现场控制点核验**（campus.verified=false），所以精度上我们只声明'OSM 众包数据 + 拓扑自洽'，不声明实测精度，控制点核验表待补。"

**Q（追问）：你们说建筑高 20 米，哪来的？**
"没有实测高度。106 栋 OSM 未标高，7 栋按层数×3.2m 估算并在旁表打 `height_estimated=1`。界面上我们做建筑高亮/2.5D 拉伸，**不称'倾斜摄影实景'**。"

**Q：为什么天津路门进不来？是不是你们数据有问题？**
"不是数据 bug，是 OSM 里校门内侧的连接路未被标注进所选 way，属于 OSM 覆盖缺口。我们如实记录、没有虚构连接；正式演练路由不依赖西门，车辆从其他校门进入。v1.1 若现场确认可通行再补，本轮按任务限制不动路网。"

## 6. 复现命令（答辩现场可当场跑）

```bash
# 重建数据包（输入为存档的原始文件，无需联网、只用标准库）
python scripts/build_seu_sipailou_package.py \
  --strict-dir <拓扑修复版目录> \
  --buildings-raw data/campuses/seu_sipailou/source/overpass_buildings_raw_2026-12-07.json \
  --boundary data/campuses/seu_sipailou/source/campus_boundary_rings.geojson \
  --out data/campuses/seu_sipailou

# 校验（Schema / ID / 端点 / 几何 / 拓扑差异 / P1 清单）
python scripts/validate_seu_sipailou.py
```

## 7. 三条"不能说"的红线

1. **不能说"倾斜摄影实景三维"**——没有三维模型，高度多为估算，公开口径是"真实 OSM 建筑轮廓 + 2.5D/高亮显示"。
2. **不能说"道路已现场核验可通行"**——`private`/`permit`/`permissive` 共 99 段均为 OSM 标注，门禁/施工/单行未现场核实，详见 `A_ACCESS_通行限制建议.md`。
3. **不能说"路网完全连通"**——19 个连通分量、最大分量 515 节点，天津路门内侧缺路（见 `VALIDATION_REPORT.md` 5.1），演练不依赖西门。
