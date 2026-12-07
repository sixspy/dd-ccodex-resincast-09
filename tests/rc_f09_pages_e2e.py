"""resincast-09 端到端：五页 API 与双戳出库全链路。

覆盖题面五页口径：
- 硬度页骑缝两枚戳都可见，真空格空白时夹子张开；
- 工单页状态与戳记一致，单戳停留「合格待出」不变「已出厂」；
- 指标台「已出厂」只认真实行，缺戳不先跳；
- 料桶不因被退回的放行扣减；
- 固化页只陈述热历史，须知口诀不替代真空戳（由数据字段固化）。
"""
from __future__ import annotations

from pathlib import Path

from backend.db import connect
from tests.rc_f09_conftest_helpers import (
    find_job_id,
    job_status,
    login,
    make_isolated_client,
    outbound_rows,
    pail_remain,
)

JOB_CODE = "RC-251125-07"
PAIL_ID = 2


def test_end_to_end_dual_stamp_gate_across_pages(monkeypatch):
    client, db_path = make_isolated_client(monkeypatch)
    headers = login(client)
    conn = connect(Path(db_path))
    job_id = find_job_id(conn, JOB_CODE)
    remain0 = pail_remain(conn, PAIL_ID)

    # 初始：指标台已出厂为 0，骑缝闸显示两格皆空、夹子张开
    metrics = client.get("/api/metrics/summary", headers=headers).json()
    assert metrics["tiles"]["已出厂"] == 0
    gates = client.get("/api/qa/stamp-gates", headers=headers).json()["items"]
    gate = next(g for g in gates if g["job_id"] == job_id)
    assert gate["vacuum_stamp"] == 0 and gate["hardness_stamp"] == 0
    assert gate["clip_open"] is True and gate["dual_complete"] is False

    # 只盖硬度戳：真空格空白，放行必须被退回
    client.post(
        f"/api/qa/stamp/{job_id}", headers=headers,
        json={"vacuum": False, "hardness": True},
    )
    rejected = client.post(f"/api/actions/outbound/{job_id}", headers=headers)
    assert rejected.status_code == 400
    assert "真空" in rejected.json()["error"]

    # 退回后：状态停留合格待出、无正式行、料桶未减、已出厂未跳
    assert job_status(conn, job_id) == "合格待出"
    assert outbound_rows(conn, job_id) == []
    assert pail_remain(conn, PAIL_ID) == remain0
    assert client.get("/api/metrics/summary", headers=headers).json()["tiles"]["已出厂"] == 0

    # 硬度页仍如实显示单戳，不误标双戳齐全
    view = client.get(f"/api/qa/stamps/{job_id}", headers=headers).json()
    assert view["dual_complete"] is False
    assert view["stamp"]["vacuum_stamp"] == 0

    # 补盖真空戳 → 双戳齐全 → 放行成功
    client.post(
        f"/api/qa/stamp/{job_id}", headers=headers,
        json={"vacuum": True, "hardness": False},
    )
    ok = client.post(f"/api/actions/outbound/{job_id}", headers=headers)
    assert ok.status_code == 200, ok.text

    # 放行后：正式行恰好一条、状态跃迁、已出厂涨为 1、夹子合上
    assert len(outbound_rows(conn, job_id)) == 1
    assert job_status(conn, job_id) == "已出厂"
    assert client.get("/api/metrics/summary", headers=headers).json()["tiles"]["已出厂"] == 1
    gate2 = next(
        g for g in client.get("/api/qa/stamp-gates", headers=headers).json()["items"]
        if g["job_id"] == job_id
    )
    assert gate2["dual_complete"] is True and gate2["clip_open"] is False

    # 报表的已出厂同样只认真实行
    report = client.get("/api/reports/shift", headers=headers).json()["report"]
    assert report["summary"]["shipped"] == 1

    # 重复放行被拒，不产生第二条正式行
    again = client.post(f"/api/actions/outbound/{job_id}", headers=headers)
    assert again.status_code == 400
    assert len(outbound_rows(conn, job_id)) == 1


def test_cure_history_is_not_a_second_stamp(monkeypatch):
    """固化入房记录只代表热历史，双戳对账不得据此补真空戳。"""
    client, db_path = make_isolated_client(monkeypatch)
    headers = login(client)
    conn = connect(Path(db_path))
    job_id = find_job_id(conn, JOB_CODE)

    client.post(
        f"/api/qa/stamp/{job_id}", headers=headers,
        json={"vacuum": False, "hardness": True},
    )
    gate = next(
        g for g in client.get("/api/qa/stamp-gates", headers=headers).json()["items"]
        if g["job_id"] == job_id
    )
    # 无论是否进过固化房，真空格空白就不能算双戳齐全
    assert gate["vacuum_stamp"] == 0
    assert gate["dual_complete"] is False
    assert gate["clip_open"] is True


def test_report_shipped_ignores_split_book_status(monkeypatch):
    """账实分裂：状态被改成已出厂却无正式出库行时，报表已出厂不得先涨。

    报表服务独立承重——即便绕过写口把状态刷成已出厂（真空格仍空白），
    shipped 也只认真式出库放行行，防止夜班把没双戳的件抬上车。
    """
    client, db_path = make_isolated_client(monkeypatch)
    headers = login(client)
    conn = connect(Path(db_path))
    job_id = find_job_id(conn, JOB_CODE)

    # 只盖硬度戳，真空格空白
    client.post(
        f"/api/qa/stamp/{job_id}", headers=headers,
        json={"vacuum": False, "hardness": True},
    )
    # 直接制造账实分裂：状态翻成已出厂，但不写任何正式出库行
    conn.execute(
        "UPDATE casting_jobs SET status = '已出厂' WHERE id = ?", (job_id,)
    )
    conn.commit()
    assert outbound_rows(conn, job_id) == []  # 正式栏确实为空

    # 报表的已出厂必须仍为 0（只认真实行，不认被篡改的状态）
    report = client.get("/api/reports/shift", headers=headers).json()["report"]
    assert report["summary"]["shipped"] == 0
    # 指标台已出厂瓦同样不跳
    tiles = client.get("/api/metrics/summary", headers=headers).json()["tiles"]
    assert tiles["已出厂"] == 0

    # 双戳补齐并走正式放行后，正式行落库才计 1
    client.post(
        f"/api/qa/stamp/{job_id}", headers=headers,
        json={"vacuum": True, "hardness": False},
    )
    # 状态已被改成已出厂，先复位为合格待出以走正常写口
    conn.execute(
        "UPDATE casting_jobs SET status = '合格待出' WHERE id = ?", (job_id,)
    )
    conn.commit()
    ok = client.post(f"/api/actions/outbound/{job_id}", headers=headers)
    assert ok.status_code == 200
    assert (
        client.get("/api/reports/shift", headers=headers)
        .json()["report"]["summary"]["shipped"]
        == 1
    )
