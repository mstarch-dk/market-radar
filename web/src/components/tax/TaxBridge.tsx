import type { ReactNode } from "react";
import type { TaxAccount, TaxPerson } from "../../api/client";
import { extent, waterfall, type Step } from "../../lib/attribution";
import { isNum, num, type Maybe } from "../../lib/format";
import { Term } from "../Term";
import { Card, KV } from "../ui";
import { Dkk } from "./common";

const STEP_LABEL: Record<string, string> = {
  realised_gains: "Gains on shares sold",
  dividends: "Dividends",
  pl_gains: "Lager gains, positive-list funds",
  listed_loss_used: "Losses on listed shares set against them",
  pl_losses: "Lager losses, positive-list funds",
  negative_in_used: "Negative share income carried in, used",
  negative_carried: "A negative year is carried forward, not taxed",
};

/** Steps in DKK from 0 to a total, as bars that start where the previous one ended. */
function DkkWaterfall({ steps, total, totalLabel, label }: { steps: Step[]; total: Maybe; totalLabel: ReactNode; label: string }) {
  const [lo, hi] = extent([...steps.flatMap((s) => [s.from, s.to]), isNum(total) ? total : null]);
  const span = hi - lo || 1;
  const x = (v: number) => `${((v - lo) / span) * 100}%`;
  const bar = (a: number, b: number, color: string) => (
    <i style={{ left: x(Math.min(a, b)), width: `max(2px, ${(Math.abs(b - a) / span) * 100}%)`, background: color }} />);
  return (
    <div className="waterfall tax-waterfall" role="table" aria-label={label}>
      {steps.map((s) => (
        <div key={s.key} className="wf-row" role="row">
          <span role="cell">{s.label}</span>
          <span role="cell" className="wf-track" style={{ ["--zero" as string]: x(0) }}>
            {s.from !== null && s.to !== null && bar(s.from, s.to, s.to >= s.from ? "var(--pos)" : "var(--neg)")}
          </span>
          <span role="cell" className="num"><Dkk v={s.value} signed /></span>
        </div>
      ))}
      <div className="wf-row wf-total" role="row">
        <span role="cell">{totalLabel}</span>
        <span role="cell" className="wf-track" style={{ ["--zero" as string]: x(0) }}>
          {isNum(total) && bar(0, total, "var(--ink-2)")}</span>
        <span role="cell" className="num"><Dkk v={total} bold /></span>
      </div>
    </div>
  );
}

/** How the person's year becomes share income and its tax, from the same numbers as the estimate. */
export function PersonBridge({ p }: { p: TaxPerson }) {
  const si = p.bridge_income;
  if (!si || !p.bridge?.length) {
    return (
      <Card title={`${p.name}: how the result arises`}>
        <p className="muted small">No rules for this year, so no share income can be worked out. The amounts per security are below.</p>
      </Card>
    );
  }
  const steps = waterfall(p.bridge.filter((s) => s.amount !== 0 || s.key === "realised_gains")
    .map((s) => ({ key: s.key, label: STEP_LABEL[s.key] ?? s.key, value: s.amount })));
  const zero = p.bridge_basis === "carried_in_zero";
  const pool = si.realised_losses + si.listed_loss_in;
  return (
    <Card title={`${p.name}: how the result arises`}>
      {zero && <p className="warn-text small">Shown with nothing carried in from earlier years, since that is unknown: losses
        carried in can only lower the tax. Enter them under What to do.</p>}
      {p.bound?.kind === "at_least" && <p className="warn-text small">Dividends: only those booked. One the prices show but
        nobody booked would add to this.</p>}
      <DkkWaterfall steps={steps} total={si.net} label="Share income, step by step"
        totalLabel={<Term k="tax_share_income">Share income</Term>} />
      <KV rows={[
        ["Tax on it", <><b>{num(si.tax, 0)} DKK</b></>,
          { hint: `${num(si.tax_low, 0)} at the low rate on up to ${num(si.limit, 0)} DKK (the progression limit)`
            + (si.tax_high ? `, ${num(si.tax_high, 0)} at the high rate above it` : "") }],
        ["Losses on listed shares", <Dkk v={-pool} signed />,
          { hint: `this year's ${num(si.realised_losses, 0)}${si.listed_loss_in ? ` + carried in ${num(si.listed_loss_in, 0)}` : ""}: `
            + `only set against gains, dividends and positive-list lager; ${num(si.listed_loss_used, 0)} used` }],
        ["Carried into next year", <><Dkk v={si.listed_loss_out} /> <span className="muted">listed losses</span>
          {si.negative_out > 0 && <> · <Dkk v={si.negative_out} /> <span className="muted">negative share income</span></>}</>,
          { hint: "what next year's årsopgørelse should show", hide: !si.listed_loss_out && !si.negative_out }],
      ]} />
    </Card>
  );
}

/** An aktiesparekonto's or pension account's year: the whole return, the rate, what is carried. */
export function PoolBridge({ a }: { a: TaxAccount }) {
  const pool = a.pool;
  if (!pool) return null;
  const steps = waterfall([
    { key: "end", label: "Value at the end", value: pool.v_end },
    { key: "start", label: "less the value at the start", value: isNum(pool.v_start) ? -pool.v_start : null },
    { key: "in", label: "less deposits", value: -pool.deposits },
    { key: "out", label: "plus withdrawals", value: pool.withdrawals },
  ]);
  return (
    <Card title={`${a.name}: how the result arises`}>
      <DkkWaterfall steps={steps} total={pool.ret} label="The account's return, step by step"
        totalLabel={<Term k="tax_pool">Return</Term>} />
      <KV rows={[
        ["Tax", a.bound?.tax != null ? <><b>{num(a.bound.tax, 0)} DKK</b>{a.bound.kind === "at_most" && <span className="muted"> at most</span>}</>
          : <span className="muted">–</span>,
          { hint: `${pool.rate != null ? num(pool.rate * 100, 1) : "–"} % of the return`
            + (a.bound?.kind === "at_most" ? `, assuming ${a.bound.assumption}` : "") }],
        ["Negative tax carried in", <Dkk v={pool.carried_in} />, { hide: !pool.carried_in }],
        ["Negative tax carried out", <Dkk v={pool.carried_out} />, { hide: !pool.carried_out }],
      ]} />
      {a.kind === "ask" && <p className="small muted">The bank works out this tax and takes it from the account in January:
        book it as a withdrawal, and there is nothing to enter on your forskudsopgørelse.</p>}
    </Card>
  );
}
