# 校园只读 API

## 开发基线

v0.1 已冻结。唯一正式实体规范是 `contracts/schemas/`，聚合入口引用这些实体，
不另定义字段。道路使用 `from_node` / `to_node`；RoadState 用 `road_id` 引用道路，
BuildingState 用 `building_id` 引用建筑。Scenario 的 `params` 当前只有 object 类型约束，
具体灾种参数需要 C/E 后续共同约定。Vehicle、Event 是调度输入，DispatchResult 是输出。
`risk_penalty_min` 为风险惩罚分钟，独立于行驶 ETA；旧 `risk_cost` 不得直接换算。
RoadState 的 `state_version` 目前为可选非负整数，DispatchResult/ExplainResult 中为必填；
只读校园接口不生成或推进版本；运行初始化、人工封路版本维护与 409 冲突拦截已实现，见下文。

## 启动

仓库根目录执行（Python 3.11+）：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.configured_app:create_configured_app --factory --host 127.0.0.1 --port 8000
```

默认地址 `http://127.0.0.1:8000`；交互文档 `/docs`，机器规范 `/openapi.json`。
所有新增接口的 OpenAPI 成功响应直接使用冻结的 JSON Schema；服务器返回前执行标准
Schema 校验与引用检查，不再维护另一套字段模型。

算法入口同时使用 C 的 `CProvider` 和 D 的 `networkx_dispatch_v1`。创建运行返回
`mode: simulation`、`data_origin: synthetic`，调度成功包装返回
`provider: networkx_dispatch_v1`。默认数据仍为合成校园。可设置
`$env:CITYRESCUE_DATA_DIR = 'data/fixtures/synthetic_campus'` 指定目录，相对路径以启动
目录为准。空间查询、灾害模型和调度使用同一套资产 ID；数据错误返回 503。
中期固定案例使用 `uvicorn backend.app:app` 启动，其返回 `fixture_replay` 和
`fixture_dispatch`，可运行原 PowerShell 演示脚本。下文日期标注的旧验收数据对应中期基线。

算法模式沿用现有情景、运行状态、封路/解封、历史及 `POST /api/v1/dispatch`。
按当前版本重复提交普通调度请求可计算新版路线。进行中任务使用 `POST /api/v1/dispatch/replan`，洪涝可预览和手动切换计算时间片。

## 接口

| 方法与路径 | 响应 |
| --- | --- |
| GET /health | status、service、version，服务存活检查 |
| GET /api/v1/campus | Campus 实体 |
| GET /api/v1/campus/nodes | Node 实体数组：node_id 与 position |
| GET /api/v1/campus/roads | Road 实体数组，geometry 为 LineString |
| GET /api/v1/campus/buildings | Building 实体数组，geometry 为 Polygon/MultiPolygon |
| GET /api/v1/campus/graph | API 包装对象，含 campus、nodes、roads；内部均为原实体 |

节点响应示例（数组第一个元素）：

```json
{"node_id":"SIM-N1","position":{"type":"Point","coordinates":[121.0,31.0]}}
```

Campus 来源标记为 `data_origin: synthetic`、`verified: false`。完整示例可查询接口，
或读取 `contracts/sample_v0_1.json` 的对应字段。graph 是查询包装，不是新增业务实体。

## 数据来源与错误

默认来源是 `data/fixtures/synthetic_campus/` 的 campus.json、nodes.geojson、
roads.geojson、buildings.geojson。这些是合成占位数据，不代表任何真实校园测绘。
文件路径相对后端模块定位，启动工作目录不影响加载。未改动 A 的空间文件。

空间文件中的 Feature.properties 转为实体属性；节点几何转为 position，
道路/建筑保留 geometry。所有五个查询接口先验证整个空间数据集，
因此任一空间文件异常会令查询返回 HTTP 503。每次请求重新读取，不缓存坏数据，
也不回退到伪造的成功响应。此加载策略适用于当前小规模样例。

错误体示例：

