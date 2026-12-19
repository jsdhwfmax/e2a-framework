"""PagedIndex matches the frozen consumer algorithms and the in-memory store.

Oracles, not production copies:
- order-to-cash-agentic-ai 4ac698329930b0a12929f12789894aad7e2a8603
  o2c-agent-service/src/o2c_agent_service/services/paged_index.py
- financial-settlement-platform 5061e655ad3f932698a3f53f621c26e6c9bf4a2d
  audit-ai-service/src/audit_ai_service/services/paged_index.py
"""
import ast
import hashlib
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from e2a import BaseAgent, CommitResult, PagedIndex
from e2a_inmemory_adapters import InMemoryTransactionalStore

FIX = Path(__file__).parent / "fixtures" / "paged_index"
O2C = FIX / "o2c_4ac6983.py"
AUDIT = FIX / "audit_5061e65.py"
O2C_SHA256 = "84bc87c3ad3e1dfdee9a338ff4a382fdb924f89fb516237ba59f4589e2fb44fa"
AUDIT_SHA256 = "46dcf2ee886f6796003b95e57e05fce575ca38686b15d5ca87e3c0359339a0ea"


def _logic(source: str) -> str:
    tree = ast.parse(source)
    body = list(tree.body)
    if body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant):
        body = body[1:]
    return ast.dump(ast.Module(body=body, type_ignores=[]), include_attributes=False)


def _legacy(path: Path):
    namespace = {"__name__": "frozen_paged_index"}
    exec(path.read_text(encoding="utf-8"), namespace)
    return namespace["PagedIndex"]


class _RejectNext(InMemoryTransactionalStore):
    """Fail the next N compare-and-set calls whose key matches, then delegate."""

    def __init__(self, rejects):
        super().__init__()
        self.rejects = list(rejects)

    def put_if_version(self, key, value, expected_version, config=None, **kw) -> CommitResult:
        if self.rejects and self.rejects[0][0](key):
            pred, left = self.rejects[0]
            left -= 1
            self.rejects[0] = (pred, left)
            if left == 0:
                self.rejects.pop(0)
            current = self.get_versioned(key)
            return CommitResult("CONFLICT", current_version=current[1] if current else None)
        return super().put_if_version(key, value, expected_version, config=config, **kw)


def _view(store, name, pages=6):
    keys = [f"{name}:head"] + [f"{name}:page:{n}" for n in range(pages)]
    return {key: store.get_versioned(key) for key in keys}


def _drive(cls, store, name, page_size, items):
    index = cls(store, name, page_size)
    for item in items:
        index.append(item)
    return index.ids(), _view(store, name)


def test_frozen_consumer_algorithms_match_and_are_unmodified():
    o2c, audit = O2C.read_bytes(), AUDIT.read_bytes()
    assert hashlib.sha256(o2c).hexdigest() == O2C_SHA256
    assert hashlib.sha256(audit).hexdigest() == AUDIT_SHA256
    assert _logic(o2c.decode()) == _logic(audit.decode())
    assert _legacy(O2C) is not PagedIndex


def test_exports_do_not_restrict_existing_imports():
    import e2a
    import e2a_base
    assert e2a.PagedIndex is PagedIndex
    assert not hasattr(e2a, "__all__")
    assert not hasattr(e2a_base, "PagedIndex")
    assert hasattr(e2a_base, "BaseTransactionalStore")
    namespace = {}
    exec("from e2a import *", namespace)
    assert namespace["PagedIndex"] is PagedIndex and namespace["BaseAgent"] is BaseAgent


def test_empty_index_uses_the_default_head_and_page_size():
    store = InMemoryTransactionalStore()
    index = PagedIndex(store, "empty")
    assert index.page_size == 500 and index.name == "empty" and index.rows is store
    assert index._head() == ({"pages": 1}, None)
    assert index.ids() == [] and list(index) == []
    assert store.get("empty:head") is None and store.get("empty:page:0") is None


def test_legacy_and_new_persist_the_same_keys_versions_and_order():
    legacy = _legacy(O2C)
    items = ["a", "a", "b", "c", "a", "d", "b"]
    for page_size in (1, 2):
        new_ids, new_rows = _drive(PagedIndex, InMemoryTransactionalStore(), "idx", page_size, items)
        old_ids, old_rows = _drive(legacy, InMemoryTransactionalStore(), "idx", page_size, items)
        assert new_ids == old_ids == ["a", "b", "c", "d"]
        assert new_rows == old_rows
        assert new_rows["idx:page:0"][0]["ids"][0] == "a"
        assert all(row is None or isinstance(row[1], int) for row in new_rows.values())


