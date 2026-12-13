# D 岗提交验收记录

正式团队数据和 12 月 13 日四个场景的验收见 [四牌楼正式调度交付](D_OFFICIAL_SIPAILOU.md)。本页保留此前独立演练的浏览器留证与版本说明。

## 数据与版本

本次使用东南大学四牌楼校区 `SEU-SPL-01` 的实际道路和建筑。A 空间包采用 [`aa8ae31`](https://github.com/mitarai-toilet/cityrescue/commit/aa8ae31)，包含 1,616 个节点、717 段道路和 113 栋建筑。E 后端以 [`24709f6`](https://github.com/mitarai-toilet/cityrescue/commit/24709f6) 为基础，测试副本接入本次 D09 改动。浏览器使用 B 的 [`e07bca8`](https://github.com/mitarai-toilet/cityrescue/commit/e07bca8)，沿用其原页面。A、B、C、E 的原分支文件由各成员维护。

演练使用 D 的两车三任务及固定洪涝、地震情景。两组情景由 C 的模型以 `seed=42` 计算，水深、车速、ETA 和通行管制按演练假设使用。实际道路沿用 A 的 OSM 数据及原始 ID，`verified=false` 表示尚未经现场控制点核验。地图数据 © OpenStreetMap contributors，采用 ODbL 1.0。合成情景和固定禁行策略见[四牌楼演练说明](D_FORMAL_INTEGRATION.md)。

## D 岗验收

| 计划项 | 交付或验收依据 |
| --- | --- |
| D03 路网断点、方向、跨层 | [拓扑报告](D_SIPAILOU_TOPOLOGY.md)记录正式空间包的端点核对、无共享节点的二维交叉及不同标记层级的不可直接换路检查。 |
| D08、D10、D13 派车、占用、四类回归 | 冻结契约下两辆车各分配一次，第三个任务待分配。正常、封路绕行、出路全封和无车回归均可用脚本复跑。报告校验禁行路段未进入有效路线。 |
| D09 途中受阻 | `POST /api/v1/dispatch/replan` 支持明确报告车辆仍在某路段上。若该路已封闭，保留原车原任务，返回空路线、空 ETA 和人工确认安全节点的提示。下游确认安全节点后可沿用原派车记录，在相同路况版本恢复重算。请求字段说明见[调度交付文档](D_DISPATCH.md)。 |
| D12、D14 固定演练、路线与解释 | [HTTP 证据](../output/dispatch/sipailou-http-report.json)记录两个灾种的旧路线、重规划和不可达解释引用。校验同次车辆、任务、快照版本、封路和 ETA 一致，读取解释不修改历史。 |
| D15 页面复验与留证 | 同一台本机用 Edge 开启三个独立会话，每轮在 B 页面完整走查洪涝和地震派车、封路、原车绕行与不可达。保存 [浏览器复验记录](../output/dispatch/sipailou-browser-report.json)、[四牌楼封路绕行](../output/dispatch/sipailou-01-detour.png)和[四牌楼完全不可达](../output/dispatch/sipailou-02-unreachable.png)。本机复验供组内终验复用，队长在实际提交环境确认最终整合版本。 |

D 分支 87 项 pytest 测试通过。接入 D09 后，E 的解释和时间轴 7 项测试通过。B 原版通过 TypeScript 检查及 Vite 生产构建。三轮页面复验中，`D-SPL-E2` 的人工封路绕行均保留 `D-SPL-V1`，路线从 5 段、约 0.42 分钟改为 6 段、约 1.01 分钟。随后封闭起点全部出路时返回空路线和空 ETA。

## 复跑方法

先按[四牌楼演练说明](D_FORMAL_INTEGRATION.md)生成工作数据目录。使用 [适配 E 集成代码的 D09 补丁](../output/dispatch/CITYRESCUE_D09_E_24709f6.patch)接入 D09，再用 E 的后端入口启动。补丁在 E `24709f6` 的后端代码上复验，E 的解释证据、洪涝时间轴和派车未分配原因均沿用现有逻辑。

后端启动后执行本仓库的取证脚本。脚本单独创建内存运行，对该运行执行派车与封路并校验返回结果。

```powershell
python -m scripts.check_dispatch_release --port 8000 --campus-id SEU-SPL-01 `
  --scenario D-EXERCISE-SPL-flood --scenario D-EXERCISE-SPL-earthquake `
  --from-node SEU-SPL-N00671 --to-node SEU-SPL-N00656 `
  --hazard-closed SEU-SPL-R00141-T001 --manual-road SEU-SPL-R00141-T005 `
  --exercise-inputs --check-flood-timeline --restricted-road SEU-SPL-R00205-T001 --check-mid-segment
```

从 B 的原项目运行前端，保持正式后端模式，按 B 的说明配置其 API 地址。在可加载 Playwright 的 Node.js 环境下运行以下脚本。若 Playwright 安装在其他目录，可通过 `CITYRESCUE_PLAYWRIGHT_MODULE` 指定其模块路径。默认使用 Edge、端口 5173，也可用 `CITYRESCUE_BROWSER_CHANNEL` 和 `CITYRESCUE_BROWSER_URL` 配置本地环境。

```powershell
node scripts/check_sipailou_browser.cjs '<浏览器证据目录>'
```

页面当前支持从手工确认的节点重规划。设备或前端知道车辆仍停留在路段时，可把路段观测作为新字段交由后端安全处理。提交演练以本记录注明的固定情景为准，最终情景及通行策略由组内确认。
