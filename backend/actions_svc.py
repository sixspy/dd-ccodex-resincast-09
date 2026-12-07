"""动作向 API：开浇注、占模具、状态推进。"""
from __future__ import annotations

import sqlite3
from typing import Any

from backend.casting import jobs as job_svc
from backend.config import (
    JOB_STATUS_CURING,
    JOB_STATUS_DEMOLD,
    JOB_STATUS_DRAFT,
    JOB_STATUS_POURING,
    JOB_STATUS_RELEASE,
    JOB_STATUS_SCRAP,
    JOB_STATUS_SHADOW,
    JOB_STATUS_SHIPPED,
)
from backend.cure import bays as bay_svc
from backend.db import utc_now
from backend.inventory import pails as pail_svc
from backend.rules import RuleError, require_non_empty, require_positive
from backend import validators as vld


def claim_mold(
    conn: sqlite3.Connection,
    *,
    mold_id: int,
    job_id: int,
    lane: str,
    operator: str,
) -> dict[str, Any]:
    lane_val = vld.lint_lane(require_non_empty(lane, "车道不能为空"))
    mold = conn.execute("SELECT * FROM molds WHERE id = ?", (mold_id,)).fetchone()
    if not mold:
        raise RuleError("模具不存在")
    job = job_svc.get_job(conn, job_id)
    if int(job["mold_id"]) != int(mold_id):
        raise RuleError("工单与模具不匹配")
    active = conn.execute(
        """
        SELECT * FROM mold_claims
        WHERE mold_id = ? AND active = 1 AND job_id <> ?
        """,
        (mold_id, job_id),
    ).fetchone()
    if active:
        raise RuleError("同模具双路抢占用：已有活动占用")
    own = conn.execute(
        """
        SELECT * FROM mold_claims
        WHERE mold_id = ? AND job_id = ? AND active = 1
        """,
        (mold_id, job_id),
    ).fetchone()
    if own:
        return {"ok": True, "claim_id": own["id"], "message": "已占用"}
    now = utc_now()
    cur = conn.execute(
        """
        INSERT INTO mold_claims (mold_id, job_id, lane, claimed_by, claimed_at, active)
        VALUES (?,?,?,?,?,1)
        """,
        (mold_id, job_id, lane_val, operator, now),
    )
    conn.execute(
        "UPDATE molds SET status = '占用', last_job_id = ? WHERE id = ?",
        (job_id, mold_id),
    )
    job_svc.append_timeline(conn, job_id, "占模", f"模具 {mold['mold_code']} 车道 {lane_val}")
    conn.commit()
    return {"ok": True, "claim_id": cur.lastrowid}


def release_mold_claim(conn: sqlite3.Connection, job_id: int, operator: str) -> None:
    rows = conn.execute(
        "SELECT * FROM mold_claims WHERE job_id = ? AND active = 1", (job_id,)
    ).fetchall()
    if not rows:
        return
    now = utc_now()
    for row in rows:
        conn.execute(
            """
            UPDATE mold_claims SET active = 0, released_at = ? WHERE id = ?
            """,
            (now, row["id"]),
        )
        conn.execute(
            "UPDATE molds SET status = '空闲' WHERE id = ?", (row["mold_id"],)
        )
    job_svc.append_timeline(conn, job_id, "释模", "模具占用已释放")
    conn.commit()


def start_pour(
    conn: sqlite3.Connection,
    *,
    job_id: int,
    vacuum_kpa: float,
    clamp_ok: bool,
    operator: str,
) -> dict[str, Any]:
    job = job_svc.get_job(conn, job_id)
    if job["status"] not in (JOB_STATUS_DRAFT, JOB_STATUS_POURING):
        raise RuleError("当前状态不允许开浇注")
    mold = conn.execute("SELECT * FROM molds WHERE id = ?", (job["mold_id"],)).fetchone()
    if not mold:
        raise RuleError("模具不存在")
    if not int(mold["vacuum_line_ok"]):
        raise RuleError("真空未达线禁开浇注")
    vac = vld.check_vacuum_reading(require_positive(vacuum_kpa, "真空度读数无效"))
    claim = conn.execute(
        "SELECT id FROM mold_claims WHERE job_id = ? AND active = 1", (job_id,)
    ).fetchone()
    if not claim:
        raise RuleError("须先占模具再开浇注")
    if not clamp_ok or not int(mold["clamp_sensor_ok"]):
        raise RuleError("模具未合模到位禁开浇注")
    now = utc_now()
    conn.execute(
        """
        UPDATE casting_jobs
        SET status = ?, vacuum_kpa = ?, clamp_ok = 1, updated_at = ?, operator = ?
        WHERE id = ?
        """,
        (JOB_STATUS_POURING, vac, now, operator, job_id),
    )
    job_svc.append_timeline(conn, job_id, "开浇注", f"真空 {vac} kPa")
    conn.commit()
    return job_svc.get_job(conn, job_id)


