from __future__ import annotations

import datetime as dt
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
CACHE = ROOT / ".cache"
DATA = ROOT / "data"
OUT = ROOT / "out"

WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def load_config(path: Path | None = None) -> dict:
    with open(path or ROOT / "config.yaml") as f:
        return yaml.safe_load(f)


def hex_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return tuple(int(h[i : i + 2], 16) for i in (0, 2, 4))


def now_local(cfg: dict) -> dt.datetime:
    return dt.datetime.now(ZoneInfo(cfg["schedule"]["timezone"]))


def theme_key_for(cfg: dict, when: dt.datetime | None = None) -> str:
    when = when or now_local(cfg)
    return WEEKDAYS[when.weekday()]


def theme_by_name(cfg: dict, name: str) -> dict:
    for key, t in cfg["themes"].items():
        if name.lower() in (key, t["name"].lower()):
            return t
    raise KeyError(f"unknown theme {name!r}")


def current_slot(cfg: dict, when: dt.datetime | None = None) -> dict:
    """The schedule slot closest to `when` (so a run fired at 11:58 or 12:07 maps to the 12:00 slot)."""
    when = when or now_local(cfg)
    minutes = when.hour * 60 + when.minute

    def dist(slot):
        h, m = map(int, slot["time"].split(":"))
        return abs(h * 60 + m - minutes)

    return min(cfg["schedule"]["slots"], key=dist)


LEVELS = ("easy", "medium", "hard")


def normalize_level(level: str | None) -> str:
    level = (level or "medium").lower()
    return {"normal": "medium"}.get(level, level)


def slot_index(cfg: dict, when: dt.datetime | None = None) -> int:
    when = when or now_local(cfg)
    return cfg["schedule"]["slots"].index(current_slot(cfg, when))


def format_for(cfg: dict, when: dt.datetime | None = None) -> str:
    """classic | text | flags | letters for the slot closest to `when` (alternates day by day)."""
    when = when or now_local(cfg)
    fmts = cfg["schedule"]["slots"][slot_index(cfg, when)].get("formats", ["classic"])
    return fmts[when.date().toordinal() % len(fmts)]


def level_for(cfg: dict, when: dt.datetime | None = None) -> str:
    """Level for a classic quiz: rotates through cfg['levels'] from one classic post to the next."""
    when = when or now_local(cfg)
    fmts = cfg["schedule"]["slots"][slot_index(cfg, when)].get("formats", ["classic"])
    levels = cfg.get("levels", list(LEVELS))
    return levels[(when.date().toordinal() // len(fmts)) % len(levels)]
