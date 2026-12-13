# CITYRESCUE 前端

## 正式集成

先按仓库 README 安装依赖，再从仓库根目录启动前后端。默认使用四牌楼数据、C 灾害模型与 D NetworkX 调度。

```powershell
.\scripts\start.ps1
.\scripts\stop.ps1
```

两端就绪后自动打开 http://127.0.0.1:5173。脚本设置 Vite 的同源 API 代理。
用 `.\scripts\start_demo.ps1` 显式启动备用合成校园。正式浏览器验收运行
`.\scripts\acceptance.ps1 -Scope Formal`，复用 `checks/unified.browser.js`。

校园路网就绪后会先显示地图。建筑、灾害情景和演练车辆与任务各自加载，失败时可在对应区块重试。没有演练输入时，仍可启动已加载的灾害情景、查看时间片和手动登记求救任务。车辆尚未加载时，派车操作不可用。

部分资源故障由正式浏览器回归中的请求中断和重试覆盖。独立的 `checks/partial-campus.browser.js` 保留用于开发时的部分数据接口验证。

### 四牌楼正式系统展示

[前端演示图册与操作步骤](SIPAILOU_DEMO.md) 包含校区总览、洪涝预览、调度、封路绕行、计算证据和地震情景六张 Edge 实测图。

默认视野和「回到校区」对准四牌楼大礼堂至南门一带。缩小地图可查看外围路段，视野调整不会裁剪路网或改变调度结果。蓝色方形十字代表车辆，玫红色圆形感叹号代表求救点。蓝色实线为当前路线，深色虚线为旧路线。红色封闭路段与紫色权限限行路段均不可通行。建筑列表优先显示高风险建筑，灰色表示未评估，可在列表内滚动查看全部建筑。

桌面端在右侧「演练控制」内滚动到「道路管制」和「车辆调度」。窄屏端的控制区位于地图与结果下方。校区空间数据、许可和核验范围见[四牌楼数据包说明](../data/campuses/seu_sipailou/README.md)，仿真条件见[集成指南](../docs/SIPAILOU_INTEGRATION_GUIDE.md)。

### 洪涝时间轴与决策解释

1. 「灾害情景」选择洪涝并启动。在地图下方「洪涝时间轴」点击任一时刻查看仿真记录。
2. 点「返回当前」结束预览，或点「设为当前时间片」让该时刻参与后续调度。预览只显示模型帧，生效状态包含人工封路。切换发生版本冲突时，页面会同步后端的当前状态，确认后可重新操作。
3. 载入演练任务并调度。若时间片变化导致路线受阻，在结果区选中受阻任务，确认右侧车辆所在节点后点击「重规划」。
4. 展开「调度结果」→「查看调度历史」→ 对应行的「查看解释」。展开「本次计算证据」查看当时的状态、车辆、任务和算法输出。重规划还有「原调度证据」，可以对照前后时间、路段与 ETA。

当前版本和预览时间分别标在地图与时间轴。建筑风险缺失时显示「未评估」。解释和证据读取自该次调度记录，后续时间片切换不改变历史记录。

### 阶段四专项回归

以下专项使用备用合成校园。若要复现洪涝自身封闭 `SIM-R01` 并触发路线改道，使用 E 的后端测试生成一份独立的合成测试数据。以下命令使用仓库根目录下此前不存在的 `.playwright-cli/stage4-synthetic`，可以换用另一个空闲路径。该数据仍由正式 C 模型计算，并交给 D 的正式调度算法。

```powershell
rtk proxy .\.venv\Scripts\python.exe -c "import sys; from pathlib import Path; sys.path.insert(0, 'tests'); from test_timeline_api import configure_evolution_dataset; configure_evolution_dataset(Path('.playwright-cli/stage4-synthetic'))"
$env:CITYRESCUE_DATA_DIR = (Join-Path $PWD '.playwright-cli/stage4-synthetic')
rtk proxy .\.venv\Scripts\python.exe -m uvicorn backend.configured_app:create_configured_app --factory --host 127.0.0.1 --port 8000
```

运行正式模式 Vite 后，在仓库根目录使用新的 Edge 会话跑专项。

```powershell
rtk proxy npx.cmd --yes --package @playwright/cli@0.1.25 playwright-cli -s=cityrescue-b-stage4 open 'http://127.0.0.1:5173/?capture' --browser=msedge
rtk proxy npx.cmd --yes --package @playwright/cli@0.1.25 playwright-cli -s=cityrescue-b-stage4 run-code --filename frontend/checks/stage4.browser.js
rtk proxy npx.cmd --yes --package @playwright/cli@0.1.25 playwright-cli -s=cityrescue-b-stage4 close
```

