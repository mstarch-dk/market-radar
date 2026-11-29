import { Fragment, useState } from "react";
import type { TaxField, TaxPerson, TaxYearView } from "../../api/client";
import { date } from "../../lib/format";
import { Dkk } from "./common";

const SECTION: Record<TaxField["section"], string> = {
  dk_withheld: "Dansk aktieindkomst. Dansk udbytteskat er indeholdt",
  dk_not_withheld: "Dansk aktieindkomst. Udbytteskat er ikke indeholdt",
  foreign_withheld: "Udenlandsk aktieindkomst. Udenlandsk udbytteskat er indeholdt",
  foreign_tax: "Betalt udenlandsk udbytteskat",
  foreign_not_withheld: "Udenlandsk aktieindkomst. Udenlandsk udbytteskat er ikke indeholdt",
  losses: "Tab fra tidligere år",
};
const PART: Record<string, string> = {
  realised: "sold", dividend: "dividend before tax", withholding: "tax withheld", lager: "lager", carried_in: "carried in",
};

/** The person's year in the fields (rubrikker) of SKAT's forskuds- and årsopgørelse for shares and securities, in
 *  the form's order: each field's amount from the estimate's own rows (click to see them), or missing with why.
 *  The fields the radar can't hold (unlisted shares and the like) are named at the end, never shown as 0. */
export function TaxFields({ p, v }: { p: TaxPerson; v: TaxYearView }) {
  const [open, setOpen] = useState<Set<string>>(new Set());
  const fields = p.fields ?? [];
  if (!fields.length) return null;
  const names = new Map(v.accounts.map((a) => [a.id, a.name]));
  const shown = fields.filter((f) => f.status !== "not_tracked");
  const gone = fields.filter((f) => f.status === "not_tracked").map((f) => f.field);
  const toggle = (k: string) => setOpen((s) => { const n = new Set(s); if (n.has(k)) n.delete(k); else n.add(k); return n; });
  const cap = p.fields_capital;
  return (
    <section className="card wide">
      <h2>{p.name}: fields on the forskuds- and årsopgørelse</h2>
      <p className="small muted">The year&apos;s amounts in the fields of <i>Aktier og værdipapirer</i>, from the rows above.
        The fields are the same on the forskudsopgørelse and the årsopgørelse: for a forskud, start from this year and
        adjust for what you expect next year. Dividends count before the tax withheld. Your aktiesparekonto has no field:
        the bank settles its tax. Click a field to see what it is made of.</p>
      <div className="table-scroll">
        <table className="t tax-fields">
          <thead><tr><th>Field</th><th style={{ textAlign: "left" }}>What</th><th className="num">Amount</th></tr></thead>
          <tbody>
            {shown.map((f, i) => (
              <Fragment key={f.field}>
                {(i === 0 || shown[i - 1]?.section !== f.section) && (
                  <tr><td colSpan={3} className="small muted" style={{ textAlign: "left" }}><b>{SECTION[f.section]}</b></td></tr>)}
                <tr className={f.parts?.length ? "clickable" : undefined} onClick={() => f.parts?.length && toggle(f.field)}>
                  <td><b>{f.field}</b></td>
                  <td style={{ textAlign: "left" }}>{f.label}
                    {(f.missing ?? []).slice(0, open.has(f.field) ? undefined : 2).map((m) => (
                      <div key={m} className="small warn-text">{m}</div>))}
                    {!open.has(f.field) && (f.missing?.length ?? 0) > 2 && (
                      <div className="small muted">and {f.missing!.length - 2} more: click to see them</div>)}</td>
                  <td className="num">{f.status === "missing"
                    ? <span className="warn-text" title={(f.missing ?? []).join("; ")}>missing</span>
                    : <Dkk v={f.amount} signed />}</td>
                </tr>
                {open.has(f.field) && (f.parts ?? []).map((x, j) => (
                  <tr key={`${f.field}-${j}`} className="small muted">
                    <td />
                    <td style={{ textAlign: "left" }}>{x.symbol ?? ""} {PART[x.kind] ?? x.kind}{x.date ? ` ${date(x.date)}` : ""}
                      {x.portfolio_id != null && names.has(x.portfolio_id) ? ` · ${names.get(x.portfolio_id)}` : ""}</td>
                    <td className="num"><Dkk v={x.amount} signed /></td>
                  </tr>))}
              </Fragment>))}
          </tbody>
        </table>
      </div>
      {gone.length > 0 && (
        <p className="small muted">Not in the radar (it holds only listed securities, and no adviser commissions or
          losses from 2002–2005): fields {gone.join(", ")}. Fill them in yourself if you have such income.</p>)}
      {cap && (cap.parts?.length ?? 0) > 0 && (
        <p className="small">Funds off the positive list are capital income, not in these fields:{" "}
          <Dkk v={cap.amount} signed /> this year.</p>)}
      {(p.fields_elsewhere ?? []).map((e, i) => (
        <p key={i} className="small muted">{e.symbol}: {e.what} <Dkk v={e.amount} />. {e.note}</p>))}
    </section>
  );
}