```json
{"detail":{"code":"invalid_reference","message":"Road SIM-R01 references missing Node"}}
```

错误码：`data_file_missing`、`invalid_json`、`data_read_error`、`invalid_geojson`、
`invalid_entity`、`duplicate_id`、`invalid_reference`；实体 Schema 缺失/错误也会明确报错。
几何端点必须对应道路起终节点。建筑几何细节检查仍受冻结 Schema 的既有限制约束。
`/health` 表示服务存活，数据损坏时仍可返回 200，不代表数据集有效。

## 测试与本次结果

```powershell
.\.venv\Scripts\python.exe -m py_compile backend/app.py backend/campus.py tests/test_campus_api.py
.\.venv\Scripts\python.exe -m pytest -q tests/test_campus_api.py tests/test_contracts.py tests/test_fixture_integrity.py tests/test_schema_validation.py
.\.venv\Scripts\python.exe -m pytest -q tests/test_api.py
```

2026-11-22 实测：本轮 API 与原数据回归 **31 passed in 8.41s**；原 ASGI 测试
单独 **1 passed in 0.30s**。API 测试启动真实 Uvicorn，使用空闲本地端口，
请求超时 3 秒、启动限时 10 秒，并在结束后清理进程。
覆盖五个查询响应、OpenAPI Schema、来源标记、数据一致性、健康接口及六类错误。

受限执行环境中同组 HTTP 测试曾出现启动可达性超时（7 failed，24 passed）；
解除执行环境本地网络限制后，代码未变即通过。ASGI 测试也在该环境通过，
没有修改原健康处理函数或测试。尚不能断言所有受限环境的 ASGI 行为已解决。

## 后续集成

已实现：只读空间文件加载、规范校验、引用与重复 ID 检查、校园/路网查询。
算法模式已接入 C 的模型和 D 的路线计算。正式四牌楼数据、进行中任务重规划、运行持久化
及 AI 解释仍待接入。任何实体字段调整须按冻结 PR 流程审批。

## 灾害状态管理 API

本节沿用 2026-11-22 的后端接口设计。算法模式用 C 计算快照，固定模式回放情景，
两个入口均由 E 实现进程内运行隔离。

| 方法与路径 | 请求/响应 |
| --- | --- |
| GET /api/v1/scenarios | 现有洪涝、地震 Scenario 数组 |
| GET /api/v1/scenarios/{scenario_id} | 对应 Scenario 实体；不存在返回 404 |
| POST /api/v1/simulation/runs | 创建回放或模型运行；201 返回运行信息包装 |
| GET /api/v1/simulation/runs/{run_id} | 运行信息、当前版本和来源 |
| GET /api/v1/simulation/runs/{run_id}/roads | 当前运行的 RoadState 数组 |
| GET /api/v1/simulation/runs/{run_id}/buildings | 当前运行的 BuildingState 数组 |
| GET /api/v1/simulation/runs/{run_id}/state | 运行信息加 roads/buildings 的完整快照 |

创建洪涝回放请求：

```json
{"scenario_id":"SIM-FLOOD-01"}
```

创建地震回放请求：

```json
{"scenario_id":"SIM-EARTHQUAKE-01","params":{"affected_road_ids":["SIM-R09","SIM-R14"],"building_risk_seed":42}}
```

`params` 可省略或为 null，表示使用该 Scenario.params；显式提供时必须与固定情景完全相同，
否则返回 422 `unsupported_replay_parameters`。不接受顶层 seed、duration_min、step_min
等覆盖字段，也不接受自定义灾种或任意输入 Scenario；这些字段由查询到的 Scenario 决定。
这是固定数据回放限制，不是对冻结 Schema 新增字段规则，也不代表能计算不同降雨或强度。

运行信息响应结构如下（run_id 的占位字符串说明结构，真实值由服务器生成）：

```text
{
  run_id: "run-<随机 UUID hex>",
  scenario_id: "SIM-FLOOD-01",
  state_version: 0,
  time_min: 20,
  mode: "fixture_replay",
  data_origin: "synthetic",
  scenario: <原始 Scenario 实体>,
  provenance: <说明所用 fixture 文件和处理方式的字符串数组>
}
```

