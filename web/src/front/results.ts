import "../styles/rail-tokens.css";
import "./front.css";
import { dashboardView, type Dashboard } from "../dashboard";
import { h } from "../dom";
import { duration, number, unassigned, withoutOwner } from "../scripted";
import withoutQueue from "./replay-results.json";
import withFirstcall from "./replay-with-firstcall.json";

const days = [
  { name: "Without a shared queue", report: withoutQueue },
  { name: "With Firstcall", report: withFirstcall },
];

type Metrics = Dashboard["metrics"];

const rows: [string, (metrics: Metrics) => string][] = [
  ["Leads without an owner", withoutOwner],
  ["Median time to claim", (m) => duration(m.speed.claim.wall.median)],
  ["Median time to first contact", (m) => duration(m.speed.contact.wall.median)],
  ["Escalations", (m) => number.format(m.escalations)],
];

document.getElementById("results")?.replaceChildren(
  h("p", { class: "results-banner", text: withoutQueue.banner }),
  h("table",
    {
      class: "results-comparison",
      attrs: { "aria-label": "Scripted sales day comparison", "aria-describedby": "comparison-note" },
    },
    h("thead", {}, h("tr", {},
      h("th", { attrs: { scope: "col" } }, h("span", { class: "sr", text: "Measure" })),
      ...days.map(({ name }) => h("th", { text: name, attrs: { scope: "col" } })),
    )),
    h("tbody", {}, ...rows.map(([label, value]) => h("tr", {},
      h("th", { text: label, attrs: { scope: "row" } }),
      ...days.map(({ report }) => h("td", { text: value(report.metrics) })),
    ))),
  ),
  h("p", { class: "results-note", attrs: { id: "comparison-note" }, text:
    `At day’s end, the owner count covers leads that reached a team. ${number.format(unassigned(withoutQueue.metrics))} leads in each day had no matched property and went to Unassigned. Their alerts count toward escalations. Times show elapsed time for leads with a claim or contact.`,
  }),
  ...days.map(({ name, report }) => h("details", { class: "results-details" },
    h("summary", { text: `Full results · ${name}` }),
    dashboardView({ ...report, banner: null }),
  )),
);
