# 四牌楼正式校园接入指南

本分支的四牌楼目录已配齐两类情景、车辆与任务。演练预检为 **WARNING**，六项检查通过，仍保留现场核验及路网等警告。最终系统验收另行确认。仅含空间数据而缺少情景与调度输入的目录仍为 **BLOCKED**。参见[成员 C 五项假设复核](C_ASSUMPTIONS.md)与[演练记录](C_SIPAILOU_TEST.txt)。

## 1. 准备数据目录

将 A 已验收的数据放在独立目录，保留原始 ID、坐标和已核验的来源标记。校区实体使用 campus.json，路网及建筑使用 nodes.geojson、roads.geojson、buildings.geojson。按 v0.1 冻结实体填写 GeoJSON properties，Node 点坐标由加载器转为 position。加载入口为 backend/campus.py。

与 C 提供同目录的 flood_scenario.json 和 earthquake_scenario.json，两个 Scenario 的 campus_id 均等于 campus.json。明确区分教学演练参数和已核验测量值，如有显式地震影响道路，使用交付路网中存在的 ID。C Provider 由 backend/c_hazard.py 加载同一目录，洪涝运行可以预览多个对齐快照，每次只激活其中一个。

与 D 按已验收 Node ID 另备 vehicles.json、events.json，两个文件均为实体数组。后端在 GET /api/v1/campus/dispatch-inputs 校验 Schema、唯一 ID 和节点引用。冻结 Event 没有任务能力字段。若演练确实需要能力策略，由团队为 D 另行约定，不写入公共实体。

## 2. 启动正式前后端

先从仓库根目录执行配置预检：

```powershell
.\.venv\Scripts\python.exe -m scripts.preflight --data-dir data/campuses/seu_sipailou
```

省略 `--data-dir` 时读取 `CITYRESCUE_DATA_DIR`，该变量未设置则检查备用合成校园。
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

在仓库根目录，用已验收的目录替换 PowerShell 变量值：

```powershell
$env:CITYRESCUE_DATA_DIR = '<已验收的四牌楼目录>'
.\.venv\Scripts\python.exe -m uvicorn backend.configured_app:create_configured_app --factory --host 127.0.0.1 --port 8000
```

在另一终端启动 Vite，正式模式保持 VITE_CITYRESCUE_MODE 未设置：

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run dev -- --host 127.0.0.1
```

浏览 http://127.0.0.1:5173。前端通过同源代理访问 API，默认后端端口为 8000。后端改用其他端口时，在启动 Vite 前设置 CITYRESCUE_API_URL。切回备用合成校园时，在 PowerShell 删除 CITYRESCUE_DATA_DIR 环境变量并重启后端。后端进程内运行和历史随重启丢失。

## 3. 首次正式回归

1. 核对实际 Campus 的名称、ID、来源和核验标记。核对地图覆盖节点、道路与建筑几何，校对单向道路和车辆任务引用。
2. 创建洪涝及地震运行，校验状态实体所用 ID 属于同一校区。缺少建筑风险时应显示未评估。
3. 用已确认的场景验证两车三任务、优先级、阶段性释放后重新调度和 D 实际返回的原因。
4. 封闭选定道路，核对受影响路线、未受影响路线和旧版本 409。验证历史版本、同车同任务重规划和不可达提示。
5. 在同一标签页从合成校园切换确认旧校园的台账不会参与正式请求。缺文件或无效节点应返回明确错误。