整体 state 响应在上述包装上增加 `roads`、`buildings` 数组，内部严格使用冻结实体。
OpenAPI 直接嵌入对应实体 Schema，并定义运行包装的必填字段与类型；包装字段不属于实体契约。

### 实际 fixture 支持边界

- 洪涝：读取 road_states.json 的第 20 分钟快照，SIM-R09 关闭；没有洪涝建筑 fixture，
  因此 buildings 返回空数组，表示无可用输出，不表示建筑没有风险。
- 地震：现有 fixture 没有完整地震道路快照；provider 仅取 road_states.json 第 0 分钟的道路 ID，
  使用 earthquake_scenario.json 的 affected_road_ids 固定关闭 SIM-R09、SIM-R14。
  所有道路输出时间为 20，非关闭道路为 open，depth_m=null、risk_penalty_min=0；这是
  明示的回放适配规则，未计算地震危险度，也未复用洪涝水深/风险。
  建筑状态读取 building_states.json，5 栋建筑 risk_level 均为 unknown。
- provider 校验状态 Schema、道路/建筑引用、重复道路时间片、时间步长及当前快照道路完整性。
  地震建筑状态时间必须与快照一致；数据错误不发布部分运行。
- 此处只初始化一个固定快照，不实现自动时间推进、全时间线播放或真实计算。

### 运行编号和版本

`scenario_id` 指可复用的固定情景；每次 POST 都产生独立的 `run_id`，包括重复的 scenario_id。
每个运行初始 `state_version=0`，把回放道路实体内的版本统一为当前运行版本，
不把 fixture 的历史版本当作运行版本。原 fixture 文件不变。BuildingState 没有版本字段，
它与 roads 同属外层快照版本。

创建新运行不替换任何已有运行、不修改校园空间数据；无全局“当前运行”。
GET 返回防御性副本，不改变版本。版本编号仅在 run_id 内比较，不能跨运行比较。
人工封路入口对完整校验后的新快照作原子发布，每次覆盖层有效变化加 1，
两个入口均保留版本冲突拦截。

每个 FastAPI app 实例有一个 RunStore；锁保护原子发布和读取，防御性拷贝隔离调用方。
所有 provider 输出通过验证后才进入发布点。尚无容量限制/淘汰策略，适用于短期单进程联调。
进程重启、reload 或新 app 实例会丢失全部 run_id；请使用单 worker，多个 worker 的内存不共享。
创建新 app 后查询旧运行返回 404。线程锁不提供跨进程一致性。

### 错误与 provider 对接

不存在的情景/运行返回 404 `scenario_not_found` / `run_not_found`。
非法请求字段或不支持的参数覆盖返回 422；fixture 缺失/JSON 损坏/状态无效返回 503，
包括 `data_file_missing`、`invalid_json`、`invalid_simulation_data`、`invalid_reference`。
错误响应沿用 detail.code/message 包装；404 code 无 message 也是有效响应。

C 可实现 `backend.simulation.SimulationProvider`，提供：

```python
def scenarios(self) -> list[dict]: ...
def replay(self, scenario: dict) -> Replay: ...
```

返回值为 `Replay(scenario, time_min, roads, buildings, provenance)`；实体必须符合冻结
Scenario/RoadState/BuildingState，引用有效资产，无重复/矛盾状态，时间片一致。
通过 `create_app(simulation_provider=provider)` 注入，不需要更改只读校园 API。
run_id 和运行版本由 E 的 RunStore 维护，C 不分配运行版本。
Replay 返回初始快照，算法洪涝另含经过校验的较早帧；Replay 支持明确的 mode/data_origin，
默认 `fixture_replay/synthetic` 不得直接复用于真实模型的标签。
真实适配器可返回 `mode=simulation` 及对应来源，包装枚举已支持，实体 Schema 不变。

