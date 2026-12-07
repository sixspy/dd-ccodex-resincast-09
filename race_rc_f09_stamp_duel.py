#!/usr/bin/env python3
"""race_rc_f09_stamp_duel.py — resincast-09 并发双请求对打脚本。

两个出库员同时对「只盖了硬度戳、真空格空白」的出库夹 RC-251125-07
按下放行。正确口径（甲·单事务双戳）下：两边都必须被拒，正式出库行为空，
工单仍停在「合格待出」，料桶余量不动，指标台已出厂不跳。

用法：
    python -I race_rc_f09_stamp_duel.py
退出码 0 = 对打结果符合双戳闸预期；非 0 = 复现了无锁双成功事故。
"""
from __future__ import annotations

import os
import sys
import tempfile
import threading
from pathlib import Path

# 允许从仓库根直接运行
sys.path.insert(0, str(Path(__file__).resolve().parent))

from backend.db import bootstrap, connect  # noqa: E402
from backend.actions_svc import release_outbound  # noqa: E402
from backend.qa.hardness import stamp_release  # noqa: E402
from backend.rules import RuleError  # noqa: E402

TARGET_JOB_CODE = "RC-251125-07"


def _setup_db() -> tuple[str, int]:
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    os.environ["RESINCAST_DB"] = tmp.name
    seed = bootstrap(Path(tmp.name))
    row = seed.execute(
        "SELECT id, pail_id FROM casting_jobs WHERE job_code = ?",
        (TARGET_JOB_CODE,),
    ).fetchone()
    if row is None:
        raise SystemExit(f"种子缺少工单 {TARGET_JOB_CODE}")
    job_id = int(row["id"])
    pail_id = int(row["pail_id"])
    # 只盖硬度戳，真空格保持空白 —— 事故现场
    stamp_release(seed, job_id, vacuum=False, hardness=True, operator="qa02")
    remain_before = float(
        seed.execute(
            "SELECT remain_kg FROM resin_pails WHERE id = ?", (pail_id,)
        ).fetchone()["remain_kg"]
    )
    seed.close()
    return tmp.name, job_id, pail_id, remain_before  # type: ignore[return-value]


def duel(db_path: str, job_id: int) -> list[bool]:
    barrier = threading.Barrier(2)
    results: list[bool] = []
    lock = threading.Lock()

    def clerk(name: str) -> None:
        conn = connect(Path(db_path))
        barrier.wait()
        try:
            release_outbound(conn, job_id=job_id, operator=name)
            ok = True
        except RuleError as exc:
            print(f"[{name}] 被双戳闸拒绝: {exc}")
            ok = False
        finally:
            conn.close()
        with lock:
            results.append(ok)

    threads = [
        threading.Thread(target=clerk, args=("出库员甲",)),
        threading.Thread(target=clerk, args=("出库员乙",)),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return results


def main() -> int:
    db_path, job_id, pail_id, remain_before = _setup_db()
    print(
        f"对打目标: {TARGET_JOB_CODE}(id={job_id}) 只盖硬度戳、真空格空白，"
        "两个出库员同时放行……"
    )
    results = duel(db_path, job_id)

    audit = connect(Path(db_path))
    rows = audit.execute(
        "SELECT * FROM outbound_releases WHERE job_id = ?", (job_id,)
    ).fetchall()
    status = audit.execute(
        "SELECT status FROM casting_jobs WHERE id = ?", (job_id,)
    ).fetchone()["status"]
    remain_after = float(
        audit.execute(
            "SELECT remain_kg FROM resin_pails WHERE id = ?", (pail_id,)
        ).fetchone()["remain_kg"]
    )
    audit.close()

    print(f"两个出库员成功位: {results}")
    print(f"正式出库放行行数: {len(rows)}")
    print(f"工单状态: {status}")
    print(f"料桶余量: {remain_before} -> {remain_after}")

    healthy = (
        results == [False, False]
        and len(rows) == 0
        and status == "合格待出"
        and remain_after == remain_before
    )
    if healthy:
        print("结论: 双戳闸生效，缺真空戳夹子保持打开，未出厂、未扣料。")
        return 0
    print("结论: 事故复现——无锁/单戳冒充双戳，正式出库被抢先写下！")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
