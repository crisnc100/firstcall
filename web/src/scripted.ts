// The scripted day "Without a shared queue", measured the same way on the results page and
// beside the visitor's own demo.

import type { Dashboard } from "./dashboard";

type Metrics = Dashboard["metrics"];

export const number = new Intl.NumberFormat("en-US");

export const unassigned = (metrics: Metrics) => metrics.teams.find(({ key }) => key === "")?.leads ?? 0;

/** Leads that reached a team and still have no owner, and all that reached a team. */
export const ownerGap = (metrics: Metrics) => ({
  waiting: metrics.unclaimed - unassigned(metrics),
  reached: metrics.leads - unassigned(metrics),
});

export const withoutOwner = (metrics: Metrics) => {
  const { waiting, reached } = ownerGap(metrics);
  return `${number.format(waiting)} of ${number.format(reached)}`;
};

/** A share as a whole percentage, or a dash when there is nothing to divide by. */
export const percent = (part: number, whole: number) => (whole ? `${Math.round((part / whole) * 100)}%` : "—");

/** A count per lead, to one decimal, or a dash before any lead. */
export const perLead = (count: number, leads: number) =>
  leads ? (count / leads).toLocaleString("en-US", { maximumFractionDigits: 1 }) : "—";

export function duration(value: number | null): string {
  if (value === null) return "—";
  const hours = Math.floor(value / 60);
  const minutes = number.format(value % 60);
  return hours ? `${hours} hr ${minutes} min` : `${minutes} min`;
}
