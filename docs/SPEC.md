# 超声复扫操作契约

`register` 接受 `panel`, `origin`, `cells`, `max_cells`, `max_entries`，`cells` 中使用 `material`, `support`, `blocked`。编码器地址为绝对整数，区间均左闭右开。`track` 查询一个试件，`track-window` 带 `start`, `stop`，`tracks` 返回全部网格登记。`travel` 返回指定试件的安全行程及支撑件范围。

`intake` 需要 `panel`, `transmission`, `rows`。行包含 `event`, `position`, `amplitude`, `gain`, `useful`。`echo-inventory` 查试件导入清单，`echo-event` 需 `panel` 与 `event`。`screen` 以 `panel`, `limit`查看回波筛查，`contrast` 比较两个试件 `first`, `second` 的告警比例。

`preview` 接受 `panel`, `windows`，每段为 `start`, `stop`。`plan` 还要 `shift`, `machine`, `limit`。`order`、`outstanding` 以 `order` 查询，`orders` 可按 `panel`、可选 `shift` 查。`traverse` 需 `order`, `leg`, `machine`, `pass_id`, `start`, `stop`, `peak`，记录实际运动的位置与回波峰。`receipt` 按 `order`, `pass_id` 找原回单。`integrity` 以 `order` 查实走差额，`closeout` 则附 `panel` 限定试件。

`stencil` 按请求顺序查询 `positions` 的编码器状态、是否要求回波及是否能走查。`capacity` 统计物料、支撑、阻挡和最大连续行程。`echo-quality` 按 `panel`, `transmission` 检索采集质量，`echo-range` 用半开区间检索原始记录。`thresholds` 按 `limits` 返回同源多阈值结果，`reading` 以 `position` 查询归一化读数及相应编码器状态。

`compare-routes` 传 `panel` 和 `{name, windows}` 列表，返回每条人工路线的进出次数及剩余步数。`machine-lineup` 按 `panel`, `machine` 查看当前候选复扫单；`plan-lengths` 查原计划长度。`passes` 以 `order` 查走查簿，支持可选 `machine`。`region-passes` 按 `order`, `start`, `stop` 查范围计划与实走差额，`leg-report` 返回某 `leg` 的单段回单明细，`shift-recap` 按 `panel`, `shift` 查每张复扫单实绩，`station-totals` 返回试件的登记统计。

## 交班证据与续做（新增）

`evidence` 接受 `panel`, `limit`，把编码器地图与去重、倍率归一后的回波剖面逐格对齐，返回：`cells`（每格 `classification` 为 `over-limit`/`normal`/`missed`/`exempt-support`/`blocked`，含归一 `level`、事件身份、原始/被排除行数与 `gap_reason`）、`denominators`（`required_material` 应观测分母、`observed_positions`/`observed_required_material` 已观测分母、`exempt_support`、`blocked`、`alert_positions`）、`ratios`（`alerts_over_observed` 即筛查的 `2/6=1/3`，以及 `observed_over_required`、`alerts_over_required`、`missing_over_required`）、`ranges`（`missing_required`/`exempt_support`/`blocked`/`alert` 半开区间）和 `uncertainty`（无记录确定缺测数、质量排除数、身份冲突数、忽略/重复行数）。结论对分批、调序、同事件重送不变；`useful=false` 或身份冲突的回波不形成覆盖点。

`retrace-plan` 接受 `panel`, `limit`, `shift`, `machine` 与可选 `strategy`（`precise-split` 默认、`single-span`、`auto`）。它从证据的超限格与漏测格导出目标连续段：精确策略在本数据上签发 `[1,3)` 与 `[5,7)`（4 格、2 次进出，用满 `max_entries=2`，不覆盖正常邻格 3、4）；单段策略签发 `[1,7)`（6 格、1 次进出）。计划文档内的 `strategy` 块持久化 `target_positions`、`covers`、`cost`（含 `max_cells/max_entries` 与余量）、`untouched_normal_neighbors`、`consequence` 与 `alternative`。任何窗口含 `blocked` 格或超出格数/进出预算都在落单前拒绝，且不创建工单。

`remainder` 接受 `order`（可带 `panel` 仅作一致性上下文），按该单全部回单区间对每条计划腿做区间差，返回每腿 `queue_state`、几何 `physical_state`（`open`/`partial`/`complete`）、`remaining` 余段、`passes` 明细以及订单级 `covered_cells`/`remaining_cells`/`resumable`。`traverse` 允许同一腿在不同 `pass_id` 下多次提交（短行程→重启→续段）；同一 `(order, pass_id)` 同运动重发原样返回旧回单，同身份不同运动报冲突。队列腿状态只表示“该腿已有回单上报”，真正未扫格始终由回单区间差与 `closeout` 裁定，部分行程不会提前结案；旧回单文档永久只反映当次实际走过的区间与格数。

可复现入口：`bash scripts/demo_shift.sh`（CLI 与 HTTP 共用 `--db` 台账，含停顿续做的跨进程/跨协议演示）；`PYTHONPATH=src python3 -m sonicstrip shift` 与 `python3 scripts/shift_handover.py all` 为单进程完整叙事。详见 `docs/HANDOVER.md`。
