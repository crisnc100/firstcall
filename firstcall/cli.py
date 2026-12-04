"""The firstcall command line."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any

import typer

if TYPE_CHECKING:
    import uvicorn
    from sqlalchemy.orm import Session, sessionmaker

app = typer.Typer(no_args_is_help=True, add_completion=False)


@app.callback()
def main() -> None:
    """Firstcall: one queue, a fast alert and one owner for every lead."""


def server_config(asgi: Any, host: str, port: int) -> uvicorn.Config:
    """The server settings. Proxy headers are off, so FIRSTCALL_TRUST_PROXY is the only
    switch that makes the app read X-Forwarded-For. The access log is off because a form
    source's key sits in its URL path, and an access log would print it on every post."""
    import uvicorn

    return uvicorn.Config(asgi, host=host, port=port, proxy_headers=False, access_log=False)


@app.command()
def api(host: str = "127.0.0.1", port: int = 8000) -> None:
    """Serve the HTTP app."""
    import uvicorn

    from firstcall.api import create_app

    uvicorn.Server(server_config(create_app(), host, port)).run()


def _sessions() -> sessionmaker[Session]:
    from firstcall.db import make_engine, make_sessions
    from firstcall.settings import Settings

    return make_sessions(make_engine(Settings().database_url))


@app.command("seed")
def seed_command(
    demo_timing: bool = typer.Option(False, help="Use short timers for the demo company"),
) -> None:
    """Load the demo company from config/demo.yaml."""
    from firstcall.seed import seed

    org_id = seed(_sessions(), demo_timing=demo_timing)
    typer.echo(f"seeded org {org_id}")


demo_app = typer.Typer(no_args_is_help=True, help="Run a scripted sales day.")
app.add_typer(demo_app, name="demo")


@demo_app.command("replay")
def demo_replay(
    company: str | None = typer.Option(None, help="Slug of an existing, empty demo company"),
    script: Annotated[
        Path | None, typer.Option(help="Replay script (default: config/replay.yaml)")
    ] = None,
    seed: int = typer.Option(11, help="Corpus and random seed: 7, 11 or 13"),
) -> None:
    """Print the dashboard as JSON. Without --company, use a throwaway demo company."""
    import json

    from firstcall.corpus.generate import GOLD_DIR, SEEDS
    from firstcall.demo.replay import DEFAULT_SCRIPT, load_script, replay
    from firstcall.evaluation.run import load_jsonl, throwaway_database
    from firstcall.seed import seed as seed_demo
    from firstcall.settings import Settings

    if seed not in SEEDS:
        raise typer.BadParameter(f"seed must be one of {SEEDS}")
    try:
        day = load_script(script or DEFAULT_SCRIPT)
        rows = load_jsonl(GOLD_DIR / f"seed-{seed}" / "messages.jsonl")
        if company is not None:
            result = replay(_sessions(), company, day, rows, seed)
        else:
            with throwaway_database(Settings().database_url) as sessions:
                seed_demo(sessions, demo_timing=True)
                result = replay(sessions, "larkspur", day, rows, seed)
    except (OSError, ValueError) as error:
        raise typer.BadParameter(str(error)) from error
    typer.echo(json.dumps(result, indent=2, sort_keys=True))


@app.command("rotate-secret")
def rotate_secret(slug: str) -> None:
    """Issue a new form key or password for a source. It is shown once."""
    from firstcall.seed import set_secret

    typer.echo(set_secret(_sessions(), slug))


@app.command()
def worker(
    until_idle: bool = typer.Option(False, help="Stop when the queue is empty."),
    kind: str = typer.Option("", help="transcribe: run only voice memo transcription"),
) -> None:
    """Process stored messages and read notes, or with --kind transcribe, transcribe voice
    memos."""
    from firstcall.outbound.dispatch import Outbound
    from firstcall.pipeline.worker import TRANSCRIBER, forget, model_reader, transcribe_work, work
    from firstcall.runtime import SystemClock
    from firstcall.settings import Settings

    sessions, clock, settings = _sessions(), SystemClock(), Settings()
    if kind == "transcribe":
        from firstcall.voice.transcribe import CannotTranscribeError, from_settings

        forget(sessions, TRANSCRIBER)
        try:
            transcriber = from_settings(settings)
        except CannotTranscribeError as error:
            typer.echo(str(error), err=True)
            raise typer.Exit(1) from error
        transcribe_work(sessions, clock, settings, transcriber, until_idle)
        return
    if kind:
        raise typer.BadParameter("--kind is transcribe, or left out for the main worker")
    forget(sessions, "worker")
    reader = model_reader(sessions, clock, settings)
    outbound = Outbound.from_settings(sessions, clock, settings)
    work(sessions, clock, settings, until_idle=until_idle, reader=reader, outbound=outbound)


