# cityrescue

CITYRESCUE AI 是校园应急决策原型。当前后端可在合成校园上运行洪涝和地震情景、计算救援任务分配，并在人工封路后基于新版本重新调度。正式四牌楼数据和进行中任务重规划仍待接入。

## 技术架构

- 前端：React + TypeScript + Vite + MapLibre（2D 优先；2.5D 可选，具体实现待核实）
- 服务端：Python + FastAPI
- 路网/调度：NetworkX
- 契约：JSON Schema v0.1 与固定模拟样例

## 模块与五人职责

| 目录/角色 | 职责 |
|---|---|
| `frontend/` · B | React 地图和交互；消费统一契约 |
| `data/` · A | 校园空间数据、来源/许可与核验记录；真实数据待提供 |
| `simulation/` · C | 洪涝/地震情景适配器与道路状态 |
| `dispatch/` · D | NetworkX 路网、车辆任务分配及封路重规划 |
| `backend/` · E（队长） | FastAPI、AI/规则解释和系统集成 |
| `contracts/` | 跨模块数据契约和样例 |
| `tests/`、`docs/` | 自动化检查、协作和运行说明 |

## 本地运行

需要 Python 3.11+。在仓库根目录执行：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.configured_app:create_configured_app --factory --host 127.0.0.1 --port 8000
```

服务默认地址为 `http://127.0.0.1:8000`，健康检查为 `GET /health`。另开终端运行：

```powershell
.\.venv\Scripts\python.exe -m pytest
```

中期固定案例以 `uvicorn backend.app:app` 启动。算法模式的数据目录和详细启动说明见 [Provider 集成指南](docs/INTEGRATION_GUIDE.md)。

## 契约

校园只读查询、响应格式、错误码和测试说明见 [后端 API](docs/BACKEND_API.md)。

v0.1 唯一正式实体契约位于 `contracts/schemas/`，使用 JSON Schema Draft 2020-12；旧聚合文件 `contracts/schema_v0_1.json` 与 `contracts/sample_v0_1.json` 仅作历史兼容参考。合成校园 fixtures 位于 `data/fixtures/synthetic_campus/`，不能作为真实校园资料使用。
