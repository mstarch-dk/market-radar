"""The shape of config/settings.yaml, checked when it is loaded: a typo, a missing key or a wrong type fails at once
with the key's path, not as a KeyError deep in a study or a proposal. Every section has a model; a key the code
reads with a default is optional here too, with that default. `config.typed()` gives the checked `Settings`,
`config.settings()` the file as written (for what records or hashes it, and the readings that take a section as a
dict)."""
from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from . import isin


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Stops(_Section):
    mode: Literal["trend", "atr"]
    trend_sma: int
    action: str
    take_profit: bool
    atr_days: int
    k_base: float
    k_min: float
    k_max: float
    k_step: float
    strong_score: float
    extended_vs_sma50: float
    reward_risk: float
    near_atr: float
    min_analysts: int
    target_cut: float
    info_anchor_days: int
    include: list[str]
    analyst_max_age_days: int | None = None


class Backtest(_Section):
    warmup_days: int
    max_years: int
    fill: Literal["next", "same"]
    park: str
    fred_lag_days: int
    oecd_lag_days: int
    valuation_lag_days: int
    fundamentals_lag_days: int
    fee_bps: float
    study_holdout_from: date
    study_min_names: int
    random_baskets: int


class StressWindow(_Section):
    key: str
    label: str
    start: date
    end: date


class _Covariance(_Section):
    history_weeks: int
    min_weeks: int
    shrink: float


class _Xray(_Section):
    min_coverage: float
    warn_coverage: float
    pair_corr: float


class Risk(_Section):
    windows: dict[str, int]
    min_weeks: int
    factors: list[str]
    budget: float
    covariance: _Covariance
    world_funds: list[str]
    stress: list[StressWindow]
    xray: _Xray


class _Tilt(_Section):
    momentum: float
    qv: float


class _Penalties(_Section):
    vol: float
    stretch: float
    corr: float


class _Caps(_Section):
    sector: float
    region: float
    currency: float


class _Gates(_Section):
    max_stale_days: int
    min_history_weeks: int
    min_adv_dkk: float


class _Exit(_Section):
    min_score: float
    min_qv: float
    weakening: float


class _Spread(_Section):
    min_adv_dkk: float
    bps: float


class _Prior(_Section):
    region: str
    report_regions: list[str]
    since: date
    components: dict[str, list[str]]
    qv: dict[str, float]
    tau_annual: float
    trend_months: int
    min_trend_eff_n: int


class _Bootstrap(_Section):
    draws: int
    block_weeks: int
    seed: int
    ewma_lambda: float


class _Filler(_Section):
    ticker: str
    model: str
    name: str
    isin: str
    min_dkk: float


class Propose(_Section):
    min_ticket_dkk: float
    max_names: int
    tilts: dict[str, _Tilt]
    require_trend_from: float
    penalties: _Penalties
    fill_gaps_bonus: float
    max_per_sector: int
    caps: _Caps
    max_corr: float
    gates: _Gates
    exit: _Exit
    spread_bps: list[_Spread]
    study_cost_bps: float
    horizons: list[int]
    study_ns: list[int]
    min_weeks: int
    acwi_drift_annual: float
    survivorship_haircut: float
    haircut_from_gauge: bool
    prior: _Prior
    bootstrap: _Bootstrap
    min_edge: float
    min_regime_dates: int
    max_swaps: int
    frontier_knee: float
    etf_filler: _Filler
    review_min: int


class Rotation(_Section):
    window: int
    tail: int


class Momentum(_Section):
    top_n: int
    min_history_days: int


class Regime(_Section):
    vix_calm: float
    vix_stress: float
    breadth_strong: float
    breadth_weak: float
    highs_lows_band: float
    vix_term_calm: float
    rates_shock: float
    copper_gold_band: float
    oil_shock: float
    revisions_band: float
    cape_rich_pct: float
    cape_cheap_pct: float
    erp_low_pct: float
    erp_high_pct: float
    momentum_payoff_band: float
    dispersion_low_pct: float
    dispersion_high_pct: float
    crash_rebound: float
    votes: dict[str, bool] = {}


class Positioning(_Section):
    lookback_weeks: int
    extreme_pct: float


class Sectors(_Section):
    cluster_min: int
    cluster_ratio: float


class Abtest(_Section):
    n: int
    max_per_sector: int
    capital: float
    value_score: Literal["qv", "value"]


class EvidenceAge(_Section):
    score: int
    longrun: int
    rules: int


class Evidence(_Section):
    max_age_days: EvidenceAge
    forward_min_months: int
    cohort_age_months: int
    cohort_min: int
    scout_min: int


