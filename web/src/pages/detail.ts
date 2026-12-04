// One lead: read-only, plus exactly the actions the API lists for this viewer.

import { api, ApiError, beta, MODEL_LIMIT, session, type Lead, type LeadDetail, type MessageRow, type Team } from "../api";
import { announce, h, link } from "../dom";
import { fullTime, shortTime } from "../format";
import { icon } from "../icons";
import { categoryLabel, reasonWord, sourceLabel, statusLabel } from "../labels";
import { busy, stateBadge, unbusy, waitTimer } from "../leadlist";
import { EVERY_MS, loadFailed } from "../poller";
import { navigate, type Cleanup } from "../router";
import { setTitle } from "../shell";
import { toast } from "../toast";
import { allTeams } from "./lists";
import { claimed, nextSteps } from "./salesperson";
import { crmSection } from "./tryit";
import { ACTION_WORD, workControls, workSections } from "./work";

const BACK: Record<string, [string, (team: string) => string]> = {
  pool: ["/pool", (team) => `Back to ${team} pool`],
  team: ["/pool", (team) => `Back to ${team} pool`],
  mine: ["/mine", () => "Back to My leads"],
  unassigned: ["/unassigned", () => "Back to Unassigned"],
  waiting: ["/waiting", () => "Back to Waiting longest"],
};


function copyButton(value: string, what: string): HTMLButtonElement {
  const button = h("button", { class: "btn secondary", attrs: { type: "button" } }, icon("copy"), "Copy");
  button.setAttribute("aria-label", `Copy ${what}`);
  button.addEventListener("click", () => {
    void navigator.clipboard?.writeText(value).then(() => {
      button.replaceChildren(icon("check"), "Copied");
      announce(`${what} copied`);
      window.setTimeout(() => button.replaceChildren(icon("copy"), "Copy"), 2000);
    });
  });
  return button;
}

function contact(value: string | null, href: string, missing: string, what: string): HTMLElement {
  if (!value) return h("dd", { class: "muted", text: missing });
  return h("dd", { class: "line" }, h("a", { class: "num", text: value, attrs: { href } }), copyButton(value, what));
}

/** The message body, or a plain line when it has none: a form post may carry only fields. */
export function messageText(text: string | null | undefined): HTMLElement {
  if (!text?.trim()) return h("p", { class: "muted", text: "No message text." });
  return h("div", { class: "msg", text });
}

function messageBlock(message: MessageRow): HTMLElement[] {
  const text = messageText(message.text);
  const parts: HTMLElement[] = [
    h(
      "div",
      { class: "line muted sm" },
      `${sourceLabel(message.source)} · ${shortTime(message.received_at)}`,
      // Every message on a lead page reads as a lead; only a different category says anything.
      message.category && message.category !== "lead"
        ? h("span", { class: "badge", text: categoryLabel(message.category) })
        : null,
      h("span", { class: "badge", text: statusLabel(message.status) }),
    ),
    text,
  ];
  if (message.model_unavailable === "budget") parts.push(h("p", { class: "notice", text: MODEL_LIMIT }));
  if ((message.text ?? "").split("\n").length > 12) {
    text.classList.add("clipped");
    const more = h("button", { class: "btn secondary", text: "Show the whole message", attrs: { type: "button" } });
    more.addEventListener("click", () => {
      text.classList.remove("clipped");
      more.remove();
    });
    parts.push(more);
  }
  return parts;
}

