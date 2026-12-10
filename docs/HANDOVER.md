# 铸件超声工位交班复盘：双分母证据、精确复扫与停顿续做

本文件记录 `gsb_solo_875_1` 班次问题在现有 `sonicstrip` 工程中的查清过程、约定策略、可复现入口与实测结果。所有命令均在仓库根目录执行，Python 3.11、仅标准库。

## 1. 结论：同样的 1/3，不是同样的覆盖

`fixtures/shift.json` 的探头记录（倍率均为 gain=2，按 `amplitude/gain` 归一，事件身份去重）在两块板上都得到 **6 个有效位置、2 个超限**，筛查比例都是 `2/6 = 1/3`：

| 位置 | 事件 | 原始幅度/倍率 | 归一读数 | cast-8 编码器（第一块） | support-8 编码器（第二块） | 证据分类 |
|---:|---|---:|---:|---|---|---|
| 0 | e0 | 8/2 | 4 | material 要求检测 | material | 正常 |
| 1 | e1 | 32/2 | **16** | material | material | **超限**（limit=12） |
| 2 | — | 无记录 | — | **material，要求检测** | **support 免扫支撑** | cast：**适用范围内漏测**；support：免扫 |
| 3 | e3 | 8/2 | 4 | material | material | 正常（既有来源 e3） |
| 4 | e4 | 6/2 | 3 | material | material | 正常（既有来源 e4） |
| 5 | — | 无记录 | — | **material，要求检测** | **support 免扫支撑** | cast：**适用范围内漏测**；support：免扫 |
| 6 | e6 | 40/2 | **20** | material | material | **超限** |
| 7 | e7 | 10/2 | 5 | material | material | 正常 |

关键在编码器地图是独立登记的：同一份探头记录交给第二块试件 `support-8`（`fixtures/support-panel.json`）时，位置 2、5 被标记为 `support`（免扫），因此第二块板“应观测分母”只有 6 个物料格，而这 6 格恰好全部有有效回波——**覆盖 6/6**；第一块 `cast-8` 八格全是要求检测的物料，位置 2、5 没有任何有效回波，是**确定的缺测区间 `[2,3)` 与 `[5,6)`**，覆盖只有 **6/8 = 3/4**。机台在筛查轮次里确实少覆盖了第一块物料板的两个要求格；`1/3` 只是“超限数 / 已观测位置数”，掩盖了分母差异。

新增 `evidence` 操作把两种分母同时给出（实测，CLI/HTTP 一致）：

```json
{
  "panel": "cast-8",
  "denominators": {"registered_cells": 8, "required_material": 8, "exempt_support": 0,
                   "blocked": 0, "observed_positions": 6, "observed_required_material": 6,
                   "alert_positions": [1, 6]},
  "ratios": {"alerts_over_observed": "1/3", "alerts_over_required": "1/4",
             "observed_over_required": "3/4", "missing_over_required": "1/4"},
  "ranges": {"missing_required": [{"start": 2, "stop": 3}, {"start": 5, "stop": 6}],
             "exempt_support": [], "blocked": []},
  "uncertainty": {"missing_cells": 2, "definite_missing_no_record": 2,
                  "missing_quality_rejected": 0, "missing_identity_conflict": 0}
}
```

```json
{
  "panel": "support-8",
  "denominators": {"registered_cells": 8, "required_material": 6, "exempt_support": 2,
                   "blocked": 0, "observed_positions": 6, "observed_required_material": 6,
                   "alert_positions": [1, 6]},
  "ratios": {"alerts_over_observed": "1/3", "alerts_over_required": "1/3",
             "observed_over_required": "1", "missing_over_required": "0"},
  "ranges": {"missing_required": [],
             "exempt_support": [{"start": 2, "stop": 3}, {"start": 5, "stop": 6}],
             "blocked": []}
}
```

不确定性口径：缺测以可解释的半开区间给出；`uncertainty.definite_missing_no_record` 统计台账中完全没有原始记录的要求格，`missing_quality_rejected` 统计仅有 `useful=false` 回波的格，`missing_identity_conflict` 统计事件身份冲突被剔除的格。被质量标记排除的回波、冲突事件都不形成覆盖点（`summarize` 既有逻辑保留）。

