#!/usr/bin/env python3
"""Drive the paused-order resume sequence over HTTP against a sonicstrip server.

The server and the CLI driver point at the same SQLite ledger, so this proves
that HTTP and the command line share one persistent台账.
"""

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from sonicstrip.handover import resume_pause_order, write_artifact  # noqa: E402


def http_caller(base_url):
    base = base_url.rstrip("/")

    def call(operation, payload):
        request = urllib.request.Request(
            f"{base}/api/{operation}",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json; charset=utf-8"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            body = error.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"HTTP {error.code} /api/{operation}: {body}") from None

    return call


def health(base_url):
    with urllib.request.urlopen(base_url.rstrip("/") + "/healthz", timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))


def main(argv=None):
    parser = argparse.ArgumentParser(description="HTTP pause-resume cross-check")
    parser.add_argument("--base", default="http://127.0.0.1:18080")
    parser.add_argument("--state", required=True)
    parser.add_argument("--out", default="")
    args = parser.parse_args(argv)

    state = json.loads(Path(args.state).read_text(encoding="utf-8"))
    healthy = health(args.base)
    report = resume_pause_order(http_caller(args.base), state["order"])
    report["http_health"] = healthy
    report["http_base"] = args.base

    if args.out:
        write_artifact(args.out, report)
    print(json.dumps({
        "http_health": healthy,
        "all_ok": report["all_ok"],
        "order": report["order"],
        "final_closeout": report["final_closeout"],
        "passes": [(item["pass_id"], item["actual_cells"]) for item in report["pass_book"]["receipts"]],
        "out": args.out,
    }, ensure_ascii=False, indent=2))
    return 0 if report["all_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