### 灾害状态测试

```powershell
.\.venv\Scripts\python.exe -m py_compile backend/app.py backend/simulation.py tests/test_campus_api.py tests/test_simulation_api.py
.\.venv\Scripts\python.exe -m pytest -q tests/test_simulation_api.py tests/test_campus_api.py tests/test_contracts.py tests/test_fixture_integrity.py tests/test_schema_validation.py tests/test_api.py
```

测试包含真实 Uvicorn HTTP 请求、Scenario 查询、两灾种创建、Schema 校验、404/422/503、
重复 GET 不变、并发独立创建、深拷贝隔离与重启后运行丢失，以及原校园/健康/契约回归。
需允许本地 HTTP 与线程访问；此前受限执行环境的超时不等同于接口逻辑失败。

本轮最终执行结果（2026-11-22）：**41 passed in 16.70s**，0 failed、0 skipped。
包含 9 项灾害状态测试、7 项校园 HTTP 测试、24 项契约/fixture/Schema 测试和
1 项原 ASGI 健康测试。Python 编译检查通过，冻结 Schema 和空间 fixture 未改动。

## 人工封路、版本冲突与调度集成

本节沿用 E 的后端 API 设计。D 的算法在独立的算法入口接入，公共实体 Schema 保持冻结。

| 方法与路径 | 用途 |
| --- | --- |
| POST /api/v1/simulation/runs/{run_id}/roads/{road_id}/close | 添加人工封路覆盖 |
| POST /api/v1/simulation/runs/{run_id}/roads/{road_id}/open | 解除人工封路覆盖 |
| GET /api/v1/simulation/runs/{run_id}/history | 返回该运行 changes 与 dispatches 记录 |
| POST /api/v1/dispatch | 使用当前运行快照调用调度 Provider |

### 修改请求、幂等性和灾害优先级

close/open 请求体均为 `{"state_version":0}`。必须提供非负整数，拒绝布尔值、字符串和额外字段。
请求包装不属于 RoadState 实体。成功响应结构示例：

```json
{
  "run_id":"run-<真实运行ID>",
  "state_version":1,
  "changed":true,
  "manual_closed":true,
  "road":{"road_id":"SIM-R01","time_min":20,"status":"closed","depth_m":0.0,
          "risk_penalty_min":1,"reason":"Manual closure","source":"manual","state_version":1}
}
```

run_id/road_id 不存在时返回 404。state_version 不匹配时返回 409：

```json
{"detail":{"code":"state_version_conflict","current_state_version":1}}
```

客户端收到 409 后先 GET `/state`，再根据最新状态和版本决定是否重试；不得盲目覆盖。
即使是重复操作也先验证版本。持有最新版本的重复 close/open 返回 changed=false，
不增加版本、不增加变更记录。成功变更后该运行所有 RoadState 的版本同步更新。

内部保留初始化灾害状态和人工覆盖集合，不修改原始空间文件或灾害 fixture。
有效道路状态遵循“灾害 closed 或人工 closed 都禁行”。灾害已 closed 时添加人工覆盖，
有效通行状态不变，但人工覆盖层发生实际变化，故版本加 1 并记录；重复添加不加版本。
对灾害禁行道路 open 只移除人工覆盖，仍输出灾害 closed/source=hazard。
灾害 caution/open 道路在解除人工覆盖后恢复初始化状态、原因与风险值。

版本比较、覆盖层更新、完整快照发布及变更记录在同一锁内原子完成，
同旧版本的两个有效修改最多一个成功。不同运行独立。history 为运行内存记录，
changes 含道路、动作、前后版本和最终状态；dispatches 保存成功调度响应及其使用版本。
冲突、无变化或失败调度不新增记录；无时间戳/持久审计数据库，重启后记录和运行均丢失。

### 调度输入和固定案例