禁止移动的格由 `fixtures/guard-panel.json` 演示：位置 3 为 `blocked`，证据视图给出 `ranges.blocked=[{"start":3,"stop":4}]`、该格 `movement_allowed=false`；任何跨 `[1,7)` 的计划都在落单前被拒绝（`rescan crosses a blocked grid cell`），不产生工单。

## 2. 不变量（保留既有逻辑）

- 倍率归一仍是 `Fraction(amplitude, gain)`，同倍率不同原始幅值等价（如 12/3 与 60/15 都是 4）。
- 事件身份去重仍是按 `event`：同事件同内容重送计 `duplicates`，同事件不同内容判 `conflicts` 并整体剔除；`useful=false` 行计入 `ignored`，不参与剖面。
- 同一批观测分批（不同 `transmission`）、调序、重送，`evidence` 的逐格分类、归一读数、事件集合与比例不变；场景脚本在变更后复核了这一点（新增 3 条重复身份、2 条质量排除行后，筛查仍是 6 位置、告警 `[1,6]`，缺测区间不变）。
- 台账持久化在 SQLite；CLI（`python3 -m sonicstrip --db <file> call ...`）与 HTTP（`python3 -m sonicstrip --db <file> serve`，`POST /api/<op>`）使用同一个 `Console(path)` 适配器与同一份表。

## 3. 原有人工计划先走通（6 格实走回单）

用 `fixtures/shift.json` 自带的人工计划 `{start:1,stop:7}` 与运动记录 `full-pass`：

```sh
jq '.track' fixtures/shift.json > /tmp/track.json
PYTHONPATH=src python3 -m sonicstrip --db var/sonicstrip-handover.sqlite3 call register /tmp/track.json
for b in 0 1; do jq ".uploads[$b]" fixtures/shift.json \
  | PYTHONPATH=src python3 -m sonicstrip --db var/sonicstrip-handover.sqlite3 call intake -; done
jq '.plan' fixtures/shift.json > /tmp/plan.json
OID=$(PYTHONPATH=src python3 -m sonicstrip --db var/sonicstrip-handover.sqlite3 call plan /tmp/plan.json | jq -r .order)
jq --arg o "$OID" '.movement + {order:$o}' fixtures/shift.json > /tmp/move.json
PYTHONPATH=src python3 -m sonicstrip --db var/sonicstrip-handover.sqlite3 call traverse /tmp/move.json
printf '{"panel":"cast-8","order":"%s"}' "$OID" \
  | PYTHONPATH=src python3 -m sonicstrip --db var/sonicstrip-handover.sqlite3 call closeout -
```

实测（内容派生的持久标识，任何全新库重跑都相同）：

- 人工工单 `order = 08f0dd36503ca14e38b2bacbfeb79438d0d0a0bf6e54c49ad4165b0b0553d138`
- 回单 `pass_id=full-pass`，区间 `[1,7)`，`actual_cells=6`，`peak=20`，回单校验和随文档持久化。
- `closeout`：`movement_verified=true, covered_cells=6, remaining_cells=0`。

这与仓库原有 `demo` 的结果完全一致（订单 ID 未因本次改动变化，证明旧契约与确定性保持）。

## 4. 选定策略：精确分段 `[1,3)` + `[5,7)`

`retrace-plan` 从证据的“超限格 ∪ 漏测格”导出目标集 `{1,2,5,6}`，合并连续整数段得到两个窗口；它同时受编码器登记的 `max_cells=6`（计划总格数）与 `max_entries=2`（进出次数）约束，并复用 `coverage_windows.intervals.validate` 的阻挡/重叠/预算校验。

两种约定内策略的成本与后果（`compare-routes` 与计划内 `strategy` 块均给出）：

| 策略 | 窗口 | 进出 | 扫格 | 覆盖 | 对 3、4 的影响 |
|---|---|---:|---:|---|---|
| **precise-split（选定）** | `[1,3)`、`[5,7)` | 2（用满 max_entries） | 4（余 2 格预算） | 精确覆盖告警 1、6 与漏测 2、5 | 窗口不含 3、4，**不替换** e3/e4 既有来源 |
| single-span（备选） | `[1,7)` | 1 | 6（用满 max_cells） | 覆盖目标并顺带重走 3、4 | 只有把本轮实际重新扫得的回波入库，才能更新 3、4 的来源 |

