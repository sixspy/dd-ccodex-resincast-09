"""resincast-09 · 失败测乙（未选口径的固化护栏）。

盯硬度质检服务的双戳对账：只盖了硬度戳的单子，绝不能被对账单
误标成「双戳齐全」。本系统落地走甲口径（无影子放行稿），
本测以断言形式锁死：单戳不得冒充双戳，乙写法不得混入。
"""
from __future__ import annotations

from pathlib import Path

from backend.db import connect
from tests.rc_f09_conftest_helpers import (
    call_outbound,
    find_job_id,
    job_status,
    login,
    make_isolated_client,
    outbound_rows,
    stamp_only_hardness,
    stamp_row,
)

JOB_CODE = "RC-251125-07"


def test_hardness_only_is_not_reconciled_as_dual_complete(monkeypatch):
    """硬度页对账：单枚硬度戳 ≠ 双戳齐全，不得给任何「可放行/可升正」结论。"""
    client, db_path = make_isolated_client(monkeypatch)
    headers = login(client)
    conn = connect(Path(db_path))
    job_id = find_job_id(conn, JOB_CODE)

    stamp_only_hardness(client, headers, job_id)

    # 硬度质检服务的双戳闸对账函数：单戳必须判为不齐全
    from backend.qa.hardness import reconcile_stamp_gate

    view = reconcile_stamp_gate(conn, job_id)
    assert view["hardness_stamp"] == 1
    assert view["vacuum_stamp"] == 0
    assert view["dual_complete"] is False
    assert view["clip_open"] is True  # 真空格空白 → 夹子保持打开
    # 任何影子/暂存放行都不得被算作正式可升正
    assert view["promotable"] is False


def test_hardness_only_never_reaches_formal_outbound(monkeypatch):
    """即便存在影子放行稿，单戳影子稿也不得升正、不得进正式出库栏。"""
    client, db_path = make_isolated_client(monkeypatch)
    headers = login(client)
    conn = connect(Path(db_path))
    job_id = find_job_id(conn, JOB_CODE)

    stamp_only_hardness(client, headers, job_id)

    # 硬度页不得把只盖硬度的单子显示成双戳齐全（骑缝处两枚戳都要看得见）
    r = client.get(f"/api/qa/stamps/{job_id}", headers=headers)
    assert r.status_code == 200, r.text
    payload = r.json()
    assert payload["ok"] is True
    assert payload["stamp"]["vacuum_stamp"] == 0
    assert payload["dual_complete"] is False

    # 放行写口必须拒绝，且无正式出库行、状态不跃迁
    r2 = call_outbound(client, headers, job_id)
    assert r2.status_code == 400
    assert outbound_rows(conn, job_id) == []
    assert job_status(conn, job_id) == "合格待出"
    assert stamp_row(conn, job_id) is not None  # 硬度戳仍在，只是不能出厂