请求包装含 run_id、state_version、Vehicle 数组、Event 数组；节点、道路和 RoadState
由后端根据运行及校园数据加载，不接受客户端伪造空间图或道路状态。
Vehicle/Event 使用完整冻结实体字段，Schema 错误、重复 ID、无效节点引用返回 422。
run_id 不存在返回 404，版本不符返回 409。

以下是固定案例的真实输入（将 run_id 替换为创建运行得到的值）：

```json
{
  "run_id":"run-<真实运行ID>",
  "state_version":0,
  "vehicles":[{"vehicle_id":"SIM-V1","node_id":"SIM-N1","capability":["medical","general"],"available_at_min":0}],
  "events":[{"event_id":"SIM-E1","node_id":"SIM-N3","priority":1,"demand":1,"status":"pending"}]
}
```

成功响应为 API 包装 `{"provider":"fixture_dispatch","result":<DispatchResult>}`。
result 完全符合冻结 DispatchResult；provider 是包装层来源标识。返回前校验版本、ID、
任务完整性、车辆/任务不重复、路线连续性、方向和禁行边。Provider 输出不合法返回 502
`invalid_dispatch_provider_result`。Provider 计算期间若道路版本变化，发布前再校验，
返回 409 且不保存过期调度结果。调度本身不增加道路版本、不更新车辆位置或任务状态。

默认 FixtureDispatchProvider **只支持**与默认合成空间数据、洪涝第 20 分钟 Scenario、
SIM-V1/SIM-E1 完整实体及完整道路快照匹配的两个案例：

| 条件 | 固定 road_ids | 固定 eta_min |
| --- | --- | --- |
| 原始洪涝道路快照（SIM-R09 禁行） | SIM-R01、SIM-R02 | 0.9 |
| 上述快照再人工关闭 SIM-R01 | SIM-R07、SIM-R03、SIM-R15 | 1.56 |

案例保存在 `backend/fixtures/dispatch_cases.json`，是 E 的接口测试用合成结果。
ETA 是该固定案例的行驶分钟值，不含风险惩罚。Provider 仅做完整输入匹配与结果选择，
未实现最短路、能力匹配或最优派车。支持 open 恢复原始快照后再次匹配；
其他车辆/事件、地震、额外封路、空间变化或任意不匹配输入返回 501
`dispatch_input_not_supported`。两车三任务等算法用例使用算法入口。

### 端到端联调顺序

1. POST `/api/v1/simulation/runs`，输入 `{"scenario_id":"SIM-FLOOD-01"}`，取得 run_id、版本 0。
2. GET `/api/v1/simulation/runs/{run_id}/state` 确认版本。
3. POST `/api/v1/dispatch`，使用上述单车单任务请求和版本 0，获得基线固定结果。
4. POST `/api/v1/simulation/runs/{run_id}/roads/SIM-R01/close`，体为 `{"state_version":0}`，取得版本 1。
5. 再 POST `/api/v1/dispatch`，仅把 state_version 改为 1，获得预设绕行结果。
6. GET `/history` 查看变更和分别绑定版本 0/1 的调度记录。
7. POST 对应 `/open`，体为 `{"state_version":1}`，恢复灾害基线并得到版本 2。

这条调用链已通过真实 Uvicorn HTTP 测试，但它证明的是固定案例与版本衔接，
不能据此称为真实算法已接入或真实封路动态重规划已验收。

### D 的 Provider 接入

`backend.dispatching.DispatchProvider` 要求提供 name 和
`dispatch(snapshot, spatial, vehicles, events) -> DispatchResult`。
通过 `create_app(dispatch_provider=provider)` 注入；后端传递隔离副本，spatial 含校园、节点、道路、建筑，
snapshot 含指定运行当前 RoadState、run_id、state_version 和其他回放信息。
D 负责真实路径/调度计算；E 保留输入校验、输出校验、并发版本拦截和运行记录。
返回的 result 必须使用输入快照版本、只引用有效 ID、避开 closed 边且遵守方向，
不得把风险惩罚当作行驶 ETA。不可达 assignment 需空路线和明确 reason；
未分配任务用 unassigned_events 引用。真实计算完成后应增加两车三任务、无车、
完全不可达和真实重规划的算法/集成验收，而不是继续扩展固定案例冒充算法。

