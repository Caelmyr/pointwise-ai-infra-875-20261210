# 超声复扫操作契约

`register` 接受 `panel`, `origin`, `cells`, `max_cells`, `max_entries`，`cells` 中使用 `material`, `support`, `blocked`。编码器地址为绝对整数，区间均左闭右开。`track` 查询一个试件，`track-window` 带 `start`, `stop`，`tracks` 返回全部网格登记。`travel` 返回指定试件的安全行程及支撑件范围。

`intake` 需要 `panel`, `transmission`, `rows`。行包含 `event`, `position`, `amplitude`, `gain`, `useful`。`echo-inventory` 查试件导入清单，`echo-event` 需 `panel` 与 `event`。`screen` 以 `panel`, `limit`查看回波筛查，`contrast` 比较两个试件 `first`, `second` 的告警比例。

`preview` 接受 `panel`, `windows`，每段为 `start`, `stop`。`plan` 还要 `shift`, `machine`, `limit`。`order`、`outstanding` 以 `order` 查询，`orders` 可按 `panel`、可选 `shift` 查。`traverse` 需 `order`, `leg`, `machine`, `pass_id`, `start`, `stop`, `peak`，记录实际运动的位置与回波峰。`receipt` 按 `order`, `pass_id` 找原回单。`integrity` 以 `order` 查实走差额，`closeout` 则附 `panel` 限定试件。

`stencil` 按请求顺序查询 `positions` 的编码器状态、是否要求回波及是否能走查。`capacity` 统计物料、支撑、阻挡和最大连续行程。`echo-quality` 按 `panel`, `transmission` 检索采集质量，`echo-range` 用半开区间检索原始记录。`thresholds` 按 `limits` 返回同源多阈值结果，`reading` 以 `position` 查询归一化读数及相应编码器状态。

`compare-routes` 传 `panel` 和 `{name, windows}` 列表，返回每条人工路线的进出次数及剩余步数。`machine-lineup` 按 `panel`, `machine` 查看当前候选复扫单；`plan-lengths` 查原计划长度。`passes` 以 `order` 查走查簿，支持可选 `machine`。`region-passes` 按 `order`, `start`, `stop` 查范围计划与实走差额，`leg-report` 返回某 `leg` 的单段回单明细，`shift-recap` 按 `panel`, `shift` 查每张复扫单实绩，`station-totals` 返回试件的登记统计。
