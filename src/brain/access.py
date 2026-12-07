"""Who may read which audience of the hub. No I/O beyond loading the account list.

The hub belongs to one person, the vault owner. Every nugget in it was shared by them, so an
audience is always relative to the owner:

  PRIVATE, drafts : the owner only
  PROJECT TEAM    : accounts in the owner's team (and department)
  DEPARTMENT      : accounts in the owner's department
  ORGANISATION    : every account

Anything unclear (no owner in the list, an unknown account) falls back to the narrowest answer.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .models import Scope

DRAFTS = "DRAFTS"


@dataclass(frozen=True)
class Account:
    handle: str
    name: str
    team: str
    department: str
    owner: bool = False


def load_accounts(examples_dir: Path, home: Path) -> list[Account]:
    """<home>/accounts.json replaces the synthetic demo accounts when it exists."""
    own = home / "accounts.json"
    path = own if own.is_file() else examples_dir / "accounts.json"
    if not path.is_file():
        return []
    return [Account(**a) for a in json.loads(path.read_text(encoding="utf-8"))]


def _same(a: str, b: str) -> bool:
    return bool(a.strip()) and a.strip().casefold() == b.strip().casefold()


def allowed_groups(account: Account, accounts: list[Account]) -> frozenset[str]:
    """The viewer groups (Scope labels and DRAFTS) this account may read."""
    owners = [a for a in accounts if a.owner]
    if account not in accounts or len(owners) != 1:
        return frozenset()
    owner = owners[0]
    if account == owner:
        return frozenset({*(s.label for s in Scope), DRAFTS})
    groups = {Scope.ORGANISATION.label}
    if _same(account.department, owner.department):
        groups.add(Scope.DEPARTMENT.label)
        if _same(account.team, owner.team):
            groups.add(Scope.PROJECT_TEAM.label)
    return frozenset(groups)
