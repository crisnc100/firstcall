# Brief: Firstcall, no closed minute in demo timing

Goal: demo timing (`firstcall seed --demo-timing` and every sandbox demo) has no closed minute at night, so escalation minutes, the Late clock and the tests agree at any time of day. Every figure that depends on demo timing is regenerated honestly, never hand-edited.
Cause: demo hours closed at 23:59, so 23:59 to midnight was closed. CI runs between 23:54 and 23:59 New York time failed tests/test_sandbox_rush_hour*.py, and the Play the salesperson LOW (a lead arriving at 23:58:30 shows Late before the server counts it) came from the same minute.
Off limits: claim and escalation rules, the hours parser, the industry packs.