@app.command()
def scheduler() -> None:
    """Run `tick` every 30 seconds."""
    from firstcall.outbound.dispatch import Outbound
    from firstcall.pipeline.worker import forget, model_reader, schedule
    from firstcall.runtime import SystemClock
    from firstcall.settings import Settings

    sessions, clock, settings = _sessions(), SystemClock(), Settings()
    forget(sessions, "scheduler")
    outbound = Outbound.from_settings(sessions, clock, settings)
    schedule(sessions, clock, settings, model_reader(sessions, clock, settings), outbound)


@app.command()
def tick() -> None:
    """One scheduler pass: expire memos waiting too long, reap expired jobs, reread
    rules-path messages and waiting notes, run the follow-up job, escalate and send due
    alerts. Expiry comes first, so a failing or slow reread never keeps stale audio."""
    from firstcall.outbound.dispatch import Outbound
    from firstcall.pipeline.worker import alert_tick, expire_tick, followup_tick, model_reader
    from firstcall.pipeline.worker import tick as run_tick
    from firstcall.runtime import SystemClock
    from firstcall.settings import Settings

    sessions, clock, settings = _sessions(), SystemClock(), Settings()
    expired = expire_tick(sessions, clock)
    outbound = Outbound.from_settings(sessions, clock, settings)
    reader = model_reader(sessions, clock, settings)
    typer.echo(
        expired
        | run_tick(sessions, clock, settings, reader)
        | followup_tick(sessions, clock)
        | alert_tick(sessions, clock, outbound)
    )


@app.command()
def health(kind: str = typer.Argument(..., help="worker, transcriber or scheduler")) -> None:
    """Exit 0 when this host's process beat in the last 60 seconds."""
    from firstcall.pipeline.worker import healthy

    raise typer.Exit(0 if healthy(_sessions(), kind) else 1)


MODES = ("rules", "replay", "record", "live")
MAX_RUN_BUDGET = 10.0


def _paid_key(mode: str) -> str:
    """The key a paid eval mode calls the model with. The kill switch stops a paid eval
    before it starts, as it stops the product's calls; the eval gateways are built here, not
    from the settings, so nothing else would."""
    from firstcall.settings import Settings

    settings = Settings()
    if settings.model_off:
        raise typer.BadParameter(
            f"--mode {mode} calls the model, and FIRSTCALL_MODEL_OFF turns it off; replay "
            "needs no call"
        )
    key = settings.model_key.get_secret_value()
    if not key:
        raise typer.BadParameter(
            f"--mode {mode} needs FIRSTCALL_MODEL_KEY; load it with `set -a; . ./.env; set +a`"
        )
    return key


