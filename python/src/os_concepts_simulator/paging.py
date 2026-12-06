"""Reference paging simulator: a TLB in front of a page table, with FIFO, LRU or Clock replacement.

Written independently of js/src/engine/paging.ts; both follow these rules:
- Every access first looks in the TLB (fully associative, least recently used entry replaced).
  A TLB hit means the page is resident.
- On a TLB miss the page table is consulted; a page that is not resident is a page fault. It goes
  into the lowest-numbered free frame, or replaces a victim chosen by the policy.
- fifo evicts the page loaded earliest; lru the page accessed least recently; clock sweeps a hand
  over the frames in order, clearing set use bits, and evicts the first page whose bit is clear,
  then moves the hand past it. Every access sets the page's use bit; a newly loaded page has it set.
- An evicted page's TLB entry is removed. After the lookup the page's TLB entry is (re)inserted.

usage: python -m os_concepts_simulator.paging <traces dir> <expected dir> [--check]
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import OrderedDict
from pathlib import Path
from typing import Any

POLICIES = ("fifo", "lru", "clock")
MAX_REFS, MAX_PAGE, MAX_FRAMES, MAX_TLB = 100_000, 1_000_000, 1024, 64
MAX_FILE = 4 * 1024 * 1024


def _bounded(value: Any, lo: int, hi: int, what: str) -> int:
    """An integer in lo..hi (booleans are not integers here)."""
    if type(value) is not int or not lo <= value <= hi:
        raise ValueError(f"{what} must be an integer in {lo}..{hi}")
    return value


def parse_page_trace(doc: Any) -> tuple[str, int, int, list[int]]:
    """Validate a page trace and return its name, frame count, TLB size and page references."""
    if not isinstance(doc, dict) or not isinstance(doc.get("name"), str) or not 1 <= len(doc["name"]) <= 64:
        raise ValueError("page trace needs a name of 1..64 characters")
    frames = _bounded(doc.get("frames"), 1, MAX_FRAMES, "frames")
    tlb = _bounded(doc.get("tlb", 0), 0, MAX_TLB, "tlb")
    refs = doc.get("refs")
    if not isinstance(refs, list) or not 1 <= len(refs) <= MAX_REFS:
        raise ValueError(f"page trace needs 1..{MAX_REFS} references")
    return doc["name"], frames, tlb, [_bounded(r, 0, MAX_PAGE, f"reference {i}") for i, r in enumerate(refs)]


def simulate_paging(refs: list[int], frames: int, policy: str, tlb_size: int = 0) -> dict[str, Any]:
    """Run one policy over a reference string; counts, the faulting positions and the final frames."""
    if policy not in POLICIES:
        raise ValueError(f"unknown policy {policy!r}")
    slots: list[int | None] = [None] * frames
    where: dict[int, int] = {}  # resident page -> frame
    loaded: dict[int, int] = {}  # page -> access index when it was loaded (fifo)
    last_use: dict[int, int] = {}  # page -> access index of its latest use (lru)
    use_bit = [False] * frames  # clock
    hand = 0
    tlb: OrderedDict[int, None] = OrderedDict()  # least recently used first
    tlb_hits = evictions = 0
    fault_at: list[int] = []
    for i, page in enumerate(refs):
        if page in tlb:
            tlb_hits += 1
        elif page not in where:
            fault_at.append(i)
            if None in slots:
                frame = slots.index(None)
            else:
                evictions += 1
                if policy == "fifo":
                    frame = where[min(where, key=lambda p: loaded[p])]
                elif policy == "lru":
                    frame = where[min(where, key=lambda p: last_use[p])]
                else:
                    while use_bit[hand]:
                        use_bit[hand] = False
                        hand = (hand + 1) % frames
                    frame = hand
                    hand = (hand + 1) % frames
                victim = slots[frame]
                assert victim is not None
                del where[victim]
                tlb.pop(victim, None)
            slots[frame] = page
            where[page] = frame
            loaded[page] = i
        last_use[page] = i
        use_bit[where[page]] = True
        if tlb_size:
            tlb[page] = None
            tlb.move_to_end(page)
            if len(tlb) > tlb_size:
                tlb.popitem(last=False)
    return {
        "policy": policy,
        "frames": frames,
        "tlb": tlb_size,
        "references": len(refs),
        "faults": len(fault_at),
        "evictions": evictions,
        "tlbHits": tlb_hits,
        "faultAt": fault_at,
        "final": slots,
    }


def render(doc: object) -> str:
    """Stable JSON text."""
    return json.dumps(doc, indent=1, sort_keys=True) + "\n"


def main(argv: list[str] | None = None) -> int:
    """Write (or with --check compare) expected/<trace>.<policy>.json for every page trace."""
    p = argparse.ArgumentParser(prog="osim-paging", description=__doc__)
    p.add_argument("traces", type=Path)
    p.add_argument("expected", type=Path)
    p.add_argument("--check", action="store_true")
    args = p.parse_args(argv)
    files = sorted(args.traces.glob("*.json"))
    if not files:
        print(f"no page traces in {args.traces}", file=sys.stderr)
        return 2
    args.expected.mkdir(parents=True, exist_ok=True)
    stale = 0
    for f in files:
        if f.stat().st_size > MAX_FILE:
            print(f"{f.name}: larger than {MAX_FILE} bytes", file=sys.stderr)
            return 2
        try:
            name, frames, tlb, refs = parse_page_trace(json.loads(f.read_text(encoding="utf-8")))
        except ValueError as e:
            print(f"{f.name}: {e}", file=sys.stderr)
            return 2
        for policy in POLICIES:
            out = args.expected / f"{f.stem}.{policy}.json"
            text = render({"trace": name, **simulate_paging(refs, frames, policy, tlb)})
            if not args.check:
                out.write_text(text, encoding="utf-8", newline="\n")
            elif not out.exists() or out.read_text(encoding="utf-8") != text:
                print(f"stale: {out}")
                stale += 1
    total = len(files) * len(POLICIES)
    print(f"{total - stale} of {total} expected paging files current" if args.check else f"wrote {total} files")
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
