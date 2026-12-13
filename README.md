# cityrescue

CITYRESCUE AI 在四牌楼空间数据上提供洪涝、地震、调度与进行中重规划演练。备用合成校园与九龙湖演练各有独立入口。

## 技术架构

- 前端：React + TypeScript + Vite + MapLibre（2D 优先；2.5D 可选，具体实现待核实）
- 服务端：Python + FastAPI
- 路网/调度：NetworkX
- 契约：JSON Schema v0.1 与固定模拟样例

## 模块与五人职责

| 目录/角色 | 职责 |
|---|---|
| `frontend/` · B | React 地图和交互；消费统一契约 |
| `data/` · A | 四牌楼空间数据、来源/许可与核验记录 |
| `simulation/` · C | 洪涝/地震情景适配器与道路状态 |
| `dispatch/` · D | NetworkX 路网、车辆任务分配及封路重规划 |
| `backend/` · E（队长） | FastAPI、AI/规则解释和系统集成 |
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
.\scripts\acceptance.ps1
```

默认前端为 http://127.0.0.1:5173，后端为 http://127.0.0.1:8000。用 `-BackendPort` 和 `-FrontendPort` 调整端口，后台运行可加 `-NoBrowser`。停止后再切换正式与备用模式。验收使用独立端口及运行目录。日志在 `.cityrescue/`。故障排查、演练步骤及数据限制见 [四牌楼接入指南](docs/SIPAILOU_INTEGRATION_GUIDE.md) 和[前端说明](frontend/README.md)。

## 契约

校园只读查询、响应格式、错误码和测试说明见 [后端 API](docs/BACKEND_API.md)。

v0.1 唯一正式实体契约位于 `contracts/schemas/`，使用 JSON Schema Draft 2020-12；旧聚合文件 `contracts/schema_v0_1.json` 与 `contracts/sample_v0_1.json` 仅作历史兼容参考。合成校园 fixtures 位于 `data/fixtures/synthetic_campus/`，不能作为真实校园资料使用。
