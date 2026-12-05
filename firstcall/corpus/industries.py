"""Industry packs: the demo companies a visitor can pick, one per file in config/industries.

A pack is a world (the company, its teams and their items, its agents and sources) plus the
words the demo uses for an item, several items and the person writing in. A pack's world is
either written inline or named by a path relative to the pack file.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from pathlib import Path

import yaml

from firstcall.corpus.world import World, load_world

INDUSTRIES_DIR = Path(__file__).resolve().parents[2] / "config" / "industries"
DEFAULT_INDUSTRY = "home"
VOCABULARY = frozenset({"item", "items", "person"})


@dataclass(frozen=True)
class Industry:
    slug: str
    label: str
    vocabulary: dict[str, str]
    world: World


def load_industry(path: Path) -> tuple[int, Industry]:
    raw = yaml.safe_load(path.read_text())
    vocabulary = {str(k): str(v) for k, v in raw["vocabulary"].items()}
    if set(vocabulary) != VOCABULARY:
        raise ValueError(f"{path.name}: vocabulary needs exactly {sorted(VOCABULARY)}")
    world = raw["world"]
    loaded = load_world(path.parent / world) if isinstance(world, str) else World(world)
    return int(raw["order"]), Industry(path.stem, str(raw["label"]), vocabulary, loaded)


@cache
def load_industries(folder: Path = INDUSTRIES_DIR) -> dict[str, Industry]:
    """Every pack by slug, in the order the picker shows them."""
    packs = sorted((load_industry(path) for path in folder.glob("*.yaml")), key=lambda p: p[0])
    return {pack.slug: pack for _, pack in packs}
