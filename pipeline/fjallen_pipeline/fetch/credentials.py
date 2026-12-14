"""Lantmäteriet credentials for authenticated STAC downloads.

Credentials are read from the environment (LM_USERNAME / LM_PASSWORD) or from
a `.env` file at the repository root. The `.env` file is git-ignored and must
never be committed.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from ..paths import REPO_ROOT

DEFAULT_ENV_FILE = REPO_ROOT / ".env"


class MissingCredentialsError(RuntimeError):
    pass


@dataclass(frozen=True)
class Credentials:
    username: str
    password: str

    def __repr__(self) -> str:  # never print the password
        return f"Credentials(username={self.username!r}, password=***)"


def _parse_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def load_credentials(env_file: Path = DEFAULT_ENV_FILE) -> Credentials:
    values = _parse_env_file(env_file) if env_file.exists() else {}
    username = os.environ.get("LM_USERNAME") or values.get("LM_USERNAME")
    password = os.environ.get("LM_PASSWORD") or values.get("LM_PASSWORD")
    if not username or not password:
        raise MissingCredentialsError(
            "Lantmäteriet credentials not found. Create a .env file at the repository "
            "root with LM_USERNAME=... and LM_PASSWORD=... (your Geotorget login), "
            "or set them as environment variables. See README.md."
        )
    return Credentials(username, password)
