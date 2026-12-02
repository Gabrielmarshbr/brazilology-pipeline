"""Configuração compartilhada: identidade do canal, chaves e pastas."""
from __future__ import annotations

import os
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


@dataclass
class Channel:
    path: Path
    data: dict

    def __getitem__(self, key):
        return self.data[key]

    def get(self, key, default=None):
        return self.data.get(key, default)

    @property
    def pronunciation(self) -> dict[str, str]:
        p = self.path.parent / "pronunciation.yaml"
        if p.exists():
            return yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        return {}


def load_channel(path: str | Path | None = None) -> Channel:
    p = Path(path) if path else ROOT / "channel" / "brazilology.yaml"
    return Channel(p, yaml.safe_load(p.read_text(encoding="utf-8")))


def env(name: str, default: str | None = None, required: bool = False) -> str | None:
    value = os.getenv(name, default)
    if required and not value:
        raise SystemExit(
            f"Falta a variável {name} no arquivo .env (veja .env.example)."
        )
    return value


def slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return text[:60] or "video"


def video_dir(slug: str) -> Path:
    d = ROOT / "videos" / slug
    d.mkdir(parents=True, exist_ok=True)
    return d
