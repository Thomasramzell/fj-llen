"""Where raw and processed data live. Everything under data/ is git-ignored."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class DataPaths:
    root: Path

    @classmethod
    def resolve(cls, override: str | None = None) -> DataPaths:
        root = override or os.environ.get("FJALLEN_DATA_DIR") or REPO_ROOT / "data"
        return cls(Path(root).resolve())

    @property
    def raw(self) -> Path:
        return self.root / "raw"

    @property
    def dtm(self) -> Path:
        return self.raw / "lantmateriet" / "dtm"

    @property
    def ortho(self) -> Path:
        return self.raw / "lantmateriet" / "ortho"

    @property
    def osm(self) -> Path:
        return self.raw / "osm"

    @property
    def raw_manifest(self) -> Path:
        return self.raw / "manifest.json"

    @property
    def build(self) -> Path:
        return self.root / "build"