class Analyst(_Section):
    max_age_days: int


class CalendarRefresh(_Section):
    max_age_days: float
    near_days: int
    near_max_age_hours: float


class CalendarInclude(_Section):
    watchlist: bool
    ex_dividend: bool
    reviews: bool


class CalendarHighlight(_Section):
    big_position: float
    near_level: float
    revision_cut: float


class Calendar(_Section):
    days: int
    soon_days: int
    stale_days: int
    include: CalendarInclude
    highlight: CalendarHighlight
    refresh: CalendarRefresh


class Coverage(_Section):
    max_age: dict[str, int]                     # source -> days behind the report's as-of date before it is stale
    blind_spots: list[str]


class Limits(_Section):
    rate: int | float | None = None
    burst: int | None = None
    concurrency: int | None = None
    retries: int | None = None
    backoff: int | float | None = None
    max_wait: int | float | None = None
    budget: int | None = None


class Cooldown(_Section):
    trip: int | None = None
    window_min: int | float | None = None
    cooldown_min: int | float | None = None
    max_cooldown_min: int | float | None = None


class Network(_Section):
    default: Limits = Limits()
    hosts: dict[str, Limits] = {}               # glob pattern -> limits, the first match wins
    cooldown: Cooldown = Cooldown()


class _FrenchFile(_Section):
    file: str
    block: str | None = None


class _JkpSet(_Section):
    region: str
    theme: str
    weighting: str
    series: str = "location"
    name: str | None = None


class _JkpPortfolios(_Section):
    weighting: str = "vw_cap"
    regions: list[str]
    characteristics: list[str]


class Factors(_Section):
    max_age_days: int = 30
    french: dict[str, str | _FrenchFile] = {}
    french_daily: dict[str, str] = {}
    jkp: dict[str, _JkpSet] = {}
    jkp_portfolios: _JkpPortfolios | None = None


class _Panel(_Section):
    label: str | None = None
    data: str
    market: str = "us"
    excess: bool = False
    n_top: int = 10
    min_names: int = 20
    members: list[str] | None = None


class Longrun(_Section):
    holdout_from: date | None = None
    horizons: list[int] = [1, 3, 6, 12]
    regime_months: int = 10
    panels: dict[str, _Panel] = {}
    factors: dict[str, tuple[str, str]] = {}    # label -> (dataset, series)


class _AttributionFactors(_Section):
    five: str = "ff5_dev"
    momentum: str = "mom_dev"


class Attribution(_Section):
    snapshot_days: int = 6
    min_proxy_coverage: float = 0.8
    min_months: int = 12
    min_weeks: int = 52
    nw_lag: int | None = None
    tolerance: float = 1e-8
    factors: _AttributionFactors = _AttributionFactors()


class Updates(_Section):
    repo: str | None = None


class Prices(_Section):
    split_ratio_tol: float = 0.10
    split_min_sigmas: float = 15.0
    split_max_volume_surge: float = 5.0
    split_hold_sessions: int = 5


class Ops(_Section):
    keep_requests_days: int = 30
    keep_events_days: int = 180


class SectorEtfsSettings(_Section):
    """The Sector ETFs page: when a record is due again, and the fund-size floor of the ranking."""
    stale_days: int = Field(default=180, gt=0)
    min_aum_musd: float = Field(default=100, ge=0)


class Valuation(_Section):
    snapshot_days: int
    fallback_max: int
    pe_range: tuple[float, float]
    fund_pe_range: tuple[float, float]
    rel_band: float
    min_peers: int
    revision_band: float
    etf_history_weeks: int
    etf_min_share: float = 0.8


class Edgar(_Section):
    refresh_days: int
    after_period_days: int
    max_per_run: int
    tickers_max_age_days: int
    max_fail_share: float
    years: int


class _Lags(_Section):
    quarterly: int
    annual: int


class YahooFundamentals(_Section):
    refresh_days: int
    after_earnings_days: int
    max_per_run: int
    min_ok_share: float
    assumed_lag_days: _Lags


class _QualityScore(_Section):
    weights: dict[str, float]
    min_pillars: int
    required: list[str]


class _ValueScore(_Section):
    weights: dict[str, float]
    min_components: int
    required_any: list[str]


class Fundamentals(_Section):
    edgar: Edgar
    yahoo: YahooFundamentals
    top_n: int
    min_sector_peers: int
    financial_industries: list[str]
    ttm_max_age_days: int
    annual_max_age_days: int
    stability_years: int
    min_fy_points: int
    ey_history_years: int
    ey_history_min_points: int
    interest_cover_cap: float
    shares_low: float
    shares_high: float
    mcap_check: float
    ranges: dict[str, tuple[float, float]]
    quality: _QualityScore
    value: _ValueScore
    financial_value: _ValueScore