def test_active_page_duplicate_is_a_noop_and_an_earlier_page_id_is_stored_again():
    store = InMemoryTransactionalStore()
    index = PagedIndex(store, "dup", page_size=2)
    index.append("a")
    assert store.get_versioned("dup:page:0") == ({"ids": ["a"]}, 1)
    index.append("a")
    assert store.get_versioned("dup:page:0") == ({"ids": ["a"]}, 1)
    index.append("b")
    index.append("c")
    index.append("a")
    assert store.get("dup:page:0") == {"ids": ["a", "b"]}
    assert store.get("dup:page:1") == {"ids": ["c", "a"]}
    assert store.get("dup:head") == {"pages": 2}
    assert index.ids() == ["a", "b", "c"]


def test_names_are_independent_and_insertion_order_is_kept():
    store = InMemoryTransactionalStore()
    left, right = PagedIndex(store, "left", 1), PagedIndex(store, "right", 1)
    for item in ("a", "b", "c"):
        left.append(item)
    right.append("a")
    assert left.ids() == ["a", "b", "c"] and right.ids() == ["a"]
    assert store.get("left:page:2") == {"ids": ["c"]}
    assert store.get("right:page:0") == {"ids": ["a"]}
    assert store.get_versioned("right:head") is None
    assert store.get("left:head") == {"pages": 3}


def test_old_and_new_read_and_write_the_same_rows():
    legacy = _legacy(AUDIT)
    store = InMemoryTransactionalStore()
    old, new = legacy(store, "mix", 2), PagedIndex(store, "mix", 2)
    old.append("a")
    assert new.ids() == ["a"]
    new.append("b")
    assert old.ids() == ["a", "b"]
    new.append("c")
    old.append("a")
    assert old.ids() == new.ids() == ["a", "b", "c"]
    assert store.get_versioned("mix:page:0") == ({"ids": ["a", "b"]}, 2)
    assert store.get_versioned("mix:page:1") == ({"ids": ["c", "a"]}, 2)
    assert store.get_versioned("mix:head") == ({"pages": 2}, 1)


def test_a_rejected_page_cas_and_a_rejected_head_cas_are_retried():
    legacy = _legacy(O2C)
    page_reject = [(lambda key: key.endswith(":page:0"), 1)]
    head_reject = [(lambda key: key.endswith(":head"), 1)]
    for cls in (PagedIndex, legacy):
        page_store = _RejectNext(page_reject)
        index = cls(page_store, "page", 2)
        index.append("a")
        assert index.ids() == ["a"]
        assert page_store.get_versioned("page:page:0") == ({"ids": ["a"]}, 1)
        assert page_store.rejects == []

        head_store = _RejectNext(head_reject)
        rolled = cls(head_store, "head", 1)
        rolled.append("a")
        rolled.append("b")
        assert rolled.ids() == ["a", "b"]
        assert head_store.get_versioned("head:head") == ({"pages": 2}, 1)
        assert head_store.get("head:page:1") == {"ids": ["b"]}
        assert head_store.rejects == []


def test_head_rollover_under_contention():
    store = InMemoryTransactionalStore()
    index = PagedIndex(store, "roll", page_size=1)
    index.append("seed")
    barrier = threading.Barrier(4)

    def append(item):
        barrier.wait(timeout=5)
        index.append(item)

    threads = [threading.Thread(target=append, args=(f"x{i}",), daemon=True) for i in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=5)
        assert not thread.is_alive()
    assert set(index.ids()) == {"seed", "x0", "x1", "x2", "x3"}
    assert len(index.ids()) == 5
    assert store.get("roll:head")["pages"] == 5


def test_g4_concurrent_appends_twenty_times():
    """Twenty runs in a child process so a hung retry is killed with the process."""
    worker = r"""
import threading
from e2a import PagedIndex
from e2a_inmemory_adapters import InMemoryTransactionalStore

def once():
    store = InMemoryTransactionalStore()
    index = PagedIndex(store, "race", page_size=3)
    shared = [f"s{i}" for i in range(16)]
    workers = 8
    barrier = threading.Barrier(workers)
    errors = []

    def run(slot):
        try:
            barrier.wait(timeout=5)
            for item in shared:
                index.append(item)
            index.append(f"u{slot}")
            index.append(shared[slot])
        except BaseException as exc:
            errors.append(repr(exc))

    threads = [threading.Thread(target=run, args=(i,), daemon=True) for i in range(workers)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
        if thread.is_alive():
            raise SystemExit("hung worker")
    if errors:
        raise SystemExit("worker errors: " + "; ".join(errors))
    got = index.ids()
    expected = set(shared) | {f"u{i}" for i in range(workers)}
    if set(got) != expected or len(got) != len(expected):
        raise SystemExit("ids mismatch: " + repr(got))

for _ in range(20):
    once()
print("PASS 20")
"""
    try:
        proc = subprocess.run(
            [sys.executable, "-I", "-c", worker],
            check=False, capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired as exc:
        pytest.fail(f"concurrency run exceeded 60s: {exc}")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "PASS 20" in proc.stdout
