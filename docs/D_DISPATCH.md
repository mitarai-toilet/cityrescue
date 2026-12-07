# D 岗调度模块交付

实现位于 `backend/networkx_dispatch.py`，公开 `NetworkXDispatchProvider.dispatch(snapshot, spatial, vehicles, events)`，可直接注入 E 的 `create_app`。返回冻结的 `DispatchResult`，使用分钟、`event_id`、`road_ids` 和输入的运行版本。

## 启动与接入

四牌楼校区的公开地图路网可通过 `backend.sipailou_app:app` 启动。其与合成校园的回归入口独立，使用相同的 DispatchProvider 和接口。数据范围、许可和南门至大礼堂南侧的复跑步骤见 [四牌楼校区路线演示](../data/fixtures/seu_sipailou_osm/README.md)。

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.dispatch_app:app --host 127.0.0.1 --port 8000
.\.venv\Scripts\python.exe -m scripts.demo_dispatch
.\.venv\Scripts\python.exe -m pytest -q tests
git diff --check
```

启动后使用现有 `POST /api/v1/simulation/runs`、`POST /api/v1/dispatch` 和道路 close/open 接口，见 [API](BACKEND_API.md)。完整 vehicles/events 使用 `data/fixtures/synthetic_campus/vehicles.json` 和 `events.json`。关闭道路后以响应中的新版本重新调度。过期请求由 IntegrationService 拒绝，计算过程中版本发生变化时也会拒绝保存。

```python
from backend.app import create_app
from backend.networkx_dispatch import NetworkXDispatchProvider

app = create_app(dispatch_provider=NetworkXDispatchProvider())
```

## 算法与约定

- 使用 NetworkX MultiDiGraph。双向道路加两个方向的边，单行道路只保留声明方向。平行道路保留独立 road_id，关闭道路从图中移除。
- 每路段行驶分钟为 `length_m / speed_kmh * 0.06`，选路代价为行驶分钟加 `risk_penalty_min`。open 和 caution 都使用给定惩罚。ETA 只累加选中道路的行驶分钟。
- 任务先按 priority 升序，再按 event_id 字符串排序。只处理 pending，其他状态列入 unassigned_events，供调用方维持覆盖关系。车辆在 available_at_min 不晚于快照 time_min 时进入候选。
- 每个任务选择综合代价最低的可达候选车，平局按 vehicle_id。道路按 road_id 排序建图，同输入和顺序打乱的实体得到可复现结果。任务分配后车辆退出本轮候选。无车或不可达任务进入 unassigned_events，继续处理后续任务。
- Event v0.1 无能力需求字段。需要匹配时，E 可在构造 Provider 时传入 `required_capabilities={'事件ID': ['medical']}`。默认不额外限制，文档中的需求量 demand 保留为业务工作量，当前每事件单车。车辆容量、服务时长和跨轮预约尚需团队明确业务语义。
- 输入保持隔离，Provider 无外部写入。E 管理运行版本、历史与占用状态。相同快照重试得到相同建议，后续轮次需要调用方传入更新的 available_at_min 和事件状态。

## 验证与交付边界

`tests/test_networkx_dispatch.py` 覆盖正常、封路绕行、完全不可达、无可用车、两车三任务、能力映射、单行、平行边、同节点、风险与 ETA 分离、非法引用与快照、双灾种 API 和计算期间封路冲突。实体和固定空间数据沿用仓库文件。

当前数据为 9 节点、16 道路的合成校园。洪涝与地震由 C 的现有 fixture Provider 提供状态，D 运行实际路径算法。`scripts.demo_dispatch` 使用两车三任务，输出两个灾种在封路前、封路后和无可用车时的完整回包，可核对路段、ETA、未分配事件和版本。真实校园核验、灾害模型和前端演示需各模块联调。

## 执行中任务的重算

用 `backend.dispatch_app:app` 启动后，调用 `POST /api/v1/dispatch/replan`。请求沿用 `run_id`、`state_version`、`vehicles` 和 `events`，并增加 `previous_dispatch_index`。该值是上一份调度记录在本次运行 `/history` 响应的 `dispatches` 数组中的索引，从 0 开始。后端从该记录读取事件与车辆绑定。请求提供车辆最新确认的 `node_id`，事件状态须为 `assigned` 或 `in_progress`。

计算使用最新确认节点和当前生效的道路状态。保留事件与车辆的绑定，车辆即使处于占用中也继续执行自己的任务。无路时保留该绑定，输出空路线、空 ETA 和明确原因。道路恢复后，新版本可沿用该绑定再次重算。输入的事件列表应是调用方要重算的范围，其他状态的事件计入 `unassigned_events`。

车辆仍在路段中行驶时，调用方可在重规划请求传入 `current_road_by_vehicle`，例如 `{"SIM-V1": "SIM-R01"}`。只填写本次重算中、由所选历史结果绑定到 `in_progress` 事件的车辆，路段 ID 必须属于当前运行。车辆仍在已封闭路段时暂停行驶，保持原车与任务的关联，返回 `unreachable`、空路线和空 ETA，原因注明封闭路段并要求人工确认安全节点。车辆仍在开放或警戒路段时等待确认安全节点。确认后把新位置填入 `vehicles[].node_id`，移除该车辆的路段记录，并再次引用先前的有效派车历史。如果路网版本未变，沿用暂停前的历史索引即可恢复重算。路段或车辆的引用无效时返回 400。

成功回包使用与首次调度相同的包装，保存后可在 `/history` 查到。未找到历史记录返回 404。快照过期、上一份结果版本并非更早或 Provider 不一致返回 409。事件状态不适合重算返回 422。未接入重算的 Provider 返回 501。车辆实时位置由上游确认，当前入口读取已确认路网节点。原 `POST /api/v1/dispatch` 继续负责待处理事件。

本分支基于 `feature/E-api` 的 Provider 集成接口。建议队长先合并 E 接口，再合并 D 分支。

## 本次执行记录

使用 Python 3.12 和仓库 `requirements.txt` 中的依赖，运行 `python -m pytest -q tests -p no:cacheprovider`，85 项通过。1 条警告来自既有 TestClient/httpx 弃用提示。

两个灾种的固定样例均在封闭 `SIM-R01` 后从版本 0 更新至版本 1。首个任务从 `SIM-R01 → SIM-R02` 改走 `SIM-R13 → SIM-R15`，ETA 从 0.90 分钟变为 1.32 分钟。封路后两组结果均未使用禁行道路。两辆车均不可用时，三个事件均保留在 `unassigned_events`。

演示继续封闭 `SIM-R02`，从版本 2 的 `SIM-N2` 重算执行中的 `SIM-E1`。固定灾害状态已关闭该节点的第三条出路，两种场景都返回原车辆 `SIM-V1`、空路线、空 ETA 和不可达原因。API 测试单独覆盖了仍有可走道路时的重算、历史记录查找及旧版本拦截。
