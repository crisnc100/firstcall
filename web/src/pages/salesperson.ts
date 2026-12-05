// Play the salesperson: the visitor claims leads as the first team's salesperson, sees how fast
// each claim was, and is shown what a salesperson does next with the lead's own controls.

import { sandbox, session, type Lead, type LeadDetail } from "../api";
import { h, link } from "../dom";
import { secondsText } from "../format";
import { words } from "../industry";
import { demoDid } from "./guide";
import { switchPersona } from "./sandbox";

// Set when the visitor claims a lead on this page load, so the lead's page can repeat it.
const results = new Map<string, string>();

/** The claim's speed as a sentence, sorted as the scorecard sorts it, kept for the lead's
 * page. Only a first claim has a time of its own; a later one gets the plain line. Any claim
 * moves the demo's guide on from its claim step. */
export function claimed(before: Lead, after: Lead): string {
  demoDid("claimed");
  const minutes = after.claim_minutes;
  if (before.claimed_at !== null || minutes === null) return "You own this lead now.";
  const name = after.name ?? after.phone ?? after.email ?? "this lead";
  let verdict = "";
  if (before.thresholds) {
    const { late, very_late: veryLate } = before.thresholds;
    verdict = minutes >= veryLate ? ": very late" : minutes >= late ? ": late" : ": on time";
  }
  const text = `You claimed ${name} in ${secondsText(minutes)}${verdict}.`;
  results.set(after.id, text);
  return text;
}

function step(done: boolean, title: string, how: string, extra?: HTMLElement): HTMLElement {
  return h(
    "li",
    { class: done ? "done" : "" },
    h("strong", { text: title }),
    done ? h("span", { class: "badge", text: "Done" }) : null,
    h("span", { class: "how", text: how }),
    extra ?? null,
  );
}

/** For a lead the visitor owns: their claim time, when they claimed it on this visit, and
 * the three things a salesperson does next, each ticked off as the lead records it. The
 * first one ticked moves the demo's guide on to the score. */
export function nextSteps(lead: LeadDetail): HTMLElement | null {
  if (lead.owner?.id !== session()?.user.id || lead.notes === undefined) return null;
  const contacted = (lead.contacts ?? []).length > 0;
  const noted = lead.notes.length > 0;
  const decided = lead.state !== "owned";
  if (contacted || noted || decided) demoDid("followed-up");
  const toForm = h("button", { class: "btn secondary", text: "Go to the note form", attrs: { type: "button" } });
  toForm.addEventListener("click", () => {
    const field = document.getElementById("note-text");
    field?.scrollIntoView({ block: "center" });
    field?.focus();
  });
  const result = results.get(lead.id);
  return h(
    "section",
    { class: "notice next-steps", attrs: { "aria-labelledby": "next-steps-title" } },
    result ? h("p", { class: "claim-result", text: result }) : null,
    h("h2", { text: "What a salesperson does next", attrs: { id: "next-steps-title" } }),
    h(
      "ol",
      {},
      step(contacted, `Contact the ${words().person}.`, "Call, text or email while they are still looking, then log it: a note that records Called, Texted or Emailed.", contacted || decided ? undefined : toForm),
      step(noted, "Write down what they want.", "A note keeps the next person up to date: budget, timing, what they asked."),
      step(decided, "Set the outcome.", "When you know, use Mark won, Mark lost or Move to nurture."),
    ),
  );
}

/** The one way into the mode: act as the first team's salesperson, then claim from that team's
 * pool. The guide's claim step already says what to do, so a visitor who is the seller on the
 * pool gets nothing more. */
export function playPrompt(reset: () => void): HTMLElement | null {
  const demo = sandbox();
  const first = demo?.first_team;
  const seller = demo?.cast.find((person) => person.email.startsWith(`${first?.slug}.salesperson@`));
  const team = seller ? Object.keys(seller.teams)[0] : undefined;
  if (!demo || !seller || !team) return null;
  const acting = demo.viewer.id === seller.id;
  const onPool = window.location.pathname === "/pool" || window.location.pathname === `/pool/${team}`;
  if (acting && onPool) return null;
  let parts: HTMLElement[];
  if (!acting) {
    const action = h("button", { class: "btn primary", text: "Play the salesperson", attrs: { type: "button" } });
    action.addEventListener("click", () => {
      action.disabled = true;
      void switchPersona(seller.id, reset);
    });
    parts = [h("p", { text: `Act as ${seller.name}.` }), action];
  } else {
    parts = [link(`/pool/${team}`, `Go to the ${first?.name} pool`)];
  }
  return h("section", { class: "play", attrs: { "aria-label": "Play the salesperson" } }, ...parts);
}