专项检查包括全部时间片切换、预览与生效隔离、建筑风险和道路水深、人工封路保留、409 恢复、同车重规划，及正常、未分配、重规划、不可达的真实解释。加载失败与重试由浏览器注入一次 404 和断网来验证。带 `?capture` 时写入 [洪涝时间轴](../output/playwright/cityrescue-b-stage4-timeline.png) 和 [重规划解释](../output/playwright/cityrescue-b-stage4-explanation.png)。

**2026-12-06 验收记录**

| 检查 | 实测结果 |
| --- | --- |
| 正式模式 Edge 回归 | 通过。默认合成校园完成初始化、洪涝与地震调度、同车重规划、不可达、无可用车辆及冲突恢复。 |
| 阶段四 Edge 专项 | 通过。7 个时间片均经过生效验证。第 60 分钟时洪涝封闭 `SIM-R01`，`SIM-V1` 为 `SIM-E1` 改走 `SIM-R13 → SIM-R15`，ETA 从 0.90 增至 1.32 分钟。人工封闭的 `SIM-R03` 保留，前后两次计算证据可查询。 |
| 九龙湖独立模式 Edge 回归 | 通过。325 个演练路段的几何与 OSM 匹配，封路绕行和版本冲突恢复正常。 |
| 构建与后端自动化 | Vite 构建通过，仍有大于 500 kB 的产物提示。`python -m pytest -q tests member_c` 为 109 通过，1 条 Starlette 弃用提示。 |

上述 12 月 6 日正式接口验收使用合成校园。当前四牌楼数据包已通过后端加载检查，现场核验范围以数据包说明为准。

## 九龙湖独立模式

下文为独立九龙湖工程。启动其 Vite 前设置
`$env:VITE_CITYRESCUE_MODE = 'exercise'` 和 `$env:CITYRESCUE_API_URL = 'http://127.0.0.1:8002'`。

### 本地启动

需要 Node.js、npm 和已安装仓库根目录 `requirements.txt` 的 Python 环境。页面使用本地 OpenStreetMap 数据绘制九龙湖校区。启用演练后，车辆、求救点、路况和路线叠加在同一个地图画布上。演练图层可以隐藏，地图视角会保留。

在仓库根目录启动独立演练后端：

```powershell
.\.venv\Scripts\python.exe frontend/reference/serve_exercise.py --backend . --port 8002
```

启动器将九龙湖数据传给当前集成分支的 FastAPI 和 NetworkX，监听 127.0.0.1:8002。另开终端，在 `frontend/` 运行：

```powershell
npm.cmd ci
npm.cmd run dev -- --host 127.0.0.1
```

打开 [调度工作台](http://127.0.0.1:5173/)。如需更换后端端口，给启动器传 `--port`，并在启动 Vite 前设置 `$env:CITYRESCUE_API_URL`。Vite 的 `/api` 代理仅适用于开发模式，部署静态站点时需配置同源 API。

### 演练

1. 启动洪涝情景，载入三项演示任务，再点击「调度待处理任务」。地图上会显示两辆车的路线，还有一项任务待分配。
2. 在 `JL-E1 · JL-V2` 的结果内点击「开始执行」。保持车辆确认节点不变，在「查看路线上的路段」中选择第二段 `JL-R300165443-36`。
3. 右侧「道路管制」会选中该路段。点击「封闭道路」，再点击「重规划 JL-E1」。同一辆车会绕开该路段，ETA 从 **2.07** 分钟更新为 **3.57** 分钟。蓝色实线表示当前路线，深色虚线表示旧路线。
4. 可继续添加任务、标记执行任务完成并释放车辆。切换到地震情景时，页面会要求确认是否清除本标签页的演练记录。

道路几何和长度来自 OpenStreetMap，路网覆盖指定校区范围内可连通的部分道路。演练采用统一假设车速 24 km/h，灾情、临时封路位置及车辆和求救点均为模拟。道路条件、校内车辆权限和校区数据尚未线下核验。台账仅在当前标签页保存，调度后端重启后需要启动新运行。详见 [地图数据来源](reference/README.md)。

### 验收

从仓库根目录运行。测试使用真实 FastAPI 和 NetworkX，验证底图与演练图层共用画布、路段几何来自 OSM，以及首次调度、追加任务、同车封路绕行、不可达、版本冲突和同步恢复。

```powershell
rtk proxy npx.cmd --yes --package @playwright/cli@0.1.25 playwright-cli -s=cityrescue-b-regression open http://127.0.0.1:5173/ --browser=msedge
rtk proxy npx.cmd --yes --package @playwright/cli@0.1.25 playwright-cli -s=cityrescue-b-regression run-code --filename frontend/checks/dispatch.browser.js
rtk proxy npx.cmd --yes --package @playwright/cli@0.1.25 playwright-cli -s=cityrescue-b-regression close
```

打开页面的 URL 后可加 `?capture` 重拍 [校区底图](../output/playwright/cityrescue-b-campus.png)、[首次调度](../output/playwright/cityrescue-b-before.png) 和 [封路重规划](../output/playwright/cityrescue-b-after.png)。
