// The private demo's side panel: the business the demo is for, a guide that shows one step at
// a time, the latest thing that happened to the visitor's messages, and the ways to send more,
// each opened on demand. The CRM preview sits on a lead's own page.

import { api, ApiError, MODEL_LIMIT, sandbox, session, type CrmRecord, type TrailRow } from "../api";
import { announce, h, link, remember } from "../dom";
import { shortTime } from "../format";
import { categoryLabel } from "../labels";
import { labelOf, picker, samples, startDemo, title, words } from "../industry";
import { poll, staleLine } from "../poller";
import { demoDid, guide, type GuideStep } from "./guide";
import { rushHour } from "./rushhour";
import { playPrompt } from "./salesperson";
import { scorecardStrip } from "./scorecard";

const SAMPLE_KEY = "firstcall.sample";
const REPEATS_KEY = "firstcall.repeats";
// While a message waits to be read the trail looks again this often, up to a minute.
const WAITING_MS = 2000;
const WAITING_TRIES = 30;

/** Which sample this demo sends next. It belongs to one demo, so a new demo, of the same
 * business or another, starts with the pack's first sample, which lands in the pool of the
 * person the demo starts as. */
function nextSample(count: number): number {
  const demo = sandbox();
  const owner = `${demo?.industry ?? ""}:${demo?.expires_at ?? ""}`;
  let next = 0;
  try {
    const saved = JSON.parse(remember(SAMPLE_KEY) ?? "null") as { demo?: unknown; next?: unknown } | null;
    if (saved?.demo === owner && Number.isInteger(saved.next)) next = saved.next as number;
  } catch {
    // A damaged or older value starts the samples over.
  }
  remember(SAMPLE_KEY, JSON.stringify({ demo: owner, next: next + 1 }));
  return next % count;
}

function repeats(): Record<string, number> {
  try {
    return JSON.parse(remember(REPEATS_KEY) ?? "{}") as Record<string, number>;
  } catch {
    return {};
  }
}

function noteRepeat(id: string): void {
  const counts = repeats();
  counts[id] = (counts[id] ?? 0) + 1;
  remember(REPEATS_KEY, JSON.stringify(counts));
}

function readLine(row: TrailRow): string {
  switch (row.read_by) {
    case null:
      return "Waiting to be read.";
    case "recording":
      return "Read by the model, from a recorded answer, at no cost.";
    case "model":
      return "Read by the model.";
    default:
      return row.model_unavailable === "budget" ? `Read by the rules only. ${MODEL_LIMIT}` : "Read by the rules only.";
  }
}

function fieldsLine(row: TrailRow): string {
  const { name, phone, email, item } = row.fields;
  const found = [
    ["Name", name],
    ["Phone", phone],
    ["Email", email],
    [title(words().item), item],
  ].map(([label, value]) => `${label}: ${value ?? "not found"}`);
  return found.join(" · ");
}

function whereLine(row: TrailRow): string {
  const team = row.team?.name;
  const { item, person } = words();
  switch (row.status) {
    case "lead_created":
      if (team) return row.fields.item ? `New lead in the ${team} pool: ${row.fields.item} is a ${team} ${item}.` : `New lead in the ${team} pool.`;
      return `New lead in Unassigned: no ${item} was named, so no team owns it yet.`;
    case "attached":
      return `Matched a ${person} who wrote before, so it was added to their lead${team ? ` in ${team}` : " in Unassigned"}.`;
    case "not_a_lead":
      return `Read as ${categoryLabel(row.category).toLowerCase()}, so it went to the Not-a-lead tray, not the board.`;
    case "duplicate_content":
      return "A repeat of a message already on the lead, so nothing new was added.";
    case "failed":
      return `Couldn't be read: ${row.reason ?? "no reason given"}.`;
    default:
      return "";
  }
}

function openLine(row: TrailRow): HTMLElement | null {
  if (row.status === "not_a_lead") {
    return row.hidden ? h("span", { class: "muted", text: "Act as Admin to see the tray." }) : link(`/tray/${row.id}`, "Open it in the tray");
  }
  if (!row.lead_id) return null;
  if (!row.hidden) return link(`/leads/${row.lead_id}`, "Open the lead");
  const who = row.team ? `a ${row.team.name} person` : "Admin";
  return h("span", { class: "muted", text: `Act as ${who} to open the lead.` });
}