@app.command("eval")
def eval_command(
    seed: int = typer.Option(..., help="7 (tune), 11 (held out) or 13 (confirm, once)"),
    date: str = typer.Option("", help="The report date, YYYY-MM-DD; today when empty"),
    mode: str = typer.Option(
        "rules", help="rules (no model), replay (recorded answers), record or live (paid)"
    ),
    budget: float = typer.Option(1.0, help="Most this run may spend, in US dollars (<= $10)"),
    model: str = typer.Option("claude-haiku-5-5", help="The model, for every mode but rules"),
) -> None:
    """Run an eval and write its reports under evals/reports/.

    rules writes <date>-rules-seed-<N>; the model modes write <date>-model-seed-<N> for
    seeds 7 and 11 and <date>-confirm-seed-13 for the confirm run. record spends money: it
    records every answer first, then writes the report from the recordings. A paid mode reads
    the key from FIRSTCALL_MODEL_KEY; load it from .env with `set -a; . ./.env; set +a`."""
    from dataclasses import replace
    from datetime import UTC, datetime
    from decimal import Decimal

    from firstcall.settings import Settings

    if mode not in MODES:
        raise typer.BadParameter(f"mode must be one of {MODES}")
    day = date or datetime.now(UTC).date().isoformat()
    settings = Settings()
    if mode == "rules":
        from firstcall.evaluation.report import write
        from firstcall.evaluation.run import evaluate

        for path in write(evaluate(seed, settings.database_url), day):
            typer.echo(f"wrote {path}")
        return

    from firstcall.evaluation.model_eval import (
        CONFIRM_SEED,
        ModelRun,
        evaluate_confirm,
        evaluate_models,
        record,
    )
    from firstcall.evaluation.model_report import write_confirm, write_model
    from firstcall.evaluation.run import FIELD_METHODS, REPO_ROOT, field_methods_frozen
    from firstcall.pipeline.model_read import load_field_methods

    key = _paid_key(mode) if mode in ("record", "live") else ""
    if budget > MAX_RUN_BUDGET:
        raise typer.BadParameter(f"--budget is at most ${MAX_RUN_BUDGET:.0f} for one run")
    if seed == CONFIRM_SEED and not field_methods_frozen(FIELD_METHODS, REPO_ROOT):
        raise typer.BadParameter("seed 13 runs only after config/field_methods.yaml is committed")
    run = ModelRun(mode=mode, model=model, budget_usd=Decimal(str(budget)), key=key)
    url = settings.database_url
    if mode == "record":
        spent = record(seed, url, run)
        typer.echo(f"recorded seed {seed}: ${spent:.4f} spent of ${budget:.2f}")
        run = replace(run, mode="replay")
    if seed == CONFIRM_SEED:
        paths = write_confirm(evaluate_confirm(seed, url, run, load_field_methods()), day)
    else:
        paths = write_model(evaluate_models(seed, url, run), day)
    for path in paths:
        typer.echo(f"wrote {path}")


MAX_INDUSTRY_BUDGET = 0.25


@app.command("record-industry")
def record_industry_command(
    industry: str = typer.Option(..., help="A pack in config/industries, e.g. saas"),
    budget: float = typer.Option(0.10, help="Most this run may spend, in US dollars (<= $0.25)"),
    model: str = typer.Option("claude-haiku-5-5", help="The model the beta reads with"),
) -> None:
    """Record the model's answer to every made-up message of an industry pack, so the demo's
    cards for it replay at no cost. It spends money: the key comes from FIRSTCALL_MODEL_KEY;
    load it from .env with `set -a; . ./.env; set +a`. A rerun pays only for what is missing."""
    from decimal import Decimal

    from firstcall.corpus.industries import load_industries
    from firstcall.evaluation.model_eval import ModelRun, record_industry
    from firstcall.settings import Settings

    if industry not in load_industries():
        raise typer.BadParameter(f"no pack named {industry} in config/industries")
    if budget > MAX_INDUSTRY_BUDGET:
        raise typer.BadParameter(f"--budget is at most ${MAX_INDUSTRY_BUDGET:.2f} for one pack")
    run = ModelRun(
        mode="record", model=model, budget_usd=Decimal(str(budget)), key=_paid_key("record")
    )
    spent = record_industry(industry, Settings().database_url, run)
    typer.echo(f"recorded {industry}: ${spent:.4f} spent of ${budget:.2f}")


