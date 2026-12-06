// The paging engine must reproduce the independent Python reference on every page trace
// (traces/pages/expected, regenerated with python -m os_concepts_simulator.paging), and the
// textbook fault counts.

import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import test from "node:test";

import { parsePageTrace, POLICIES, simulatePaging, type Policy } from "../src/engine/paging.ts";

const pages = new URL("../../traces/pages/", import.meta.url);
const expected = new URL("expected/", pages);
const files = readdirSync(pages).filter((f) => f.endsWith(".json")).sort();

const BELADY = [1, 2, 3, 4, 1, 2, 5, 1, 2, 3, 4, 5];

function faults(refs: number[], frames: number, policy: Policy, tlb = 0): number {
  return simulatePaging(parsePageTrace({ name: "t", frames, tlb, refs }), policy).faults;
}

test("every page trace and policy matches the Python reference exactly", () => {
  assert.ok(files.length >= 5);
  for (const f of files) {
    const trace = parsePageTrace(JSON.parse(readFileSync(new URL(f, pages), "utf-8")));
    for (const policy of POLICIES) {
      const want: unknown = JSON.parse(readFileSync(new URL(f.replace(/\.json$/, `.${policy}.json`), expected), "utf-8"));
      assert.deepEqual(simulatePaging(trace, policy), want, `${f} ${policy}`);
    }
  }
});

test("Belady's anomaly: FIFO faults more with 4 frames than with 3, LRU does not", () => {
  assert.equal(faults(BELADY, 3, "fifo"), 9);
  assert.equal(faults(BELADY, 4, "fifo"), 10);
  assert.equal(faults(BELADY, 3, "lru"), 10);
  assert.equal(faults(BELADY, 4, "lru"), 8);
});

test("clock spares a page whose use bit was set again", () => {
  const run = simulatePaging(parsePageTrace({ name: "t", frames: 3, refs: [1, 2, 3, 4, 2, 5] }), "clock");
  assert.deepEqual(run.final, [4, 2, 5]);
});

test("bad page traces and policies are refused", () => {
  const bad: unknown[] = [
    null,
    { name: "t", frames: 0, refs: [1] },
    { name: "t", frames: 2, refs: [] },
    { name: "t", frames: 2, refs: [1, -1] },
    { name: "t", frames: 2, refs: [1, "2"] },
    { name: "t", frames: 2, tlb: 65, refs: [1] },
  ];
  for (const b of bad) assert.throws(() => parsePageTrace(b), Error, JSON.stringify(b));
  assert.throws(() => simulatePaging(parsePageTrace({ name: "t", frames: 1, refs: [1] }), "opt" as Policy), /policy/);
});