选定理由：本班次的证据缺口是两个离散段，精确策略用最少格数、恰好两次进出消除全部已证实问题，且不扰动健康邻格的既有记录；两段各自只有 2 格，天然支持交接时在第一段中途停顿续做。计划把覆盖、成本、后果与备选方案写入工单文档并随台账持久化，可经 `order` / `orders` / `plan-lengths` / `passes` / `integrity` / `closeout` 用持久标识查询。

实测签发的复扫单（全新库内容相同）：

- `order = 1af90c9231d8be9f184df7cf48837d936fd7f48df4083ad04b9a6fc3f75183f9`（计划元数据版本不同会改变内容哈希；同一份代码、同一台账内容在任何全新库重跑都得到该 ID）
- `plan.windows = [{"start":1,"stop":3},{"start":5,"stop":7}]`，`plan.strategy.cost = {entries:2, cells:4, spare_cells:2, spare_entries:0}`
- `plan.strategy.untouched_normal_neighbors = [3,4]`
- `plan.strategy.alternative = {id:"single-span", windows:[{"start":1,"stop":7}], cells:6, entries:1}`

### 实走之后能看到的选择后果

完整一轮（回单 `round-split-l0` 走 `[1,3)` peak 32；`round-split-l1` 走 `[5,7)` peak 40）后：

- `remainder`：`covered_cells=4, remaining_cells=0`，两腿 `physical_state=complete`；`closeout` 4/4 验证通过；`passes` 簿保留两张回单。
- 按真实复扫结果入库 `fixtures/retrace-split.json`（新事件 r1/r2/r5/r6，仍走倍率归一与身份去重）后再查证据：cast-8 已观测要求格 **8/8**，`observed_over_required="1"`；位置 2 的来源变为 `r2`（读数 `9/2`），位置 5 变为 `r5`（`7/2`）；位置 3 仍是 `e3=4`、位置 4 仍是 `e4=3`——精确策略没有动它们；复扫同时再次确认 1（e1=16 与 r1=15 的中位 `31/2`）、6（e6=20 与 r6=19 的中位 `39/2`）超限，告警仍为 `[1,6]`。
- `shift-recap`（panel=cast-8, shift=day）同时列出原人工单（6/6）与精确复扫单（4/4），交班统计互不混淆。

## 5. 交接停顿与续做（同一单、同一台账、跨重启、跨协议）

在独立停顿台账 `var/sonicstrip-pause.sqlite3` 上签发同一张精确策略单（内容派生同一订单 ID `1af90c…`，与主台账、独立 HTTP 检查库完全一致），交接时设备只做正常短行程：

1. 第一段（leg 0，计划 `[1,3)`）只实际走过 `[1,2)`，提交回单 `handover-first`（peak 18）：`actual_cells=1`。
2. 当时 `closeout` 明确 `movement_verified=false, covered_cells=1, remaining_cells=3`；`remainder`（或 `leg-report`）给出真正余段：`[{leg:0,start:2,stop:3},{leg:1,start:5,stop:7}]`。**未执行格没有结案。**
3. 重启（新进程/新 `Console` 打开同一 SQLite 文件；演示脚本在 `pause-start` 与 `pause-resume` 两个进程阶段之间落盘 `pause-state.json`，shell 演示则由 HTTP 服务进程持有同一库）。
4. 重开后用持久标识 `order` + `pass_id=handover-first` 查回旧单，文档仍是 `{start:1,stop:2,actual_cells:1}`；原样重发同一 `traverse`（同校验和）返回同一回单，`remainder` 前后完全不变；同 `pass_id` 改 peak 重发会被拒绝（`pass identity already has different motion`）。
5. 同一轮复扫继续：新回单 `handover-continue-l0` 走余段 `[2,3)`（1 格）→ 余段只剩 leg 1 `[5,7)`；`handover-l1` 走 `[5,7)`（2 格）。
6. 终态：`remainder` 0 余格、覆盖 4；`closeout` 验证通过；走查簿三张回单格数 `1,1,2`（合计 4，对应两次进出中的第一次被停顿拆成两段真实行程）；订单两腿状态最终 `["complete","complete"]`；旧回单 `handover-first` 永远只反映那次实际走的一格。

