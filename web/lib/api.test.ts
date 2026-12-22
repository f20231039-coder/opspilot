import { afterEach, describe, expect, it, vi } from "vitest";

import { health } from "./api";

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
