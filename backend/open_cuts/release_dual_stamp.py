"""开切空桩：出库缺真空加硬度双戳。

落地口径（甲·单事务双戳）：真空达标戳与硬度戳在同一数据库事务内核验，
任一缺失则整包回滚，不写正式出库放行行。本函数只做闸口判定，
由动作写口服务在持锁事务内调用，不自行提交，保证原子性。
"""
from __future__ import annotations

import sqlite3

from backend.open_cuts import register
from backend.rules import RuleError


@register("release_dual_stamp")
def enforce_stub(ctx: dict) -> None:
    """规则落地：ctx 携带两枚戳位，缺一即拒绝，夹子保持打开。"""
    vacuum = int(ctx.get("vacuum_stamp", 0) or 0)
    hardness = int(ctx.get("hardness_stamp", 0) or 0)
    if not vacuum or not hardness:
        missing = "真空达标戳" if not vacuum else "硬度戳"
        raise RuleError(f"出库戳记不完整：缺{missing}，夹子保持打开")
    return None


def gate_stamps(conn: sqlite3.Connection, job_id: int) -> tuple[int, int]:
    """读取某工单当前两枚戳位（无戳记行按两格皆空处理）。"""
    row = conn.execute(
        "SELECT vacuum_stamp, hardness_stamp FROM release_stamps WHERE job_id = ?",
        (job_id,),
    ).fetchone()
    if row is None:
        return 0, 0
    return int(row["vacuum_stamp"]), int(row["hardness_stamp"])


def describe() -> str:
    return "出库缺真空加硬度双戳"