function who(row: TrailRow): string {
  if (row.hidden) return `Details hidden from ${session()?.user.name ?? "the person you act as"}`;
  return row.fields.name ?? (row.read_by === null ? "New message" : "No name found");
}

function trailItem(row: TrailRow, again: number): HTMLElement {
  const steps = [h("li", { text: `Received at ${shortTime(row.received_at)}.` }), h("li", { text: readLine(row) })];
  if (row.read_by !== null && !row.hidden) steps.push(h("li", { class: "print", text: fieldsLine(row) }));
  const where = whereLine(row);
  if (where) steps.push(h("li", { text: where }));
  if (again) {
    steps.push(
      h("li", {
        text: `Sent again ${again === 1 ? "once" : `${again} times`} within 10 minutes: a duplicate, so nothing new was stored.`,
      }),
    );
  }
  const open = openLine(row);
  if (open) steps.push(h("li", {}, open));
  return h(
    "li",
    {},
    h("p", { class: "who", text: who(row) }),
    h("ol", { class: "steps" }, ...steps),
  );
}

function contactForm(onSent: (id: string, repeat: boolean) => void): HTMLElement {
  const demo = sandbox();
  const { item: itemWord } = words();
  const listing = h("select", { attrs: { id: "contact-listing", name: itemWord } });
  listing.add(new Option(`No particular ${itemWord}`, ""));
  const groups = new Map<string, HTMLOptGroupElement>();
  for (const item of demo?.listings ?? []) {
    let group = groups.get(item.team);
    if (!group) {
      group = h("optgroup", { attrs: { label: item.team } });
      groups.set(item.team, group);
      listing.append(group);
    }
    group.append(new Option(item.name, item.name));
  }
  const field = (id: string, label: string, control: HTMLElement): HTMLElement =>
    h("div", { class: "field" }, h("label", { text: label, attrs: { for: id } }), control);
  const name = h("input", { attrs: { id: "contact-name", name: "name", autocomplete: "off", maxlength: "200" } });
  const email = h("input", { attrs: { id: "contact-email", name: "email", type: "email", autocomplete: "off", maxlength: "200" } });
  const phone = h("input", { attrs: { id: "contact-phone", name: "phone", type: "tel", autocomplete: "off", maxlength: "50" } });
  const message = h("textarea", { attrs: { id: "contact-message", name: "message", rows: "3", maxlength: "2000" } });
  const send = h("button", { class: "btn primary", text: "Send", attrs: { type: "submit" } });
  const error = h("p", { class: "danger-text", attrs: { role: "alert" } });
  const form = h(
    "form",
    { class: "panel contact", attrs: { "aria-labelledby": "contact-title" } },
    h("h3", { text: "Contact us", attrs: { id: "contact-title" } }),
    h("p", { class: "muted sm", text: `The form of a made-up ${demo?.company ?? "company"} site.` }),
    field("contact-name", "Name", name),
    field("contact-email", "Email", email),
    field("contact-phone", "Phone", phone),
    field("contact-listing", title(itemWord), listing),
    field("contact-message", "Message", message),
    send,
    h("p", {
      class: "muted sm",
      text: "A live AI model reads what you type, within a shared $1 a day limit. Use made-up details.",
    }),
    error,
  );
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    send.disabled = true;
    error.textContent = "";
    const body = {
      name: name.value.trim(),
      email: email.value.trim(),
      phone: phone.value.trim(),
      // The pack's site form reads the item from the field named after its own word.
      [itemWord]: listing.value,
      message: message.value.trim(),
    };
    // Sent for the demo whose items the form lists.
    void api<{ status: string; message_id: string }>("POST", "/sandbox/intake", body, demo?.expires_at)
      .then((sent) => onSent(sent.message_id, sent.status !== "received"))
      .catch((caught) => {
        error.textContent = caught instanceof ApiError ? caught.detail : "Couldn’t send. Try again.";
      })
      .finally(() => {
        send.disabled = false;
      });
  });
  return form;
}

