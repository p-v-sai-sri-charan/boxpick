from __future__ import annotations

from typing import Iterator

# ---------------------------------------------------------------------------
# BK-tree over Hamming distance for 64-bit perceptual hashes.
#
# Replaces the O(m^2) all-pairs sweep in find_duplicate_groups: build once,
# then one bounded-radius query per hash finds every near neighbour in
# roughly O(log m) node visits for a small radius. Pure Python, no deps.
# ---------------------------------------------------------------------------


def hamming(a: int, b: int) -> int:
    return (a ^ b).bit_count()


class BKTree:
    __slots__ = ("_root",)

    def __init__(self) -> None:
        # node = [key, payload_list, {distance: child_node}]
        self._root: list | None = None

    def add(self, key: int, payload: object) -> None:
        if self._root is None:
            self._root = [key, [payload], {}]
            return
        node = self._root
        while True:
            d = hamming(key, node[0])
            if d == 0:
                node[1].append(payload)
                return
            child = node[2].get(d)
            if child is None:
                node[2][d] = [key, [payload], {}]
                return
            node = child

    def query(self, key: int, max_distance: int) -> Iterator[tuple[object, int]]:
        """Yield (payload, distance) for every stored key within
        `max_distance` bits of `key`, including exact matches."""
        if self._root is None:
            return
        stack = [self._root]
        while stack:
            node = stack.pop()
            d = hamming(key, node[0])
            if d <= max_distance:
                for payload in node[1]:
                    yield payload, d
            lo, hi = d - max_distance, d + max_distance
            for edge, child in node[2].items():
                if lo <= edge <= hi:
                    stack.append(child)
