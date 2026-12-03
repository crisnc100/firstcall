# PR 6a-2 build report

## Company and lifecycle

The migration stores the cookie hash, selected user, creation and end times, and paid attempts. The selected user has a composite foreign key to the same company. Shared budget admission and the sandbox's paid-attempt counter commit together. The beta scheduler and one-shot tick sweep ended companies in dependency order.

Targeted Postgres tests ran against a temporary native PostgreSQL 17 instance. The schema, site budget, quiet-company, rate limit, user CLI and replay tests passed (27).
