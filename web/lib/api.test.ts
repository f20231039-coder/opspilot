import { afterEach, describe, expect, it, vi } from "vitest";

import { health, startRun } from "./api";

describe("health", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
  });

  it("on the hosted site (no API) answers false without making a request", async () => {
    vi.stubEnv("NEXT_PUBLIC_LIVE_API", "off");
    const fetchSpy = vi.fn();
    vi.stubGlobal("fetch", fetchSpy);
    expect(await health()).toBe(false);
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it("locally it asks the API", async () => {
    const fetchSpy = vi.fn().mockResolvedValue(new Response(JSON.stringify({ ok: true }), { status: 200 }));
    vi.stubGlobal("fetch", fetchSpy);
    expect(await health()).toBe(true);
    expect(fetchSpy).toHaveBeenCalledOnce();
  });
});

describe("API errors", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("show the API's own message, not raw JSON", async () => {
    const detail = "The live demo has used its 30 runs for today. Try again tomorrow, or watch the recorded runs.";
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ detail }), { status: 429, statusText: "Too Many Requests" })));
    await expect(startRun("orbit-operator", "hi", null)).rejects.toThrow(new Error(detail));
  });
});
