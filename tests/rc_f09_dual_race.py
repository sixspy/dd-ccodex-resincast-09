"""resincast-09 · 争用失败测：两个出库员同时放行缺真空戳的夹子。

无锁时两个事务都可能读到「硬度戳=1」就抢写正式出库行；
正确实现下，缺真空戳的单子两边都必须失败，且正式出库行为空。
另含双戳齐全的对打：有锁时至多一人成功，绝不产生两行正式放行。
"""
from __future__ import annotations

import threading
from pathlib import Path

import pytest

from backend.db import connect
from backend.rules import RuleError
from tests.rc_f09_conftest_helpers import (
    find_job_id,
    job_status,
    login,
    make_isolated_client,
    outbound_rows,
    stamp_both,
    stamp_only_hardness,
)

JOB_CODE = "RC-251125-07"


def _concurrent_release(db_path: str, job_id: int, clerks: int = 2):
    """两个出库员各自持独立连接，同时对同一夹子按下放行。"""
    barrier = threading.Barrier(clerks)
    outcomes: list[bool] = []
    lock = threading.Lock()

    from backend.actions_svc import release_outbound

    def clerk() -> None:
        conn = connect(Path(db_path))
        barrier.wait()  # 同时起跑，制造真争用
        try:
            release_outbound(conn, job_id=job_id, operator=f"clerk-{threading.get_ident()}")
            ok = True
        except RuleError:
            ok = False
        finally:
            conn.close()
        with lock:
            outcomes.append(ok)

    threads = [threading.Thread(target=clerk) for _ in range(clerks)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return outcomes


def test_dual_clerks_both_fail_on_missing_vacuum(monkeypatch):
    """缺真空戳：两个出库员无锁双双成功的事故不得重演。"""
    client, db_path = make_isolated_client(monkeypatch)
    headers = login(client)
    conn = connect(Path(db_path))
    job_id = find_job_id(conn, JOB_CODE)
    stamp_only_hardness(client, headers, job_id)
    conn.close()

    outcomes = _concurrent_release(db_path, job_id)

    # 两边都不得成功
    assert outcomes == [False, False]
    # 正式出库栏依旧为空，夹子保持打开
    check = connect(Path(db_path))
    assert outbound_rows(check, job_id) == []
    assert job_status(check, job_id) == "合格待出"
    check.close()


def test_dual_clerks_at_most_one_wins_when_complete(monkeypatch):
    """双戳齐全的对打：行锁串行化，至多一人放行，正式行恰好一条。"""
    client, db_path = make_isolated_client(monkeypatch)
    headers = login(client)
    conn = connect(Path(db_path))
    job_id = find_job_id(conn, JOB_CODE)
    stamp_both(client, headers, job_id)
    conn.close()

    outcomes = _concurrent_release(db_path, job_id)

    assert sorted(outcomes) == [False, True]  # 一成一败，不是双成
    check = connect(Path(db_path))
    rows = outbound_rows(check, job_id)
    assert len(rows) == 1
    assert int(rows[0]["shipped"]) == 1
    assert job_status(check, job_id) == "已出厂"
    check.close()
