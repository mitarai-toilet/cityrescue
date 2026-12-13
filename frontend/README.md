# CITYRESCUE 前端

## 正式集成

在仓库根目录启动统一后端。默认使用合成校园、C 灾害模型与 D NetworkX 调度。

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.configured_app:create_configured_app --factory --host 127.0.0.1 --port 8000
```

在另一终端：

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run dev -- --host 127.0.0.1
```

浏览器打开 http://127.0.0.1:5173。Vite 同源代理 /api，默认目标为 8000。
后端使用其他端口时，启动 Vite 前设置 `$env:CITYRESCUE_API_URL`。
正式模式保持 `VITE_CITYRESCUE_MODE` 未设置，部署静态构建时需要同源代理 /api。
构建命令为 `npm.cmd run build`。正式浏览器检查位于 `checks/unified.browser.js`。

校园路网就绪后会先显示地图。建筑、灾害情景和演练车辆与任务各自加载，失败时可在对应区块重试。没有演练输入时，仍可启动已加载的灾害情景、查看时间片和手动登记求救任务。车辆尚未加载时，派车操作不可用。

可用 C 的部分四牌楼数据复验这条流程。按上方启动正式后端前，在仓库根目录执行 `$env:CITYRESCUE_DATA_DIR = (Join-Path $PWD 'member_c/sipailou/spl_campus')`，然后在 Edge 运行 `frontend/checks/partial-campus.browser.js`。该目录能提供真实片区路网、建筑和灾害情景，未提供车辆和任务输入。它用于验证部分接口可用时的前端行为。

### 洪涝时间轴与决策解释

1. 「灾害情景」选择洪涝并启动。在地图下方「洪涝时间轴」点击任一时刻查看仿真记录。
2. 点「返回当前」结束预览，或点「设为当前时间片」让该时刻参与后续调度。预览只显示模型帧，生效状态包含人工封路。切换发生版本冲突时，页面会同步后端的当前状态，确认后可重新操作。
3. 载入演练任务并调度。若时间片变化导致路线受阻，在结果区选中受阻任务，确认右侧车辆所在节点后点击「重规划」。
4. 展开「调度结果」→「查看调度历史」→ 对应行的「查看解释」。展开「本次计算证据」查看当时的状态、车辆、任务和算法输出。重规划还有「原调度证据」，可以对照前后时间、路段与 ETA。

当前版本和预览时间分别标在地图与时间轴。建筑风险缺失时显示「未评估」。解释和证据读取自该次调度记录，后续时间片切换不改变历史记录。

### 阶段四专项回归

默认合成校园用于常规验收。若要复现洪涝自身封闭 `SIM-R01` 并触发路线改道，使用 E 的后端测试生成一份独立的合成测试数据。以下命令使用仓库根目录下此前不存在的 `.playwright-cli/stage4-synthetic`，可以换用另一个空闲路径。该数据仍由正式 C 模型计算，并交给 D 的正式调度算法。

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

四牌楼正式端到端验收使用 A 交付给 E 的已核验数据包。上述正式接口验收使用合成校园。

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
