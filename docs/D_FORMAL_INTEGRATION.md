# D 岗四牌楼联调复验

D 的 NetworkX 调度模块已由 E 接入 [integration/v0.2 的 1005096](https://github.com/mitarai-toilet/cityrescue/commit/1005096)。该提交内的 `backend/networkx_dispatch.py` 与 D 分支 `2c6981d` 相同。以下复验使用 E 原版启动入口和 C 的四牌楼配套路网，尚未使用 A 的正式交付包。

## 使用 C 路网的跨模块 HTTP 验收

- E 入口为 `backend.configured_app:create_configured_app`。
- C 配套数据在 `member_c/sipailou/spl_campus`，校区 ID 为 `SEU-SPL`，有 75 个节点、88 条道路和 2 栋建筑。数据来源与许可沿用 [C 的说明](https://github.com/mitarai-toilet/cityrescue/blob/1005096/member_c/sipailou/README.md)。
- 本案为大礼堂附近的路网节点间调度。车辆与任务用于测试。C 的仿真发布两种场景的第 60 分钟快照。演示车速为数据包提供的估算值。

| 四牌楼情景 | 当前灾情路线 | 再人工封一段原路线后 | 已覆盖的异常 |
| --- | --- | --- | --- |
| `SPL-flood` | 8 段，ETA 1.08416 分钟 | 15 段，ETA 1.3418 分钟 | 旧版本 409、无车待分配、出路全封后不可达 |
| `SPL-earthquake` | 8 段，ETA 1.08416 分钟 | 15 段，ETA 1.3418 分钟 | 旧版本 409、无车待分配、出路全封后不可达 |

两种路由均通过端点、连续性、方向、RoadState 禁行和 ETA 校验。另对每个场景提交两车三任务，先分配 `D-VERIFY-E1`、`D-VERIFY-E2`，两车各使用一次，`D-VERIFY-E3` 等待车辆。

## 复跑命令

在 E/C 集成分支的本地副本根目录启动后端。

```powershell
$env:CITYRESCUE_DATA_DIR=(Resolve-Path 'member_c/sipailou/spl_campus').Path
python -m uvicorn backend.configured_app:create_configured_app --factory --host 127.0.0.1 --port 8000
```

在 D 分支根目录另开终端运行以下命令。脚本只访问本机服务，为两个场景各创建一个新的内存运行，并输出带道路 ID 的 JSON。两端可用同一套仓库依赖。

```powershell
python -m scripts.check_dispatch_integration --port 8000 --campus-id SEU-SPL --scenario SPL-flood --scenario SPL-earthquake --from-node SPL-N2449713763 --to-node SPL-N2449059361 --hazard-closed SPL-R237022770-1 --manual-road SPL-R237022771-6
```

`/api/v1/dispatch/replan` 的执行中重算接口目前位于 D 分支。E 的 `1005096` 已提供基于新版快照的派车与封路重算，正式执行中入口仍待 E 确认。此次跨模块验收使用 E 当前已有的接口。

## A 正式数据包的只读预检

`scripts.check_dispatch_package` 使用与 E 集成分支相同的校园加载器及冻结 Schema。把 A 的包解压到独立目录后，对该目录运行以下命令。它会报告缺失文件、加载错误和路网统计。可同时传入当前包的 `--from-node` 与 `--to-node`，额外检查单行方向下的拓扑可达性。加载失败或指定端点不可达时退出码为 2。

```powershell
python -m scripts.check_dispatch_package "<四牌楼数据目录>"
```

这一步检查文件与拓扑。调度验收还需用 C 的道路状态和 E 的接口运行上面的 HTTP 脚本。

检查 [A 分支 938c59b](https://github.com/mitarai-toilet/cityrescue/commit/938c59b) 中的严格道路拓扑修复版压缩包。它含 1,616 个节点和 717 条路段。当前原包缺 `campus.json`、`buildings.geojson`，实际拓扑文件名为 `nodes_topology_strict.geojson`、`roads_topology_strict.geojson`。节点和道路仍附有冻结 Schema 未声明的源数据属性，原样加载首先报缺少 `campus.json`。

本次仅在内存中投影出冻结字段。1,616 个节点、717 条路段均通过对应 Schema，且无缺失端点或几何端点不匹配。按本次预检设定排除 284 条带通行限制或不在机动车演示路型范围内的路段后，D 能从 `SEU-SPL-N00627` 到 `SEU-SPL-N00623`，使用 A 的原道路 ID `SEU-SPL-R00141-T001`。这是算法兼容性检查，正式路网的可通行集合及灾害状态由 A、C、E 确认。

A 正式包通过后端加载验收后，E 将数据目录切换至该包，C 生成与 A 的道路 ID 一致的状态快照。D 可用同一脚本传入新校区 ID、场景 ID 和端点，完成四牌楼正式数据的调度复验。
