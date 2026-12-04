// The visitor's own demo in four numbers, beside the scripted day without a shared queue.
// Every number is either the visitor's own data or the labelled script; nothing else.

import { api, type Scorecard } from "../api";
import withoutQueue from "../front/replay-results.json";
import { h } from "../dom";
import { poll, staleLine } from "../poller";
import { duration, number, ownerGap, percent, perLead, withoutOwner } from "../scripted";

const scripted = withoutQueue.metrics;

function claimTime(minutes: number | null): string {
  if (minutes === null) return "No claims yet";
  if (minutes < 1) return "Under 1 min";
  return duration(Math.round(minutes));
}

/** A cell with the measure large and the raw count it comes from small beneath it. */
function cell(): { td: HTMLElement; set: (figure: string, count?: string) => void } {
  const figure = h("span", { class: "figure", text: "—" });
  const count = h("span", { class: "raw" });
  return {
    td: h("td", {}, figure, count),
    set: (value, raw = "") => {
      figure.textContent = value;
      count.textContent = raw;
      count.hidden = !raw;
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

  const draw = (card: Scorecard): void => {
    own.leads.set(number.format(card.leads));
    own.claim.set(claimTime(card.claim_median_minutes));
    own.owner.set(
      percent(card.without_owner, card.in_team),
      `${number.format(card.without_owner)} of ${number.format(card.in_team)}`,
    );
    own.escalations.set(perLead(card.escalations, card.leads), `${number.format(card.escalations)} in all`);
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
        row("Leads in", own.leads.td, ref.leads.td),
        row("Median time to first claim", own.claim.td, ref.claim.td),
        row("Without an owner", own.owner.td, ref.owner.td),
        row("Escalations per lead (late or very late)", own.escalations.td, ref.escalations.td),
      ),
    ),
    waiting,
    h(
      "p",
      { class: "muted sm", attrs: { id: "scorecard-note" } },
      `Without an owner counts leads that reached a team. The small figures are the counts behind each rate. The scripted column is one made-up day of ${number.format(scripted.leads)} leads like these, where salespeople claim slowly and some leads are never claimed. Its numbers are script settings, not measurements of real teams. `,
      h("a", { text: "See the scripted day", attrs: { href: "/results" } }),
    ),
  );
  waiting.hidden = true;
  void poller.now();
  return { element, stop: poller.stop };
}