### 本轮校验

```powershell
.\.venv\Scripts\python.exe -m py_compile backend/app.py backend/simulation.py backend/dispatching.py tests/test_closure_dispatch_api.py
.\.venv\Scripts\python.exe -m pytest -q tests/test_closure_dispatch_api.py tests/test_simulation_api.py tests/test_campus_api.py tests/test_contracts.py tests/test_fixture_integrity.py tests/test_schema_validation.py tests/test_api.py
```

测试通过真实 HTTP 验证封路/恢复/409/调度调用链，并单独验证同旧版本并发修改、
灾害禁行保留、Provider 不匹配拒绝、Provider 返回坏路由/版本拒绝、计算期间状态变化拒绝。
未覆盖真实 D 算法与真实动态重规划。原始 fixture 与冻结 Schema 不变。

最终回归结果（2026-11-22）：**55 passed, 1 warning in 19.12s**，0 failed、0 skipped。
其中新增封路/调度测试 14 项，原有回归 41 项；包含真实 Uvicorn HTTP 和原 ASGI 健康测试。
警告来自 Starlette 对当前 TestClient/httpx 组合的弃用提示，测试本次执行成功。
Python 编译、`git diff --check` 均通过；契约和空间 fixture 无改动。

11 月 26 日中期最小闭环仍需：D 提交真实 DispatchProvider（至少一车一任务路径、
封路绕行和不可达）；B 接入当前 API 并显示版本冲突/来源标记与路线；C/E 共同确认
灾害输出快照及时间片交接。两车三任务、真实校园合法数据与正式灾害计算仍需各责任人交付。

## 第四步 Provider 集成验收

调用签名保持既有 SimulationProvider/DispatchProvider 兼容。RunStore 统一校验所有
Provider 的 Scenario、状态实体、空间引用、时间片和来源上下文；IntegrationService
统一执行调度副本隔离、输入输出校验、版本复核和结果记录。GET 无隐式更新。

错误规则保留原 404/409/422/501/502/503；新增框架无关 ProviderError，明确参数错误 400、
暂不可用 503、未支持 501，未知模块异常为可识别的 500，不向响应暴露堆栈或敏感路径。
新适配器接入步骤、示例与最低交付见 [INTEGRATION_GUIDE.md](INTEGRATION_GUIDE.md)。

真实 HTTP 演示脚本为 `scripts/demo_backend.ps1`。服务启动后执行：

```powershell
pwsh -NoProfile -File scripts/demo_backend.ps1 -BaseUrl http://127.0.0.1:8000
.\.venv\Scripts\python.exe -m pytest -q tests
```

脚本读取现有 ID、创建专用运行并验证固定调度、封路和 409；不改变原有运行或原始数据，
只访问本机回环地址并绕过系统代理。失败返回非零，明确输出真实算法尚未覆盖。
本轮新增 `tests/test_provider_integration.py`，覆盖模块异常、坏 Schema/引用、失败隔离、
模式来源标签和真实 PowerShell HTTP 演示；前三步既有并发/版本/回归测试继续保留。

2026-11-22 最终完整回归：**70 passed, 1 warning in 23.34s**，无失败、无跳过；
其中新增 15 项集成测试。PowerShell 演示退出码 0，输出 PASS 及未覆盖真实算法的提示。
唯一警告为既有 TestClient/httpx 弃用提示。编译与差异检查通过。


## 统一前端新增使用的接口

- GET /api/v1/campus/dispatch-inputs 读取当前校园目录下的 vehicles.json 和 events.json。
  返回 vehicles、events 两个实体数组。后端验证冻结 Schema、唯一 ID 和节点引用。
  缺失文件或不合规数据返回 503。这个接口提供初始数据，任务台账仍由当前浏览器标签页维护。
