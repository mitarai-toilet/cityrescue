# CITYRESCUE AI

ResQ 队开发的校园应急救援辅助决策与教学演练原型。面向组织校园演练的师生，系统在同一张地图上展示道路受灾变化、救援任务及路线，让参与者比较封路前后的调度方案，并追溯每次决定所依据的状态和计算记录。

正式演练使用东南大学四牌楼校区的 OpenStreetMap 空间数据。灾害情景、救援车辆和任务均为模拟配置。未核验的空间数据及模拟结果不得直接用于现实应急指挥。[最终系统验收报告](FINAL_SYSTEM_ACCEPTANCE_REPORT.md)

## 技术架构

- `React / TypeScript / Vite / MapLibre` 渲染二维地图、洪涝时间轴、车辆任务、路线和证据面板。
- `Python / FastAPI` 统一读取校园数据，编排仿真与调度 Provider，管理运行状态、版本、人工封路及历史。
- 洪涝模型按设定降雨、排水及局部汇水系数计算水深，再按阈值更新通行和建筑风险。地震按预设影响生成固定快照。
- `NetworkX` 按道路方向构建路网，排除禁行路段，按任务优先级、车辆可用性、能力和路径代价分配车辆。风险惩罚计入路径代价，ETA 使用行驶时间。进行中重规划保留原车辆与任务。
- 规则解释绑定本次计算的道路状态、调度结果和历史证据。运行时解释采用确定性规则，没有接入生成式 AI 服务。

## 模块与五人职责

| 目录/角色 | 职责 |
|---|---|
| `frontend/` · B | React 地图和交互；消费统一契约 |
| `data/` · A | 四牌楼空间数据、来源/许可与核验记录 |
| `simulation/` · C | 洪涝/地震情景适配器与道路状态 |
| `dispatch/` · D | NetworkX 路网、车辆任务分配及封路重规划 |
| `backend/` · E（队长） | FastAPI、状态与证据管理、规则解释、系统集成与交付验收 |
| `contracts/` | 跨模块数据契约和样例 |
| `tests/`、`docs/` | 自动化检查、协作和运行说明 |

## 本地运行

Windows 需 Python 3.11+、Node.js 20.19+ 或 22.12+（22 系列及更新版本）、npm。浏览器验收使用已安装的 Microsoft Edge。首次在仓库根目录执行：

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd --prefix frontend ci
```

常用命令：

```powershell
.\scripts\preflight.ps1
.\scripts\start.ps1
.\scripts\stop.ps1
.\scripts\start_demo.ps1
.\scripts\acceptance.ps1 -Scope All
```

默认前端为 http://127.0.0.1:5173，后端为 http://127.0.0.1:8000。用 `-BackendPort` 和 `-FrontendPort` 调整端口，后台运行可加 `-NoBrowser`。停止后再切换正式与备用模式。验收使用独立端口及运行目录。日志在 `.cityrescue/`。故障排查、演练步骤及数据限制见 [四牌楼接入指南](docs/SIPAILOU_INTEGRATION_GUIDE.md) 和[前端说明](frontend/README.md)。

## 推荐演练顺序

1. 打开正式前端，核对校区 `SEU-SPL-01` 和地图署名。选择洪涝情景创建运行，预览时间轴，再激活 60 分钟时间片进行调度演练。
2. 载入演练车辆和任务并调度。查看两辆车各自的路线、ETA 及第三项任务的未分配原因，开始执行第一项任务。
3. 在第一辆车的当前路线中封闭 `SEU-SPL-R00142-T003`，对同一任务进行重规划，比较两条路线及解释证据。完成该任务后，再调度剩余任务。
4. 打开调度历史复查原始状态版本。新建地震运行，查看道路及建筑风险与洪涝运行分别保存的结果。

## 数据、许可与限制

- 校园道路、节点及建筑轮廓来自 OpenStreetMap / Overpass，署名 © OpenStreetMap contributors，适用 ODbL 1.0。第三方软件依赖按各自的许可发布，依赖清单见 `requirements.txt` 和 `frontend/package.json`。[数据来源与许可](docs/DATA_SOURCE_AND_LICENSE.md)
- 四牌楼 `campus.verified=false`，99 条通行条件待核验的道路按保守策略限制通行。天津路门内侧连接有缺口，部分高度和车速为估算，灾害参数未经现场校准。现场核验与模型校准是后续改进方向。
- 运行、调度历史和证据暂存在后端进程内，服务重启后需创建新运行。合成校园备用模式和九龙湖独立演练使用各自的数据入口。

## 契约

校园只读查询、响应格式、错误码和测试说明见 [后端 API](docs/BACKEND_API.md)。

v0.1 唯一正式实体契约位于 `contracts/schemas/`，使用 JSON Schema Draft 2020-12；旧聚合文件 `contracts/schema_v0_1.json` 与 `contracts/sample_v0_1.json` 仅作历史兼容参考。合成校园 fixtures 位于 `data/fixtures/synthetic_campus/`，不能作为真实校园资料使用。
