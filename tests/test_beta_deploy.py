from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

import pytest
import yaml

from firstcall.api import create_app
from firstcall.model.recordings import TASK_PREFIXES, Recordings
from firstcall.settings import Settings

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = "https://firstcall.example.com"


def test_hosted_beta_uses_only_the_inbox_backend() -> None:
    services = yaml.safe_load((ROOT / "compose.prod.yaml").read_text())["services"]
    app_services = {"api", "worker", "scheduler"}
    assert app_services <= services.keys()
    for name, service in services.items():
        environment = service.get("environment", {})
        if name in app_services or "FIRSTCALL_EMAIL_BACKEND" in environment:
            assert environment.get("FIRSTCALL_EMAIL_BACKEND") == "inbox", name


def test_beta_model_recordings_are_available_to_the_app_image() -> None:
    example = dict(
        line.split("=", 1) for line in (ROOT / ".env.beta.example").read_text().splitlines()
    )
    model = example["FIRSTCALL_MODEL_NAME"]
    folder = Path(Settings().model_recordings)
    recordings = Recordings(folder)
    paths = [recordings.path(model)]
    paths.extend(recordings.for_task(task).path(model) for task in TASK_PREFIXES)
    rules = [
        line.strip().strip("/")
        for line in (ROOT / ".dockerignore").read_text().splitlines()
        if line.strip() and not line.startswith("#")
    ]
    for path in paths:
        assert (ROOT / path).is_file()
        excluded = True
        for rule in rules:
            pattern = rule.removeprefix("!")
            if any(fnmatchcase(part.as_posix(), pattern) for part in (path, *path.parents)):
                excluded = not rule.startswith("!")
        assert not excluded, path
    assert f"COPY {folder} ./{folder}" in (ROOT / "Dockerfile").read_text().splitlines()


@pytest.mark.parametrize(
    ("proxy_settings", "variable"),
    [
        ({"trust_proxy": False}, "FIRSTCALL_TRUST_PROXY"),
        ({"trust_proxy": True, "trusted_hops": 0}, "FIRSTCALL_TRUSTED_HOPS"),
        ({"trust_proxy": True, "trusted_hops": -1}, "FIRSTCALL_TRUSTED_HOPS"),
    ],
)
def test_beta_api_refuses_invalid_proxy_settings_before_opening_the_database(
    proxy_settings: dict[str, Any], variable: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def unexpected_engine(_url: str) -> None:
        pytest.fail("Proxy settings must be checked before making the database engine")

    monkeypatch.setattr("firstcall.api.make_engine", unexpected_engine)
    settings = Settings(env="beta", base_url=ORIGIN, **proxy_settings)
    with pytest.raises(ValueError, match=variable):
        create_app(settings)


@pytest.mark.parametrize("key", ["", "  "])
def test_live_beta_requires_a_nonblank_model_key(key: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FIRSTCALL_MODEL_KEY", key)
    with pytest.raises(ValueError, match="FIRSTCALL_MODEL_KEY"):
        Settings(env="beta", base_url=ORIGIN, model_mode="live", model_off=False)


def test_disabled_beta_model_can_start_without_a_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FIRSTCALL_MODEL_KEY", "")
    assert Settings(env="beta", base_url=ORIGIN, model_mode="live", model_off=True).model_off


def test_settings_error_omits_supplied_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FIRSTCALL_MODEL_KEY", "private-value")
    with pytest.raises(ValueError, match="FIRSTCALL_BASE_URL") as error:
        Settings(env="beta", base_url="http://firstcall.example.com")
    assert "private-value" not in str(error.value)