/** The newest message in a line or two: who sent it and where it went. */
function latestItem(row: TrailRow): HTMLElement[] {
  const what = row.read_by === null ? "Waiting to be read." : whereLine(row) || readLine(row);
  const open = openLine(row);
  return [
    h("p", { class: "who", text: who(row) }),
    h("p", { class: "latest-what" }, what, open ? " " : null, open),
  ];
}

/** The business the demo is for, and a way to switch. Switching deletes this demo and opens a
 * new one, so it asks first. */
function businessSwitch(reset: () => void): HTMLElement {
  const now = sandbox()?.industry ?? "home";
  const loaded = sandbox()?.expires_at;
  const open = h("button", {
    class: "btn secondary",
    text: "Switch business",
    attrs: { type: "button", "aria-controls": "business-switch", "aria-expanded": "false" },
  });
  const choice = picker("switch-business", now);
  const warning = h("p", { class: "start-over" });
  const confirm = h("button", { class: "btn primary", attrs: { type: "button" } });
  const cancel = h("button", { class: "btn secondary", text: "Keep my demo", attrs: { type: "button" } });
  const error = h("p", { class: "danger-text", attrs: { role: "alert" } });
  const box = h("div", { class: "business-switch", attrs: { id: "business-switch" } }, choice.element, warning, h("div", { class: "line" }, confirm, cancel), error);
  // Set from the confirm until the page leaves, so only one restart is ever in flight.
  let busy = false;
  const draw = (): void => {
    const picked = choice.value();
    const same = picked === now;
    warning.textContent = same
      ? "Pick another business to switch."
      : `Start over? This demo's leads, messages and claims are deleted, and a new ${labelOf(picked)} demo opens.`;
    confirm.textContent = same ? "Start over" : `Start over as ${labelOf(picked)}`;
    confirm.disabled = same || busy;
  };
  const lock = (locked: boolean): void => {
    busy = locked;
    choice.element.disabled = locked;
    cancel.disabled = locked;
    open.disabled = locked;
    draw();
  };
  const show = (shown: boolean): void => {
    box.hidden = !shown;
    open.setAttribute("aria-expanded", String(shown));
    if (shown) draw();
  };
  open.addEventListener("click", () => show(box.hidden));
  cancel.addEventListener("click", () => {
    show(false);
    open.focus();
  });
  choice.element.addEventListener("change", draw);
  confirm.addEventListener("click", async () => {
    if (busy) return;
    // The choice is read once, here: the picker is locked from now on, but nothing after the
    // confirm may change which business opens.
    const target = choice.value();
    if (target === now) return;
    lock(true);
    error.textContent = "";
    try {
      await api("DELETE", "/sandbox", undefined, loaded);
    } catch (caught) {
      // A demo that already ended needs no delete; any other failure keeps the demo as it is.
      if (!(caught instanceof ApiError && caught.status === 404)) {
        error.textContent = "Couldn’t switch. Your demo is unchanged; try again.";
        lock(false);
        return;
      }
    }
    reset();
    // The old demo is gone either way; if the new one could not open, the start page can.
    const opened = await startDemo(target).catch(() => false);
    window.location.replace(opened ? "/pool" : "/signin");
  });
  box.hidden = true;
  return h(
    "div",
    { class: "business" },
    h("p", { class: "business-now" }, "Business: ", h("strong", { text: labelOf(now) }), " ", open),
    box,
  );
}

// Which parts of the panel are open. They live here, not in the panel, so they stay as the
// visitor left them when a new page draws the panel again.
let writing = false;
let scoreOpen = false;
let allOpen = false;

function toggle(text: string, controls: string): HTMLButtonElement {
  return h("button", { class: "btn secondary", text, attrs: { type: "button", "aria-controls": controls, "aria-expanded": "false" } });
}

