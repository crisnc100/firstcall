"""Process settings, read from FIRSTCALL_* environment variables."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal
from urllib.parse import urlsplit

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LOCAL_BASE_URL = "http://localhost:8020"
LOCAL_DATABASE_URL = (
    "postgresql+psycopg://firstcall:firstcall@127.0.0.1:57432/firstcall"  # pragma: allowlist secret
)
# The Whisper sizes ADR-005 names as candidates, smallest first.
WhisperSize = Literal["tiny.en", "base.en", "small.en"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="FIRSTCALL_", extra="ignore", hide_input_in_errors=True
    )

    env: Literal["local", "test", "beta"] = "local"
    database_url: str = LOCAL_DATABASE_URL
    failpoint: str = ""
    # X-Forwarded-For is attacker-controlled unless a trusted proxy sets it.
    trust_proxy: bool = False
    # How many proxies in front of the api append to X-Forwarded-For. The client address is
    # that many entries from the right; entries further left are whatever the client sent.
    trusted_hops: int = 1
    job_lease_seconds: int = 60
    max_attempts: int = 5
    source_rate_per_minute: int = 60
    ip_rate_per_minute: int = 30
    form_max_bytes: int = 1_000_000
    email_max_bytes: int = 10_000_000
    # The model read. Offline makes no model calls; every message takes the rules path.
    model_mode: Literal["replay", "record", "live", "offline"] = "offline"
    model_name: str = ""
    model_key: SecretStr = SecretStr("")
    # The kill switch, FIRSTCALL_MODEL_OFF=1: no model call is made while it is set.
    model_off: bool = False
    # Beta has a fixed site cap. This controls spend per org and day outside beta.
    model_daily_cap_usd: Decimal = Decimal("1.00")
    model_timeout_seconds: float = 8.0
    model_max_output_tokens: int = 400
    model_recordings: str = "evals/recordings"
    # Voice memos (ADR-005). local runs faster-whisper in the transcriber; replay reads
    # recorded transcripts, for tests and the page test.
    transcribe_mode: Literal["local", "replay"] = "local"
    whisper_size: WhisperSize = "small.en"
    # Where the Whisper model downloads to and stays; empty is Hugging Face's own cache.
    whisper_models: str = ""
    voice_transcripts: str = "evals/recordings/voice-transcripts.jsonl"
    session_days: int = 7
    signin_rate_per_minute: int = 10
    # Alerts. The inbox backend keeps email in the app; smtp sends to a mail server, which is
    # Mailpit locally.
    email_backend: Literal["smtp", "inbox"] = "inbox"
    smtp_host: str = "127.0.0.1"
    smtp_port: int = 1025
    email_from: str = "Firstcall <alerts@firstcall.localhost>"
    digest_seconds: int = 60
    # A digest that fails waits digest_seconds x 2 after the first failure, doubling after
    # each one after that, and after this many retries its alerts are marked failed.
    email_retries: int = 3
    # Links in alerts point here: the address people open the board at.
    base_url: str = LOCAL_BASE_URL
    # Web push. With no private key, push is off and email still goes out.
    vapid_private_key: SecretStr = SecretStr("")
    vapid_public_key: str = ""
    vapid_subject: str = "mailto:alerts@firstcall.localhost"
    push_retries: int = 3
    # The push services browsers hand out endpoints on. A leading "." matches subdomains.
    push_hosts: list[str] = [
        "fcm.googleapis.com",
        "updates.push.services.mozilla.com",
        "web.push.apple.com",
        ".notify.windows.com",
        # Chrome's Beta, Dev and Canary channels subscribe here rather than at FCM.
        "jmt17.google.com",
    ]
    # Plain-http push endpoints, for the fake push service in tests and compose only.
    push_allow_http: bool = False

    @property
    def beta_origin(self) -> str:
        url = urlsplit(self.base_url)
        port = url.port
        authority = (
            url.netloc.lower()
            if port not in (None, 443)
            else url.netloc.lower().removesuffix(":443")
        )
        return f"https://{authority}"

    @model_validator(mode="after")
    def _validate_beta(self) -> Settings:
        if self.env == "beta" and self.failpoint:
            raise ValueError("FIRSTCALL_FAILPOINT is refused when FIRSTCALL_ENV=beta")
        if self.env == "beta" and self.push_allow_http:
            raise ValueError("FIRSTCALL_PUSH_ALLOW_HTTP is refused when FIRSTCALL_ENV=beta")
        if self.env == "beta":
            url = urlsplit(self.base_url)
            if url.scheme != "https" or not url.hostname or url.username is not None:
                raise ValueError(
                    "set FIRSTCALL_BASE_URL to the board's public HTTPS address in beta"
                )
            _ = url.port
            if (
                self.model_mode == "live"
                and not self.model_off
                and not self.model_key.get_secret_value().strip()
            ):
                raise ValueError("set FIRSTCALL_MODEL_KEY for the live model in beta")
        return self
