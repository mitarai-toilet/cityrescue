# B｜阶段四前端接入任务

## 1. 决策解释面板

- 从已存在的 history.dispatches 取零基索引 index。用 GET /api/v1/simulation/runs/{run_id}/dispatches/{index}/explanation 查询 ExplainResult。历史记录使用它的 run_id 与索引，历史版本以 ExplainResult.state_version 为准。
- 按原样展示 summary 和 limitations。对每个 evidence_ids 提供 GET /api/v1/simulation/runs/{run_id}/evidence/{evidence_id} 的展开入口，显示证据自己的 state_version、snapshot.time_min、vehicles、events、snapshot.roads、dispatch。重规划第一条证据是本次计算，第二条是上次计算。证据版本可以不同，两条均属于同一运行。
- 没有调度记录时显示空状态，404 时提示运行或证据不可用。切换运行或索引时取消旧请求或忽略迟到响应。解释不更新当前版本。

实际 HTTP 的正常调度 ExplainResult：

```json
{
  "run_id": "run-ab07259a96a742aa9f110c2c2d13cc5e",
  "state_version": 1,
  "summary": "第 0 分钟的仿真快照，调度模块 networkx_dispatch_v1。\n待处理任务按优先级数值从小到大、同级按任务 ID 排序。算法在当时可用且符合能力要求的车辆中比较可达路线代价，同代价按车辆 ID 排序。\n任务 SIM-E1（优先级 1）与车辆 SIM-V1：SIM-R01 → SIM-R02，ETA 0.90 分钟。路段状态：SIM-R01(open)、SIM-R02(open)；风险惩罚合计 0 分钟，计入选路代价，ETA 为行驶时间。",
  "evidence_ids": [
    "run-ab07259a96a742aa9f110c2c2d13cc5e-dispatch-0"
  ],
  "limitations": [
    "根据保存的算法输出及输入解释，未保存所有候选路线与车辆的比较轨迹。",
    "仿真时间表示灾害快照的时间，ETA 表示路线行驶分钟。"
  ]
}
```

其他实际响应的摘要摘录：

- 未分配：任务 SIM-E3 未分配：本轮可用车辆已分配完（insufficient_vehicles）。
- 重规划：任务 SIM-E1（优先级 1）与车辆 SIM-V1：SIM-R13 → SIM-R15，ETA 1.32 分钟。路段状态：SIM-R13(open)、SIM-R15(open)；风险惩罚合计 0 分钟，计入选路代价，ETA 为行驶时间。旧路线 SIM-R01 → SIM-R02（ETA 0.90 分钟），新路线 SIM-R13 → SIM-R15（ETA 1.32 分钟）。原路线当前封闭路段：SIM-R01（hazard）。ETA 变化 +0.42 分钟。
- 不可达：任务 SIM-E1（优先级 1）与车辆 SIM-V1：无路段，无 ETA。不可达（outcome=unreachable）：当前确认节点至事件节点无可通行路线。旧路线 SIM-R13 → SIM-R15（ETA 1.32 分钟），新路线 无路段（无 ETA）。原路线当前封闭路段：SIM-R13（manual）。

## 2. 洪涝时间轴

路径共同前缀为 /api/v1/simulation/runs/{run_id}。

| 操作 | 接口 | 前端更新 |
| --- | --- | --- |
| 获取列表及当前时间 | GET /timeline | 使用 times_min、当前 time_min、state_version |
| 查询当前生效快照 | GET /state | 替换当前道路与建筑风险，作为可操作视图 |
| 预览某一时间 | GET /timeline/{time_min} | 单独显示模型帧的 roads、buildings，保留当前版本和当前调度状态 |
| 激活时间片 | POST /timeline | 携带已知 state_version，返回实际生效的完整快照 |

列表响应实测：

```json
{
  "run_id": "run-ab07259a96a742aa9f110c2c2d13cc5e",
  "time_min": 60,
  "state_version": 5,
  "times_min": [
    0,
    10,
    20,
    30,
    40,
    50,
    60
  ]
}
```

实测 POST 请求为 {"time_min": 0, "state_version": 0}，响应顶层字段摘录为 {"run_id": "run-ab07259a96a742aa9f110c2c2d13cc5e", "time_min": 0, "state_version": 1}。完整响应同时含 roads、buildings、scenario 与来源。
初始是第 60 分钟、v0，第一次切到第 0 分钟后为 v1。激活不同时间片增加版本，同帧请求不递增。
预览不带运行版本且无人工封路覆盖。缺失的建筑风险显示「未评估」。激活后按 road_id 与 building_id 更新地图，
用新 roads 检查旧 route.road_ids。发现 closed 则标为受影响，以原执行车辆的确认节点和原任务调用现有重规划，
使用新的 state_version 和旧的 previous_dispatch_index。未受影响的路线保留其历史版本。切换期间禁用冲突操作。

409 时重新并行读取 /timeline、/state、/history，再检查历史包装中的 state_version 与当前状态一致。
现有前端以最后一个人工封路版本比对历史，接时间轴时改用 history.state_version。
过期切换、封路或派车请求不自动重试。不存在的时间片返回 404。
