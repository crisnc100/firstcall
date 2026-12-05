import "./styles/rail-tokens.css";
import "./styles/app.css";

import { beta, loadSession, sandbox, serverNow, session, whenSessionChanged } from "./api";
import { accountPage } from "./pages/account";
import { alertsPage } from "./pages/alerts";
import { dashboardPage } from "./pages/dashboard";
import { detailPage } from "./pages/detail";
import { inboxPage } from "./pages/inbox";
import { minePage, poolPage, unassignedPage } from "./pages/lists";
import { endRush } from "./pages/rushhour";
import { sandboxStart } from "./pages/sandbox";
import { tryItPanel } from "./pages/tryit";
import { rememberRoute, signInPage } from "./pages/signin";
import { trayMessagePage, trayPage } from "./pages/tray";
import { usersPage } from "./pages/users";
import { waitingPage } from "./pages/waiting";
import { navigate, route, start, type Cleanup, type Page } from "./router";
import { frame, leadsTeams, homeFor, inTeam, watches } from "./shell";

const root = document.getElementById("app") as HTMLElement;
let cleanup: Cleanup = () => undefined;
let renderVersion = 0;

function reset(): void {
  renderVersion += 1;
  cleanup();
  cleanup = () => undefined;
  root.replaceChildren();
}

if (beta) {
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) window.location.reload();
  });
}

route("/signin", () => beta ? sandboxStart(root) : signInPage(root));
route("/pool", poolPage);
route("/pool/:teamId", poolPage);
route("/mine", minePage);
route("/leads/:id", detailPage);
route("/unassigned", unassignedPage);
route("/dashboard", dashboardPage);
route("/waiting", waitingPage);
route("/tray", trayPage);
route("/tray/:id", trayMessagePage);
route("/inbox", inboxPage);
route("/admin/users", usersPage);
route("/alerts", alertsPage);
route("/account", accountPage);

// Pages a role cannot use go to that user's home page rather than showing empty frames.
const ALLOWED: Record<string, (roles: string[], team: boolean) => boolean> = {
  "/pool": (_, team) => team,
  "/mine": (_, team) => team,
  "/unassigned": (roles) => roles.includes("monitor") || roles.includes("admin"),
  "/waiting": (roles) => roles.includes("monitor") || roles.includes("admin"),
  "/tray": (roles) => roles.includes("monitor") || roles.includes("admin"),
  "/admin": (roles) => roles.includes("admin"),
};

whenSessionChanged((fresh) => {
  if (window.location.pathname === "/signin") return;
  if (beta) {
    // A Rush hour run outlives the panel, and its cards were picked for the demo now gone.
    endRush();
    reset();
    window.location.replace(fresh ? homeFor(fresh) : "/signin");
  } else {
    rememberRoute();
    navigate("/signin?expired=1", true);
  }
});

async function render(page: Page, params: Record<string, string>): Promise<void> {
  const version = ++renderVersion;
  cleanup();
  cleanup = () => undefined;
  const path = window.location.pathname;
  if (path === "/signin") {
    cleanup = page(root, params) ?? cleanup;
    return;
  }
  const s = session() ?? (await loadSession().catch(() => null));
  if (version !== renderVersion) return;
  if (!s) {
    if (!beta) rememberRoute();
    navigate("/signin", true);
    return;
  }
  const area = Object.keys(ALLOWED).find((prefix) => path === prefix || path.startsWith(`${prefix}/`));
  if (
    (area && !ALLOWED[area](s.user.roles, inTeam(s))) ||
    (path === "/dashboard" && !leadsTeams(s))
  ) {
    navigate(homeFor(s), true);
    return;
  }
  const panel = beta ? tryItPanel(reset) : null;
  const main = frame(root, reset, panel?.element);
  const pageCleanup = page(main, params);
  const demo = sandbox();
  const expiry = demo ? window.setTimeout(() => {
    reset();
    window.location.replace("/signin");
  }, Math.max(0, Date.parse(demo.expires_at) - serverNow())) : undefined;
  cleanup = () => {
    pageCleanup?.();
    panel?.stop();
    window.clearTimeout(expiry);
  };
  if (watches(s) || inTeam(s)) window.scrollTo(0, 0);
}

start(
  (page, params) => void render(page, params),
  () => {
    const s = session();
    if (s) navigate(homeFor(s), true);
    else void loadSession().then((found) => navigate(found ? homeFor(found) : "/signin", true));
  },
);
