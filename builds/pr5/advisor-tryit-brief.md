# Advisory brief: how a visitor freely tries Firstcall, with no CRM to connect

## THE ASK
Cristian wants Firstcall's public demo to:
1. show the problem it solves, helping sales and marketing teams handle inbound leads so none are dropped and the fastest rep follows up;
2. show what Firstcall does and how the process works (intake from many sources, AI reading, matching, team pools with a timed first claim, alerts, follow-up rhythm, outcomes, a leadership dashboard);
3. let a visitor freely test it as a real-life example.

He worries testing "requires connecting certain CRMs or whatever" and asks us to be creative. Voice notes are secondary; lead with the sales and marketing problem.

## WHAT WE KNOW
- **Repo:** /Users/cortega/Documents/Projects/firstcall/firstcall-trunk (main f1145b8). Merged:
  - rules plus Claude Haiku intake and matching with measured cost per lead;
  - sign-in, team boards, timed claims, urgency, push and email alerts;
  - notes, follow-ups and outcomes, with an AI note reader a person confirms;
  - local voice transcription;
  - a full redesign of the front page and the app ("On the Rail" look);
  - fast CI.
- **The front page already has a playable ticket demo:** press "Heard" on a ticket and the timer freezes with "Claimed by you".
- **Remaining plan:** builds/v01/plan.md.
  - PR5: the dashboard, `firstcall demo replay` (scripted salespeople run one seed day on a fake clock), a cost and value page with sliders, and docs.
  - PR6: hosted beta with one shared demo company, persona pick (salesperson, team lead, monitor, admin), an in-app inbox instead of real email, a "Send a sample lead" button through the real intake path (10 an hour per visitor, 500 a day), and a nightly reset. Its plan says "behind an invite code"; Cristian later ruled no invite codes on any public demo, with limits hidden until hit.
  - PR7: CRM events.
- **Standing rules:**
  - every public demo has three layers: Show (video and results page), Try (no login, $0 replay of recorded answers) and Live ($1 a day cap);
  - no invite codes; anyone may submit data;
  - hosting on a cristianortega.dev subdomain on the Atlas VPS.
- **Sister projects already solved "try it" this way:**
  - Docket gives each browser a private sandbox (cookie, no sign-up), sample documents, and a small built-in ERP that receives what Docket would send, instead of a real ERP.
  - Askwell runs live questions under a $1 a day cap.

## CURRENT DIRECTION (attack it)
- **A private sandbox per browser,** like Docket: one demo company per visitor, no sign-up, reset after a day. This replaces PR6's single shared company, so visitors don't see each other's entries and the privacy copy gets simpler.
- **Real-life ways in, no CRM needed:**
  - (a) a fake "Contact us" form on a fake company site, shown beside the board, so a visitor fills it and watches the lead land, get read, alert and start its timer;
  - (b) paste any email or text message as a lead;
  - (c) "Send a sample lead" for realistic synthetic ones;
  - (d) optionally, the visitor's own phone gets the push alert and claims from it.
- **Scripted teammates:** they compete for claims on the visitor's leads, so the timed-first-claim race feels real.
- **A built-in mini CRM view** (like Docket's ERP) shows the contact or deal record Firstcall would create, plus the webhook payload. An optional "send to your own webhook URL" lets a technical visitor see a real delivery. No real CRM is ever connected.
- **The dashboard fills** from the visitor's session plus the replay day.

## DECISIONS IN PLAY
1. Shared demo company (PR6 as planned) versus a private sandbox per browser: which is right, and what does each cost?
2. Which ways in give the most real-life feel for the least risk and cost: form, paste, sample button, phone push, or real email forwarding to a demo address?
3. How to show "the CRM part" credibly without connecting a real CRM.
4. Order and cut lines: what must ship for the demo video versus later. How PR5, PR6 and PR7 should be re-cut for this goal. Keep PRs small.

## READ FIRST
- /Users/cortega/Documents/Projects/firstcall/firstcall-trunk/builds/v01/plan.md (PR5, PR6, PR7 sections, about lines 707 onward)
- /Users/cortega/Documents/Projects/firstcall/firstcall-trunk/PRODUCT.md and README.md
- /Users/cortega/Documents/Projects/docket/docket-sandbox/builds/sandbox/plan.md ("Data model", "Routes and ownership", "Deletion"), the sandbox pattern to borrow