@app.command("eval-notes")
def eval_notes_command(
    seed: int = typer.Option(7, help="7 (tune) or 11 (held out, once, frozen prompt)"),
    date: str = typer.Option("", help="The report date, YYYY-MM-DD; today when empty"),
    mode: str = typer.Option("replay", help="replay (recorded answers) or record (paid)"),
    budget: float = typer.Option(0.10, help="Most this run may spend, in US dollars"),
    limit: int = typer.Option(0, help="Read only the first N scripts (0 reads all 150)"),
    model: str = typer.Option("claude-haiku-5-5", help="The model"),
    unit: bool = typer.Option(False, help="Read the five fixed F31 notes instead of a seed"),
) -> None:
    """Run the note eval and write evals/reports/<date>-notes-seed-<N>. record spends money:
    it records every answer, then writes the report from the recordings in replay mode. It
    reads the key from FIRSTCALL_MODEL_KEY; load it with `set -a; . ./.env; set +a`."""
    from datetime import UTC, datetime
    from decimal import Decimal

    from firstcall.evaluation.note_eval import (
        IncompleteRecordingError,
        NoteRun,
        evaluate_notes,
        record_and_report,
        write_notes,
        write_record_pass,
    )
    from firstcall.settings import Settings

    if mode not in ("replay", "record"):
        raise typer.BadParameter("mode must be replay or record")
    if budget > MAX_RUN_BUDGET:
        raise typer.BadParameter(f"--budget is at most ${MAX_RUN_BUDGET:.0f} for one run")
    settings = Settings()
    key = _paid_key(mode) if mode == "record" else ""
    run = NoteRun(mode=mode, model=model, budget_usd=Decimal(str(budget)), key=key)
    url = settings.database_url
    if unit:
        from firstcall.evaluation.note_eval import read_unit_notes

        for note_id, kinds in read_unit_notes(url, run).items():
            typer.echo(f"{note_id}: {', '.join(kinds) or 'no suggestion'}")
        return
    day = date or datetime.now(UTC).date().isoformat()
    if mode == "record":

        def keep(paid: dict[str, Any]) -> None:
            path = write_record_pass(paid, seed, day)
            typer.echo(
                f"recorded seed {seed}: {paid['calls']} calls ({paid['failed']} failed), "
                f"${paid['ledger_usd']} on the ledger; wrote {path}"
            )

        try:
            report = record_and_report(seed, url, run, limit or None, on_recorded=keep)
        except IncompleteRecordingError as error:
            typer.echo(str(error), err=True)
            raise typer.Exit(1) from error
    else:
        report = evaluate_notes(seed, url, run, limit or None)
    for path in write_notes(report, day):
        typer.echo(f"wrote {path}")


