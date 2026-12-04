// The visitor's own demo in four numbers, beside the scripted day without a shared queue.
// Every number is either the visitor's own data or the labelled script; nothing else.

import { api, type Scorecard } from "../api";
import withoutQueue from "../front/replay-results.json";
import { h } from "../dom";
import { poll, staleLine } from "../poller";
import { duration, number, withoutOwner } from "../scripted";

const scripted = withoutQueue.metrics;

function claimTime(minutes: number | null): string {
  if (minutes === null) return "No claims yet";
  if (minutes < 1) return "Under 1 min";
  return duration(Math.round(minutes));
}

export function scorecardStrip(): { element: HTMLElement; stop: () => void } {
  const own = {
    leads: h("td", { text: "—" }),
    claim: h("td", { text: "—" }),
    owner: h("td", { text: "—" }),
    escalations: h("td", { text: "—" }),
  };
  const row = (label: string, mine: HTMLElement, reference: string): HTMLElement =>
    h("tr", {}, h("th", { text: label, attrs: { scope: "row" } }), mine, h("td", { text: reference }));
  const waiting = h("p", { class: "muted sm" });
  const stale = staleLine();

  const draw = (card: Scorecard): void => {
    own.leads.textContent = number.format(card.leads);
    own.claim.textContent = claimTime(card.claim_median_minutes);
    own.owner.textContent = `${number.format(card.without_owner)} of ${number.format(card.in_team)}`;
    own.escalations.textContent = number.format(card.escalations);
    waiting.hidden = card.unassigned_waiting === 0;
    waiting.textContent = `Plus ${number.format(card.unassigned_waiting)} in Unassigned: no listing was named, so they wait for someone to place them on a team.`;
  };
  const poller = poll(async () => draw(await api<Scorecard>("GET", "/sandbox/scorecard")), stale);

  const element = h(
    "section",
    { class: "scorecard", attrs: { "aria-labelledby": "scorecard-title" } },
    h("h3", { text: "Your demo's scorecard", attrs: { id: "scorecard-title" } }),
    stale,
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
          h("th", { text: "Without a shared queue (scripted)", attrs: { scope: "col" } }),
        ),
      ),
      h(
        "tbody",
        {},
        row("Leads in", own.leads, number.format(scripted.leads)),
        row("Median time to first claim", own.claim, duration(scripted.speed.claim.wall.median)),
        row("Without an owner", own.owner, withoutOwner(scripted)),
        row("Escalations (late or very late)", own.escalations, number.format(scripted.escalations)),
      ),
    ),
    waiting,
    h(
      "p",
      { class: "muted sm", attrs: { id: "scorecard-note" } },
      `Without an owner counts leads that reached a team. The scripted column is one made-up day of ${number.format(scripted.leads)} leads like these, where salespeople claim slowly and some leads are never claimed. Its numbers are script settings, not measurements of real teams. `,
      h("a", { text: "See the scripted day", attrs: { href: "/results" } }),
    ),
  );
  waiting.hidden = true;
  void poller.now();
  return { element, stop: poller.stop };
}
