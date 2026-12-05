import { api, ApiError, loadSession, sandbox, serverNow } from "../api";
import { h } from "../dom";
import { picker, startDemo } from "../industry";
import type { Cleanup } from "../router";

export function sandboxStart(root: HTMLElement): Cleanup {
  document.title = "Try the demo · Firstcall";
  const business = picker("business", "home");
  const button = h("button", { class: "btn primary", text: "Try the demo", attrs: { type: "button" } });
  const error = h("p", { class: "danger-text", attrs: { role: "alert" } });
  let active = true;

  button.addEventListener("click", async () => {
    button.disabled = true;
    error.textContent = "";
    try {
      if (!(await startDemo(business.value()))) throw new Error("Allow cookies for this site to open your demo.");
      if (active) window.location.replace("/pool");
    } catch (caught) {
      if (!active) return;
      error.textContent = caught instanceof Error ? caught.message : "Couldn’t open the demo. Try again.";
      button.disabled = false;
    }
  });

  root.replaceChildren(
    h("main", { class: "signin", attrs: { id: "main" } },
      h("a", { class: "mark", text: "Firstcall", attrs: { href: "/" } }),
      h("h1", { text: "Try the demo" }),
      h("p", { text: "Open a private demo company, switch between its people, and use the board. Your demo expires after 24 hours." }),
      h(
        "section",
        { class: "panel guide", attrs: { "aria-labelledby": "business-title" } },
        h("h2", { text: "Pick your business", attrs: { id: "business-title" } }),
        h("p", { class: "guide-line", text: "Your demo's leads, teams and products come from the business you pick. You can switch later; switching starts a fresh demo." }),
        business.element,
      ),
      button,
      error,
    ),
  );
  return () => { active = false; };
}

/** Act as someone else. The page loads afresh, so nothing drawn for the last person stays. */
export async function switchPersona(userId: string, reset: () => void): Promise<void> {
  reset();
  let destination = "/pool";
  try {
    await api("POST", "/sandbox/persona", { user_id: userId });
  } catch {
    if (await loadSession().catch(() => undefined) === null) destination = "/signin";
  }
  window.location.replace(destination);
}

export function sandboxControls(reset: () => void): HTMLElement {
  const activeDemo = sandbox();
  if (!activeDemo) throw new Error("The demo needs a session.");
  const demo = activeDemo;
  const select = h("select", { attrs: { "aria-label": "Act as" } });
  for (const person of demo.cast) {
    select.add(new Option(person.name, person.id, false, person.id === demo.viewer.id));
  }
  const remove = h("button", { text: "Delete now", attrs: { type: "button" } });
  const error = h("p", { class: "danger-text", attrs: { role: "alert" } });
  const expiry = new Date(demo.expires_at);

  async function deleteDemo(): Promise<void> {
    select.disabled = true;
    remove.disabled = true;
    error.textContent = "";
    try {
      await api("DELETE", "/sandbox");
      reset();
      window.location.replace("/signin");
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 404) {
        const live = await loadSession().catch(() => undefined);
        if (live === null || serverNow() >= expiry.getTime()) {
          reset();
          window.location.replace("/signin");
          return;
        }
        if (live && live.user.id !== demo.viewer.id) {
          reset();
          window.location.replace("/pool");
          return;
        }
      }
      error.textContent = "Couldn’t delete your demo. Try again.";
      select.disabled = false;
      remove.disabled = false;
    }
  }

  select.addEventListener("change", () => void switchPersona(select.value, reset));
  remove.addEventListener("click", () => void deleteDemo());
  return h("div", { class: "sandbox-controls" },
    h("label", {}, "Act as", select),
    h("p", { class: "muted sm", text: `Expires ${expiry.toLocaleString()}` }),
    remove,
    error,
  );
}
