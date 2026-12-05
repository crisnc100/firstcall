// Rush hour: the visitor picks recorded messages from their business's pack and they arrive
// over about half a minute, as on a busy morning. The run lives at module level, so it keeps
// going while the visitor opens a lead to claim it and the panel is drawn again.

import { api, ApiError, sandbox } from "../api";
import { announce, h } from "../dom";
import { rushCards, words } from "../industry";
import { refreshAll } from "../poller";

// One run stays far inside a demo's 200 messages, so the visitor can run it again.
export const RUN_LIMIT = 15;
const SURPRISE_MIN = 10;
const SPREAD_MS = 30000;
// A recorded answer is read within a few seconds, and then the board has a new lead to show.
const READ_MS = 2500;

interface Card {
  id: string;
  body: string;
  name: string;
  item: string;
  message: string;
}

type Sent = (id: string, repeat: boolean) => void;

interface Run {
  /** The demo the cards were picked for, as its status gave its expiry. Every send names it. */
  demo: string;
  total: number;
  arrived: number;
  settled: number;
  timers: number[];
  state: "running" | "done" | "stopped";
  error: string;
}

// Built on first use: the demo's business is known only once its session has loaded, and a
// switch of business reloads the page, so one deck serves the whole page.
let cached: Card[] | null = null;

function deck(): Card[] {
  cached ??= rushCards().map(({ id, body }) => {
    const fields = JSON.parse(body) as Record<string, string>;
    return { id, body, name: fields.name, item: fields[words().item] ?? "", message: fields.message };
  });
  return cached;
}
const picked = new Set<string>();
const sentIds = new Set<string>();
const watchers = new Set<{ draw: () => void; sent: Sent }>();
let run: Run | null = null;
let open = false;
let refreshing = 0;

function changed(): void {
  for (const watcher of watchers) watcher.draw();
}

function refreshSoon(): void {
  if (refreshing) return;
  refreshing = window.setTimeout(() => {
    refreshing = 0;
    refreshAll();
  }, READ_MS);
}

/** The first arrives at once and the rest at random points in the spread, so some come in a
 * cluster and some after a lull. */
function arrivals(count: number): number[] {
  const later = Array.from({ length: count - 1 }, () => Math.random() * SPREAD_MS);
  return [0, ...later.sort((a, b) => a - b)];
}

function end(current: Run, state: "done" | "stopped", error = ""): void {
  if (current.state !== "running") return;
  current.timers.forEach((timer) => window.clearTimeout(timer));
  current.state = state;
  current.error = error;
  announce(
    state === "done"
      ? `Rush hour over: ${current.arrived} leads arrived.`
      : `Rush hour stopped: ${current.arrived} of ${current.total} arrived.`,
  );
}

function send(current: Run, card: Card): void {
  // Sent byte for byte as recorded, so the model's answer is found and replayed.
  const body = new Blob([card.body], { type: "application/json" });
  void api<{ status: string; message_id: string }>("POST", "/sandbox/intake", body, current.demo)
    .then((reply) => {
      current.arrived += 1;
      sentIds.add(card.id);
      for (const watcher of watchers) watcher.sent(reply.message_id, reply.status !== "received");
      refreshSoon();
    })
    .catch((caught) => {
      end(current, "stopped", caught instanceof ApiError ? caught.detail : "Couldn’t send. Try again.");
    })
    .finally(() => {
      current.settled += 1;
      if (current.settled === current.total) end(current, "done");
      changed();
    });
}

function start(): void {
  const chosen = deck().filter((card) => picked.has(card.id)).slice(0, RUN_LIMIT);
  if (!chosen.length || run?.state === "running") return;
  picked.clear();
  const demo = sandbox()?.expires_at;
  if (!demo) return;
  const current: Run = { demo, total: chosen.length, arrived: 0, settled: 0, timers: [], state: "running", error: "" };
  run = current;
  const times = arrivals(chosen.length);
  current.timers = chosen.map((card, index) => window.setTimeout(() => send(current, card), times[index]));
  announce(`Rush hour started: ${chosen.length} leads on the way.`);
  changed();
}

function surprise(): void {
  const shuffled = [...deck()];
  for (let index = shuffled.length - 1; index > 0; index -= 1) {
    const other = Math.floor(Math.random() * (index + 1));
    [shuffled[index], shuffled[other]] = [shuffled[other], shuffled[index]];
  }
  const count = SURPRISE_MIN + Math.floor(Math.random() * (RUN_LIMIT - SURPRISE_MIN + 1));
  picked.clear();
  for (const card of shuffled.slice(0, count)) picked.add(card.id);
  changed();
}

