# 四牌楼校区灾害演练｜成员 C

[五项情景假设复核](C_ASSUMPTIONS.md) · [敏感性与地震路线对照数据](C_ASSUMPTIONS.json)

本版使用 A 的正式校区 SEU-SPL-01（1,616 节点、717 路段、113 栋建筑）。情景沿用 SPL-flood、SPL-earthquake，按校区目录加载。复用 member_c/hazard.py、backend.c_hazard.CProvider 和集成分支的 NetworkXDispatchProvider。复核基线为 integration/v0.2 提交 cb0ac62。

## 1　如何复验

将交付包内的 data、docs、scripts、tests 合入对应仓库目录。在仓库根目录使用已安装 requirements.txt 的 Python 环境。

```powershell
python -m scripts.prepare_c_sipailou
python -m scripts.preflight --data-dir data/campuses/seu_sipailou
python -m scripts.review_c_assumptions
python -m scripts.verify_c_sipailou
python -m pytest -q tests/test_formal_sipailou.py tests/test_preflight.py
$env:CITYRESCUE_DATA_DIR = (Resolve-Path data/campuses/seu_sipailou).Path
python -m uvicorn backend.configured_app:create_configured_app --factory
```

第一条命令只比对空间参数。A 更新路网后先复核道路 ID、影响名单与准入规则，再运行 `python -m scripts.prepare_c_sipailou --write` 刷新两类情景的基础限制和洪涝的建筑映射。危险路段与地震建筑等级由人指定。正式数据目录内的 vehicles.json 和 events.json 直接采用 D 在 8daa197 中给出的两车三任务。前端默认模式可从 /api/v1/campus/dispatch-inputs 读取。

## 2　演示顺序

单车用 D-SPL-V1 接 D-SPL-E1，起点为南门附近 SEU-SPL-N00671，终点为大礼堂附近 SEU-SPL-N00656。下文省略 SEU-SPL- 前缀。两车三任务的调度独立复验，见[完整路径和分配记录](C_SIPAILOU_TEST.json)。

1. 新建洪涝运行，初始为第 60 分钟。把 0 分钟设为当前，再派车。路线沿中央大道，经过 R00141-T001。预览只读，设为当前才更新版本。
2. 同一起点逐帧独立选路，比较 10、20、30 分钟。20 分钟 T001 进入警戒，路线从 T004 转入 R00164-T001，仍为 9 段。30 分钟绕行通道也出现警戒，车辆改走群贤路一侧。
3. 验证发车前重规划时，从第 0 分钟的原调度记录出发，将 50 分钟设为当前，并用原车、原任务、当前版本及原调度索引调用 /api/v1/dispatch/replan。此时 T001 已关闭。时间片表示不同的灾情条件，不代表车辆已行驶 50 分钟。
4. 确认车辆沿 R00141-T006 到达 N01244，关闭下一段 T005。任务设为 in_progress，按最新版本重规划。车辆经 T006 返回再绕行。再封 T006，剩余的 R00290 为步道，结果不可达、路线为空、ETA 为 null。解封 T006，恢复 14 段路线。
5. 新建地震运行可复验相同的途中封路、不可达与恢复过程。固定地震只发布第 60 分钟快照。

## 3　空间适配与限制

- OSM way 237022770 的旧首段 SPL-R237022770-1 和正式 R00141-T001 的两端坐标一致。其余段按正式拓扑识别，旧第 2、3 段合成当前 T002。大礼堂 236944775 对应 B00089，孟芳图书馆 236945093 对应 B00056。
- 按 D 的 prepare_sipailou_dispatch.py 口径，旁表 access 非空或 highway 不在 primary、primary_link、secondary、tertiary、unclassified、residential、living_street、service 中的路段取并集。共 350 段从第 0 分钟受限，写入 manual_closed_from_min。可参与演练的路段共 367 段。解封运行时人工覆盖后仍执行基础限制。可视化和统计应单列这 350 段，避免误报为洪涝新增禁行。
- 当前预检按 access 属性识别的 99 段已包含在这 350 段内，其余 251 段由道路类型筛除。两个数不能相加。若后续修改通行许可，需同步复核两个情景中的基础限制与救援车道候选集。
- 建筑外轮廓和道路折线以纬度 32.058° 为基准投影到局部米制平面。取各外环与可用道路所有线段的最短距离，距离相同按道路 ID 排序。以 20 米作为本次演练邻近上限，控制远距离误配。88 栋关联成功，24 栋超距，南门与道路图形相交也留作 unknown。健雄院到 R00152 约 2.57 米，孟芳图书馆到 R00164-T003 约 7.71 米。长路段的多栋关联建筑共用一个暴露等级。
- 正式空间数据来自 A 的 [校区数据包](../data/campuses/seu_sipailou/README.md)，© OpenStreetMap contributors，ODbL 1.0。校区 verified=false，通行条件和速度尚待现场核验。

## 4　洪涝模型与参数依据

初始水深为零。对每段道路按恒定雨强和等效排水计算，水深 h(t) = max(0, I × F − Q) × t / 60000。I、Q 的单位为毫米/小时，分别取 80 和 10。F 为无量纲的有效汇水倍率，t 为分钟。除以 60 将分钟换算为小时，再除以 1000 将毫米换算为米。净流入非正时积水保持为零。

水深保留六位小数，达到 0.10 米进入 caution，达到 0.30 米进入 closed。邻路水深对应建筑低、中、高暴露。D 先删除禁行边，再按行驶时间与警戒代价之和选路。每段警戒代价 3 分钟，行驶时间按 0.06 × 长度（米）/ 速度（千米/小时）求和，单独计入 ETA。

沿用原样例的雨强、排水和中央大道主段参数。新增倍率按希望观察到的阈值时刻设计。对于 I、t 均为正的情况，F = (60000h/t + Q)/I。T001 的净流入为 390 毫米/小时，理论警戒和禁行时刻约为 15.38、46.15 分钟，首个命中采样分别在 20、50 分钟。

|路段|倍率 F|首个警戒帧|首个禁行帧|
|---|---:|---:|---:|
|香园餐厅附近 R00282|7.75|10|30|
|体育馆附近 R00278|6|20|40|
|中央大道 R00141-T001|5|20|50|
|兰园 R00054-T001|4|20|60|
|R00289、R00164-T003、R00135-T003、R00154-T002|2.75|30|未达到|
|中央大道 R00141-T002、T003|2.1|40|未达到|
|其余路段|1|未达到|未达到|

## 5　固定地震与适用范围

地震演练假设中央大道 T001 与孟芳图书馆关联路段 R00164-T003 中断，R00164-T002、R00154-T002、R00154-T003 警戒。水深为 null。建筑字段 risk_level 表示巡查优先级，孟芳图书馆为高，大礼堂与吴健雄纪念馆为中，中心楼为低，另 109 栋为 unknown。道路影响与巡查名单分别设定。

两种灾害均为确定性教学情景，seed 固定为 42，当前计算无随机项。缺少实测高程、管网、积水和建筑鉴定资料。分区倍率、雨强、通行阈值与风险名单均为演练设定。模型省略路段间水流、雨停后消退与结构破坏过程。邻近距离无法确定建筑入口、汇水方向和室内水深。地震等级不表示倒塌概率。
