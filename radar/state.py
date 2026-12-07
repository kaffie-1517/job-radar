"""Small JSON files in state/ that are committed back by the workflow."""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"


def load(name: str, default):
    p = STATE / name
    if p.exists():
        try:
            return json.loads(p.read_text())
        except Exception:
            return default
    return default


def save(name: str, data) -> None:
    STATE.mkdir(exist_ok=True)
    (STATE / name).write_text(json.dumps(data, indent=1, ensure_ascii=False, sort_keys=True))


def fresh(entry: dict, days: int) -> bool:
    try:
        return date.fromisoformat(entry.get("checked", "")) > date.today() - timedelta(days=days)
    except Exception:
        return False


def prune_seen(seen: dict, days: int = 75) -> dict:
    cut = (date.today() - timedelta(days=days)).isoformat()
    return {k: v for k, v in seen.items() if v >= cut}


def profiles_path():
    """config/profiles.yaml (private, git-ignored), or the public example if it's missing."""
    from pathlib import Path
    cfg = Path(__file__).resolve().parent.parent / "config"
    p = cfg / "profiles.yaml"
    return p if p.exists() else cfg / "profiles.example.yaml"


def load_profiles() -> dict:
    """profiles.yaml, with each person's summary and keywords as edited in the app (state/profiles_local.json)."""
    import yaml
    cfg = yaml.safe_load(profiles_path().read_text())
    for key, edits in load("profiles_local.json", {}).items():
        p = cfg.get("profiles", {}).get(key)
        if p is None:
            continue
        if edits.get("summary"):
            p["summary"] = edits["summary"]
        if edits.get("keywords"):
            p["boost_keywords"] = edits["keywords"]
    return cfg
