## 1. SCOPE VERDICT

**Over-built** — the private sandbox, the fake Contact form and the sample button are right, but four extras don't serve the ask, and five things the demo cannot work without are missing.

(I read this worktree at d3fe098, one commit behind the brief's f1145b8; the difference is the voice eval only.)

## 2. ADVISORY

**Keep: a private sandbox per browser.** With no invite code and free text, a shared company is a public board for whatever anyone types, and strangers claim each other's leads. The real cost is that a second company has never existed:
- The plan puts a company per visitor out of scope (`builds/v01/plan.md:880`), and no cross-company test exists.
- `sources.slug` is unique across all companies (`firstcall/db.py:114`) and intake is `/intake/{slug}` (`firstcall/api.py:174`). Give the sandbox its own cookie-scoped route into the same store step, and keep public intake closed.
- Only one foreign key cascades, so deleting a sandbox is an ordered delete across every table.
- The user commands refuse to run with more than one company (`firstcall/cli.py:283`).

**Missing, must ship:**
1. **A global model cap.** The $1 a day is counted per company (`firstcall/db.py:308`, `firstcall/model/gateway.py:203`), so each sandbox would get its own dollar.
2. **Demo timing.** Timers count business minutes, Monday to Saturday, 09:00 to 18:00 (`config/demo.yaml:8`). I ran it: a Sunday or 9pm visitor gets 0.0 minutes, so nothing ever turns Late. Late also takes 15 minutes (`firstcall/core/escalation.py:36`).
   - Open the sandbox company all week, 00:00 to 23:59 (accepted; 24:00 is refused).
   - Set Late and Very late to about 1.5 and 4 minutes (accepted), and label it "demo timing".
3. **Aged seed leads.** Follow-ups run nightly in whole days, so a short-lived sandbox never creates one. Follow-up rhythm and outcomes can only come from seeded leads, so PR5's replay must take a company and a short script as parameters.
4. **A "what happened to your message" strip.** Without it, half the outcomes look broken:
   - A pasted email with no listed property lands in Unassigned, which a salesperson cannot see (`firstcall/core/place.py:21`, `firstcall/core/access.py:81`).
   - The same form sent twice within 10 minutes stores nothing.
   - A pasted email without a Message-ID is a duplicate forever.

   Status, reason, the fields read and the model answer are already stored (`firstcall/db.py:126`). This strip is what shows "how the process works", and it replaces PR5's walk-through animation (F45). Give the form a listing dropdown so routing visibly works.
5. **Recorded answer first, live otherwise.** The model mode is process-wide and replay raises on a miss (`firstcall/model/gateway.py:241`).
   - Recordings are keyed on the whole prompt, company config included (`firstcall/model/recordings.py:38`), so the sandbox must copy `demo.yaml`'s teams and items exactly.
   - The sample button must draw from recorded messages, not "fresh synthetic" ones (`plan.md:780`).
   - A live read costs $0.00035 per lead, so $1 covers about 2,800.

**Cut:**
- **"Send to your own webhook URL."** Anonymous visitors would make your server post to any address, and it pulls all of PR7's URL safety into the public demo. The plan already keeps endpoints locked in beta (`plan.md:49`).
- **The mini CRM service on the host.** Show a read-only "what your CRM would receive" panel built from the lead events, with the contact, activities, deal stage and payload. Real delivery and the mini CRM stay in compose for self-hosters, after launch.
- **Phone push hand-off.** It means moving the sandbox cookie to a second device, and iPhone push is still untested (F52). Cristian's own phone in the video covers it.
- **Real email forwarding.** It needs an inbound domain the plan avoided (`plan.md:771`); paste covers it.
- **The blended dashboard.** The replay day is deterministic (F42), so publish it as a public results page. The sandbox dashboard shows only the visitor's company. Mixing makes the "scripted salespeople" banner half-true.
- **The cost and value page.** It is not in the ask; move it after launch.

**Order:**
1. **PR5a:** dashboard, the parameterised replay, demo timing and the results page. The video can be recorded locally after this; it needs neither hosting nor a sandbox.
2. **PR6a:** sandbox isolation only — created on a POST, cookie, persona switch, route table with a cross-company test, delete and sweep, the global cap.
3. **PR6b:** the Contact form beside the board, the sample button, the strip and the CRM panel.
4. **PR6c:** deploy to Atlas.
5. **PR6d:** paste, with a one-line notice.
6. **Later:** PR7 delivery, the cost page, scripted rivals.

## 3. QUESTIONS

1. **Should the front page lead with the sales problem or the AI method?** Today the headline is "The AI reads. People decide." (`web/index.html:31`), and `PRODUCT.md:11` names hiring managers as the main audience. Recommended: a problem-first headline with the AI line as the second beat, and update `PRODUCT.md`.
2. **Should typed and pasted text go to the live model?** Recommended: yes, under the global $1 cap with a one-line notice, as Docket decided; rules-only when the cap is hit.
3. **Do scripted rivals ship at launch?** A rival who always claims hides the escalation that proves "none are dropped". Recommended: defer; if built later, rivals take only sample-button leads.
4. **How long does a sandbox live?** Recommended: 2 hours rather than a day, since it holds text a visitor typed.
