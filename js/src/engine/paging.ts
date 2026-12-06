// Paging with a TLB in front of the page table and FIFO, LRU or Clock replacement.
//
// Rules shared with the Python reference (python/src/os_concepts_simulator/paging.py):
// - Every access looks in the TLB first (fully associative, least recently used entry replaced);
//   a TLB hit means the page is resident.
// - On a TLB miss a page that is not resident is a fault. It takes the lowest-numbered free frame,
//   or replaces a victim: fifo the page loaded earliest, lru the page used least recently, clock the
//   first page under the sweeping hand whose use bit is clear (set bits are cleared on the way, and
//   the hand then moves past the victim's frame). Every access sets its page's use bit.
// - An evicted page leaves the TLB; after each lookup the page is (re)inserted as most recent.

/** Replacement policies the engine implements. */
export const POLICIES = ["fifo", "lru", "clock"] as const;
export type Policy = (typeof POLICIES)[number];

/** A validated page reference trace. */
export interface PageTrace {
  readonly name: string;
  readonly frames: number;
  readonly tlb: number;
  readonly refs: readonly number[];
}

/** What one run produced; field names match the Python reference's JSON. */
export interface PagingResult {
  readonly trace: string;
  readonly policy: Policy;
  readonly frames: number;
  readonly tlb: number;
  readonly references: number;
  readonly faults: number;
  readonly evictions: number;
  readonly tlbHits: number;
  /** Positions in the reference string where a page fault happened. */
  readonly faultAt: readonly number[];
  /** Page held by each frame at the end, or null for a frame never used. */
  readonly final: readonly (number | null)[];
}

/** Limits that keep a run small enough for a browser tab. */
export const PAGING_LIMITS = { refs: 100_000, page: 1_000_000, frames: 1024, tlb: 64 } as const;

/** Checks an untrusted value and returns it as a page trace, or throws with the first problem. */
export function parsePageTrace(value: unknown): PageTrace {
  if (typeof value !== "object" || value === null) throw new Error("page trace must be an object");
  const v = value as Record<string, unknown>;
  const name = v["name"];
  if (typeof name !== "string" || name.length === 0 || name.length > 64) throw new Error("page trace name must be 1..64 characters");
  const frames = bounded(v["frames"], 1, PAGING_LIMITS.frames, "frames");
  const tlb = v["tlb"] === undefined ? 0 : bounded(v["tlb"], 0, PAGING_LIMITS.tlb, "tlb");
  const refs = v["refs"];
  if (!Array.isArray(refs) || refs.length === 0 || refs.length > PAGING_LIMITS.refs) {
    throw new Error(`page trace needs 1..${PAGING_LIMITS.refs} references`);
  }
  return { name, frames, tlb, refs: refs.map((r: unknown, i: number) => bounded(r, 0, PAGING_LIMITS.page, `reference ${i}`)) };
}

function bounded(value: unknown, min: number, max: number, what: string): number {
  if (typeof value !== "number" || !Number.isInteger(value) || value < min || value > max) {
    throw new Error(`${what} must be an integer in ${min}..${max}`);
  }
  return value;
}

/** Runs one replacement policy over a page trace. */
export function simulatePaging(trace: PageTrace, policy: Policy): PagingResult {
  if (!POLICIES.includes(policy)) throw new Error(`unknown policy ${String(policy)}`);
  const n = trace.frames;
  const page: (number | null)[] = new Array<number | null>(n).fill(null);
  const loadedAt = new Array<number>(n).fill(-1); // per frame, for fifo
  const usedAt = new Array<number>(n).fill(-1); // per frame, for lru
  const useBit = new Array<boolean>(n).fill(false); // per frame, for clock
  const frameOf = new Map<number, number>();
  const tlb: number[] = []; // least recently used first
  let hand = 0;
  let free = 0;
  let evictions = 0;
  let tlbHits = 0;
  const faultAt: number[] = [];

  trace.refs.forEach((p, i) => {
    const t = tlb.indexOf(p);
    if (t >= 0) {
      tlbHits++;
      tlb.splice(t, 1);
    } else if (!frameOf.has(p)) {
      faultAt.push(i);
      let f: number;
      if (free < n) {
        f = free++;
      } else {
        evictions++;
        f = victim(policy);
        const old = page[f]!;
        frameOf.delete(old);
        const at = tlb.indexOf(old);
        if (at >= 0) tlb.splice(at, 1);
      }
      page[f] = p;
      loadedAt[f] = i;
      frameOf.set(p, f);
    }
    const f = frameOf.get(p)!;
    usedAt[f] = i;
    useBit[f] = true;
    if (trace.tlb > 0) {
      const again = tlb.indexOf(p);
      if (again >= 0) tlb.splice(again, 1);
      tlb.push(p);
      if (tlb.length > trace.tlb) tlb.shift();
    }
  });

  /** The frame whose page the policy replaces; every frame is in use. */
  function victim(p: Policy): number {
    if (p === "clock") {
      while (useBit[hand]) {
        useBit[hand] = false;
        hand = (hand + 1) % n;
      }
      const f = hand;
      hand = (hand + 1) % n;
      return f;
    }
    const when = p === "fifo" ? loadedAt : usedAt;
    let best = 0;
    for (let f = 1; f < n; f++) if (when[f]! < when[best]!) best = f;
    return best;
  }

  return {
    trace: trace.name,
    policy,
    frames: n,
    tlb: trace.tlb,
    references: trace.refs.length,
    faults: faultAt.length,
    evictions,
    tlbHits,
    faultAt,
    final: page,
  };
}
