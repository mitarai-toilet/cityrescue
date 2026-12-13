# 东南大学四牌楼校区空间数据包（v0.1 契约）

本目录是符合 `contracts/schemas/*.schema.json`（v0.1，冻结）的正式四牌楼校区空间数据包，
已通过后端同款 `load_campus()` 校验（见 `VALIDATION_REPORT.md`）。

## 1. 文件清单
| 文件 | 内容 | 规模 |
|---|---|---|
| `campus.json` | 校园实体（campus_id=SEU-SPL-01） | 1 |
| `nodes.geojson` | 路网节点（Point） | 1,616 |
| `roads.geojson` | 路段（LineString，端点=节点） | 717 |
| `buildings.geojson` | 建筑轮廓（Polygon/MultiPolygon） | 113 |
| `side_tables/` | OSM 属性与拓扑辅助字段旁表（3 个 CSV） | — |
| `source/` | 可复现的源数据（校区边界环、建筑 Overpass 原始响应） | — |
| `VALIDATION_REPORT.md` | Schema 校验、拓扑复查、与拓扑修复版差异比对、P1 核查 | — |

## 2. 后端加载方式
`backend/app.py` 的 `create_app(data_directory=...)` 传入本目录即可：
```python
create_app(data_directory=Path("data/campuses/seu_sipailou"))
```
五个校园接口（/api/v1/campus、/campus/nodes、/campus/roads、/campus/buildings、/campus/graph）
随后正常返回。默认 fixture（synthetic_campus）未做任何改动。

## 3. 字段与旁表对应关系
主文件只保留冻结 Schema 声明的字段；OSM 属性与拓扑辅助字段按下表迁入旁表，按 ID 一一关联：

| 主文件 | 保留字段（Schema 声明） | 旁表 | 旁表字段（Schema 未声明） |
|---|---|---|---|
| nodes.geojson | node_id, position | nodes_osm_attributes.csv | osm_node_id, data_origin |
| roads.geojson | road_id, from_node, to_node, length_m, speed_kmh, one_way, data_origin | roads_osm_topology_attributes.csv | osm_way_id, name, highway, surface, access(+access_review 两列), source_road_id, topology_method, topology_verified_osm_node_id, osm_from_node_id, osm_to_node_id |
| buildings.geojson | building_id, name, geometry, data_origin, height_m | buildings_osm_attributes.csv | osm_id, osm_type, osm_name, building, height_source, height_estimated, height_m_value, verified_on_site, osm_tags_json |

## 4. 数据来源与许可
- 节点/道路：OpenStreetMap，Overpass API，抓取时间 2026-11-25T06:07:15Z（拓扑严格修复版）。
- 建筑轮廓：OpenStreetMap，Overpass API，抓取时间 2026-12-07；校区边界（OSM relation「东南大学(四牌楼校区)」5 个外环）内质心筛选。
- 许可：ODbL 1.0，任何分发须署名 "© OpenStreetMap contributors"。详见 `docs/DATA_SOURCE_AND_LICENSE.md`。
- ID 规则沿用既有约定：`SEU-SPL-N/R/B + 序号`；道路拆分段保留 `-T001` 后缀与 `source_road_id`（旁表）。
- **campus.verified = false**：全包未做现场控制点核验；建筑高度 106/113 为空、7 栋为层数×3.2m 估算（旁表 height_estimated=1）。估算与未核验信息完整清单见 `VALIDATION_REPORT.md` 第 5.3 节。

## 5. 复现与校验命令
```bash
python scripts/build_seu_sipailou_package.py \
  --strict-dir <拓扑修复版zip解压目录> \
  --buildings-raw <Overpass建筑原始响应.json> \
  --boundary <校区边界环.geojson> \
  --out data/campuses/seu_sipailou
python scripts/validate_seu_sipailou.py   # 需 jsonschema；默认比对 C:/Users/GLM/Desktop/seu_zip_extract
```
构建脚本内置端点一致性断言：任何核心数据（ID/坐标/长度/方向）变化都会使构建失败。

## 6. 已知边界（读我）
1. 天津路门（西门）内侧道路不在数据内，校内路网与天津路之间仅长距离城市道路绕行；演示路由不依赖该门（详见 VALIDATION_REPORT.md 5.1）。
2. access=private/permit/permissive 共 99 条路段，通行条件未核验，禁行决策由 D/E 按旁表执行（5.2）。
3. 道路 speed_kmh（20/5）为 OSM 默认推定值；ETA 计算请按业务层修正。
