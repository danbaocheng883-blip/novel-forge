from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


DEFAULT_MODEL = "/Users/shanbaocheng/offline-llm/models/Qwen3-8B-4bit"
DEFAULT_DATA = Path.home() / ".novel-forge"


@dataclass
class Config:
    model_path: str = DEFAULT_MODEL
    data_dir: Path = field(default_factory=lambda: DEFAULT_DATA)
    context_chars: int = 3500
    max_new_tokens: int = 900
    temperature: float = 0.7
    top_p: float = 0.9
    chunk_size: int = 9000
    chunk_overlap: int = 600

    @property
    def db_path(self) -> Path:
        return self.data_dir / "novel_forge.sqlite3"

    @property
    def export_dir(self) -> Path:
        return self.data_dir / "exports"

    @classmethod
    def from_env(cls) -> "Config":
        cfg = cls()
        if os.getenv("NOVEL_FORGE_MODEL"):
            cfg.model_path = os.environ["NOVEL_FORGE_MODEL"]
        if os.getenv("NOVEL_FORGE_DATA"):
            cfg.data_dir = Path(os.environ["NOVEL_FORGE_DATA"])
        return cfg

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.export_dir.mkdir(parents=True, exist_ok=True)
