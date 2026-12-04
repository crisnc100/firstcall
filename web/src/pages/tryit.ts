// The private demo's side panel: a made-up site's contact form, a sample lead, and what
// happened to each message the visitor sent. The CRM preview sits on a lead's own page.

import { api, ApiError, MODEL_LIMIT, sandbox, session, type CrmRecord, type TrailRow } from "../api";
import { announce, h, link, remember } from "../dom";
import { shortTime } from "../format";
import { categoryLabel } from "../labels";
import { poll, staleLine } from "../poller";
import samples from "../samples.json";
import { rushHour } from "./rushhour";
import { playPrompt } from "./salesperson";
import { scorecardStrip } from "./scorecard";

const SAMPLE_KEY = "firstcall.sample";
const REPEATS_KEY = "firstcall.repeats";
// While a message waits to be read the trail looks again this often, up to a minute.
const WAITING_MS = 2000;
const WAITING_TRIES = 30;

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
    ["Listing", item],
  ].map(([label, value]) => `${label}: ${value ?? "not found"}`);
  return found.join(" · ");
}

function whereLine(row: TrailRow): string {
  const team = row.team?.name;
  switch (row.status) {
    case "lead_created":
      if (team) return row.fields.item ? `New lead in the ${team} pool: ${row.fields.item} is a ${team} listing.` : `New lead in the ${team} pool.`;
      return "New lead in Unassigned: no listing was named, so no team owns it yet.";
    case "attached":
      return `Matched a buyer who wrote before, so it was added to their lead${team ? ` in ${team}` : " in Unassigned"}.`;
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
  const listing = h("select", { attrs: { id: "contact-listing", name: "listing" } });
  listing.add(new Option("No particular listing", ""));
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
    field("contact-name", "Name", name),
    field("contact-email", "Email", email),
    field("contact-phone", "Phone", phone),
    field("contact-listing", "Listing", listing),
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
      listing: listing.value,
      message: message.value.trim(),
    };
    void api<{ status: string; message_id: string }>("POST", "/sandbox/intake", body)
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

export function tryItPanel(reset: () => void): { element: HTMLElement; stop: () => void } {
  const list = h("ol", { class: "list-plain trail", attrs: { "aria-label": "Your messages" } });
  const empty = h("p", { class: "muted", text: "Nothing sent yet." });
  const stale = staleLine();
  let rows: TrailRow[] = [];
  let quick = 0;
  let tries = 0;
  let stopped = false;

  const draw = (): void => {
    const counts = repeats();
    empty.hidden = rows.length > 0;
    list.hidden = rows.length === 0;
    list.replaceChildren(...rows.map((row) => trailItem(row, counts[row.id] ?? 0)));
  };
  const load = async (): Promise<void> => {
    rows = await api<TrailRow[]>("GET", "/sandbox/messages");
    if (stopped) return;
    draw();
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
  };
  const sent = (id: string, repeat: boolean): void => {
    arrived(id, repeat);
    announce(repeat ? "Sent again. It was a duplicate, so nothing new was stored." : "Sent. See what happened to it below.");
  };
  const rush = rushHour(arrived);
  const scorecard = scorecardStrip();

  const sample = h("button", { class: "btn secondary", text: "Send a sample lead", attrs: { type: "button" } });
  const sampleError = h("p", { class: "danger-text", attrs: { role: "alert" } });
  sample.addEventListener("click", () => {
    const index = Number(remember(SAMPLE_KEY) ?? "0") % samples.length;
    remember(SAMPLE_KEY, String(index + 1));
    sample.disabled = true;
    sampleError.textContent = "";
    // Sent byte for byte as recorded, so the model's answer is found and replayed.
    const body = new Blob([samples[index].body], { type: "application/json" });
    void api<{ status: string; message_id: string }>("POST", "/sandbox/intake", body)
      .then((reply) => sent(reply.message_id, reply.status !== "received"))
      .catch((caught) => {
        sampleError.textContent = caught instanceof ApiError ? caught.detail : "Couldn’t send. Try again.";
      })
      .finally(() => {
        sample.disabled = false;
      });
  });

  const element = h(
    "aside",
    { class: "tryit", attrs: { "aria-labelledby": "tryit-title" } },
    h("h2", { text: "Try it", attrs: { id: "tryit-title" } }),
    h("p", {
      text: "Leads get lost when they land in scattered inboxes and nobody owns the reply. Send one the way a buyer would and watch where it goes.",
    }),
    h("div", { class: "line" }, rush.button, sample),
    h("p", { class: "muted sm", text: "Both send recorded buyer messages. The model's answers replay, at no cost." }),
    sampleError,
    rush.section,
    playPrompt(reset),
    scorecard.element,
    h("h3", { text: "What happened to your messages" }),
    stale,
    empty,
    list,
    h("p", { class: "write-own", text: "Or write your own, on the contact form of a made-up Larkspur Realty site:" }),
    contactForm(sent),
  );
  list.hidden = true;
  void poller.now().then(watchWaiting);
  return {
    element,
    stop: () => {
      stopped = true;
      window.clearTimeout(quick);
      poller.stop();
      rush.stop();
      scorecard.stop();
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
            h("dt", { text: "Listing" }),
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
