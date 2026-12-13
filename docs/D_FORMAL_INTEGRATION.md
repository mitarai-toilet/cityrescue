# D 岗四牌楼联调复验

正式团队配置和最新复验见 [四牌楼正式调度交付](D_OFFICIAL_SIPAILOU.md)。本页记录此前固定演练配置及其证据。

## A 正式路网上的调度演练

空间数据使用 [A 的 aa8ae31](https://github.com/mitarai-toilet/cityrescue/commit/aa8ae31) 交付的 `data/campuses/seu_sipailou`。校区 ID 为 `SEU-SPL-01`，包含 1,616 个节点、717 段道路和 113 栋建筑。四份空间文件按字节复制到单独的演练目录，保留 A 的原始 ID、几何和通行方向。后端使用 [E 的 24709f6](https://github.com/mitarai-toilet/cityrescue/commit/24709f6) 中的原版入口和 C 仿真模块。

D 提供 [`vehicles.json`](../data/fixtures/seu_sipailou_dispatch/vehicles.json) 和 [`events.json`](../data/fixtures/seu_sipailou_dispatch/events.json)，均为冻结 v0.1 实体数组。演练车和任务的五个位置都引用 A 的原始节点。单车验收从南门附近的 `SEU-SPL-N00671` 到大礼堂附近的道路节点 `SEU-SPL-N00656`。

演练生成器读取 A 的道路属性旁表。临时禁用有未核实通行标记的 99 段道路，以及 251 段步道、小径、台阶或自行车道。限制按 C 已支持的 `manual_closed_from_min` 加入两个演练场景，从第 0 分钟生效。按场景限制的道路经运行期解封仍保持禁行。演练路线避开天津路门。车辆、任务、灾害和禁行条件均为教学演练设置。速度沿用 A 的估算，校园数据标记为 `verified=false`。公开地图数据 © OpenStreetMap contributors，ODbL 1.0。

### 复跑步骤

在 D 分支使用 A 正式包的本地路径生成演练目录。目标目录必须尚不存在。

```powershell
python -m scripts.prepare_sipailou_dispatch '<A 的 data/campuses/seu_sipailou 目录>' '<新的演练目录>'
```

在 E 集成分支 `24709f6` 的本地副本中启动其原版后端。

```powershell
$env:CITYRESCUE_DATA_DIR = '<新的演练目录>'
python -m uvicorn backend.configured_app:create_configured_app --factory --host 127.0.0.1 --port 8000
```

在 D 分支回归两个演练情景。追加 `--replan` 复验 E 的执行中重规划，`--exercise-inputs` 从后端读取 D 交付的两车三任务并提交调度。

```powershell
python -m scripts.check_dispatch_integration --port 8000 --campus-id SEU-SPL-01 `
  --scenario D-EXERCISE-SPL-flood --scenario D-EXERCISE-SPL-earthquake `
  --from-node SEU-SPL-N00671 --to-node SEU-SPL-N00656 `
  --hazard-closed SEU-SPL-R00141-T001 --manual-road SEU-SPL-R00141-T005 `
  --replan --exercise-inputs --check-flood-timeline --restricted-road SEU-SPL-R00205-T001
```

### HTTP 复验结果

| 第 60 分钟快照 | 人工封路前 | 人工封路后重新派车 | 执行中同车重规划 |
| --- | --- | --- | --- |
| 洪涝 | 9 段，1.18545 分钟 | 5 段，1.19538 分钟 | 6 段，1.30302 分钟 |
| 地震 | 9 段，1.18545 分钟 | 5 段，1.19538 分钟 | 6 段，1.30302 分钟 |

- 两个场景先避开灾害封闭的 `SEU-SPL-R00141-T001`，再绕过人工封闭的 `SEU-SPL-R00141-T005`。重规划从车辆已确认前进到的 `SEU-SPL-N01244` 开始，保留原车辆与原任务。出路全封时，仍保留绑定，路线为空且 ETA 为 `null`。
- 两车三任务演练中，车辆 `D-SPL-V2` 接 `D-SPL-E1`，车辆 `D-SPL-V1` 接 `D-SPL-E2`，`D-SPL-E3` 等待车辆。无可用车辆、无可通行路线和旧版本 HTTP 409 均通过复验。
- 洪涝时间轴可预览第 0 至 60 分钟的 7 帧。预览保留当前版本，切换推进版本，旧版本切换返回 409。受固定演练限制的道路在运行内解封后仍关闭。

组内联合验收时，请使用 C 确认的 `SEU-SPL-01` 同 ID 场景并由 E 确认车辆通行规则。D 提供的演练参数用于复验接口与算法，真实道路几何沿用 A 的正式包。

## 早期复验记录

D 的 NetworkX 调度模块已由 E 接入 [integration/v0.2 的 1005096](https://github.com/mitarai-toilet/cityrescue/commit/1005096)。该提交内的 `backend/networkx_dispatch.py` 与 D 分支 `2c6981d` 相同。以下记录使用当时的 E 启动入口和 C 的四牌楼配套路网。

### 使用 C 路网的跨模块 HTTP 验收

- E 入口为 `backend.configured_app:create_configured_app`。
- C 配套数据在 `member_c/sipailou/spl_campus`，校区 ID 为 `SEU-SPL`，有 75 个节点、88 条道路和 2 栋建筑。数据来源与许可沿用 [C 的说明](https://github.com/mitarai-toilet/cityrescue/blob/1005096/member_c/sipailou/README.md)。
- 本案为大礼堂附近的路网节点间调度。车辆与任务用于测试。C 的仿真发布两种场景的第 60 分钟快照。演示车速为数据包提供的估算值。

| 四牌楼情景 | 当前灾情路线 | 再人工封一段原路线后 | 已覆盖的异常 |
| --- | --- | --- | --- |
| `SPL-flood` | 8 段，ETA 1.08416 分钟 | 15 段，ETA 1.3418 分钟 | 旧版本 409、无车待分配、出路全封后不可达 |
| `SPL-earthquake` | 8 段，ETA 1.08416 分钟 | 15 段，ETA 1.3418 分钟 | 旧版本 409、无车待分配、出路全封后不可达 |

两种路由均通过端点、连续性、方向、RoadState 禁行和 ETA 校验。另对每个场景提交两车三任务，先分配 `D-VERIFY-E1`、`D-VERIFY-E2`，两车各使用一次，`D-VERIFY-E3` 等待车辆。

### 复跑命令

在 E/C 集成分支的本地副本根目录启动后端。

```powershell
$env:CITYRESCUE_DATA_DIR=(Resolve-Path 'member_c/sipailou/spl_campus').Path
python -m uvicorn backend.configured_app:create_configured_app --factory --host 127.0.0.1 --port 8000
```

在 D 分支根目录另开终端运行以下命令。脚本只访问本机服务，为两个场景各创建一个新的内存运行，并输出带道路 ID 的 JSON。两端可用同一套仓库依赖。

```powershell
python -m scripts.check_dispatch_integration --port 8000 --campus-id SEU-SPL --scenario SPL-flood --scenario SPL-earthquake --from-node SPL-N2449713763 --to-node SPL-N2449059361 --hazard-closed SPL-R237022770-1 --manual-road SPL-R237022771-6
```

当时 E 的 `1005096` 已提供基于新版快照的派车与封路重算。后续的 `24709f6` 已提供 `/api/v1/dispatch/replan` 执行中重算接口。

### A 初版压缩包的只读预检

`scripts.check_dispatch_package` 使用与 E 集成分支相同的校园加载器及冻结 Schema。把 A 的包解压到独立目录后，对该目录运行以下命令。它会报告缺失文件、加载错误和路网统计。可同时传入当前包的 `--from-node` 与 `--to-node`，额外检查单行方向下的拓扑可达性。加载失败或指定端点不可达时退出码为 2。

```powershell
python -m scripts.check_dispatch_package "<四牌楼数据目录>"
```

这一步检查文件与拓扑。调度验收还需用 C 的道路状态和 E 的接口运行上面的 HTTP 脚本。

检查 [A 分支 938c59b](https://github.com/mitarai-toilet/cityrescue/commit/938c59b) 中的严格道路拓扑修复版压缩包。它含 1,616 个节点和 717 条路段。当时的原包缺 `campus.json`、`buildings.geojson`，实际拓扑文件名为 `nodes_topology_strict.geojson`、`roads_topology_strict.geojson`。节点和道路仍附有冻结 Schema 未声明的源数据属性，原样加载首先报缺少 `campus.json`。

本次仅在内存中投影出冻结字段。1,616 个节点、717 条路段均通过对应 Schema，且无缺失端点或几何端点不匹配。按本次预检设定排除 284 条带通行限制或不在机动车演示路型范围内的路段后，D 能从 `SEU-SPL-N00627` 到 `SEU-SPL-N00623`，使用 A 的原道路 ID `SEU-SPL-R00141-T001`。这是算法兼容性检查，正式路网的可通行集合及灾害状态由 A、C、E 确认。
