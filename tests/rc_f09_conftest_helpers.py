"""resincast-09 双戳出库闸的共享测试辅助。

每个测试用独立临时库，互不污染；断言既走 HTTP 写口，也直连库核账，
防止「接口报错但库里已落正式行」的账实分裂。
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


def make_isolated_client(monkeypatch: pytest.MonkeyPatch):
    """起一个指向独立临时库的 FastAPI 测试客户端。"""
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    db_path = Path(tmp.name)
    monkeypatch.setenv("RESINCAST_DB", str(db_path))

    import backend.main as main_mod

    main_mod._conn = None  # 强制按新环境变量重新 bootstrap
    from backend.db import bootstrap

    bootstrap(db_path)
    client = TestClient(main_mod.app)
    return client, db_path


def login(client: TestClient) -> dict[str, str]:
    r = client.post(
        "/api/login", json={"username": "cast01", "password": "cast01"}
    )
    assert r.status_code == 200, r.text
    return {"X-Token": r.json()["token"]}


def find_job_id(conn, job_code: str) -> int:
    row = conn.execute(
        "SELECT id FROM casting_jobs WHERE job_code = ?", (job_code,)
    ).fetchone()
    assert row is not None, f"种子缺少工单 {job_code}"
    return int(row["id"])


def stamp_row(conn, job_id: int):
    return conn.execute(
        "SELECT * FROM release_stamps WHERE job_id = ?", (job_id,)
    ).fetchone()


def outbound_rows(conn, job_id: int):
    return conn.execute(
        "SELECT * FROM outbound_releases WHERE job_id = ? ORDER BY id",
        (job_id,),
    ).fetchall()


def job_status(conn, job_id: int) -> str:
    return conn.execute(
        "SELECT status FROM casting_jobs WHERE id = ?", (job_id,)
    ).fetchone()["status"]


def pail_remain(conn, pail_id: int) -> float:
    return float(
        conn.execute(
            "SELECT remain_kg FROM resin_pails WHERE id = ?", (pail_id,)
        ).fetchone()["remain_kg"]
    )


def shipped_count(client: TestClient, headers: dict[str, str]) -> int:
    r = client.get("/api/reports/shift", headers=headers)
    assert r.status_code == 200, r.text
    return int(r.json()["report"]["summary"]["shipped"])


def stamp_only_hardness(client: TestClient, headers: dict[str, str], job_id: int):
    """只盖硬度戳：真空格保持空白（夹子仍张开）。"""
    r = client.post(
        f"/api/qa/stamp/{job_id}",
        headers=headers,
        json={"vacuum": False, "hardness": True},
    )
    assert r.status_code == 200, r.text
    return r


def stamp_both(client: TestClient, headers: dict[str, str], job_id: int):
    r = client.post(
        f"/api/qa/stamp/{job_id}",
        headers=headers,
        json={"vacuum": True, "hardness": True},
    )
    assert r.status_code == 200, r.text
    return r


def call_outbound(client: TestClient, headers: dict[str, str], job_id: int):
    return client.post(f"/api/actions/outbound/{job_id}", headers=headers)