- POST /api/v1/dispatch/replan 在普通调度请求上增加非负整数 previous_dispatch_index。
  索引指向同一运行较旧版本的调度历史。事件需为 assigned 或 in_progress，
  车辆 node_id 应为当前确认位置。沿用原车辆和任务。版本过期返回 409，历史索引无效返回
  404。无路时返回 unreachable、空 route 和空 ETA。成功结果按本次状态版本追加至调度历史。
- GET /api/v1/simulation/runs/{run_id}/history 返回该运行的封路和调度记录。
  浏览器刷新后使用该历史和标签页台账恢复。服务重启后内存运行及历史丢失。

联合启动见 [前端说明](../frontend/README.md)。正式四牌楼数据切换和时间轴联动待验收。

多车调度的 HTTP 包装可包含 unassigned_reasons。D 按未分配任务 ID 提供原始诊断码，版本化历史保留同一映射。冻结 DispatchResult 内的 unassigned_events 仍是 ID 数组。中期固定结果可以省略原因字段。界面只翻译 Provider 返回的原因，依次区分本轮车辆用尽、全部车辆暂不可用、能力不匹配、适配车辆无可通行路线，以及任务不处于待处理状态。道路版本变化后，旧结果仍保留原始版本。原路线只要所有道路仍可通行，对应任务可继续操作，受影响任务需按当前版本重规划。

四牌楼配置与回归步骤见 [正式校园接入指南](SIPAILOU_INTEGRATION_GUIDE.md)。

## 第四阶段规则解释与洪涝时间片

路径前缀为 /api/v1/simulation/runs/{run_id}。

| 方法 | 路径 | 响应 |
| --- | --- | --- |
| GET | /dispatches/{index}/explanation | 冻结 v0.1 ExplainResult，index 为同一运行 history.dispatches 的零基索引 |
| GET | /evidence/{evidence_id} | 当次调度固定的证据，包括原快照、车辆、任务、道路、结果及可选的上次调度索引 |
| GET | /timeline | run_id、当前 time_min、state_version 与 times_min |
| GET | /timeline/{time_min} | 指定分钟原始模型状态，含道路及建筑，供只读预览 |
| POST | /timeline | 使用 JSON time_min、state_version 切换当前生效时间片，返回完整 /state 格式 |

证据 ID 限定在运行内，重规划解释同时引用本次和上一次计算记录。解释从保存的状态生成，查询不会改变版本。
运行、时间片、历史索引或证据不存在返回 404，版本过期返回 409 并携带 current_state_version，
请求类型或范围不合法返回 422。

合成洪涝有 0、10、20、30、40、50、60 分钟共 7 帧，创建时沿用最后一帧作为初始生效时间。
GET 预览返回原始模型状态，不携带运行版本、不包含人工覆盖。POST 选中不同帧时加一版本，
选中相同帧保持版本，两个操作都要求客户端版本匹配。已有人工封路随运行保留，原灾害禁行优先。
历史包装中的 state_version 是当前运行版本，changes 仍只记录人工封路操作。它的最后一项
可能早于时间片切换版本。原中期回放和算法地震仍只有一个可用时间片。

最新浏览器接入步骤及真实 HTTP 示例见 [B 阶段四任务](B_STAGE4_INTEGRATION_TASKS.md)。

## 校园演练道路权限

运行创建时读取并固定校园权限策略。四牌楼旁表缺失或无效返回 503。
有效路况合并权限限制、灾害禁行与人工封路，任一限制生效时道路不参与派车或重规划。
仅由权限关停的道路使用现有 `baseline` 来源和权限说明。灾害已经关停时保留灾害状态。
只读时间片预览展示 C 模型原始数据，生效快照及调度始终使用合并后的状态。

证据接口附带 `closure_sources`、`access_restrictions`、`access_overrides`，
分别记录各道路独立的关闭来源、受限道路属性及批准放行依据。字段位于证据包装。
权限只用于演练安全决策。运行开关和时间片变更语义见 [正式接入指南](SIPAILOU_INTEGRATION_GUIDE.md)。