class Sentiment(_Section):
    putcall_backfill_days: int
    putcall_retry_days: int = 10
    putcall_lookback_days: int
    aaii_extreme_pct: float


class Gauge(_Section):
    scale: Literal["diverging", "sequential"] = "diverging"
    unit: Literal["num", "pct"] = "num"
    anchors: list[tuple[float, float]]          # (value, score): +1 good / bullish / cheap, -1 a warning
    labels: list[tuple[float | None, str]]      # (upper bound, word); the last bound is None
    ticks: list[float] = []
    range: tuple[float, float] | None = None
    abs_from: float | None = None


class Settings(_Section):
    """The whole of config/settings.yaml."""
    history_years: int
    prices: Prices = Prices()
    constituents_max_age_days: int
    snapshot_min_gap_days: int
    rotation: Rotation
    momentum: Momentum
    regime: Regime
    positioning: Positioning
    sectors: Sectors
    stops: Stops
    backtest: Backtest
    abtest: Abtest
    evidence: Evidence
    propose: Propose
    risk: Risk
    analyst: Analyst
    calendar: Calendar
    coverage: Coverage
    network: Network
    factors: Factors
    longrun: Longrun
    attribution: Attribution = Attribution()
    updates: Updates = Updates()
    ops: Ops = Ops()
    sector_etfs: SectorEtfsSettings = SectorEtfsSettings()
    valuation: Valuation
    fundamentals: Fundamentals
    sentiment: Sentiment
    gauges: dict[str, Gauge]


class SettingsError(ValueError):
    """config/settings.yaml doesn't have the shape the code reads."""


def check(raw: dict, source: str = "config/settings.yaml") -> Settings:
    """The checked settings; SettingsError naming every key that is missing, unknown (a typo?) or of the wrong type."""
    return _validate(Settings, raw, source)


def _validate(model, raw: dict, source: str):
    try:
        return model.model_validate(raw)
    except ValidationError as e:
        problems = []
        for err in e.errors():
            where = ".".join(str(p) for p in err["loc"])
            what = {"missing": "missing", "extra_forbidden": "unknown key (a typo?)"}.get(err["type"], err["msg"])
            problems.append(f"{where}: {what}")
        raise SettingsError(f"{source} is invalid: " + "; ".join(problems)) from None


# ---------------- config/tax_dk.yaml ----------------

class _ShareIncome(_Section):
    low_rate: float = Field(ge=0, le=1)
    high_rate: float = Field(ge=0, le=1)
    progression_limit: float = Field(gt=0)
    source: str


class _AskRules(_Section):
    rate: float = Field(ge=0, le=1)
    deposit_cap: float = Field(gt=0)
    source: str


class _PensionRules(_Section):
    pal_rate: float = Field(ge=0, le=1)
    source: str


class _LossRules(_Section):
    listed_offsets: list[Literal["realised", "dividends", "pl_lager"]]
    pl_lager: Literal["share_income"]
    source: str


class TaxYear(_Section):
    """One income year's rules, every number from its source (config/tax_dk.yaml). `assumed_from`: the numbers are
    that year's, not checked for this one (TaxRules fills them in)."""
    verified: date | None = None
    assumed_from: int | None = None
    share_income: _ShareIncome
    ask: _AskRules
    pension: _PensionRules
    losses: _LossRules


class TaxFields(_Section):
    """How the estimate's amounts are placed in the fields of SKAT's forskuds- and årsopgørelse (tax_fields.py):
    the countries whose dividends go in field 503 instead of 509 (SKAT names them as examples, so the list may be
    longer), with its source and the day it was checked."""
    verified: date | None = None
    dividend_503_countries: list[str]
    source: str

    @model_validator(mode="after")
    def _codes(self) -> TaxFields:
        bad = [c for c in self.dividend_503_countries if len(c) != 2 or not c.isupper()]
        if bad:
            raise ValueError(f"dividend_503_countries: two-letter ISIN country codes, not {bad}")
        return self


