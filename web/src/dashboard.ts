import { h } from "./dom";
import { reasonWord, sourceLabel } from "./labels";
import "./styles/dashboard.css";

interface Rate {
  total: number;
  rate: number | null;
}

interface Speed {
  median: number | null;
  p90: number | null;
}

interface Conversion {
  key: string;
  name: string;
  leads: number;
  won: number;
  rate: number;
}

export interface Dashboard {
  banner: string | null;
  metrics: {
    leads: number;
    duplicates_merged: number;
    possible_duplicates: number;
    unclaimed: number;
    escalations: number;
    followups: Rate & { on_time: number };
    voice: Rate & { count: number };
    speed: Record<"claim" | "contact", Record<"business" | "wall", Speed>>;
    sources: Conversion[];
    teams: Conversion[];
    lost_reasons: Record<string, number>;
  };
}

const count = new Intl.NumberFormat("en-US");
const minutes = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 });
const percent = new Intl.NumberFormat("en-US", { style: "percent", maximumFractionDigits: 1 });

function rate(label: string, part: number, value: Rate): [string, string] {
  return [label, value.rate === null ? "—" : `${percent.format(value.rate)} · ${part} of ${value.total}`];
}

function figures(rows: [string, string | number][]): HTMLElement {
  return h("dl", { class: "dashboard-figures" }, ...rows.map(([label, value]) =>
    h("div", {}, h("dt", { text: label }), h("dd", { text: typeof value === "number" ? count.format(value) : value })),
  ));
}

function column(label: string): HTMLElement {
  return h("th", { text: label, attrs: { scope: "col" } });
}

function conversion(title: string, rows: Conversion[], name: (row: Conversion) => string): HTMLElement {
  const heading = h("h3", { text: title });
  if (!rows.length) return h("div", { class: "dashboard-paper" }, heading, h("p", { text: "No leads yet." }));
  return h(
    "div", { class: "dashboard-paper" }, heading,
    h("table", { class: "dashboard-table", attrs: { "aria-label": title } },
      h("thead", {}, h("tr", {}, ...["", "Leads", "Won", "Rate"].map(column))),
      h("tbody", {}, ...rows.map((row) => h("tr", {},
        h("th", { text: name(row), attrs: { scope: "row" } }),
        h("td", { text: count.format(row.leads) }),
        h("td", { text: count.format(row.won) }),
        h("td", { text: percent.format(row.rate) }),
      ))),
    ),
  );
}

function speedRows(speed: Dashboard["metrics"]["speed"], clock: "business" | "wall"): HTMLElement {
  const time = (value: number | null) => value === null ? "—" : `${minutes.format(value)} min`;
  return h("table", { class: "dashboard-table", attrs: { "aria-label": clock === "business" ? "Business minutes" : "Wall-clock minutes" } },
    h("thead", {}, h("tr", {}, ...["", "Median", "90th percentile"].map(column))),
    h("tbody", {}, ...([["Claim", speed.claim[clock]], ["First contact", speed.contact[clock]]] as const)
      .map(([label, row]) => h("tr", {},
        h("th", { text: label, attrs: { scope: "row" } }),
        h("td", { text: time(row.median) }),
        h("td", { text: time(row.p90) }),
      ))),
  );
}

export function dashboardView(data: Dashboard): HTMLElement {
  const m = data.metrics;
  const losses = Object.entries(m.lost_reasons).map(([key, value]): [string, number] => [reasonWord(key) || key, value]);
  return h("div", { class: "dashboard" },
    data.banner && h("p", { class: "dashboard-banner", text: data.banner }),
    h("div", { class: "dashboard-grid dashboard-summary" },
      h("section", { class: "dashboard-paper" },
        h("h2", { text: "Speed to lead" }),
        h("p", { class: "dashboard-caption", text: "Time during team opening hours" }),
        speedRows(m.speed, "business"),
        h("details", {},
          h("summary", { text: "Wall-clock minutes" }), speedRows(m.speed, "wall"),
        ),
      ),
      h("section", { class: "dashboard-paper" },
        h("h2", { text: "Lead flow" }),
        figures([
          ["Leads", m.leads], ["Waiting for an owner", m.unclaimed], ["Escalations", m.escalations],
          ["Repeat messages joined to a lead", m.duplicates_merged], ["Possible duplicate leads", m.possible_duplicates],
        ]),
      ),
      h("section", { class: "dashboard-paper" },
        h("h2", { text: "Follow-through" }),
        figures([
          rate("Follow-ups done on time", m.followups.on_time, m.followups),
          rate("Contacts logged by voice", m.voice.count, m.voice),
        ]),
      ),
    ),
    h("section", { class: "dashboard-conversion" },
      h("h2", { text: "Conversion" }),
      h("p", { class: "dashboard-caption", text: "Won leads as a share of all leads in each group." }),
      h("div", { class: "dashboard-grid" },
        conversion("By source", m.sources, (row) => sourceLabel(row.key)),
        conversion("By team", m.teams, (row) => row.name),
        h("div", { class: "dashboard-paper" },
          h("h3", { text: "Why leads were lost" }),
          losses.length ? figures(losses) : h("p", { text: "No lost leads." }),
        ),
      ),
    ),
  );
}