def record_pour_weight(
    conn: sqlite3.Connection,
    *,
    job_id: int,
    pour_weight_g: float,
    return_weight_g: float | None,
    operator: str,
    same_pen: bool = True,
) -> dict[str, Any]:
    job = job_svc.get_job(conn, job_id)
    if job["status"] != JOB_STATUS_POURING:
        raise RuleError("仅浇注中可记重量")
    if not int(job["clamp_ok"]):
        raise RuleError("模具未合模到位禁记浇注重量")
    pw = vld.check_pour_weight(require_positive(pour_weight_g, "浇注重量须为正"))
    rw = 0.0
    if return_weight_g is not None:
        rw = require_positive(return_weight_g, "回称重量须为正")
        if not same_pen:
            raise RuleError("浇注重量与余料回称须同笔对齐")
    if int(job["archived"]):
        raise RuleError("浇注归档后禁改配比点")
    now = utc_now()
    conn.execute(
        """
        UPDATE casting_jobs
        SET pour_weight_g = ?, return_weight_g = ?, updated_at = ?, operator = ?
        WHERE id = ?
        """,
        (pw, rw, now, operator, job_id),
    )
    if job.get("pail_id"):
        used_kg = pw / 1000.0
        pail_svc.deduct_remain(conn, int(job["pail_id"]), used_kg, operator)
    job_svc.append_timeline(conn, job_id, "称重", f"浇注 {pw}g 回称 {rw}g")
    conn.commit()
    return job_svc.get_job(conn, job_id)


def enter_curing(
    conn: sqlite3.Connection, job_id: int, bay_id: int, operator: str
) -> dict[str, Any]:
    job = job_svc.get_job(conn, job_id)
    if job["status"] != JOB_STATUS_POURING:
        raise RuleError("须先完成浇注段")
    if float(job["pour_weight_g"]) <= 0:
        raise RuleError("缺少浇注重量")
    now = utc_now()
    conn.execute(
        """
        UPDATE casting_jobs SET status = ?, updated_at = ?, operator = ? WHERE id = ?
        """,
        (JOB_STATUS_CURING, now, operator, job_id),
    )
    job_svc.append_timeline(conn, job_id, "固化", "进入固化计时")
    conn.commit()
    bay_svc.assign_job_to_bay(conn, bay_id=bay_id, job_id=job_id, operator=operator)
    return job_svc.get_job(conn, job_id)


def enter_demold(conn: sqlite3.Connection, job_id: int, operator: str) -> dict[str, Any]:
    job = job_svc.get_job(conn, job_id)
    if job["status"] != JOB_STATUS_CURING:
        raise RuleError("须固化完成后方可待脱模")
    now = utc_now()
    if job.get("bay_id"):
        bay_svc.release_bay(conn, int(job["bay_id"]), operator)
    conn.execute(
        """
        UPDATE casting_jobs SET status = ?, updated_at = ?, operator = ? WHERE id = ?
        """,
        (JOB_STATUS_DEMOLD, now, operator, job_id),
    )
    job_svc.append_timeline(conn, job_id, "待脱模", "固化结束等待脱模")
    conn.commit()
    return job_svc.get_job(conn, job_id)