class TaxRules(_Section):
    years: dict[int, TaxYear]
    fields: TaxFields | None = None

    @model_validator(mode="before")
    @classmethod
    def _assumed(cls, raw: Any) -> Any:
        """A block with only `assumed_from: Y` gets Y's numbers, without Y's `verified`. Y must be a checked year."""
        years = raw.get("years") if isinstance(raw, dict) else None
        if not isinstance(years, dict):
            return raw
        out = dict(years)
        for year, block in years.items():
            if not isinstance(block, dict) or block.get("assumed_from") is None:
                continue
            src = block["assumed_from"]
            if len(block) > 1:
                raise ValueError(f"years.{year}: a block with assumed_from holds nothing else")
            if not isinstance(years.get(src), dict) or not years[src].get("verified"):
                raise ValueError(f"years.{year}.assumed_from: {src} has no verified rules")
            out[year] = years[src] | {"verified": None, "assumed_from": src}
        return raw | {"years": out}


def check_tax(raw: dict, source: str = "config/tax_dk.yaml") -> TaxRules:
    """The checked tax rules; SettingsError naming every key that is missing, unknown or of the wrong type."""
    return _validate(TaxRules, raw, source)


# ---------------- config/index_funds.yaml ----------------

class IndexDef(_Section):
    """An index as a slice of ACWI's holdings: its countries (English names, as constituents.country_en gives
    them), or every country but `exclude`."""
    label: str
    countries: list[str] | Literal["all"]
    exclude: list[str] = []
    note: str | None = None


class IndexFund(_Section):
    """A fund counted as the index it tracks; `hedged`: the currency its share class hedges to (its currency
    exposure, instead of the index's)."""
    name: str
    index: str
    hedged: str | None = None
    isin: str | None = None


class IndexFunds(_Section):
    indexes: dict[str, IndexDef]
    funds: dict[str, IndexFund]

    @model_validator(mode="after")
    def _known_indexes(self) -> IndexFunds:
        bad = sorted(f"{t} ({f.index})" for t, f in self.funds.items() if f.index not in self.indexes)
        if bad:
            raise ValueError(f"funds name an index that isn't under indexes: {', '.join(bad)}")
        return self


def check_index_funds(raw: dict, source: str = "config/index_funds.yaml") -> IndexFunds:
    """The checked index-fund map; SettingsError naming every key that is missing, unknown or of the wrong type."""
    return _validate(IndexFunds, raw, source)


# ---------------- config/sector_etfs.yaml ----------------

class SectorSeed(_Section):
    """A known UCITS candidate for a sector: where /sector-etfs starts, never a pick."""
    isin: str
    ticker: str
    name: str
    scope: Literal["world", "us", "europe"]

    @model_validator(mode="after")
    def _isin(self) -> SectorSeed:
        if not isin.valid(self.isin):
            raise ValueError(f"{self.isin}: not a valid ISIN (shape or check digit)")
        return self


class SectorDef(_Section):
    """A sector of the Sector ETFs page: a GICS sector (Yahoo's name, no parent) or an EU supersector (`parent`:
    its GICS sector), the rotation tickers that stand for it, the name words of its discovery-pool funds and the
    seed candidates."""
    label: str
    parent: str | None = None
    rotation: list[str] = []
    match: list[str] = []          # name words that offer a discovery-pool fund
    seeds: list[SectorSeed] = []


class SectorEtfTaxonomy(_Section):
    sectors: dict[str, SectorDef]

    @model_validator(mode="after")
    def _consistent(self) -> SectorEtfTaxonomy:
        problems = []
        for key, d in self.sectors.items():
            if d.parent is not None and (d.parent not in self.sectors or self.sectors[d.parent].parent is not None):
                problems.append(f"{key}: parent {d.parent} isn't a sector without a parent")
            isins = [s.isin for s in d.seeds]
            if len(isins) != len(set(isins)):
                problems.append(f"{key}: a seed ISIN is listed twice")
        seen: dict[str, str] = {}
        for key, d in self.sectors.items():
            for t in d.rotation:
                if t in seen:
                    problems.append(f"{t} stands for both {seen[t]} and {key}")
                seen.setdefault(t, key)
        if problems:
            raise ValueError("; ".join(problems))
        return self

    def gics(self) -> list[str]:
        """The GICS sectors, in file order."""
        return [k for k, d in self.sectors.items() if d.parent is None]

    def for_ticker(self, ticker: str) -> str | None:
        """The sector a rotation ticker stands for; None for one that stands for none."""
        return next((k for k, d in self.sectors.items() if ticker in d.rotation), None)


def check_sector_etfs(raw: dict, source: str = "config/sector_etfs.yaml") -> SectorEtfTaxonomy:
    """The checked sector map; SettingsError naming every key that is missing, unknown or of the wrong type."""
    return _validate(SectorEtfTaxonomy, raw, source)