function sentence(
  event: LeadDetail["events"][number],
  names: Map<string, string>,
  teams: Team[],
  lead: LeadDetail,
): string {
  const p = event.payload;
  const who = (key: string): string => names.get(String(p[key] ?? "")) ?? "a teammate";
  const team = (value: unknown): string =>
    teams.find((t) => t.id === value || t.slug === value)?.name ?? "another team";
  switch (event.type) {
    case "lead.created": {
      const first = lead.messages[0];
      return `Arrived from ${first ? sourceLabel(first.source) : "a source"}`;
    }
    case "lead.placed":
      return `Placed in ${team(p.team)}`;
    case "lead.claimed":
      return `Claimed by ${who("owner_id")}`;
    case "lead.released":
      return `Released to the pool by ${who("by")}`;
    case "lead.returned":
      return p.reason === "owner_left"
        ? `Returned to the pool: ${who("owner_id")} left the team`
        : `Returned to the pool by ${who("by")}`;
    case "lead.reassigned":
      return `Reassigned from ${who("from")} to ${who("to")}`;
    case "lead.moved_team":
      return `Moved from ${team(p.from_team)} to ${team(p.to_team)}`;
    case "lead.activity":
      return "New message from the buyer";
    case "lead.rescued":
      return `Rescued from Not-a-lead by ${who("by")}`;
    case "note.added":
      return `Note added by ${who("by")}`;
    case "contact.logged":
      return `${ACTION_WORD[String(p.kind)] ?? "Contact"}: logged by ${who("logged_by")}`;
    case "lead.outcome": {
      const outcome = String(p.outcome);
      if (outcome === "nurture") return `Moved to nurture by ${who("by")}`;
      const word = outcome === "won" ? "won" : outcome === "lost" ? "lost" : "not real";
      const reason = reasonWord(typeof p.reason === "string" ? p.reason : null);
      return `Marked ${word}${reason ? ` (${reason.toLowerCase()})` : ""} by ${who("by")}`;
    }
    case "lead.escalated":
      return "Escalation triggered";
    case "lead.reopened": {
      const where = p.to === "pool" ? "to the pool" : "to its owner";
      if (p.reason === "buyer_wrote") return `Reopened ${where}: the buyer wrote again`;
      if (p.reason === "resumed") return `Back from nurture, by ${who("by")}`;
      return `Reopened ${where} by ${who("by")}`;
    }
    case "followup.created":
      return "Follow-up due";
    case "followup.done":
      return "Follow-up done";
    case "followup.cancelled":
      return "Follow-up closed: the lead left its owner";
    default:
      return event.type.replace(/[._]/g, " ");
  }
}

export function detailPage(main: HTMLElement, params: Record<string, string>): Cleanup {
  const from = new URLSearchParams(window.location.search).get("from") ?? "pool";
  let stopped = false;
  // Every load and poll takes the next number, and only the newest may draw: an answer that
  // comes back after a newer one has started is dropped.
  let latest = 0;
  const load = async (): Promise<void> => {
    const mine = ++latest;
    window.clearTimeout(timer);
    let lead: LeadDetail;
    try {
      lead = await api<LeadDetail>("GET", `/leads/${params.id}`);
    } catch (error) {
      if (stopped || mine !== latest) return;
      if (error instanceof ApiError && error.status === 404) {
        setTitle("Lead not available");
        main.replaceChildren(
          h("h1", { text: "Lead not available" }),
          h("p", { text: "This lead isn't available. It may have moved to a team you're not in." }),
          link(BACK[from]?.[0] ?? "/pool", "Back"),
        );
        return;
      }
      main.replaceChildren(loadFailed("the lead", () => void load()));
      return;
    }
    const teams = await allTeams().catch(() => [] as Team[]);
    if (stopped || mine !== latest) return;
    if (!(await draw(main, lead, teams, from, load, () => !stopped && mine === latest))) return;
    drawn = controls();
    watch(lead, teams);
  };

  // While a note waits for its transcript or the model, look again every poll. The page is
  // redrawn only when a note's read has changed and nothing is being edited, so no unsaved
  // input is lost.
  let timer = 0;
  let drawn = new Map<Element, string>();
  const reads = (lead: LeadDetail): string =>
    JSON.stringify((lead.notes ?? []).map((n) => [n.id, n.read_state, n.suggestions.length]));
  // Each form control's state as drawn. A value set by code (a profile field filled in, a
  // select set to the saved choice) is part of the drawn state, not an edit.
  const controls = (): Map<Element, string> => {
    const found = new Map<Element, string>();
    for (const field of main.querySelectorAll<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>("input, textarea, select")) {
      const checkable = field instanceof HTMLInputElement && (field.type === "checkbox" || field.type === "radio");
      found.set(field, checkable ? String(field.checked) : field.value);
    }
    return found;
  };
  const editing = (): boolean => {
    if (main.querySelector(".panel, [data-busy]")) return true;
    const active = document.activeElement;
    if (active && main.contains(active) && active.matches("input, textarea, select")) return true;
    const now = controls();
    if (now.size !== drawn.size) return true;
    for (const [field, value] of now) if (drawn.get(field) !== value) return true;
    return false;
  };
  const watch = (lead: LeadDetail, teams: Team[]): void => {
    window.clearTimeout(timer);
    const waiting = (lead.notes ?? []).some((n) => ["transcribing", "pending", "needs_model"].includes(n.read_state));
    if (!waiting || stopped) return;
    timer = window.setTimeout(() => {
      void (async () => {
        const mine = ++latest;
        const fresh = await api<LeadDetail>("GET", `/leads/${params.id}`).catch(() => null);
        // A newer load owns the page now, and it keeps the polling going.
        if (stopped || mine !== latest) return;
        if (fresh && reads(fresh) !== reads(lead) && !editing()) {
          // Drawing waits on the team's member list; anything typed meanwhile still wins.
          if (await draw(main, fresh, teams, from, load, () => !stopped && mine === latest && !editing())) {
            drawn = controls();
            watch(fresh, teams);
            return;
          }
          if (stopped || mine !== latest) return;
        }
        watch(lead, teams);
      })();
    }, EVERY_MS);
  };
  void load();
  return () => {
    stopped = true;
    window.clearTimeout(timer);
  };
}

