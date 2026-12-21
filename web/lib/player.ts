import type { RunEvent } from "./api";

export type Playback = { cancel(): void; done: Promise<void> };

/** Feed recorded events to `onEvent` at reading pace (one per `delayMs`), or all at once when `instant`. */
export function playEvents(
  events: RunEvent[], onEvent: (e: RunEvent) => void, opts: { delayMs?: number; instant?: boolean } = {},
): Playback {
  const delayMs = opts.delayMs ?? 600;
  if (opts.instant) {
    events.forEach(onEvent);
    return { cancel() {}, done: Promise.resolve() };
  }
  let timer: ReturnType<typeof setTimeout> | null = null;
  let finish: () => void = () => {};
  const done = new Promise<void>((resolve) => { finish = resolve; });
  let i = 0;
  const step = () => {
    timer = null;
    if (i >= events.length) return finish();
    onEvent(events[i++]);
    if (i >= events.length) return finish();
    timer = setTimeout(step, delayMs);
  };
  timer = setTimeout(step, delayMs);
  return {
    cancel() {
      if (timer !== null) clearTimeout(timer);
      timer = null;
      finish();
    },
    done,
  };
}
