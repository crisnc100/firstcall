import { api } from "../api";
import { dashboardView, type Dashboard } from "../dashboard";
import { h } from "../dom";
import type { Cleanup } from "../router";
import { setTitle } from "../shell";

export function dashboardPage(main: HTMLElement): Cleanup {
  setTitle("Dashboard");
  const slot = h("div", {}, h("p", { text: "Loading dashboard…" }));
  main.replaceChildren(h("h1", { class: "dashboard-title", text: "Dashboard" }), slot);
  void api<Dashboard>("GET", "/dashboard")
    .then((data) => slot.replaceChildren(dashboardView(data)))
    .catch(() => slot.replaceChildren(h("p", { text: "Couldn't load the dashboard. Reload to try again." })));
  return () => undefined;
}
