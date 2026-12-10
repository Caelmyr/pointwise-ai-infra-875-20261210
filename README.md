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

## 可选容器运行

```sh
docker compose up --build
docker compose down
```
