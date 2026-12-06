"""The reference paging simulator against textbook fault counts and hand-worked cases."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from os_concepts_simulator.paging import POLICIES, main, parse_page_trace, simulate_paging

BELADY = [1, 2, 3, 4, 1, 2, 5, 1, 2, 3, 4, 5]
SILBERSCHATZ = [7, 0, 1, 2, 0, 3, 0, 4, 2, 3, 0, 3, 2, 1, 2, 0, 1, 7, 0, 1]
PAGES = Path(__file__).resolve().parents[2] / "traces" / "pages"


def faults(refs: list[int], frames: int, policy: str, tlb: int = 0) -> int:
    """Page faults of one run."""
    n: int = simulate_paging(refs, frames, policy, tlb)["faults"]
    return n


def test_beladys_anomaly_fifo_faults_more_with_more_frames() -> None:
    assert faults(BELADY, 3, "fifo") == 9
    assert faults(BELADY, 4, "fifo") == 10


def test_lru_is_a_stack_algorithm_and_never_gets_worse_with_more_frames() -> None:
    assert faults(BELADY, 3, "lru") == 10
    assert faults(BELADY, 4, "lru") == 8
    for frames in range(1, 8):
        assert faults(SILBERSCHATZ, frames + 1, "lru") <= faults(SILBERSCHATZ, frames, "lru")


def test_silberschatz_reference_string_with_three_frames() -> None:
    assert faults(SILBERSCHATZ, 3, "fifo") == 15
    assert faults(SILBERSCHATZ, 3, "lru") == 12


def test_clock_gives_a_used_page_a_second_chance() -> None:
    # Frames hold 1, 2, 3 (all use bits set). Page 4: the sweep clears all three bits and evicts 1.
    # Page 2 sets its bit again. Page 5: frame 1 (page 2) is spared, frame 2 (page 3) is evicted.
    run = simulate_paging([1, 2, 3, 4, 2, 5], 3, "clock")
    assert run["final"] == [4, 2, 5]
    assert run["faultAt"] == [0, 1, 2, 3, 5]
    assert simulate_paging([1, 2, 3, 4, 2, 5], 3, "fifo")["final"] == [4, 5, 3]


def test_tlb_hits_and_an_evicted_page_leaves_the_tlb() -> None:
    run = simulate_paging([1, 1, 2, 1, 3, 1], 2, "fifo", tlb_size=2)
    # 1 miss+fault, 1 hit, 2 fault, 1 hit, 3 fault evicts 1 (loaded first), so 1 misses and faults.
    assert (run["tlbHits"], run["faults"], run["evictions"]) == (2, 4, 2)
    assert simulate_paging([1, 1, 2, 1, 3, 1], 2, "fifo")["tlbHits"] == 0


def test_a_loop_one_page_larger_than_memory_faults_on_every_access() -> None:
    loop = [p for _ in range(4) for p in range(5)]
    for policy in POLICIES:
        assert faults(loop, 4, policy) == len(loop)


@pytest.mark.parametrize(
    "doc",
    [
        None,
        {"name": "x", "frames": 0, "refs": [1]},
        {"name": "x", "frames": 2, "refs": []},
        {"name": "x", "frames": 2, "refs": [1, -1]},
        {"name": "x", "frames": 2, "refs": [1, True]},
        {"name": "x", "frames": 2, "tlb": 65, "refs": [1]},
        {"name": "", "frames": 2, "refs": [1]},
    ],
)
def test_bad_page_traces_are_refused(doc: object) -> None:
    with pytest.raises(ValueError):  # noqa: PT011 (each case has its own message)
        parse_page_trace(doc)
    with pytest.raises(ValueError, match="policy"):
        simulate_paging([1], 1, "opt")


def test_cli_writes_then_checks(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "t.json").write_text(json.dumps({"name": "t", "frames": 3, "refs": BELADY}), encoding="utf-8")
    assert main([str(tmp_path), str(tmp_path / "out")]) == 0
    assert main([str(tmp_path), str(tmp_path / "out"), "--check"]) == 0
    (tmp_path / "out" / "t.lru.json").write_text("{}", encoding="utf-8")
    assert main([str(tmp_path), str(tmp_path / "out"), "--check"]) == 1
    assert "stale" in capsys.readouterr().out
    assert main([str(PAGES), str(PAGES / "expected"), "--check"]) == 0