export function tryItPanel(reset: () => void): { element: HTMLElement; stop: () => void } {
  const list = h("ol", { class: "list-plain trail", attrs: { id: "trail-all", "aria-label": "Your messages" } });
  const latest = h("div", { class: "latest" }, h("p", { class: "muted", text: "Nothing sent yet." }));
  const seeAll = h("button", { class: "see-all", attrs: { type: "button", "aria-controls": "trail-all", "aria-expanded": "false" } });
  const stale = staleLine();
  let rows: TrailRow[] = [];
  let quick = 0;
  let tries = 0;
  let stopped = false;

  const drawTrail = (): void => {
    const counts = repeats();
    if (rows.length) latest.replaceChildren(...latestItem(rows[0]));
    seeAll.hidden = rows.length === 0;
    seeAll.textContent = allOpen ? "Hide" : `See all (${rows.length})`;
    seeAll.setAttribute("aria-expanded", String(allOpen));
    list.hidden = !allOpen || rows.length === 0;
    list.replaceChildren(...rows.map((row) => trailItem(row, counts[row.id] ?? 0)));
  };
  const load = async (): Promise<void> => {
    rows = await api<TrailRow[]>("GET", "/sandbox/messages");
    if (stopped) return;
    drawTrail();
  };
  const poller = poll(load, stale);
  const watchWaiting = (): void => {
    window.clearTimeout(quick);
    if (stopped || tries >= WAITING_TRIES || !rows.some((row) => row.read_by === null)) return;
    quick = window.setTimeout(() => {
      tries += 1;
      void poller.now().then(watchWaiting);
    }, WAITING_MS);
  };
  const arrived = (id: string, repeat: boolean): void => {
    if (repeat) noteRepeat(id);
    tries = 0;
    void poller.now().then(watchWaiting);
    demoDid("sent");
  };
  const sent = (id: string, repeat: boolean): void => {
    arrived(id, repeat);
    announce(repeat ? "Sent again. It was a duplicate, so nothing new was stored." : "Sent. See what happened to it in the panel.");
  };
  seeAll.addEventListener("click", () => {
    allOpen = !allOpen;
    drawTrail();
  });

  const rush = rushHour(arrived);
  const scorecard = scorecardStrip();
  const play = playPrompt(reset);
  const form = contactForm(sent);
  form.id = "contact-form";

  const sample = h("button", { class: "btn secondary", text: "Send a sample lead", attrs: { type: "button" } });
  const sampleError = h("p", { class: "danger-text", attrs: { role: "alert" } });
  sample.addEventListener("click", () => {
    const deck = samples();
    const loaded = sandbox()?.expires_at;
    const index = nextSample(deck.length);
    sample.disabled = true;
    sampleError.textContent = "";
    // Sent byte for byte as recorded, so the model's answer is found and replayed.
    const body = new Blob([deck[index].body], { type: "application/json" });
    void api<{ status: string; message_id: string }>("POST", "/sandbox/intake", body, loaded)
      .then((reply) => sent(reply.message_id, reply.status !== "received"))
      .catch((caught) => {
        sampleError.textContent = caught instanceof ApiError ? caught.detail : "Couldn’t send. Try again.";
      })
      .finally(() => {
        sample.disabled = false;
      });
  });
  const write = toggle("Write your own", "contact-form");
  const scoreKey = toggle("Scorecard", "scorecard");
  scorecard.element.id = "scorecard";
  const senders = h("div", { class: "line" }, rush.button, sample, write);
  const tools = h("div", { class: "line tools" });
  const opened = h("div", { class: "opened" });
  const onLeadPage = window.location.pathname.startsWith("/leads/");
  let step = 0;

  const steps: GuideStep[] = [
    {
      title: "Send in leads",
      line: "Send a rush of up to 15, or just one. Both replay recorded messages at no cost.",
      doneBy: "sent",
      body: () => [senders, sampleError],
    },
    {
      title: "Claim one before it goes late",
      line: "The first to press Claim owns the lead. Unclaimed leads turn Late at 1.5 minutes.",
      doneBy: "claimed",
      body: () => [play],
    },
    {
      title: "Do what a salesperson does next",
      line: "Log a contact, note what they want, then set the outcome.",
      doneBy: "followed-up",
      body: () => [onLeadPage ? h("p", { class: "muted sm", text: "Use the steps on this lead." }) : link("/mine", "Open My leads")],
    },
    {
      title: "See your score",
      line: "How fast you claimed, beside a scripted homebuilding day with no shared queue.",
      body: () => [scorecard.element],
    },
  ];

  const place = (): void => {
    const last = step === steps.length - 1;
    rush.button.classList.toggle("primary", step === 0);
    rush.button.classList.toggle("secondary", step !== 0);
    write.setAttribute("aria-expanded", String(writing));
    scoreKey.setAttribute("aria-expanded", String(scoreOpen));
    scoreKey.hidden = last;
    if (step === 0) {
      senders.replaceChildren(rush.button, sample, write);
      tools.replaceChildren(scoreKey);
    } else {
      tools.replaceChildren(rush.button, sample, write, scoreKey);
    }
    opened.replaceChildren(
      ...[rush.section, writing ? form : null, step !== 0 ? sampleError : null, scoreOpen && !last ? scorecard.element : null].filter(
        (node): node is HTMLElement => node !== null,
      ),
    );
  };
  const flow = guide(steps, (current) => {
    step = current;
    place();
  });

  write.addEventListener("click", () => {
    writing = !writing;
    if (writing) rush.close();
    place();
    if (writing) form.querySelector<HTMLElement>("input")?.focus();
  });
  rush.button.addEventListener("click", () => {
    if (!writing) return;
    writing = false;
    place();
  });
  scoreKey.addEventListener("click", () => {
    scoreOpen = !scoreOpen;
    place();
  });

  const element = h(
    "aside",
    { class: "tryit", attrs: { "aria-labelledby": "tryit-title" } },
    h("h2", { text: "Try it", attrs: { id: "tryit-title" } }),
    businessSwitch(reset),
    flow.element,
    h(
      "section",
      { class: "happened", attrs: { "aria-labelledby": "happened-title" } },
      h("h3", { text: "What happened", attrs: { id: "happened-title" } }),
      stale,
      latest,
      seeAll,
      list,
    ),
    tools,
    opened,
  );
  list.hidden = true;
  seeAll.hidden = true;
  void poller.now().then(watchWaiting);
  return {
    element,
    stop: () => {
      stopped = true;
      window.clearTimeout(quick);
      poller.stop();
      rush.stop();
      scorecard.stop();
      flow.stop();
    },
  };
}

