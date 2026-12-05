// The demo's industry packs as the page sees them: the picker's list, each pack's recorded
// cards and samples, and the words the copy uses for the current demo.

import { api, loadSession, sandbox, type Vocabulary } from "./api";
import { h } from "./dom";
import list from "./industries.json";
import autoRush from "./industries/auto/rushhour.json";
import autoSamples from "./industries/auto/samples.json";
import insuranceRush from "./industries/insurance/rushhour.json";
import insuranceSamples from "./industries/insurance/samples.json";
import saasRush from "./industries/saas/rushhour.json";
import saasSamples from "./industries/saas/samples.json";
import homeRush from "./rushhour.json";
import homeSamples from "./samples.json";

export interface Recorded {
  id: string;
  body: string;
}

export interface Industry {
  slug: string;
  label: string;
  blurb: string;
}

export const industries: Industry[] = list;
const HOME = "home";
const HOME_WORDS: Vocabulary = { item: "listing", items: "listings", person: "buyer" };

// Each card is sent byte for byte as recorded, so the model's answer is found and replayed.
const recorded: Record<string, { rushhour: Recorded[]; samples: Recorded[] }> = {
  home: { rushhour: homeRush, samples: homeSamples },
  saas: { rushhour: saasRush, samples: saasSamples },
  auto: { rushhour: autoRush, samples: autoSamples },
  insurance: { rushhour: insuranceRush, samples: insuranceSamples },
};

function current(): string {
  return sandbox()?.industry ?? HOME;
}

export function words(): Vocabulary {
  return sandbox()?.vocabulary ?? HOME_WORDS;
}

/** A word with its first letter capitalised, for a label. */
export function title(word: string): string {
  return word.charAt(0).toUpperCase() + word.slice(1);
}

export function rushCards(): Recorded[] {
  return (recorded[current()] ?? recorded[HOME]).rushhour;
}

export function samples(): Recorded[] {
  return (recorded[current()] ?? recorded[HOME]).samples;
}

export function labelOf(slug: string): string {
  return industries.find((industry) => industry.slug === slug)?.label ?? slug;
}

/** The businesses to pick from, as radio buttons; the chosen one is read back with value(). */
export function picker(name: string, chosen: string): { element: HTMLFieldSetElement; value: () => string } {
  const options = industries.map((industry) => {
    const id = `${name}-${industry.slug}`;
    const radio = h("input", { attrs: { type: "radio", name, id, value: industry.slug } });
    radio.checked = industry.slug === chosen;
    return {
      radio,
      row: h(
        "div",
        { class: "business-option" },
        radio,
        h("label", { attrs: { for: id } }, h("strong", { text: industry.label }), h("span", { class: "muted sm", text: industry.blurb })),
      ),
    };
  });
  return {
    element: h("fieldset", { class: "business-picker" }, h("legend", { text: "Your business" }), ...options.map((option) => option.row)),
    value: () => options.find((option) => option.radio.checked)?.radio.value ?? HOME,
  };
}

/** Open a new demo for a business. Returns false when the browser kept no session. */
export async function startDemo(slug: string): Promise<boolean> {
  await api("POST", `/sandbox?industry=${encodeURIComponent(slug)}`);
  return (await loadSession()) !== null;
}
