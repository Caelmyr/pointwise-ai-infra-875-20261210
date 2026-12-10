# 铸件超声复扫台

## 本机运行

铸件检查站收集编码器网格上的回波并归档真实复扫行程。需要 Python 3.11，只使用标准库。

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 -m sonicstrip --db var/work.sqlite3 demo
PYTHONPATH=src python3 -m sonicstrip bench --size 256 --trials 7
PYTHONPATH=src python3 -m sonicstrip fuzz --seed 18 --rounds 100
```

## 操作入口

CLI 通过 `call <操作> <JSON文件>` 执行操作。使用 `-` 从标准输入读取 JSON。操作包括 `register`、`intake`、`screen`、`plan`、`traverse`、`receipt`。每次调用可通过 `--db` 指定同一工作库。`demo` 可指定 `--scenario`。默认样例位于 `fixtures/shift.json`，其中可查到日常操作所需的数据字段。完整接口见 `docs/SPEC.md`。

用 `PYTHONPATH=src python3 -m sonicstrip serve --port 8080` 开启 HTTP。`GET /healthz` 检查服务，`GET /routes` 列出操作。各操作也接受 `POST /api/<操作>`，正文与 CLI 相同。

## 交班复盘（证据视图 → 复扫单 → 停顿续做）

一条可复现的端到端入口（会重建 `var/sonicstrip-handover.sqlite3` 与 `var/sonicstrip-pause.sqlite3` 两份演示台账，并把全部结果写入 `var/handover-artifacts/`）：

```sh
bash scripts/demo_shift.sh
```

它依次演示：纯 CLI 登记三块编码器地图、把 `fixtures/shift.json` 的同一份探头记录交给 `cast-8` 与独立地图的 `support-8`、`evidence` 双分母证据视图（1、6 超限；cast-8 的 2、5 为适用范围内漏测；support-8 的 2、5 为免扫支撑；guard-8 的 3 为禁止移动）、走通原人工计划 `[1,7)` 的 6 格回单、签发选定的精确策略 `[1,3)`+`[5,7)`（4 格、两次进出，不碰邻格 3、4）、完整一轮与实扫后来源更新，以及交接短行程只走 `[1,2)`、重启后经 HTTP 取余段并由同一单续做。CLI 与 HTTP 始终指向同一个 `--db` 台账。

单进程版本（同样跑完整叙事并写出 `var/handover-artifacts/shift-report.json`）：

```sh
PYTHONPATH=src python3 -m sonicstrip shift
PYTHONPATH=src python3 scripts/shift_handover.py all
```

新增操作：`evidence`（编码器×探头逐格证据与双分母比例）、`retrace-plan`（按证据选择 `precise-split`/`single-span` 策略，计划内写明覆盖、成本与后果并持久化）、`remainder`（按回单区间计算订单每段真正未扫余段与物理状态）。详见 `docs/HANDOVER.md`。

## 可选容器运行

```sh
docker compose up --build
docker compose down
```
