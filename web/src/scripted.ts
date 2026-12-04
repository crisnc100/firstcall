// The scripted day "Without a shared queue", measured the same way on the results page and
// beside the visitor's own demo.

import type { Dashboard } from "./dashboard";

type Metrics = Dashboard["metrics"];

export const number = new Intl.NumberFormat("en-US");

export const unassigned = (metrics: Metrics) => metrics.teams.find(({ key }) => key === "")?.leads ?? 0;

/** Leads that reached a team and still have no owner, out of all that reached a team. */
export const withoutOwner = (metrics: Metrics) =>
  `${number.format(metrics.unclaimed - unassigned(metrics))} of ${number.format(metrics.leads - unassigned(metrics))}`;

export function duration(value: number | null): string {
  if (value === null) return "—";
  const hours = Math.floor(value / 60);
  const minutes = number.format(value % 60);
  return hours ? `${hours} hr ${minutes} min` : `${minutes} min`;
}
