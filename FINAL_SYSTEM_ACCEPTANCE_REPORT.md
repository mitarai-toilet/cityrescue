# CITYRESCUE AI 最终系统验收报告

- **团队** ResQ
- **实测日期** 2026-12-13，18:20:27–18:22:24（北京时间）
- **受验提交** `37c810d399f931266bd3a9a49030031d1801c698`（`integration/v0.2`）
- **技术结论** **READY FOR RELEASE**，范围为校园模拟演练软件。GitHub 发布状态以合并记录与版本标签为准。

## 环境与证据

Windows，Python 3.11 系列，Node.js，Vite 8.3.8，Uvicorn 同机 HTTP，Microsoft Edge 实际浏览器。验收批次启动时受 Git 追踪的文件无修改。本轮只补充文档和证据，业务代码、测试、配置及数据与受验提交一致，沿用该批结果。

- [23 项检查摘录](docs/release-evidence/acceptance-summary.json)保留原执行时间、退出码和结果。保存的原始批次位于 `.cityrescue/acceptance/20261213-182027-2df3b19d/`，该目录由验收工具在本地生成。
- 实际 Edge 截图覆盖[正式校园](docs/release-evidence/formal-01-campus.png)、[洪涝时间轴](docs/release-evidence/formal-02-flood.png)及[重规划解释](docs/release-evidence/formal-04-explanation.png)。正式 HTTP 全流程核验了 37 个实际响应。
- 正式数据目录为 `data/campuses/seu_sipailou/`，备用数据目录为 `data/fixtures/synthetic_campus/`。四牌楼路网与建筑来自 OpenStreetMap / Overpass，使用 ODbL 1.0。[来源及许可](docs/DATA_SOURCE_AND_LICENSE.md)

## 正式演练配置

| 项目 | 受验配置 |
| --- | --- |
| 空间数据 | `SEU-SPL-01`，1,616 个节点、717 段道路、113 栋建筑，`verified=false` |
| 通行限制 | 66 段 `permissive`、16 段 `private`、17 段 `permit` 暂按受限处理 |
| 洪涝 `SEU-SPL-FLOOD-01` | 假设降雨 80 mm/h、排水 10 mm/h，警戒 0.10 m、封闭 0.30 m，seed 42。`SEU-SPL-R00143-T003` 汇水系数为 5，`SEU-SPL-B00067` 风险用关联道路水深作代理。0 至 60 分钟，每 10 分钟一帧 |
| 地震 `SEU-SPL-EARTHQUAKE-01` | seed 43。固定关闭 `SEU-SPL-R00142-T003`，将 `SEU-SPL-B00067` 标记为高风险。接口对本场景提供单个生效快照 |
| 救援 | 两辆演练车辆，三项模拟任务。首轮分配两项，释放第一辆车后分配第三项 |

## 发布条件验收

| 验收项 | 结论 | 实测证据 |
| --- | --- | --- |
| 四牌楼正式空间数据 | PASS | HTTP 核对校区和实体数量，Edge 渲染真实路网及建筑轮廓并显示 OSM 署名 |
| 正式配置预检 | PASS | 正式配置 `WARNING`、退出 0，记录数据局限。缺配置 `BLOCKED`、退出 2 |
| 道路通行限制 | PASS | 报出 99 条限制，正式路线未使用受限路段。人工解封后仍保留灾害禁行及权限限制 |
| 洪涝多时间片联动 | PASS | 实际计算并预览和激活全部七帧，末帧示例路段水深 0.39 m。预览保留当前版本，激活更新版本与地图状态 |
| 地震情景 | PASS | Edge 创建正式地震运行并派车，核对禁行、建筑风险、未评估提示和独立运行 |
| 多车辆救援调度 | PASS | 首轮 `V01→E01`、`V02→E02`，`E03` 显示车辆已分配完。完成 `E01` 后 `V01` 接手 `E03`，`V02` 状态保持 |
| 人工封路及重规划 | PASS | 封闭 `SEU-SPL-R00142-T003` 后原车原任务绕行，同机演练案例 ETA 约从 0.50 增至 0.69 分钟，另一车辆路线保持可用 |
| 异常情况处理 | PASS | 正式 HTTP/Edge 覆盖不可达、无可用车、非法节点 422、过期版本 409、重复操作及网络/部分资源恢复。车辆能力不匹配由独立自动化用例覆盖 |
| 规则决策解释 | PASS | 实测显示分配、未分配、绕行、不可达与权限限制。解释内容源于保存的计算结果 |
| `evidence_ids` 证据绑定 | PASS | Edge 查询调度与重规划的实际记录。历史解释使用原运行与原版本状态 |
| 调度历史及复盘 | PASS | 核对新旧路线、状态版本、时间片切换后的历史结果，以及页面刷新恢复 |
| 一键启动与停止 | PASS | 预检、后端健康、校园 HTTP 及前端就绪均实测。重复启动、端口占用和超时受到保护，安全停止后端口释放 |
| 备用演示模式 | PASS | 独立启动 `SIM-CAMPUS-01`，实际 C/D Provider、HTTP 与 Edge 回归通过 |
| 后端自动化测试 | PASS | **126 passed，0 failed，0 skipped**，34.67 秒，1 条 TestClient/httpx 弃用告警，覆盖纳入正式测试的 C 模型用例 |
| 前端构建 | PASS | TypeScript 检查及 Vite 生产构建通过，构建有包体积提示 |
| Edge 端到端验收 | PASS | 正式与备用环境均完成关键业务操作，并通过重启后的界面恢复用例 |
| 系统稳定性 | PASS | 同一组端口完成三次独立正式启动、操作及停止。后端重启后过期运行返回 404，前端提示创建新运行 |

三轮正式服务就绪耗时约为 1.50、1.48、1.51 秒，备用约为 1.30 秒，计时从启动服务开始。正式调度及重规划实测请求约为 245–271 ms，属于同机回环样本。

## 修复和保留限制

阶段 B 补齐了地图上的 OSM 署名和数据局限提示，并使浏览器验收使用实际校园 ID、状态版本及正式接口。本轮核对未发现新的阻断问题，补充了受验版本、公开证据及操作说明。

99 段待核验道路保留限制，天津路门内侧连接仍不完整，车速和部分建筑高度为估算。洪涝与地震影响、车辆及任务均为演练假设，ETA 为模型估计。运行、历史和证据随后端进程重启失效。当前解释采用规则和真实记录，现实指挥前需要现场核验与人工决策。

```powershell
.\scripts\preflight.ps1
.\scripts\start.ps1
.\scripts\stop.ps1
.\scripts\start_demo.ps1
.\scripts\acceptance.ps1 -Scope All
```

[安装与运行](README.md) · [四牌楼配置与排错](docs/SIPAILOU_INTEGRATION_GUIDE.md) · [提交材料事实表](docs/FINAL_SUBMISSION_FACTS.md)
