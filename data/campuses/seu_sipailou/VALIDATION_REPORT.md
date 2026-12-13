# 四牌楼空间数据包校验与拓扑复查报告

数据包: `data/campuses/seu_sipailou/` · 依据契约: `contracts/schemas/*.schema.json`（v0.1，2026-11-22 冻结）
校验时间: 见 git 提交 · 校验工具: `scripts/validate_seu_sipailou.py`
规模: 节点 1616 · 道路段 717 · 建筑 113 · campus 1

## 1. v0.1 Schema 校验

- node: 1616 条记录，违规 0
- road: 717 条记录，违规 0
- building: 113 条记录，违规 0
- campus: 1 条记录，违规 0

**结论: 通过**（0 违规 = 通过冻结 Schema）

## 2. ID 唯一性与引用完整性

- 重复 node_id: 0 组 []
- 重复 road_id: 0 组 []
- 重复 building_id: 0 组 []
- 悬空道路端点: 0 []
- 道路端点坐标与节点坐标不一致: 0 []
- 起终点相同路段: 0

## 3. 几何有效性

- 道路: 坐标点<2 或连续重复点: 0 []
- 节点坐标越界: 0
- 建筑: 未闭合或顶点<4 的环: 0

## 4. 拓扑复查与差异比对

- 参与图构建的道路端点节点: 557 / 1616（其余节点为道路中间形状点）
- 连通分量: 19 个；最大分量 515 节点（占比 92.5%）
- 前几个分量: 515, 5, 5, 2, 2, 2, 2, 2
- 度数=1 端点: 136 个（道路尽头，需人工复核的是否漏接）

与拓扑修复版（zip 内 roads_topology_strict）逐字段比对:
- 路段数: 717 = 717；节点数: 1616 = 1616
- 核心字段（from/to/length/speed/one_way/data_origin）不一致: 0 处
- 道路总长: 71402.31 m = 71402.31 m
- **差异仅存在于属性存储位置（Schema 字段 vs 旁表），核心数据无变化**

## 5. P1 空间数据质量核查

### 5.1 天津路门连接状况
- 名称含「天津路」的道路段 6 条（城市西侧道路，access 均为空），涉及端点节点 7 个
- 天津路端点所在连通分量: [1]（最大分量即 515 节点主网）——天津路本身与城市路网连通良好
- 天津路端点直接邻接的道路均为城市道路（鼓楼公园/汉口路/小粉桥）或校外无名 service 路，**没有一条校区边界环内的校内道路直接衔接天津路门位置**
- 图上最近路径: 从端点 SEU-SPL-N00430 出发需经 **8 段城市道路**绕行后才到达最近校内道路 SEU-SPL-R00279-T001（access=permit）
- 初步结论: **天津路门（西门）内侧道路未进入本次 353 条所选 OSM way**（门内连接路缺失或被门禁/private 标注排除），导致校内路网与天津路之间只有长距离城市道路绕行，无可用的直接衔接。
- 处理建议: 在现场核验西门可通行后，由 A 在数据包 v1.1 中补充门内连接路段并声明来源；本次 P0 不擅自改动核心路网（任务限制）。**正式演示路由不依赖天津路门**，救援车辆经其他校门（如南门方向）进入，主分量 515 节点覆盖全部演示场景。

### 5.2 access 道路通行条件
- access 为空（默认公共通行）: 618 条
- access=permissive: 66 条（样例 SEU-SPL-R00013-T001, SEU-SPL-R00013-T002, SEU-SPL-R00049-T001, SEU-SPL-R00049-T002, SEU-SPL-R00049-T003, SEU-SPL-R00049-T004）——已迁入旁表 `roads_osm_topology_attributes.csv`，通行条件需现场/保卫处核实；在核实前 D 不应将其视为可通行救援路线
- access=private: 16 条（样例 SEU-SPL-R00205-T001, SEU-SPL-R00205-T002, SEU-SPL-R00205-T003, SEU-SPL-R00205-T004, SEU-SPL-R00205-T005, SEU-SPL-R00206-T001）——已迁入旁表 `roads_osm_topology_attributes.csv`，通行条件需现场/保卫处核实；在核实前 D 不应将其视为可通行救援路线
- access=permit: 17 条（样例 SEU-SPL-R00279-T001, SEU-SPL-R00279-T002, SEU-SPL-R00279-T003, SEU-SPL-R00279-T004, SEU-SPL-R00279-T005, SEU-SPL-R00279-T006）——已迁入旁表 `roads_osm_topology_attributes.csv`，通行条件需现场/保卫处核实；在核实前 D 不应将其视为可通行救援路线
- 处理原则: 核心文件 roads.geojson 保留 OSM 原始事实，不擅自推断放行；路由禁行策略由 E/D 按旁表 access 字段决策

### 5.3 真实 / 估算 / 未现场核验信息清单

| 数据项 | 标记 | 说明 |
|---|---|---|
| 节点坐标（1616 个） | real | OSM node 实测坐标，未经现场核验 |
| 道路几何/长度（717 段） | real | OSM way 几何，length_m 为几何长度非实测里程 |
| 道路 speed_kmh | estimated | 20/5 为 OSM 默认推定值，非实测车速 |
| one_way（150 段单向） | real | 沿用 OSM 标注，未现场核验方向牌 |
| 建筑轮廓（113 栋） | real | OSM way/relation 轮廓 |
| 建筑名称 | 88 栋 OSM 命名 / 25 栋「未命名建筑」 | 未命名不代表无名称，仅 OSM 缺标注 |
| 建筑高度 height_m | 106 栋为空；7 栋按层数×3.2m 估算（旁表 height_estimated=1） | 估算值，非实测 |
| campus.verified | false | 全包未做现场控制点核验，核验前不作为实测精度声明 |
| 天津路门连接 | 未核验 | 见 5.1 |

## 6. 现有后端加载验收

- `load_campus(data/campuses/seu_sipailou)` **加载成功**，campus/nodes/roads/buildings 四类实体全部通过后端校验
- 对应五个接口: /api/v1/campus、/campus/nodes、/campus/roads、/campus/buildings、/campus/graph（E 以后端启动参数传入本目录即可）

## 7. 结论

- P0: 四类实体齐全，全部通过冻结 v0.1 Schema；核心路网（1616 节点 / 717 路段）与拓扑修复版逐字段一致，无非预期变化；无重复 ID、无悬空端点、无无效几何。
- P1: 天津路门、access 通行条件、真实/估算清单已如实记录（见第 5 节），未虚构任何核验结论。
- 旁表与主文件按 node_id / road_id / building_id 一一对应，Schema 未声明属性零残留。