@app.command("eval-voice")
def eval_voice_command(
    size: str = typer.Option(..., help="tiny.en, base.en or small.en"),
    condition: str = typer.Option(..., help="clean or degraded"),
    mode: str = typer.Option("replay", help="replay (recorded answers) or record (paid)"),
    budget: float = typer.Option(0.10, help="Most this run's reads may spend, in US dollars"),
    model: str = typer.Option("claude-haiku-5-5", help="The model that reads the transcripts"),
    seed: int = typer.Option(11, help="11, the voice gold; any other seed needs --clips"),
    clips: str = typer.Option("", help="Rendered clips: seed-N/ and MANIFEST.json (gold if empty)"),
    out: str = typer.Option("", help="Where transcripts and run files go (evals/voice if empty)"),
    recordings: str = typer.Option("", help="Recorded answers (evals/recordings if empty)"),
    models: str | None = typer.Option(
        None, help="Where the Whisper model downloads to (FIRSTCALL_WHISPER_MODELS if not given)"
    ),
    transcribe_only: bool = typer.Option(False, help="Transcribe, then stop: no reads, no key"),
) -> None:
    """One pair of the voice eval: transcribe every clip of a condition with one Whisper size,
    once, then read each transcript and print the notes floors. record spends money; it reads
    the key from FIRSTCALL_MODEL_KEY (`set -a; . ./.env; set +a`). Transcribing needs
    faster-whisper: `uv sync --group voice`, or the voice image. `eval-voice-report` writes
    the report."""
    from decimal import Decimal

    from firstcall.corpus.voice import CONDITIONS, VOICE_DIR, VOICE_SEED
    from firstcall.evaluation.note_eval import RECORDINGS, IncompleteRecordingError, NoteRun
    from firstcall.evaluation.voice_eval import (
        VOICE_RUNS,
        ClipFailedError,
        Clips,
        TranscribedError,
        compute,
        evaluate_pair,
        local_transcriber,
        machine,
        record_pair,
        transcribe_pair,
        transcribed,
        transcripts_path,
        whisper_size,
    )
    from firstcall.settings import Settings
    from firstcall.voice.transcribe import CannotTranscribeError

    try:
        chosen = whisper_size(size)
    except ValueError as error:
        raise typer.BadParameter(str(error)) from error
    if condition not in CONDITIONS:
        raise typer.BadParameter(f"condition must be one of {CONDITIONS}")
    if mode not in ("replay", "record"):
        raise typer.BadParameter("mode must be replay or record")
    if budget > MAX_RUN_BUDGET:
        raise typer.BadParameter(f"--budget is at most ${MAX_RUN_BUDGET:.0f} for one run")
    source = Clips(Path(clips) if clips else VOICE_DIR, seed)
    folder = Path(out) if out else VOICE_RUNS
    gold = seed == VOICE_SEED and source.root.resolve() == VOICE_DIR.resolve()
    if folder.resolve() == VOICE_RUNS.resolve() and not gold:
        raise typer.BadParameter("evals/voice holds the voice gold's runs only; pass --out")
    key = _paid_key(mode) if mode == "record" and not transcribe_only else ""

    path = transcripts_path(folder, chosen, condition)
    try:
        done = transcribed(folder, chosen, condition)
    except TranscribedError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error
    if done:
        typer.echo(f"using {path}: each pair is transcribed once")
    else:
        try:
            transcriber = local_transcriber(chosen, models)
            rows = transcribe_pair(source, chosen, condition, folder, transcriber)
        except (CannotTranscribeError, ClipFailedError) as error:
            typer.echo(str(error), err=True)
            raise typer.Exit(1) from error
        timing = compute(source.rows(condition), rows)
        typer.echo(
            f"transcribed {timing['clips']} clips, {timing['audio_seconds']} s of audio, in "
            f"{timing['compute_seconds']} s: {timing['per_minute']} compute s per audio minute "
            f"on {machine()}; wrote {path}"
        )
    if transcribe_only:
        return

    run = NoteRun(mode=mode, model=model, budget_usd=Decimal(str(budget)), key=key,
                  recordings=Path(recordings) if recordings else RECORDINGS)  # fmt: skip
    url = Settings().database_url
    if mode == "record":
        try:
            result = record_pair(source, chosen, condition, url, run, folder)
        except IncompleteRecordingError as error:
            typer.echo(str(error), err=True)
            raise typer.Exit(1) from error
    else:
        result = evaluate_pair(source, chosen, condition, url, run, folder)
    whole, wer = result["score"]["all"], result["wer"]
    typer.echo(
        f"{chosen} {condition}: {sum(bool(r['met']) for r in whole['floors'])} of "
        f"{len(whole['floors'])} floors met; WER {wer['wer']} ({wer['errors']} of "
        f"{wer['words']} words); {len(result['not_transcribed'])} not transcribed; "
        f"{whole['unreadable']} unreadable; {result['calls']['calls']} reads"
    )
    for row in [*whole["floors"], whole["strict"]]:
        met = {True: "met", False: "MISSED", None: ""}[row["met"]]
        typer.echo(f"  {row['measure']} {row['floor']}: {row['value']} {met}".rstrip())


@app.command("eval-voice-report")
def eval_voice_report_command(
    date: str = typer.Option("", help="The report date, YYYY-MM-DD; today when empty"),
    model: str = typer.Option("claude-haiku-5-5", help="The model that read the transcripts"),
) -> None:
    """Write evals/reports/<date>-voice-seed-11 in replay mode, with no Whisper and no key,
    from the committed transcripts, recorded answers, record passes and Atlas timing, and
    apply ADR-005's pick rule. Every pair must be in and complete."""
    from datetime import UTC, datetime

    from firstcall.evaluation.voice_eval import evaluate_voice, write_voice
    from firstcall.settings import Settings

    day = date or datetime.now(UTC).date().isoformat()
    try:
        report = evaluate_voice(Settings().database_url, model)
        paths = write_voice(report, day)
    except ValueError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error
    for path in paths:
        typer.echo(f"wrote {path}")
    typer.echo(f"pick: {report['pick']['size']} ({report['pick']['rule']})")


user_app = typer.Typer(no_args_is_help=True, help="Users and passwords.")
app.add_typer(user_app, name="user")


def _one_org(session: Session) -> Any:
    from sqlalchemy import select

    from firstcall.db import Org, outside_sandboxes

    orgs = list(session.scalars(select(Org).where(outside_sandboxes(Org.id))))
    if len(orgs) != 1:
        raise typer.BadParameter("these commands expect exactly one org; run `firstcall seed`")
    return orgs[0]


