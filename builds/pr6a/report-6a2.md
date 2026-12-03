# PR 6a-2 build report

## Company and lifecycle

The migration stores the cookie hash, selected user, creation and end times, and paid attempts. The selected user has a composite foreign key to the same company. Shared budget admission and the sandbox's paid-attempt counter commit together. The beta scheduler and one-shot tick sweep ended companies in dependency order.

Targeted Postgres tests ran against a temporary native PostgreSQL 17 instance. The schema, site budget, quiet-company, rate limit, user CLI and replay tests passed (27).

## HTTP gate and intake

The beta route table applies before body parsing. The new cookie routes use the case's own company, and the board resolves the selected person through the existing role rules. Sandbox intake goes through the existing delivery deduplication and queue. Public intake, including preflight, returns 404 before lookup or any body read.

The sandbox API tests passed (11). They cover the route inventory, closed methods, foreign IDs and validation order, cookie lifecycle and rollback, seed and source boundaries, and concurrent admission at the creation and message caps.
