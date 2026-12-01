# Firstcall: try it, recut (2026-11-30)

The advisor's verdict (Fable) is in advisor-tryit.md, and the brief it answered is in advisor-tryit-brief.md. Cristian approved the recut and these decisions on 2026-11-30.

## Goal
A visitor understands three things, in this order:
1. **The problem:** sales and marketing teams lose inbound leads and respond too slowly.
2. **What Firstcall does,** and how the process works.
3. **A real example they can try freely,** with no CRM to connect.

Voice notes are secondary; mention them only in passing.

## Decisions (Cristian, 2026-11-30)
- **Front page:** lead with the sales and marketing problem. "The AI reads. People decide." becomes the second beat, and PRODUCT.md is updated to match.
- **Typed or pasted lead text** goes to the live model, under one site-wide $1 a day cap with a one-line notice. When the cap is hit, it is read by rules only.
- **A visitor's private demo company** lives 1 day, then is deleted.
- **No invite codes;** limits stay hidden until hit.

## PRs, in order (one after another, each small)
1. **PR5a, this PR:**
   - the leadership dashboard (plan.md PR5 "Dashboard", F41);
   - `firstcall demo replay`, made to take a company and a short script as parameters (F42), so later sandboxes can seed aged leads;
   - "demo timing" for a demo company: open all week 00:00-23:59, Late at about 1.5 minutes and Very late at about 4, labelled "demo timing";
   - a public results page showing the deterministic replay day, with the "scripted salespeople, not real work" banner;
   - the problem-first front page headline;
   - PR5's docs (F46).

   Out of PR5a: the cost and value page (F43, F44), and the walk-through animation (F45), which the 6b strip replaces.
2. **PR6a:** sandbox isolation (a company per browser, created on a POST, cookie, persona switch, a route table with a cross-company test, ordered delete and sweep at 1 day, one global model cap).
3. **PR6b:** the Contact form (with a listing dropdown) beside the board, the sample button (recorded messages), the "what happened to your message" strip, and a read-only "what your CRM would receive" panel.
4. **PR6c:** deploy to Atlas.
5. **PR6d:** paste an email or text, with a one-line notice.
6. **Later:** PR7 delivery, the cost page, scripted rivals.

## Decision: before vs after (Cristian, 2026-12-01)
The first build's scripted day told a bad-news story: 130 of 385 leads never got an owner, there were 806 escalations, and the median first contact took about 8 hours. The results page must now show the same seed-11 leads run twice, side by side, both labelled as scripted:
- **"Without a shared queue":** slow, scattered claims and dropped leads.
- **"With Firstcall":** most leads claimed within minutes, almost none left without an owner, few escalations.

The two scripts differ only in salesperson behaviour, never in the pipeline. The page says so, and says that both are script settings, not measurements of real teams. Unassigned leads (no listed property) are explained on the page rather than counted as dropped. The signed-in dashboard keeps showing the one company it belongs to.
