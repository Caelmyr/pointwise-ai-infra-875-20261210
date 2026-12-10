# 超声复扫工作台

- `track_map` 负责登记试件网格，调用 `register`。
- `echo_intake` 负责收集探头回波批次，调用 `intake`。
- `echo_stats` 负责判断有回波的异常格，调用 `screen`。
- `coverage_windows` 负责核实复扫范围及运动许可，调用 `preview`。
- `retrace_work` 负责查看待复扫区段，调用 `outstanding`。
- `travel_receipt` 负责写入真实行程回单，调用 `traverse`。
- `scan_station` 负责核实试件交班所需的到达覆盖，调用 `closeout`。

编码器保留网格及运行许可。声学采集接收入档与复扫几何互相独立。复扫工作单绑定工位及已核实的计划。工作站允许提交回件和继续查询各区段。`integrity` 提供计划与实走差额，`closeout` 汇总实际走查是否完整。
