"""The Danish tax rules per income year (config/tax_dk.yaml), checked on load. A year is used only when its block
is there and marked `verified`, or says `assumed_from` another year (the report then says so): a year without either
raises NoRules, and nothing is borrowed from another year silently."""
from __future__ import annotations

from functools import cache

from ..config import load_yaml
from ..config_schema import TaxRules, TaxYear, check_tax


class NoRules(LookupError):
    """No verified or assumed rules for this income year in config/tax_dk.yaml."""

    def __init__(self, year: int):
        super().__init__(f"no rules for {year}")
        self.year = year


@cache
def load() -> TaxRules:
    return check_tax(load_yaml("tax_dk.yaml"))


def reset() -> None:
    load.cache_clear()


def rules(year: int) -> TaxYear:
    """The year's verified or assumed rules, or NoRules."""
    y = load().years.get(int(year))
    if y is None or not _usable(y):
        raise NoRules(int(year))
    return y


def _usable(y: TaxYear) -> bool:
    return y.verified is not None or y.assumed_from is not None


def years() -> list[int]:
    """The income years with verified or assumed rules, oldest first."""
    return sorted(y for y, r in load().years.items() if _usable(r))


def sources(year: int) -> list[str]:
    r = rules(year)
    return list(dict.fromkeys([r.share_income.source, r.ask.source, r.pension.source, r.losses.source]))


def fields():
    """How amounts are placed in SKAT's fields (config/tax_dk.yaml `fields`), or None when not there or not
    verified."""
    f = load().fields
    return f if f is not None and f.verified is not None else None
