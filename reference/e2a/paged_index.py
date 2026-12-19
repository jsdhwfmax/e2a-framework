"""Append-only list of ids stored as fixed-size pages on a BaseTransactionalStore.

Keys are ``{name}:head`` and ``{name}:page:{n}`` with pages numbered from 0.
A missing head reads as ``{"pages": 1}`` and no version. A missing page reads
as ``{"ids": []}``. Appends use a versioned read and ``put_if_version``. A
rejected page compare-and-set is retried. A full page advances the head, and
the append is attempted again on the new page. The head write's result is not
inspected; the next loop reads whatever won.

An id already on the active page is left unchanged. An id from an earlier page
may be stored again after the head rolls over. Iteration yields each id once,
in first-seen order. Append does not deduplicate across pages, and a read is
not an atomic snapshot of every page.

``append`` retries with ``while True``. There is no attempt cap, backoff or
deadline: a compare-and-set that never commits does not return.

Example::

    from e2a import PagedIndex
    from e2a_inmemory_adapters import InMemoryTransactionalStore

    index = PagedIndex(InMemoryTransactionalStore(), "approvals")
    index.append("APR-1")
    assert index.ids() == ["APR-1"]
"""
from typing import Iterator, List

from .ports import BaseTransactionalStore


class PagedIndex:
    def __init__(self, rows: BaseTransactionalStore, name: str, page_size: int = 500) -> None:
        self.rows, self.name, self.page_size = rows, name, page_size

    def _head(self):
        return self.rows.get_versioned(f"{self.name}:head") or ({"pages": 1}, None)

    def append(self, item_id: str) -> None:
        while True:
            head, head_version = self._head()
            page_key = f"{self.name}:page:{head['pages'] - 1}"
            page, page_version = self.rows.get_versioned(page_key) or ({"ids": []}, None)
            if item_id in page["ids"]:
                return
            if len(page["ids"]) < self.page_size:
                if self.rows.put_if_version(page_key, {"ids": page["ids"] + [item_id]}, page_version).committed:
                    return
                continue                                   # another replica appended first: read again
            # The last page is full: open the next one (one replica wins; the others read again).
            self.rows.put_if_version(f"{self.name}:head", {"pages": head["pages"] + 1}, head_version)

    def __iter__(self) -> Iterator[str]:
        seen = set()
        for number in range(self._head()[0]["pages"]):
            for item_id in (self.rows.get(f"{self.name}:page:{number}") or {"ids": []})["ids"]:
                if item_id not in seen:
                    seen.add(item_id)
                    yield item_id

    def ids(self) -> List[str]:
        return list(self)
