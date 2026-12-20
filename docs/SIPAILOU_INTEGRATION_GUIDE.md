# 四牌楼正式校园接入指南

四牌楼空间数据及正式模拟演练流程已通过软件交付验收。灾情、车辆、任务和 ETA 均属演练，现场通行权与参数适用性仍待复核。[最终系统验收报告](../FINAL_SYSTEM_ACCEPTANCE_REPORT.md)

## 1. 准备数据目录

将 A 已验收的数据放在独立目录，保留原始 ID、坐标和已核验的来源标记。校区实体使用 campus.json，路网及建筑使用 nodes.geojson、roads.geojson、buildings.geojson。按 v0.1 冻结实体填写 GeoJSON properties，Node 点坐标由加载器转为 position。加载入口为 backend/campus.py。

同目录的 flood_scenario.json 和 earthquake_scenario.json 均指向 `SEU-SPL-01`。C Provider 由 backend/c_hazard.py 加载同一目录，洪涝运行可以预览多个对齐快照，每次只激活其中一个。

vehicles.json 和 events.json 按已验收的 Node ID 提供两车三任务。后端在 GET /api/v1/campus/dispatch-inputs 校验 Schema、唯一 ID 和节点引用。冻结 Event 没有任务能力字段，此案例按现有通用调度规则执行。

### 模拟假设与点位

- 洪涝采用 80 mm/h 模拟降雨和 10 mm/h 排水，警戒深度 0.10 m、封路深度 0.30 m，seed 42。用路段 `SEU-SPL-R00143-T003` 的汇水系数 5 演示局部道路封闭，将邻近的中大院实体 `SEU-SPL-B00067` 绑定至该路段作为建筑积水风险代理。其余未配置关联的建筑风险为未知。
- 地震用 seed 43，固定关闭中央大道连接路段 `SEU-SPL-R00142-T003`，将中大院示例实体设为高风险。参数用于呈现路网变化和建筑风险标识。
- 五个车辆、任务点均位于资料中的校园边界内，属于保守权限策略下最大的有向强连通分量。所验收路线避开限制路段及天津路门。C 复核水深阈值、汇水参数和建筑风险代理，D 复核点位、道路通行及演练车辆能力。

## 2. 启动正式前后端

先从仓库根目录执行配置预检：

```powershell
.\scripts\preflight.ps1
```

PowerShell 入口默认指定四牌楼数据并检查端口及工具环境。仅检查数据时可执行
`.\.venv\Scripts\python.exe -m scripts.preflight --data-dir data/campuses/seu_sipailou`。
JSON 输出列出校园、实体数量、各项检查、缺失文件、错误及警告。
`PASS` 和 `WARNING` 退出 0，`FAIL` 退出 1，`BLOCKED` 退出 2。
后两者表示正式演练启动条件尚未满足。

四牌楼每条道路需在 `side_tables/roads_osm_topology_attributes.csv` 有唯一完整记录。
字段按 `road_id` 关联，读取 `access` 及两列复核信息。空值与 `yes` 不增加限制。
`permissive`、`private`、`permit` 和未知值均按演练策略限制。旁表缺失、结构损坏、
漏行、重复 ID 或悬空 ID 会阻止创建运行。空间数据可单独加载供核对。

完成通行核验后，由团队将明确批准的限制道路加入同目录
`road_access_overrides.json`。格式示例中的 ID 和内容应替换为真实核验记录。

```json
{
  "<road_id>": {"reason": "<批准理由>", "source": "<核验记录或许可出处>"}
}
```

新运行读取新配置，既有运行与历史证据保留原决策。灾害和人工封路仍独立生效。
构建或修改配置时保留 A 原始空间文件及旁表。

C 交付同校区的两种 Scenario，洪涝需由现有 C 模型计算至少六个合法时间片。
D 与 E 交付至少两辆车与三个待处理任务，车辆填写能力，任务填写优先级，二者引用
参与当前有向路网的节点。预检使用洪涝初始生效帧和 D 的路网验证方向、限制和绕行。
如包含刻意不可达的任务，在同目录 `preflight_expectations.json` 的
`expected_unreachable_event_ids` 数组中列出。仍需有至少一个可正常调度、封路后可绕行的案例。

按 README 完成首次安装后执行：

```powershell
.\scripts\start.ps1
.\scripts\stop.ps1
.\scripts\start_demo.ps1
.\scripts\acceptance.ps1
```

默认打开 http://127.0.0.1:5173，后端使用 8000。端口冲突时传入空闲的
`-BackendPort` 和 `-FrontendPort`。缺少依赖时按 README 安装。
预检失败时先检查输出中的具体文件和错误；就绪超时时查看启动输出所指的后端和前端日志。
重复启动会报错，用停止命令结束当前服务，再选择所需模式。后台运行可加 `-NoBrowser`。
验收默认覆盖构建、后端、四牌楼和备用浏览器回归，范围选项为 `All`、`Formal`、`Demo`、`Build`。
调度、历史和证据在单后端进程内，重启后需新建运行。

四牌楼空间数据源为 OpenStreetMap / Overpass，许可为 ODbL 1.0，署名为 © OpenStreetMap contributors。
99 段路保持保守限制。降雨、地震影响与资源需求用于演练，估算车速和建筑高度仍待现场复核。

## 3. 首次正式回归

1. 核对实际 Campus 的名称、ID、来源和核验标记。核对地图覆盖节点、道路与建筑几何，校对单向道路和车辆任务引用。
2. 创建洪涝及地震运行，校验状态实体所用 ID 属于同一校区。缺少建筑风险时应显示未评估。
3. 用已确认的场景验证两车三任务、优先级、阶段性释放后重新调度和 D 实际返回的原因。
4. 封闭选定道路，核对受影响路线、未受影响路线和旧版本 409。验证历史版本、同车同任务重规划和不可达提示。
5. 在同一标签页从合成校园切换确认旧校园的台账不会参与正式请求。缺文件或无效节点应返回明确错误。
