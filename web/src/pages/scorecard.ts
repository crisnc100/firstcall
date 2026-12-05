// The visitor's own demo in four numbers, beside the scripted homebuilding day without a shared
// queue. Every number is either the visitor's own data or the labelled script; nothing else.
// The script is the same whichever business the visitor picked, so it is always labelled as a
// homebuilding day and never presented as theirs.

import { api, type Scorecard } from "../api";
import withoutQueue from "../front/replay-results.json";
import { h } from "../dom";
import { secondsText } from "../format";
import { words } from "../industry";
import { poll, staleLine } from "../poller";
import { duration, number, ownerGap, percent, perLead, withoutOwner } from "../scripted";

const scripted = withoutQueue.metrics;

function claimTime(minutes: number | null): string {
  if (minutes === null) return "No claims yet";
  if (minutes < 1) return "Under 1 min";
  return duration(Math.round(minutes));
}

/** A cell with the measure large and the raw count it comes from small beneath it. */
function cell(tag: "td" | "dd" = "td"): { node: HTMLElement; set: (figure: string, count?: string) => void } {
  const figure = h("span", { class: "figure", text: "—" });
  const count = h("span", { class: "raw" });
  return {
    node: h(tag, {}, figure, count),
    set: (value, raw = "") => {
      figure.textContent = value;
      count.textContent = raw;
      count.hidden = !raw;
    },
  };
}

/** The visitor's own claims to the second. The script has no fastest or on-time figures, so
 * this stands apart from the table rather than in rows the script would leave empty. */
function yourSpeed(): { element: HTMLElement; draw: (card: Scorecard) => void } {
  const claims = cell("dd");
  const fastest = cell("dd");
  const middle = cell("dd");
  const onTime = cell("dd");
  const item = (label: string, value: { node: HTMLElement }): HTMLElement =>
    h("div", {}, h("dt", { text: label }), value.node);
  const list = h(
    "dl",
    { class: "speed" },
    item("Claims", claims),
    item("Fastest", fastest),
    item("Median", middle),
    item("On time", onTime),
  );
  const none = h("p", { class: "muted sm", text: "No claims yet. Claim a lead to see how fast you were." });
  const element = h(
    "div",
    { class: "your-speed", attrs: { role: "group", "aria-labelledby": "speed-title" } },
    h("h4", { text: "Your speed", attrs: { id: "speed-title" } }),
    none,
    list,
    h("p", { class: "muted sm", text: "Your own first claims in this demo, counted from when each lead arrived. On time means before it turned Late." }),
  );
  list.hidden = true;
  return {
    element,
    draw: (card) => {
      const mine = card.claims;
      none.hidden = mine.count > 0;
      list.hidden = mine.count === 0;
      claims.set(number.format(mine.count));
      fastest.set(mine.fastest_minutes === null ? "—" : secondsText(mine.fastest_minutes, true));
      middle.set(card.claim_median_minutes === null ? "—" : secondsText(card.claim_median_minutes, true));
      const behind = [mine.late && `${number.format(mine.late)} late`, mine.very_late && `${number.format(mine.very_late)} very late`];
      onTime.set(`${number.format(mine.on_time)} of ${number.format(mine.count)}`, behind.filter(Boolean).join(", "));
    },
  };
}

export function scorecardStrip(): { element: HTMLElement; stop: () => void } {
  const own = { leads: cell(), claim: cell(), owner: cell(), escalations: cell() };
  const ref = { leads: cell(), claim: cell(), owner: cell(), escalations: cell() };
  const gap = ownerGap(scripted);
  ref.leads.set(number.format(scripted.leads));
  ref.claim.set(duration(scripted.speed.claim.wall.median));
  ref.owner.set(percent(gap.waiting, gap.reached), withoutOwner(scripted));
  ref.escalations.set(perLead(scripted.escalations, scripted.leads), `${number.format(scripted.escalations)} in all`);
  for (const mine of Object.values(own)) mine.set("—");
  const row = (label: string, mine: HTMLElement, reference: HTMLElement): HTMLElement =>
    h("tr", {}, h("th", { text: label, attrs: { scope: "row" } }), mine, reference);
  const waiting = h("p", { class: "muted sm" });
  const stale = staleLine();
  const speed = yourSpeed();

  const draw = (card: Scorecard): void => {
    speed.draw(card);
    own.leads.set(number.format(card.leads));
    own.claim.set(claimTime(card.claim_median_minutes));
    own.owner.set(
      percent(card.without_owner, card.in_team),
      `${number.format(card.without_owner)} of ${number.format(card.in_team)}`,
    );
    own.escalations.set(perLead(card.escalations, card.leads), `${number.format(card.escalations)} in all`);
    waiting.hidden = card.unassigned_waiting === 0;
    waiting.textContent = `Plus ${number.format(card.unassigned_waiting)} in Unassigned: no ${words().item} was named, so they wait for someone to place them on a team.`;
  };
  const poller = poll(async () => draw(await api<Scorecard>("GET", "/sandbox/scorecard")), stale);

  const element = h(
    "section",
    { class: "scorecard", attrs: { "aria-labelledby": "scorecard-title" } },
    h("h3", { text: "Your demo's scorecard", attrs: { id: "scorecard-title" } }),
    stale,
    speed.element,
    h(
      "table",
      { attrs: { "aria-labelledby": "scorecard-title", "aria-describedby": "scorecard-note" } },
      h(
        "thead",
        {},
        h(
          "tr",
          {},
          h("th", { attrs: { scope: "col" } }, h("span", { class: "sr", text: "Measure" })),
          h("th", { text: "Your demo", attrs: { scope: "col" } }),
          h(
            "th",
            { attrs: { scope: "col" } },
            "Without a shared queue (scripted)",
            h("span", { class: "raw", text: "A homebuilding day" }),
          ),
        ),
      ),
      h(
        "tbody",
        {},
        row("Leads in", own.leads.node, ref.leads.node),
        row("Median time to first claim", own.claim.node, ref.claim.node),
        row("Without an owner", own.owner.node, ref.owner.node),
        row("Escalations per lead (late or very late)", own.escalations.node, ref.escalations.node),
      ),
    ),
    waiting,
    h(
      "p",
      { class: "muted sm", attrs: { id: "scorecard-note" } },
      `Without an owner counts leads that reached a team. The small figures are the counts behind each rate. The scripted column is one made-up homebuilding day of ${number.format(scripted.leads)} leads, the same whichever business you picked, where salespeople claim slowly and some leads are never claimed. Its numbers are script settings, not measurements of real teams. `,
      h("a", { text: "See the scripted day", attrs: { href: "/results" } }),
    ),
  );
  waiting.hidden = true;
  void poller.now();
  return { element, stop: poller.stop };
}