function statusText(): string {
  if (run?.state === "running") return `Arriving: ${run.arrived} of ${run.total} so far.`;
  if (picked.size) return `${picked.size} picked. Up to ${RUN_LIMIT} a run.`;
  if (run?.state === "done") return `All ${run.arrived} arrived. Claim them before they go late, or run it again.`;
  if (run?.state === "stopped") return `Stopped after ${run.arrived} of ${run.total}.`;
  return `Pick up to ${RUN_LIMIT}, or press Surprise me.`;
}

/** A card's row, built once so a ticked box keeps focus; the returned function redraws it. */
function cardItem(card: Card): { item: HTMLElement; draw: (busy: boolean) => void } {
  const id = `rush-${card.id}`;
  const box = h("input", { attrs: { id, type: "checkbox" } });
  const stamp = h("span", { class: "badge", text: "Sent" });
  box.addEventListener("change", () => {
    if (box.checked) picked.add(card.id);
    else picked.delete(card.id);
    changed();
  });
  const item = h(
    "li",
    {},
    box,
    h(
      "label",
      { attrs: { for: id } },
      h("span", { class: "rush-name", text: card.name }),
      stamp,
      h("span", { class: "print", text: `${card.item || `No ${words().item} named`} · Website form` }),
      h("span", { class: "rush-snippet", text: card.message }),
    ),
  );
  return {
    item,
    draw: (busy) => {
      box.checked = picked.has(card.id);
      box.disabled = busy || (!box.checked && picked.size >= RUN_LIMIT);
      stamp.hidden = !sentIds.has(card.id);
    },
  };
}

/** Stop a run's pending sends. Called when the page's demo changes, since the run's cards were
 * picked for the demo it started in. */
export function endRush(): void {
  if (run) end(run, "stopped");
  changed();
}

/** The Rush hour button and the section it opens. */
export function rushHour(sent: Sent): { button: HTMLElement; section: HTMLElement; close: () => void; stop: () => void } {
  const button = h("button", {
    class: "btn primary",
    text: "Rush hour",
    attrs: { type: "button", "aria-controls": "rush-hour", "aria-expanded": "false" },
  });
  const surpriseKey = h("button", { class: "btn secondary", text: "Surprise me", attrs: { type: "button" } });
  const go = h("button", { class: "btn primary", text: "Start rush hour", attrs: { type: "button" } });
  const halt = h("button", { class: "btn secondary", text: "Stop", attrs: { type: "button" } });
  const status = h("p", { class: "muted sm", attrs: { role: "status" } });
  const error = h("p", { class: "danger-text", attrs: { role: "alert" } });
  const rows = deck().map(cardItem);
  const list = h(
    "ul",
    { class: "list-plain rush-cards", attrs: { "aria-label": "Incoming leads to pick" } },
    ...rows.map(({ item }) => item),
  );
  const section = h(
    "section",
    { class: "rush", attrs: { id: "rush-hour", "aria-label": "Rush hour" } },
    h("p", { text: "Pick who writes in. They arrive over about 30 seconds, as on a busy morning." }),
    h("div", { class: "line" }, surpriseKey, go, halt),
    status,
    error,
    list,
  );

  const draw = (): void => {
    const busy = run?.state === "running";
    button.setAttribute("aria-expanded", String(open));
    section.hidden = !open;
    surpriseKey.disabled = busy;
    go.hidden = busy;
    go.disabled = picked.size === 0;
    halt.hidden = !busy;
    status.textContent = statusText();
    error.textContent = run?.error ?? "";
    // While a run sends, the picks are locked, so the list only takes room from the board.
    list.hidden = busy;
    for (const row of rows) row.draw(busy);
  };
  const watcher = { draw, sent };
  watchers.add(watcher);

  button.addEventListener("click", () => {
    open = !open;
    draw();
  });
  surpriseKey.addEventListener("click", surprise);
  go.addEventListener("click", start);
  halt.addEventListener("click", () => {
    if (run) end(run, "stopped");
    changed();
  });
  draw();
  return {
    button,
    section,
    close: () => {
      open = false;
      changed();
    },
    stop: () => watchers.delete(watcher),
  };
}