function activityText(activity: CrmRecord["activities"][number]): string {
  const words = activity.type.replace(/[._]+/g, " ");
  const detail = [activity.kind, activity.outcome].filter((part) => typeof part === "string").join(", ");
  return `${words.charAt(0).toUpperCase()}${words.slice(1)}${detail ? ` (${detail})` : ""}${activity.by ? ` by ${activity.by}` : ""}`;
}

/** A read-only preview of what a CRM would get for this lead. Nothing is sent. */
export function crmSection(leadId: string): HTMLElement[] {
  const body = h("div", {});
  const show = h("button", { class: "btn secondary", text: "Show it", attrs: { type: "button" } });
  show.addEventListener("click", () => {
    show.disabled = true;
    void api<CrmRecord>("GET", `/sandbox/leads/${leadId}/crm`)
      .then((record) => {
        const value = (text: string | null, missing = "Not given"): HTMLElement => h("dd", { text: text ?? missing });
        body.replaceChildren(
          h(
            "dl",
            {},
            h("dt", { text: "Contact" }),
            value(record.contact.name),
            h("dt", { text: "Email" }),
            value(record.contact.email),
            h("dt", { text: "Phone" }),
            value(record.contact.phone),
            h("dt", { text: "Deal stage" }),
            value(record.deal.stage),
            h("dt", { text: title(words().item) }),
            value(record.deal.listing),
            h("dt", { text: "Owner" }),
            value(record.deal.owner, "No owner yet"),
          ),
          h("p", { class: "muted sm", text: "Activities:" }),
          h(
            "ul",
            { class: "history", attrs: { "aria-label": "Activities" } },
            ...record.activities.map((activity) =>
              h("li", {}, h("time", { class: "num", text: shortTime(activity.at), attrs: { datetime: activity.at } }), h("span", { text: activityText(activity) })),
            ),
          ),
          h("p", { class: "muted sm", text: "The JSON a CRM would get:" }),
          h("pre", { class: "msg", text: JSON.stringify(record, null, 2) }),
        );
        show.textContent = "Refresh";
      })
      .catch(() => {
        body.replaceChildren(h("p", { class: "danger-text", attrs: { role: "alert" }, text: "Couldn’t build the preview. Try again." }));
      })
      .finally(() => {
        show.disabled = false;
      });
  });
  return [
    h("h2", { text: "What your CRM would receive" }),
    h("p", { class: "muted", text: "Built from this lead's history. Nothing is sent anywhere." }),
    show,
    body,
  ];
}
