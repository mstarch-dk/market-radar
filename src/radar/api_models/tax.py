"""The tax estimate (tax.py): per account and tax person for an income year, and the inputs you edit (tax
persons, instruments, openings). An estimate, not tax advice. Missing figures are None, never 0."""
from __future__ import annotations

from typing import Literal

from pydantic import Field

from .common import Num, Strict
from .portfolios import PortfolioKind

TaxClass = Literal["stock", "pl_fund", "fund", "dk_distributing", "unknown"]     # taxinputs.classify
ManualTaxClass = Literal["stock", "pl_fund", "fund", "dk_distributing"]          # userstore.TAX_CLASSES
OpeningPool = Literal["ask_negative_tax", "pension_negative_tax", "listed_loss", "negative_share_income"]


class TaxRulesRef(Strict):
    """The year's rules in config/tax_dk.yaml: the day they were checked and their sources, or the
    year whose rules are assumed to hold (not checked)."""
    year: int
    verified: str | None = None
    assumed_from: int | None = None
    sources: list[str]


class ShareIncomeView(Strict):
    """A person's share income (aktieindkomst) after the loss rules, and its tax with the progression limit."""
    realised_gains: float
    realised_losses: float
    dividends: float
    pl_gains: float
    pl_losses: float
    listed_loss_in: float
    listed_loss_used: float
    listed_loss_out: float
    negative_in: float
    negative_out: float
    net: float
    limit: float
    tax_low: float
    tax_high: float
    tax: float


class TaxBases(Strict):
    """The year's amounts before any netting, also when there are no rules for the year."""
    realised_gains: float
    realised_losses: float
    dividends: Num = None         # none: a dividend the prices show isn't booked
    pl_gains: float
    pl_losses: float
    capital_base: Num = None      # none: a holding has no class, or a fund's lager or dividend is missing


class CapitalIncome(Strict):
    base: Num = None              # none: unknown, see the notes
    rate: Num = None              # the person's own marginal rate; none: no tax shown
    tax: Num = None


ActionKind = Literal["carried_in_missing", "no_rules", "value_unknown", "gain_unknown", "lager_unknown", "unclassified",
                     "dividend_unbooked", "oversold", "capital_rate_missing", "negative_capital", "ask_fee_january",
                     "ask_holding", "ask_settled_by_bank", "year_open", "isin_missing",
                     "depot_missing", "withholding_missing"]


class TaxAction(Strict):
    """Something to do about the estimate: `blocks` (no tax without it), `imprecise` (a figure is only a bound, or
    a part is missing) or `info`. What it names is in the optional keys; `estimate_dkk` is a dividend's estimated
    amount (from the price step) or an unclassified holding's value."""
    kind: ActionKind
    severity: Literal["blocks", "imprecise", "info"]
    message: str
    person_id: int | None = None
    portfolio_id: int | None = None
    symbol: str | None = None
    date: str | None = None
    year: int | None = None
    pool: OpeningPool | None = None
    quantity: Num = None
    estimate_dkk: Num = None
    tx_ids: list[int] | None = None


class TaxBound(Strict):
    """How sure the tax figure is: exact, at most (nothing carried in assumed), at least (only the dividends
    booked), or none (more than one kind of input is missing). `net` is the base the tax is on."""
    kind: Literal["exact", "at_most", "at_least", "none"]
    tax: Num = None
    net: Num = None
    assumption: str | None = None


BridgeKey = Literal["realised_gains", "dividends", "pl_gains", "listed_loss_used", "pl_losses", "negative_in_used",
                    "negative_carried"]


class TaxBridgeStep(Strict):
    """One step from the year's amounts to share income (model/tax.py share_bridge); the steps sum to `net`."""
    key: BridgeKey
    amount: float


class TaxPositionRow(Strict):
    """A security's year in one account: realised (average cost, one average per person), lager, dividends, and
    for a share taxed on realisation what is held with its cost and the unrealised gain (taxed only when sold)."""
    symbol: str
    portfolio_id: int
    portfolio: str | None = None
    tax_class: TaxClass
    treatment: Literal["realisation", "lager", "unknown"]
    income: Literal["share", "capital", "unknown"]
    sales: int
    realised: Num = None
    lager: Num = None
    dividends: float
    dividends_missing: int
    quantity: float
    basis: Num = None
    value: Num = None
    unrealised: Num = None
    contribution: Num = None      # what it adds to the year's bases; none: unknown


class TaxAccountResult(Strict):
    """A frie midler account's result for the year as a broker shows it (value now − value at the start − buys +
    sales + dividends, DKK) and the bridge to what the tax counts: result = realised + lager + (unrealised_end −
    unrealised_start) + dividends + rest."""
    v_start: Num = None
    v_end: Num = None
    buys: Num = None
    sales: Num = None
    dividends: float
    result: Num = None
    realised: Num = None
    lager: Num = None
    unrealised_start: Num = None
    unrealised_end: Num = None
    rest: Num = None


class TaxFieldPart(Strict):
    """One row in a field: a sale, a dividend (before the tax withheld), its withholding tax, a lager amount, or
    the loss carried in."""
    kind: Literal["realised", "dividend", "withholding", "lager", "carried_in"]
    symbol: str | None = None
    portfolio_id: int | None = None
    date: str | None = None
    amount: Num = None