async function draw(
  main: HTMLElement,
  lead: LeadDetail,
  teams: Team[],
  from: string,
  reload: () => Promise<void>,
  still: () => boolean,
): Promise<boolean> {
  const s = session();
  const names = new Map<string, string>(Object.entries(lead.people ?? {}));
  if (s) names.set(s.user.id, s.user.name);
  if (lead.owner) names.set(lead.owner.id, lead.owner.name);
  let members: { id: string; name: string }[] = [];
  if (lead.team && (lead.actions.includes("reassign") || s?.user.roles.includes("admin"))) {
    members = await api<{ id: string; name: string }[]>("GET", `/teams/${lead.team.id}/members`).catch(() => []);
  }
  if (!still()) return false;
  for (const member of members) names.set(member.id, member.name);

  const teamName = lead.team?.name ?? "Unassigned";
  setTitle(lead.name ?? "No name given");
  const [backHref, backText] = BACK[from] ?? BACK.pool;
  const header: HTMLElement[] = [
    link(backHref, backText(teamName), "sm"),
    h("h1", { class: "lead-name" }, lead.name ?? "No name given"),
    h(
      "div",
      { class: "line" },
      stateBadge(lead.state),
      h("span", { class: "muted sm", text: `${teamName} · ${lead.owner ? `Owned by ${lead.owner.name}` : "No owner"}` }),
    ),
  ];
  if (!lead.name) header[1].classList.add("none");
  if (lead.state === "pool") {
    header.push(h("div", { class: "line", attrs: { style: "margin-top: 16px" } }, waitTimer(lead)));
  } else if (lead.claim_minutes !== null && lead.claim_business_minutes !== null) {
    header.push(
      h("p", {
        class: "num",
        text: `Claimed in ${Math.round(lead.claim_business_minutes)} business minutes (${Math.round(lead.claim_minutes)} min on the clock)`,
      }),
    );
  }

  const facts = h(
    "dl",
    {},
    h("dt", { text: "Phone" }),
    contact(lead.phone, `tel:${lead.phone ?? ""}`, "No phone given", "phone"),
    h("dt", { text: "Email" }),
    contact(lead.email, `mailto:${lead.email ?? ""}`, "No email given", "email"),
    h("dt", { text: "Asked about" }),
    h("dd", { text: lead.item ?? "No details yet" }),
    h("dt", { text: "Arrived" }),
    h("dd", { class: "num", text: fullTime(lead.arrival_at) }),
  );
  const sent = lead.messages[0]?.source_time;
  if (sent && Math.abs(Date.parse(sent) - Date.parse(lead.arrival_at)) > 60000) {
    facts.append(h("dt", { text: "Sent at (per the message)" }), h("dd", { class: "num", text: fullTime(sent) }));
  }
  if (lead.state === "pool" && lead.pool_since && Date.parse(lead.pool_since) - Date.parse(lead.arrival_at) > 60000) {
    facts.append(h("dt", { text: "Back in pool since" }), h("dd", { class: "num", text: fullTime(lead.pool_since) }));
  }

  const notices: HTMLElement[] = [];
  if (lead.possible_duplicates.length) {
    const box = h(
      "div",
      { class: "notice" },
      icon("info", true),
      h("div", {}, h("p", { text: "This may be the same buyer as another lead.", attrs: { style: "margin: 0" } })),
    );
    notices.push(box);
    for (const id of lead.possible_duplicates) {
      void api<LeadDetail>("GET", `/leads/${id}`)
        .then((other) => box.lastElementChild?.append(h("p", { attrs: { style: "margin: 4px 0 0" } }, link(`/leads/${other.id}?from=${from}`, other.name ?? "No name given"))))
        .catch(() => undefined);
    }
  }
  if (lead.flags.length) {
    notices.push(h("div", { class: "notice" }, icon("info", true), h("p", { text: "Flagged for the monitor to check.", attrs: { style: "margin: 0" } })));
  }

  const messages: HTMLElement[] = [h("h2", { text: `Messages (${lead.messages.length})` })];
  for (const message of lead.messages) messages.push(...messageBlock(message));
  const history = h(
    "ul",
    { class: "history" },
    ...[...lead.events]
      .reverse()
      .map((event) =>
        h("li", {}, h("time", { class: "num", text: shortTime(event.at), attrs: { datetime: event.at } }), h("span", { text: sentence(event, names, teams, lead) })),
      ),
  );

  const work = workSections(lead, reload);
  const column = h(
    "div",
    {},
    ...header,
    beta ? nextSteps(lead) : null,
    ...notices,
    facts,
    ...work,
    ...messages,
    h("h2", { text: "History" }),
    history,
    ...(beta ? crmSection(lead.id) : []),
  );
  const actions = actionColumn(lead, teams, members, reload, from);
  main.replaceChildren(h("div", { class: actions ? "detail" : "" }, column, actions));
  return true;
}

