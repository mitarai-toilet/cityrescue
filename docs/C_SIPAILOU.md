# 四牌楼校区灾害情景与调度复验

## 接入

基于 integration/v0.2 的 e21a2d0。将本包按目录覆盖到仓库根目录。正式目录为 data/campuses/seu_sipailou，校区 SEU-SPL-01。情景 ID 延用 SPL-flood 与 SPL-earthquake，切换校区目录后新建运行。使用现有 member_c/hazard.py、backend.c_hazard.CProvider 与 backend.networkx_dispatch.NetworkXDispatchProvider。

```powershell
python -m scripts.verify_c_sipailou
$env:CITYRESCUE_DATA_DIR = (Resolve-Path data/campuses/seu_sipailou).Path
python -m uvicorn backend.configured_app:create_configured_app --factory
```

空间数据来自 A 的 1616 个节点、717 段道路和 113 栋建筑，© OpenStreetMap contributors，ODbL 1.0。实地核验状态 verified=false。优先用 OSM 要素号迁移。原 237022770 拆为 R00141 系列，原首段对应 SEU-SPL-R00141-T001。大礼堂 236944775 对应 B00089，孟芳图书馆 236945093 对应 B00056。下文省略 SEU-SPL- 前缀。

## 车辆约束

依据 D 分支 8daa197 的 prepare_sipailou_dispatch.py，读取 A 的道路旁表。access 非空或 highway 不在 primary、primary_link、secondary、tertiary、unclassified、residential、living_street、service 中的路段取并集，共 350 段。两份配置均通过 manual_closed_from_min 从第 0 分钟限制通行，剩余 367 段参与演练。此项为演练假设，运行时撤销人工封路仍保留这些基础限制。下表单列新增洪涝禁行数。

## 洪涝

沿用固定雨强和恒定排水的简化水量平衡。初始水深为零，h(t) = max(0, I × F − Q) × t / 60000。I 为雨强，Q 为等效排水，均为毫米/小时。F 为无量纲汇水倍率，t 为分钟。除以 60 换算小时，再除以 1000 换算米。水深保留六位小数，达到 0.10 米为 caution，达到 0.30 米为 closed。D 在路径成本中为 caution 加 3 分钟，ETA 仅累加路段行驶时间。

雨强 80、排水 10、主段倍率 5 和禁行阈值沿用旧样例及 D 的复验设定。普通路段倍率 1，一小时水深 0.07 米。根据 t = 60000h / (IF − Q) 反推分批进入警戒的倍率。孟芳图书馆、健雄院、吴健雄纪念馆的关联路段取 2.75，中央大道 T002 和 T003 取 2.1。七栋建筑按轮廓外环顶点平均位置选取端点最近的可用道路，以该路水深映射低、中、高暴露，其他建筑为 unknown。

|分钟|T001 水深（米）|警戒段数|洪涝禁行段数|
|---:|---:|---:|---:|
|0|0|0|0|
|10|0.065|0|0|
|20|0.130|1|0|
|30|0.195|4|0|
|40|0.260|6|0|
|50|0.325|5|1|
|60|0.390|5|1|

## 固定地震

以局部道路中断和建筑巡查为演练条件。R00141-T001 禁行，孟芳图书馆附近 R00164-T003 警戒，水深为 null。孟芳图书馆设为高风险，大礼堂与吴健雄纪念馆为中风险，中心楼为低风险，其余 109 栋为 unknown。分级供演练排定巡查次序。后端发布第 60 分钟固定快照。

## D 联调案例与实测

复用 D 的 D-SPL-V1、D-SPL-E1，南门附近 N00671 至大礼堂附近 N00656。验收脚本直接调用集成分支的 dispatch 与 replan_active。每次检查车辆、任务绑定和禁行集合。洪涝时间切换模拟发车前更新情景，车辆位置保持起点。第 50 分钟为时间轴取样，实际警戒代价可能使车辆更早绕行。

|情景|路段数|ETA（分钟）|
|---|---:|---:|
|洪涝 0 分钟，经 T001|9|0.74670|
|切换至 50 分钟，T001 关闭|15|1.36920|
|地震固定封路后|15|1.36920|
|两灾种均沿 T006 到 N01244，再人工封闭 T005，原车执行中重规划|14|1.48935|

最后一行按已确认的位置计算剩余行程。可用路线包含返回起点方向的路段。实测路径见随包测试记录。时间轴切换和人工封路后由脚本显式发起重规划。前端自动触发及 D 本人签核尚待团队确认。

## 模型局限

seed 固定为 42，当前计算无随机项。参数依据为教学演练需要，尚缺现场高程、排水管网、实测积水和建筑抗震鉴定。恒定汇水模型忽略路段间水流和雨后消退。邻路水深仅作暴露代理，地震分级采用人工情景，无结构损伤概率含义。