class TaxField(Strict):
    """A field (rubrik) of the forskuds- and årsopgørelse: its amount, or missing with why (a part can't be placed
    or valued), or not in the radar (unlisted shares and the like)."""
    field: str
    section: Literal["dk_withheld", "dk_not_withheld", "foreign_withheld", "foreign_tax", "foreign_not_withheld",
                     "losses"]
    label: str
    amount: Num = None
    status: Literal["ok", "missing", "not_tracked"]
    parts: list[TaxFieldPart] = []
    missing: list[str] = []


class TaxFieldsCapital(Strict):
    """Funds off the positive list: capital income, outside these fields."""
    amount: Num = None
    parts: list[TaxFieldPart] = []
    missing: list[str] = []


class TaxFieldElsewhere(Strict):
    kind: str
    what: str
    note: str
    symbol: str | None = None
    portfolio_id: int | None = None
    date: str | None = None
    amount: Num = None


class TaxPerson(Strict):
    id: int
    name: str
    accounts: list[str]
    share_income: ShareIncomeView | None = None
    bases: TaxBases | None = None
    capital_income: CapitalIncome | None = None
    bound: TaxBound | None = None
    bridge: list[TaxBridgeStep] = []
    bridge_basis: Literal["estimate", "carried_in_zero"] | None = None
    bridge_income: ShareIncomeView | None = None      # what the bridge is from (on 0 carried in when that's unknown)
    positions: list[TaxPositionRow] = []
    fields: list[TaxField] = []                       # SKAT's fields for shares and securities
    fields_capital: TaxFieldsCapital | None = None
    fields_elsewhere: list[TaxFieldElsewhere] = []
    complete: bool
    notes: list[str]


class TaxPool(Strict):
    """An aktiesparekonto's or a pension account's year: return = v_end − v_start − deposits + withdrawals."""
    v_start: Num = None
    v_end: Num = None
    deposits: float
    withdrawals: float
    ret: Num = None
    carried_in: Num = None        # negative tax carried in
    rate: Num = None
    gross_tax: Num = None
    used: Num = None
    tax: Num = None
    carried_out: Num = None


class TaxSale(Strict):
    symbol: str
    date: str
    portfolio_id: int | None = None
    portfolio: str | None = None
    quantity: float
    proceeds: Num = None
    basis: Num = None
    gain: Num = None
    tax_class: TaxClass
    reason: str | None = None


class TaxLager(Strict):
    symbol: str
    tax_class: TaxClass
    v_start: Num = None
    v_end: Num = None
    buys: Num = None
    sales: Num = None
    gain: Num = None
    portfolio_id: int
    portfolio: str


class TaxDividend(Strict):
    symbol: str
    date: str
    portfolio_id: int
    portfolio: str
    amount: float                 # what was credited
    withholding_tax: Num = None   # the tax withheld, DKK; null: not entered
    tax_class: TaxClass
    reason: str | None = None


class TaxAccount(Strict):
    id: int
    name: str
    kind: PortfolioKind
    person_id: int | None = None
    pool: TaxPool | None = None
    bound: TaxBound | None = None
    result: TaxAccountResult | None = None
    realised: list[TaxSale]
    lager: list[TaxLager]
    dividends: list[TaxDividend]
    complete: bool
    warnings: list[str]
    notes: list[str]


class TaxUnknown(Strict):
    symbol: str
    portfolio_id: int
    portfolio: str
    value_dkk: Num = None
    reason: str | None = None


class TaxYearView(Strict):
    year: int
    asof: str
    complete_year: bool
    rules: TaxRulesRef | None = None
    disclaimer: str
    persons: list[TaxPerson]
    accounts: list[TaxAccount]
    unknown: list[TaxUnknown]
    actions: list[TaxAction] = []
    notes: list[str]


class TaxPersonView(Strict):
    id: int
    name: str
    capital_income_rate: Num = None
    note: str | None = None
    portfolio_ids: list[int]
    created_at: str
    updated_at: str


class TaxPersonIn(Strict):
    name: str
    capital_income_rate: float | None = Field(None, ge=0, le=1)
    note: str | None = None


class InstrumentView(Strict):
    symbol: str
    isin: str | None = None
    tax_class: ManualTaxClass | None = None
    source: Literal["manual", "import", "universe", "discovery"]
    note: str | None = None
    updated_at: str


class InstrumentIn(Strict):
    isin: str | None = None
    tax_class: ManualTaxClass | None = None      # none: decided automatically
    note: str | None = None


class TaxOpeningView(Strict):
    id: int
    year: int
    pool: OpeningPool
    portfolio_id: int | None = None
    tax_person_id: int | None = None
    amount: float
    note: str | None = None
    created_at: str


class TaxOpeningIn(Strict):
    year: int = Field(ge=1990, le=2100)
    pool: OpeningPool
    portfolio_id: int | None = None
    tax_person_id: int | None = None
    amount: float = Field(ge=0)   # what the årsopgørelse carries into `year`; 0: nothing
    note: str | None = None
