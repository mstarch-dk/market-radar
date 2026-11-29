import { Fragment, useMemo, useState } from "react";
import type { TaxPerson, TaxPositionRow, TaxYearView } from "../../api/client";
import { date, isNum, num } from "../../lib/format";
import { Term } from "../Term";
import { TickerLink } from "../TickerLink";
import { Badge } from "../ui";
import { CLASS_LABEL, Dkk } from "./common";

type SortKey = "contribution" | "realised" | "unrealised" | "symbol";

const TREATMENT: Record<TaxPositionRow["treatment"], [string, string, string]> = {
  realisation: ["taxed when sold", "", "A share (or a Danish distributing fund) is taxed on realisation: the gain or loss counts in the year you sell. What it has risen or fallen while you hold it is unrealised and not taxed yet."],
  lager: ["taxed every year", "accent", "A fund on lager: the year's change in value counts whether you sold or not."],
  unknown: ["unknown", "warn", "The radar can't tell how this is taxed: set its ISIN or class under What to do."],
};

/** The year per security and account: what was realised (expandable to the sales), the lager gain, dividends,
 *  and for a share held at the end its average cost and the unrealised gain, which is not taxed until it is sold. */
export function TaxPositions({ p, v }: { p: TaxPerson; v: TaxYearView }) {
  const [sort, setSort] = useState<SortKey>("contribution");
  const [open, setOpen] = useState<Set<string>>(new Set());
  const [only, setOnly] = useState<"all" | "sold" | "held">("all");
  const rows = useMemo(() => {
    const r = (p.positions ?? []).filter((x) => only === "all" || (only === "sold" ? x.sales > 0 || x.lager != null : x.quantity > 1e-9));
    const val = (x: TaxPositionRow) => (sort === "symbol" ? 0 : (x[sort] ?? 0));
    return [...r].sort((a, b) => (sort === "symbol" ? a.symbol.localeCompare(b.symbol) : val(a) - val(b)));
  }, [p.positions, sort, only]);
  const sales = v.accounts.flatMap((a) => a.realised);
  const many = new Set((p.positions ?? []).map((x) => x.portfolio_id)).size > 1;
  const sum = (k: "contribution" | "realised" | "lager" | "dividends" | "unrealised") =>
    rows.reduce<number | null>((t, x) => (t === null || (x[k] == null && (k === "contribution" || (k === "unrealised" && x.quantity > 1e-9 && x.treatment === "realisation")))
      ? null : t + (x[k] ?? 0)), 0);
  const toggle = (k: string) => setOpen((s) => { const n = new Set(s); if (n.has(k)) n.delete(k); else n.add(k); return n; });
  const th = (k: SortKey, label: string) => (
    <th aria-sort={sort === k ? "ascending" : undefined}>
      <button type="button" className="linkish" onClick={() => setSort(k)}>{label}{sort === k ? " ↑" : ""}</button></th>);
  if (!p.positions?.length) return null;
  return (
    <section className="card wide">
      <h2>{p.name}: per security</h2>
      <p className="small muted">Sorted with what cost the most first. A share is taxed when sold, so what it has gained or lost
        while held (unrealised) is not in this year&apos;s tax; a fund on lager is taxed on the year&apos;s change either way.
        Costs are by the average-cost method, one average per person across your frie midler accounts. Click a row with
        sales to see them.</p>
      <div className="tab-bar small">
        {(["all", "sold", "held"] as const).map((k) => (
          <button key={k} type="button" className={`btn small ${only === k ? "primary" : ""}`} onClick={() => setOnly(k)}>
            {k === "all" ? "All" : k === "sold" ? "Sold or on lager this year" : "Held at the end"}</button>))}
      </div>
      <div className="table-scroll">
        <table className="t tax-positions">
          <thead><tr>
            {th("symbol", "Security")}{many && <th>Account</th>}<th>Taxed</th>
            {th("realised", "Realised")}<th>Lager</th><th>Dividends</th><th>Held</th><th>Cost</th><th>Value</th>
            {th("unrealised", "Unrealised")}{th("contribution", "Counts this year")}
          </tr></thead>
          <tbody>
            {rows.map((x) => {
              const k = `${x.portfolio_id}:${x.symbol}`;
              const mine = sales.filter((s) => s.symbol === x.symbol && s.portfolio_id === x.portfolio_id);
              const [label, kind, why] = TREATMENT[x.treatment];
              return (
                <Fragment key={k}>
                  <tr className={mine.length ? "clickable" : ""} onClick={mine.length ? () => toggle(k) : undefined}>
                    <td>{mine.length > 0 && <span className="muted">{open.has(k) ? "▾ " : "▸ "}</span>}
                      <TickerLink symbol={x.symbol} marker={false} /></td>
                    {many && <td>{x.portfolio}</td>}
                    <td><Badge kind={kind} title={why}>{label}</Badge>{" "}
                      <span className="muted small">{CLASS_LABEL[x.tax_class]}{x.income === "capital" ? ", capital income" : ""}</span></td>
                    <td>{x.treatment === "lager" ? <span className="muted">–</span>
                      : x.sales ? <><Dkk v={x.realised} signed /> <span className="muted small">{x.sales} sale{x.sales > 1 ? "s" : ""}</span></>
                        : <span className="muted">no sales</span>}</td>
                    <td>{x.treatment === "lager" ? <Dkk v={x.lager} signed /> : <span className="muted">–</span>}</td>
                    <td>{x.dividends ? <Dkk v={x.dividends} /> : null}
                      {x.dividends_missing > 0 && <Badge kind="warn" title="The prices show a dividend nobody booked: see What to do">
                        {x.dividends_missing} not booked</Badge>}
                      {!x.dividends && !x.dividends_missing && <span className="muted">–</span>}</td>
                    <td>{x.quantity > 1e-9 ? num(x.quantity, x.quantity % 1 ? 2 : 0) : <span className="muted">sold out</span>}</td>
                    <td>{x.quantity > 1e-9 && x.treatment === "realisation" ? <Dkk v={x.basis} /> : <span className="muted">–</span>}</td>
                    <td>{x.quantity > 1e-9 ? <Dkk v={x.value} /> : <span className="muted">–</span>}</td>
                    <td title={x.treatment === "realisation" && x.quantity > 1e-9 ? "Not taxed until sold" : undefined}>
                      {x.treatment === "realisation" && x.quantity > 1e-9 ? <Dkk v={x.unrealised} signed /> : <span className="muted">–</span>}</td>
                    <td><Dkk v={x.contribution} signed bold why="Unknown: the class, a value or a rate is missing" /></td>
                  </tr>
                  {open.has(k) && mine.map((s, i) => (
                    <tr key={`${k}${i}`} className="sub">
                      <td colSpan={many ? 3 : 2} className="small muted">sold {num(s.quantity, s.quantity % 1 ? 2 : 0)} on {date(s.date)}</td>
                      <td className="small" colSpan={2}><Dkk v={s.gain} signed /></td>
                      <td className="small muted" colSpan={5}>proceeds <Dkk v={s.proceeds} /> less average cost <Dkk v={s.basis} /></td>
                      <td />
                    </tr>
                  ))}
                </Fragment>
              );
            })}
          </tbody>
          <tfoot><tr>
            <td colSpan={many ? 3 : 2}><b>Total</b></td>
            <td><Dkk v={sum("realised")} signed /></td><td><Dkk v={sum("lager")} signed /></td><td><Dkk v={sum("dividends")} /></td>
            <td colSpan={3} />
            <td><Dkk v={sum("unrealised")} signed /></td>
            <td><Dkk v={sum("contribution")} signed bold /></td>
          </tr></tfoot>
        </table>
      </div>
      {isNum(sum("contribution")) && only === "all" && (
        <p className="small muted">The total is this year&apos;s <Term k="tax_share_income">share income</Term> and capital
          income before the loss rules: the gains and losses, lager and dividends that the steps above start from.</p>
      )}
    </section>
  );
}
