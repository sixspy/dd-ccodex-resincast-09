"""resincast-09 · 失败测甲（选定口径：单事务双戳）。

盯动作写口服务：缺真空戳时，出库放行写口不得写下任何正式出库放行。
先复现 RC-251125-07「只有硬度、没有真空，夹子却被合上准备出厂」。
"""
from __future__ import annotations

from pathlib import Path

from backend.db import connect
from backend.rules import RuleError
from tests.rc_f09_conftest_helpers import (
    call_outbound,
    find_job_id,
    job_status,
    login,
    make_isolated_client,
    outbound_rows,
    pail_remain,
    shipped_count,
    stamp_only_hardness,
    stamp_row,
)

JOB_CODE = "RC-251125-07"
PAIL_ID = 2  # 种子中 RC-251125-07 绑定的料桶


def test_missing_vacuum_stamp_writes_no_formal_release(monkeypatch):
    """甲：缺真空戳 → 整包取消，正式出库放行行零改，夹子保持打开。"""
    client, db_path = make_isolated_client(monkeypatch)
    headers = login(client)
    conn = connect(Path(db_path))
    job_id = find_job_id(conn, JOB_CODE)

    # 工单停在「合格待出」，料桶余量先记下
    assert job_status(conn, job_id) == "合格待出"
    remain_before = pail_remain(conn, PAIL_ID)

    # 只盖硬度戳，真空格空白
    stamp_only_hardness(client, headers, job_id)
    row = stamp_row(conn, job_id)
    assert int(row["hardness_stamp"]) == 1
    assert int(row["vacuum_stamp"]) == 0

    # 动作写口服务对缺真空戳的夹子放行 → 必须拒绝（HTTP 400）
    r = call_outbound(client, headers, job_id)
    assert r.status_code == 400, r.text
    assert "真空" in r.json()["error"]

    # 服务层同样不得放行，且整包回滚不留半截
    from backend.actions_svc import release_outbound

    try:
        release_outbound(conn, job_id=job_id, operator="cast01")
    except RuleError:
        conn.rollback()
    else:  # pragma: no cover - 红期会走到这里
        raise AssertionError("缺真空戳时 release_outbound 不应成功")

    # 正式出库栏：零正式放行行
    assert outbound_rows(conn, job_id) == []
    # 工单仍停在合格待出，未变成已出厂
    assert job_status(conn, job_id) == "合格待出"
    # 料桶不因这次未完成的放行扣减
    assert pail_remain(conn, PAIL_ID) == remain_before
    # 指标台/报表「已出厂」数字不得先跳
    assert shipped_count(client, headers) == 0


def test_dual_stamps_release_atomically(monkeypatch):
    """甲的正向面：两枚戳都在，单事务原子放行，夹子才合上。"""
    client, db_path = make_isolated_client(monkeypatch)
    headers = login(client)
    conn = connect(Path(db_path))
    job_id = find_job_id(conn, JOB_CODE)

    from tests.rc_f09_conftest_helpers import stamp_both

    stamp_both(client, headers, job_id)
    r = call_outbound(client, headers, job_id)
    assert r.status_code == 200, r.text

    rows = outbound_rows(conn, job_id)
    assert len(rows) == 1
    assert int(rows[0]["shipped"]) == 1
    assert job_status(conn, job_id) == "已出厂"
    assert shipped_count(client, headers) == 1

    # 重复放行不得再写第二行（幂等闸）
    r2 = call_outbound(client, headers, job_id)
    assert r2.status_code == 400
    assert len(outbound_rows(conn, job_id)) == 1
