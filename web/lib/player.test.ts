import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { RunEvent } from "./api";
import { playEvents } from "./player";

const events: RunEvent[] = [1, 2, 3].map((id) => ({ id, event: "node", data: { node: `n${id}` } }));

describe("playEvents", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("delivers one event per 600 ms, in order", async () => {
    const seen: number[] = [];
    const p = playEvents(events, (e) => seen.push(e.id));
    expect(seen).toEqual([]);
    await vi.advanceTimersByTimeAsync(600);
    expect(seen).toEqual([1]);
    await vi.advanceTimersByTimeAsync(1200);
    expect(seen).toEqual([1, 2, 3]);
    await p.done;
  });

  it("delivers everything at once when instant (reduced motion)", async () => {
    const seen: number[] = [];
    const p = playEvents(events, (e) => seen.push(e.id), { instant: true });
    expect(seen).toEqual([1, 2, 3]);
    await p.done;
  });

  it("stops after cancel, and done still resolves", async () => {
    const seen: number[] = [];
    const p = playEvents(events, (e) => seen.push(e.id));
    await vi.advanceTimersByTimeAsync(600);
    p.cancel();
    await vi.advanceTimersByTimeAsync(5000);
    expect(seen).toEqual([1]);
    await expect(p.done).resolves.toBeUndefined();
  });
});