@user_app.command("add")
def user_add(
    email: str,
    name: str = typer.Option(..., help="The name the board shows"),
    role: Annotated[
        list[str] | None, typer.Option(help="An org role: monitor or admin; repeatable")
    ] = None,
    team: Annotated[
        list[str] | None, typer.Option(help="slug=salesperson or slug=team_lead; repeatable")
    ] = None,
) -> None:
    """Add a user with no password. Set one with `firstcall user password`."""
    from sqlalchemy import select

    from firstcall.board import accounts
    from firstcall.db import Team
    from firstcall.runtime import SystemClock

    with _sessions().begin() as session:
        org = _one_org(session)
        slugs = {t.slug: t.id for t in session.scalars(select(Team).where(Team.org_id == org.id))}
        wanted = {}
        for entry in team or []:
            slug, sep, team_role = entry.partition("=")
            if not sep:
                raise typer.BadParameter(f"--team takes slug=role, not {entry}")
            if slug not in slugs:
                raise typer.BadParameter(f"no team {slug}")
            wanted[slugs[slug]] = team_role
        try:
            user = accounts.create_user(session, org.id, email, name, role or [])
            accounts.set_memberships(session, user, wanted, SystemClock())
        except accounts.AccountError as error:
            raise typer.BadParameter(str(error)) from error
        typer.echo(f"added {user.email}")


@user_app.command("password")
def user_password(email: str) -> None:
    """Set a user's password. It is typed at a prompt, never passed as an argument."""
    from sqlalchemy import select

    from firstcall.board import accounts
    from firstcall.db import User

    with _sessions().begin() as session:
        org = _one_org(session)
        address = accounts.normal_email(email)
        user = session.scalar(select(User).where(User.org_id == org.id, User.email == address))
        if user is None:
            raise typer.BadParameter(f"no user {address}")
        password = typer.prompt("New password", hide_input=True, confirmation_prompt=True)
        try:
            accounts.set_password(session, user, password)
        except accounts.AccountError as error:
            raise typer.BadParameter(str(error)) from error
        typer.echo(f"password set for {user.email}")


corpus_app = typer.Typer(no_args_is_help=True, help="The synthetic corpus.")
app.add_typer(corpus_app, name="corpus")


@corpus_app.command("generate")
def corpus_generate(seed: int = typer.Option(..., help="7, 11 or 13")) -> None:
    """Write evals/gold/seed-N and record its hashes in the manifest."""
    from firstcall.corpus.generate import SEEDS, write_seed
    from firstcall.corpus.manifest import record_seed

    if seed not in SEEDS:
        raise typer.BadParameter(f"seed must be one of {SEEDS}")
    hashes = write_seed(seed)
    record_seed(seed, hashes)
    for name, digest in hashes.items():
        typer.echo(f"seed {seed} {name} {digest}")


@corpus_app.command("notes")
def corpus_notes(seed: int = typer.Option(..., help="7 or 11")) -> None:
    """Write evals/gold/notes/seed-N and record its hashes in the notes manifest."""
    from firstcall.corpus.notes import NOTE_SEEDS, record_notes_seed, write_notes

    if seed not in NOTE_SEEDS:
        raise typer.BadParameter(f"seed must be one of {NOTE_SEEDS}")
    hashes = write_notes(seed)
    record_notes_seed(seed, hashes)
    for name, digest in hashes.items():
        typer.echo(f"notes seed {seed} {name} {digest}")


@corpus_app.command("voice")
def corpus_voice(
    piper: str = typer.Option(
        "piper", help="How to run Piper, e.g. 'uvx --from piper-tts==1.8.0 piper'"
    ),
    models: str = typer.Option(..., help="A folder holding each voice's .onnx and .onnx.json"),
) -> None:
    """Render evals/gold/voice/seed-11 and write the voice manifest. Piper is GPL-3.0, so it
    runs as its own program and is never a project dependency."""
    import shlex

    from firstcall.corpus.voice import render_voice

    hashes = render_voice(shlex.split(piper), Path(models))
    typer.echo(f"voice gold: {len(hashes)} files")


if __name__ == "__main__":
    app()
