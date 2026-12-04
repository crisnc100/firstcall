// The demo's guide: one card that shows only the step the visitor is on. It moves itself on
// when the visitor does the step, and Back and Next let them skip or replay any step.

import { sandbox } from "../api";
import { announce, h, remember } from "../dom";

/** What the visitor just did, as the guide hears it from the rest of the demo. */
export type Did = "sent" | "claimed" | "followed-up";

const EVENT = "firstcall:demo-did";
const KEY = "firstcall.guide";

/** Tell the guide the visitor did something. Pages call this; only an open guide listens. */
export function demoDid(what: Did): void {
  window.dispatchEvent(new CustomEvent<Did>(EVENT, { detail: what }));
}

export interface GuideStep {
  title: string;
  line: string;
  /** Doing this moves the guide on from this step. */
  doneBy?: Did;
  /** The step's controls, built once by the caller and moved into the card when shown. */
  body: () => (HTMLElement | null)[];
}

interface State {
  demo: string;
  step: number;
  furthest: number;
}

// A demo has no id in the page, but its expiry is fixed when it starts, so a new demo gets a
// fresh guide while a reload of the same one keeps its step.
function demoKey(): string {
  return sandbox()?.expires_at ?? "";
}

function load(): State {
  const fresh = { demo: demoKey(), step: 0, furthest: 0 };
  try {
    const saved = JSON.parse(remember(KEY) ?? "null") as State | null;
    if (saved && saved.demo === fresh.demo && Number.isInteger(saved.step) && Number.isInteger(saved.furthest)) return saved;
  } catch {
    // A damaged value starts the guide over.
  }
  return fresh;
}

export function guide(steps: GuideStep[], changed: (step: number) => void): { element: HTMLElement; stop: () => void } {
  let state = load();
  state.step = Math.min(Math.max(state.step, 0), steps.length - 1);
  const count = h("p", { class: "guide-count" });
  const title = h("h3", { attrs: { id: "guide-title", tabindex: "-1" } });
  const line = h("p", { class: "guide-line" });
  const body = h("div", { class: "guide-body" });
  const back = h("button", { class: "btn secondary", text: "Back", attrs: { type: "button" } });
  const next = h("button", { class: "btn secondary", text: "Next", attrs: { type: "button" } });
  const element = h(
    "section",
    { class: "panel guide", attrs: { "aria-label": "Guide" } },
    // Back and Next sit at the top, so a long step (the scorecard) never pushes them out of view.
    h("div", { class: "guide-head" }, count, h("div", { class: "guide-nav" }, back, next)),
    title,
    line,
    body,
  );

  const draw = (): void => {
    const step = steps[state.step];
    const last = state.step === steps.length - 1;
    count.textContent = `Step ${state.step + 1} of ${steps.length}`;
    title.textContent = step.title;
    line.textContent = step.line;
    body.replaceChildren(...step.body().filter((node): node is HTMLElement => node !== null));
    back.disabled = state.step === 0;
    next.textContent = last ? "Start over" : "Next";
    remember(KEY, JSON.stringify(state));
    changed(state.step);
  };
  const go = (step: number, focus: boolean, restart = false): void => {
    state = { ...state, step, furthest: restart ? step : Math.max(state.furthest, step) };
    draw();
    if (focus) title.focus();
    else announce(`Step ${step + 1} of ${steps.length}: ${steps[step].title}`);
  };

  back.addEventListener("click", () => go(state.step - 1, true));
  // Start over replays the whole guide, so it moves itself on again as each step is done.
  next.addEventListener("click", () => {
    if (state.step === steps.length - 1) go(0, true, true);
    else go(state.step + 1, true);
  });
  // The guide moves itself on only from the furthest step reached, so a visitor who went Back
  // to replay a step is not pushed forward again by what they do there.
  const heard = (event: Event): void => {
    const what = (event as CustomEvent<Did>).detail;
    const step = steps[state.step];
    if (step.doneBy !== what || state.step !== state.furthest || state.step === steps.length - 1) return;
    go(state.step + 1, false);
  };
  window.addEventListener(EVENT, heard);
  draw();
  return { element, stop: () => window.removeEventListener(EVENT, heard) };
}
