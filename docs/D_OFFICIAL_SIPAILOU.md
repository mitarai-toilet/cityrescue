# 四牌楼正式调度交付

演练统一使用 `SEU-SPL-01`。空间文件和道路旁表沿用 A 的 `aa8ae31`，共 1,616 个节点、717 段道路、113 栋建筑。车辆、任务和双灾种参数采用 E 的正式集成配置 `32155bd`。洪涝演进由 C 的模型按时间片计算，并以 C 对中大院情景的复核记录为依据。D 分支沿用已有 NetworkX 调度及途中暂停保护。[A 空间包](https://github.com/mitarai-toilet/cityrescue/tree/aa8ae31/data/campuses/seu_sipailou) · [E 正式配置](SIPAILOU_INTEGRATION_GUIDE.md) · [C 参数复核](https://github.com/mitarai-toilet/cityrescue/blob/eb7634e/docs/C_TEAM_REVIEW.md)

## 正式车辆与任务

配置在同一数据目录的 [vehicles.json](../data/campuses/seu_sipailou/vehicles.json) 和 [events.json](../data/campuses/seu_sipailou/events.json)。两个文件通过冻结 v0.1 契约和后端预检，五个点位落在四牌楼边界内。按行车方向及当前通行限制检查，两辆车与三个任务点的六种组合均可达。三项任务的优先级依次为 1、2、3，数值越小越紧急。

| 对象 | 节点 | 能力或优先级 |
| --- | --- | --- |
| `SEU-SPL-EX-V01` | `SEU-SPL-N00616` | `medical`、`general` |
| `SEU-SPL-EX-V02` | `SEU-SPL-N00624` | `general` |
| `SEU-SPL-EX-E01` | `SEU-SPL-N00618` | 1 |
| `SEU-SPL-EX-E02` | `SEU-SPL-N00617` | 2 |
| `SEU-SPL-EX-E03` | `SEU-SPL-N00619` | 3 |

## 四个演练案例

### 正常调度、人工封路、完全不可达

1. 新建 `SEU-SPL-FLOOD-01`，保持默认第 60 分钟，载入两车三任务。`V01` 分配给 `E01`，`V02` 分配给 `E02`，`E03` 显示等待车辆。
2. 封闭 `SEU-SPL-R00142-T003`。用新快照和原派车记录为 `E01` 重规划，原车由 5 段、0.50127 分钟改为 9 段、0.69450 分钟。`E02` 原路线仍可通行。
3. 封闭 `V01` 所在 `SEU-SPL-N00616` 的其余可用出路。`E01` 返回 `unreachable`、空路线和空 ETA，仍保留原车辆和任务。三个结果均能从后台历史读取对应说明和证据。

### 洪涝演进触发重规划

1. 新建同一正式洪涝情景，启用第 0 分钟快照。在该专项演练中只提交 `V01` 和 `E03`，记录原分配和所用快照。车辆在 `N00616` 等待发车，路线经过群贤路的 `SEU-SPL-R00143-T003`。
2. 启用第 50 分钟，第 20 分钟已进入警戒的该路段现因模拟积水 0.325 米封闭。期间无需人工封路。用新快照和原分配记录重规划，原车原任务改走 9 段可用道路，ETA 由 0.90198 变为 0.95463 分钟。已过期快照返回 HTTP `409`。
3. 对照解释证据。新旧记录分别指向第 0、50 分钟，封闭来源为 `hazard`，人工封路历史为空。时间片表示灾情演进，重规划仍从确认位置起算。

## 特殊道路通行限制

E 的运行管理层读取 A 的道路旁表。当前按 `access` 限制 `permissive` 66 段、`private` 16 段、`permit` 17 段，共 99 段。在调度中剔除生效状态为 `closed` 的道路。验收覆盖人工解封无法放开受限路段，灾害禁行与人工封路并存，以及解释中分别记录这些来源。当前四个案例的有效路线也通过步道、小径、台阶和自行车道排除检查。E 的全局访问策略以 `access` 为依据，非机动车路型的核对覆盖本文演练路线。现场通行权或例外需由团队核实并记录来源。

## 复跑与证据

使用 D 分支，在仓库根目录执行以下命令。两个脚本读取同一正式数据目录。第二个脚本通过本机进程内 FastAPI 创建独立演练运行，并验证路线连续性、行驶方向、禁行、ETA、版本和历史证据。

```powershell
python -m scripts.preflight --data-dir data/campuses/seu_sipailou
python -m scripts.check_official_sipailou --data-dir data/campuses/seu_sipailou
```

正式包预检六项通过，整体为 `WARNING` 且 `ready=true`，保留未现场核验、车速估算和天津路门内侧连接不完整等说明。D 分支全量 pytest 共 119 项通过。见[正式验收 JSON](../output/dispatch/sipailou-official-d-report.json)及[路线、分配、风险代价和动态重规划原理](D_DISPATCH_ALGORITHM.md)。地图数据来自 OpenStreetMap contributors，ODbL 1.0。车辆、任务、灾害和 ETA 均为演练设置，校区 `verified=false`，道路权限和预设速度仍需现场核实。