function actionColumn(
  lead: LeadDetail,
  teams: Team[],
  members: { id: string; name: string }[],
  reload: () => Promise<void>,
  from: string,
): HTMLElement | null {
  const gone = (): void => navigate(BACK[from]?.[0] ?? "/pool");
  const controls = workControls(lead, reload, gone);
  if (!lead.actions.length && !controls.length) return null;
  const status = h("div", { attrs: { role: "status" } });
  const aside = h("aside", { class: "actions", attrs: { "aria-label": "Actions" } });
  // Layout lives in the stylesheet: an inline display would beat the phone rule that hides it.
  const rest = h("div", { class: "rest" });
  const teamName = lead.team?.name ?? "the";

  const run = async (
    button: HTMLButtonElement,
    working: string,
    label: string,
    path: string,
    body: unknown,
    done: string | ((reply: { lead: Lead }) => string),
  ): Promise<void> => {
    status.replaceChildren();
    busy(button, working);
    let said: string;
    try {
      const reply = await api<{ lead: Lead }>("POST", `/leads/${lead.id}/${path}`, body);
      said = typeof done === "string" ? done : done(reply);
    } catch (error) {
      unbusy(button, label);
      let text = `Couldn't ${label.toLowerCase().replace(/…$/, "")}. Check your connection and try again.`;
      if (error instanceof ApiError && error.status === 409) {
        text = error.detail === "already claimed" ? "Already claimed by a teammate" : "This lead has moved on.";
      } else if (error instanceof ApiError && error.status === 422) {
        text = error.detail.charAt(0).toUpperCase() + error.detail.slice(1);
      }
      status.replaceChildren(h("p", { class: "danger-text" }, icon("alert"), text));
      announce(text);
      return;
    }
    toast(said);
    announce(said);
    await reload();
  };

  const simple = (
    name: string,
    label: string,
    working: string,
    style: string,
    done: string | ((reply: { lead: Lead }) => string),
  ): HTMLButtonElement => {
    const button = h("button", { class: `btn ${style}`, text: label, attrs: { type: "button" } });
    button.addEventListener("click", () => void run(button, working, label, name, undefined, done));
    return button;
  };

  // An inline panel under its trigger. With options it holds a select; without, it is the
  // confirmation for taking a lead from someone, and its button says the whole sentence.
  const panel = (
    label: string,
    selectLabel: string,
    options: { id: string; name: string }[] | null,
    verb: (choice: string) => string,
    working: string,
    path: string,
    field: string,
    done: (choice: string) => string,
  ): HTMLElement => {
    const style = options === null ? "danger" : "secondary";
    const trigger = h("button", { class: `btn ${style}`, text: label, attrs: { type: "button", "aria-expanded": "false" } });
    const wrap = h("div", {}, trigger);
    let open: HTMLElement | null = null;
    const close = (): void => {
      open?.remove();
      open = null;
      trigger.setAttribute("aria-expanded", "false");
      trigger.focus();
    };
    trigger.addEventListener("click", () => {
      if (open) {
        close();
        return;
      }
      const id = `panel-${path}`;
      const select = h("select", { attrs: { id } }, ...(options ?? []).map((o) => h("option", { text: o.name, attrs: { value: o.id } })));
      const choiceName = (): string => (options ?? []).find((o) => o.id === select.value)?.name ?? "";
      const go = h("button", { class: "btn primary", text: verb(choiceName()), attrs: { type: "button" } });
      select.addEventListener("change", () => {
        go.textContent = verb(choiceName());
      });
      const body = options === null ? undefined : (): unknown => ({ [field]: select.value });
      go.addEventListener("click", () => void run(go, working, verb(choiceName()), path, body?.(), done(choiceName())));
      const cancel = h("button", { class: "btn secondary", text: "Cancel", attrs: { type: "button" }, on: { click: close } });
      const buttons = h("div", { class: "row-buttons" }, go, cancel);
      open = options === null
        ? h("div", { class: "panel" }, buttons)
        : h("div", { class: "panel" }, h("label", { text: selectLabel, attrs: { for: id } }), select, buttons);
      open.addEventListener("keydown", (event) => {
        if (event.key === "Escape") close();
      });
      if (options !== null && !options.length) {
        open.replaceChildren(h("p", { text: "There is no one else to choose." }), cancel);
      }
      wrap.append(open);
      trigger.setAttribute("aria-expanded", "true");
      (options === null ? go : options.length ? select : cancel).focus();
    });
    return wrap;
  };

  const otherTeams = teams.filter((t) => t.id !== lead.team?.id);
  let primary: HTMLElement | null = null;
  const others: HTMLElement[] = [];
  for (const action of lead.actions) {
    if (action === "claim") {
      const done = beta ? (reply: { lead: Lead }) => claimed(lead, reply.lead) : "You own this lead now.";
      primary = simple("claim", "Claim", "Claiming…", "primary claim", done);
    }
    if (action === "release") {
      const button = simple("release", "Release to pool", "Releasing…", "secondary", `Released to ${teamName} pool.`);
      if (primary) others.push(button);
      else primary = button;
    }
    if (action === "return") {
      others.push(
        panel("Return to pool…", "", null, () => `Return to ${teamName} pool`, "Returning…", "return", "", () => `Returned to ${teamName} pool.`),
      );
    }
    if (action === "reassign") {
      const choices = members.filter((m) => m.id !== lead.owner?.id);
      others.push(panel("Reassign…", "New owner", choices, (n) => `Reassign to ${n}`, "Reassigning…", "reassign", "user_id", (n) => `Reassigned to ${n}.`));
    }
    if (action === "move_team") {
      others.push(panel("Move to another team…", "Team", otherTeams, (n) => `Move to ${n}`, "Moving…", "move", "team_id", (n) => `Moved to ${n}.`));
    }
    if (action === "place") {
      const place = panel("Place in a team…", "Team", teams, (n) => `Place in ${n}`, "Placing…", "place", "team_id", (n) => `Placed in ${n}.`);
      if (primary) others.push(place);
      else primary = place;
    }
  }
  others.push(...controls);
  if (primary) aside.append(primary);
  if (others.length) {
    const more = h("button", { class: "btn secondary more", text: "More actions", attrs: { type: "button", "aria-expanded": "false" } });
    more.addEventListener("click", () => {
      const isOpen = aside.classList.toggle("open");
      more.setAttribute("aria-expanded", String(isOpen));
    });
    rest.append(...others);
    aside.append(more, rest);
  }
  aside.append(status);
  return aside;
}
