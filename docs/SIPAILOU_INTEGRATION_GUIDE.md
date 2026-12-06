# 四牌楼正式校园接入指南

当前四牌楼实际数据加载与最终系统验收均为 **BLOCKED**，等待 A 修正数据包并通过验收。两个合成校园只用于接口和数据隔离测试。

## 1. 准备数据目录

将 A 已验收的数据放在独立目录，保留原始 ID、坐标和已核验的来源标记。校区实体使用 campus.json，路网及建筑使用 nodes.geojson、roads.geojson、buildings.geojson。按 v0.1 冻结实体填写 GeoJSON properties，Node 点坐标由加载器转为 position。加载入口为 backend/campus.py。

与 C 提供同目录的 flood_scenario.json 和 earthquake_scenario.json，两个 Scenario 的 campus_id 均等于 campus.json。明确区分教学演练参数和已核验测量值，如有显式地震影响道路，使用交付路网中存在的 ID。C Provider 由 backend/c_hazard.py 加载同一目录，洪涝运行可以预览多个对齐快照，每次只激活其中一个。

与 D 按已验收 Node ID 另备 vehicles.json、events.json，两个文件均为实体数组。后端在 GET /api/v1/campus/dispatch-inputs 校验 Schema、唯一 ID 和节点引用。冻结 Event 没有任务能力字段。若演练确实需要能力策略，由团队为 D 另行约定，不写入公共实体。

## 2. 启动正式前后端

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