def handle_wrong_pour(
    conn: sqlite3.Connection,
    job_id: int,
    *,
    mode: str,
    operator: str,
) -> dict[str, Any]:
    """错浇处置：整模报废或影子隔离择一。"""
    job = job_svc.get_job(conn, job_id)
    if job["status"] not in (JOB_STATUS_POURING, JOB_STATUS_CURING):
        raise RuleError("错浇处置仅适用于浇注或固化段")
    if mode not in ("scrap", "shadow"):
        raise RuleError("须选择整模报废或影子隔离")
    now = utc_now()
    st = JOB_STATUS_SCRAP if mode == "scrap" else JOB_STATUS_SHADOW
    conn.execute(
        """
        UPDATE casting_jobs SET status = ?, updated_at = ?, operator = ?, note = ?
        WHERE id = ?
        """,
        (st, now, operator, f"错浇处置:{mode}", job_id),
    )
    release_mold_claim(conn, job_id, operator)
    job_svc.append_timeline(conn, job_id, "错浇", st)
    conn.commit()
    return job_svc.get_job(conn, job_id)


def pre_demold_gate_for_next(
    conn: sqlite3.Connection, mold_id: int, operator: str
) -> None:
    """脱模未点检禁开下一模：检查同模具上一工单。"""
    mold = conn.execute("SELECT last_job_id FROM molds WHERE id = ?", (mold_id,)).fetchone()
    if not mold or not mold["last_job_id"]:
        return
    prev = conn.execute(
        "SELECT demold_checked, status FROM casting_jobs WHERE id = ?",
        (mold["last_job_id"],),
    ).fetchone()
    if not prev:
        return
    if prev["status"] == JOB_STATUS_DEMOLD and not int(prev["demold_checked"]):
        raise RuleError("脱模未点检禁开下一模")


def release_outbound(
    conn: sqlite3.Connection, *, job_id: int, operator: str
) -> dict[str, Any]:
    """出库放行写口（甲口径：真空戳与硬度戳同一事务，缺一整包取消）。

    - BEGIN IMMEDIATE 取写锁，两个出库员并发时串行化，杜绝无锁双成功；
    - 同一事务内核对双戳并写正式出库行，任一缺失则回滚，正式栏零改；
    - 不放行不扣料桶，指标台已出厂不跳。
    """
    job = job_svc.get_job(conn, job_id)
    if job["status"] not in (JOB_STATUS_RELEASE, JOB_STATUS_SHIPPED):
        raise RuleError("仅合格待出工单可出库放行")

    started_here = not conn.in_transaction
    if started_here:
        try:
            conn.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:  # 另一出库员正持写锁
            raise RuleError("出库放行正被另一出库员处理，请重试") from exc
    try:
        # 幂等闸：已合上的夹子不得再写第二张正式放行
        dup = conn.execute(
            "SELECT id FROM outbound_releases WHERE job_id = ? AND shipped = 1",
            (job_id,),
        ).fetchone()
        if dup or job["status"] == JOB_STATUS_SHIPPED:
            raise RuleError("该工单已正式出库，禁止重复放行")

        stamp = conn.execute(
            "SELECT * FROM release_stamps WHERE job_id = ?", (job_id,)
        ).fetchone()
        vacuum = int(stamp["vacuum_stamp"]) if stamp else 0
        hardness = int(stamp["hardness_stamp"]) if stamp else 0
        # 双戳闸（开切空桩 release_dual_stamp）：真空格或硬度格空白，
        # 夹子保持打开，整包回滚。规则在持锁事务内核验，不另开提交。
        from backend.open_cuts.release_dual_stamp import enforce_stub

        enforce_stub(
            {"vacuum_stamp": vacuum, "hardness_stamp": hardness}
        )

        now = utc_now()
        conn.execute(
            """
            INSERT INTO outbound_releases
            (job_id, vacuum_stamp, hardness_stamp, shipped, released_at, operator)
            VALUES (?,?,?,1,?,?)
            """,
            (job_id, vacuum, hardness, now, operator),
        )
        conn.execute(
            "UPDATE casting_jobs SET status = ?, updated_at = ?, operator = ? WHERE id = ?",
            (JOB_STATUS_SHIPPED, now, operator, job_id),
        )
        job_svc.append_timeline(conn, job_id, "出库放行", "双戳齐全，夹子合上出厂")
        if started_here:
            conn.commit()
    except Exception:
        if started_here:
            conn.rollback()
        raise
    return job_svc.get_job(conn, job_id)