shell 演示中步骤 4–6 全部经 **HTTP**（`POST /api/remainder|receipt|traverse|closeout|passes`，由 `scripts/shift_http_check.py` 用标准库 urllib 驱动）完成，随后第 8 步再用 **CLI** `call closeout/passes/receipt` 读取 HTTP 写入同一台账的结果；反向同理（CLI 写入的首段回单被 HTTP 读到）。

## 6. 可复现入口

| 入口 | 作用 |
|---|---|
| `bash scripts/demo_shift.sh` | 一键全流程：纯 CLI 登记/导入/筛查/原计划 6 格回单 → 驱动精确策略完整一轮 → 停顿首段 → 起两个 HTTP 服务（主台账与停顿台账各一）→ HTTP 续做 → CLI 回读。产物在 `var/handover-artifacts/`，控制台输出即本文件的实测数字。退出码 0 表示全部 46 项场景检查通过。 |
| `PYTHONPATH=src python3 -m sonicstrip shift` | 单进程跑完整叙事，写 `var/handover-artifacts/{main-report,pause-resume,shift-report}.json` 并打印汇总。 |
| `python3 scripts/shift_handover.py all` | 同上的脚本入口（可 `main` / `pause-start` / `pause-resume` / `evidence` 分阶段）。 |
| `python3 scripts/shift_handover.py pause-start --db <db> --state <state.json>` 与 `... pause-resume --db <db> --state <state.json>` | 跨进程演示停顿-重启-续做的两个阶段。 |
| `PYTHONPATH=src python3 -m unittest discover -s tests` | 71 个单元/集成测试（含新增 `tests/test_evidence_handover.py` 9 个）全部通过。 |

最近一次完整运行的原始控制台记录保存在 `docs/handover-demo-transcript.txt`（退出码 0，主叙事 33 项 + 停顿续做 13 项检查全部通过；各阶段完整 JSON 在运行时写入 `var/handover-artifacts/`）。

手工 HTTP 示例（与 CLI 共用 `--db`）：

```sh
PYTHONPATH=src python3 -m sonicstrip --db var/sonicstrip-pause.sqlite3 serve --port 18080 &
curl -s -X POST localhost:18080/api/evidence -H 'Content-Type: application/json' \
  -d '{"panel":"cast-8","limit":12}' | jq '.ratios'
curl -s -X POST localhost:18080/api/remainder -H 'Content-Type: application/json' \
  -d '{"order":"1af90c9231d8be9f184df7cf48837d936fd7f48df4083ad04b9a6fc3f75183f9"}' | jq '.remaining'
```

## 7. 改动清单

- 新增 `src/sonicstrip/evidence_view.py`：编码器×探头证据分类、双分母比例、缺测区间与确定/未知计数、策略推导与成本/后果元数据。
- `src/sonicstrip/scan_station/station.py`、`scan_station/service.py`：注册 `evidence`、`retrace-plan`、`remainder` 三个操作。
- `src/sonicstrip/travel_receipt/service.py`：新增 `remainder` 余段包；`travel_receipt/passes.py` 改用容忍同一腿多张回单的上报过渡。
- `src/sonicstrip/retrace_work/queue.py`、`retrace_work/service.py`：新增 `mark_reported/at_report`（首单上报置 complete，续单不再被拒）；严格的 `complete` 语义与既有测试不变。
- `src/sonicstrip/coverage_windows/contracts.py`：`ValidatedPlan` 增加可选 `strategy` 持久化元数据（缺省不改变旧计划文档与订单 ID）。
- 新增 `src/sonicstrip/handover.py`、`scripts/shift_handover.py`、`scripts/shift_http_check.py`、`scripts/demo_shift.sh`：可复现场景与 CLI/HTTP 交叉验证。
- 数据夹具：使用仓库初始已备的 `fixtures/support-panel.json`（第二块板独立地图，位置 2、5 为 support）；新增 `fixtures/guard-panel.json`（位置 3 为 blocked）与 `fixtures/retrace-split.json`（精确轮实扫后的新回波 r1/r2/r5/r6）。
- 新增 `tests/test_evidence_handover.py`（9 个用例）；`docs/SPEC.md`、`README.md` 同步接口与入口说明，并新增本文件。

设计上保留了原有两层事实模型：工单腿状态是“该腿已有回单上报”的台账标记，而计划-实走差额始终由回单区间几何计算（`compare_windows`），交班裁决走 `closeout`/`remainder`。因此部分行程永远不能提前结案，续做与重放都有确定行为。
