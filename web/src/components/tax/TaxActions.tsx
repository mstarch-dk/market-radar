import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api, type TaxAction, type TaxYearView } from "../../api/client";
import { date, num } from "../../lib/format";
import { TickerLink } from "../TickerLink";
import { CLASS_LABEL } from "./common";

const GROUPS: { key: TaxAction["severity"]; title: string; hint: string }[] = [
  { key: "blocks", title: "Blocks the estimate", hint: "No tax figure for the pool until these are fixed." },
  { key: "imprecise", title: "Makes it imprecise", hint: "The tax is shown as at most or at least until these are fixed." },
  { key: "info", title: "Good to know", hint: "Nothing to fix." },
];

/** What you can do about the year's estimate, grouped by what it does to it, each with its fix in place. */
export function TaxActions({ v, onChanged, onOpenSettings }: {
  v: TaxYearView; onChanged: () => void; onOpenSettings: () => void;
}) {
  const acts = v.actions ?? [];
  const names = Object.fromEntries(v.accounts.map((a) => [a.id, a.name]));
  const persons = Object.fromEntries(v.persons.map((p) => [p.id, p.name]));
  if (!acts.length) return null;
  return (
    <section className="card wide" id="tax-todo">
      <h2>What to do</h2>
      {GROUPS.map((g) => {
        const rows = acts.filter((a) => a.severity === g.key);
        if (!rows.length) return null;
        return (
          <div key={g.key} className={`tax-group tax-${g.key}`}>
            <h3>{g.title} <span className="muted small">{rows.length} · {g.hint}</span></h3>
            <ul className="tax-actions">
              {rows.map((a, i) => (
                <li key={`${a.kind}${a.symbol ?? ""}${a.date ?? ""}${a.portfolio_id ?? ""}${a.person_id ?? ""}${i}`}>
                  <Action a={a} owner={a.portfolio_id != null ? names[a.portfolio_id] : a.person_id != null ? persons[a.person_id] : undefined}
                    onChanged={onChanged} onOpenSettings={onOpenSettings} />
                </li>
              ))}
            </ul>
          </div>
        );
      })}
    </section>
  );
}

function Action({ a, owner, onChanged, onOpenSettings }: {
  a: TaxAction; owner?: string; onChanged: () => void; onOpenSettings: () => void;
}) {
  switch (a.kind) {
    case "carried_in_missing": return <CarriedIn a={a} onChanged={onChanged} />;
    case "dividend_unbooked": return <BookDividend a={a} owner={owner} onChanged={onChanged} />;
    case "unclassified":
    case "isin_missing": return <Classify a={a} owner={owner} onChanged={onChanged} />;
    case "depot_missing":
      return <>{a.message}{" "}<button type="button" className="btn small" onClick={onOpenSettings}>Set the depot</button></>;
    case "capital_rate_missing":
      return <>{a.message}{" "}<button type="button" className="btn small" onClick={onOpenSettings}>Set the rate</button></>;
    case "ask_fee_january":
      return <>{a.message}{" "}<Link className="btn small" to="/portfolio?tab=transactions">Open the transactions</Link></>;
    default: return <>{a.message}</>;
  }
}

/** The årsopgørelse's carried amount into the year, entered in place (it replaces the radar's own count). */
function CarriedIn({ a, onChanged }: { a: TaxAction; onChanged: () => void }) {
  const [amount, setAmount] = useState("");
  const person = a.pool === "listed_loss" || a.pool === "negative_share_income";
  const [pool, setPool] = useState(a.pool ?? "listed_loss");
  const save = useMutation({
    mutationFn: () => api.addTaxOpening({ year: a.year!, pool: pool as never, amount: Number(amount),
      ...(person ? { tax_person_id: a.person_id! } : { portfolio_id: a.portfolio_id! }) }),
    onSuccess: () => { setAmount(""); onChanged(); },
  });
  const ok = amount !== "" && Number(amount) >= 0 && a.year != null;
  return (
    <div>
      <p>{a.message}</p>
      <div className="tab-bar small">
        {person ? (
          <select value={pool} onChange={(e) => setPool(e.target.value as never)} aria-label="What is carried">
            <option value="listed_loss">Loss on listed shares carried forward</option>
            <option value="negative_share_income">Negative share income carried forward</option>
          </select>
        ) : <span>Negative tax carried forward</span>}
        <input type="number" min={0} value={amount} placeholder="DKK from the årsopgørelse" size={18}
          aria-label="Amount in DKK" onChange={(e) => setAmount(e.target.value)} />
        <button type="button" className="btn small" disabled={!ok || save.isPending} onClick={() => save.mutate()}>
          Save for {a.year}</button>
        <span className="muted">0 if nothing is carried.{person && " Enter the other kind too if your årsopgørelse shows both."}</span>
        {save.isError && <span className="neg">{save.error.message}</span>}
      </div>
    </div>
  );
}

/** A dividend the prices show but nobody booked: book it from the broker's note (the estimate is a start). */
function BookDividend({ a, owner, onChanged }: { a: TaxAction; owner?: string; onChanged: () => void }) {
  const [amount, setAmount] = useState(a.estimate_dkk != null ? String(Math.round(a.estimate_dkk)) : "");
  const [day, setDay] = useState(a.date ?? "");
  const [tax, setTax] = useState("");
  const [force, setForce] = useState(false);
  const save = useMutation({
    mutationFn: () => api.addTx({ symbol: a.symbol!, date: day, type: "DIVIDEND", amount: Number(amount), currency: "DKK",
      withholding_tax: tax === "" ? null : Number(tax),
      portfolio_id: a.portfolio_id!, fee: 0, confirm: force, note: "booked from the Tax tab" }),
    onSuccess: onChanged,
    onError: () => setForce(true),
  });
  return (
    <div className="tab-bar small">
      <b><TickerLink symbol={a.symbol!} marker={false} /></b>
      <span>{owner} · ex-dividend {date(a.date)} · {num(a.quantity, a.quantity && a.quantity % 1 ? 2 : 0)} held</span>
      <span className="muted" title="From the step in the price on the ex-day, before any withholding tax: use the amount on the broker's dividend note">
        estimate {a.estimate_dkk != null ? `${num(a.estimate_dkk, 0)} DKK` : "–"}</span>
      <input type="date" value={day} aria-label="Pay date" onChange={(e) => setDay(e.target.value)} />
      <input type="number" min={0} step="0.01" value={amount} size={8} aria-label={`Dividend from ${a.symbol} in DKK`}
        onChange={(e) => setAmount(e.target.value)} /> DKK credited
      <input type="number" min={0} step="0.01" value={tax} size={7} placeholder="tax" aria-label={`Tax withheld on ${a.symbol} in DKK`}
        title="The tax withheld, from the dividend note (0 if none): SKAT's fields want the dividend before it"
        onChange={(e) => setTax(e.target.value)} /> DKK withheld
      <button type="button" className="btn small" disabled={!(Number(amount) > 0) || !day || save.isPending}
        onClick={() => save.mutate()}>{force ? "Save anyway" : "Book it"}</button>
      {save.isError && <span className="neg">{save.error.message}</span>}
    </div>
  );
}

/** A holding the radar can't classify: its ISIN, or its class. */
function Classify({ a, owner, onChanged }: { a: TaxAction; owner?: string; onChanged: () => void }) {
  const [isin, setIsin] = useState("");
  const [cls, setCls] = useState("");
  const save = useMutation({
    mutationFn: () => api.setInstrument(a.symbol!, { isin: isin || null, tax_class: (cls || null) as never }),
    onSuccess: onChanged,
  });
  return (
    <div className="tab-bar small">
      <b><TickerLink symbol={a.symbol!} marker={false} /></b>
      <span>{owner}{a.estimate_dkk != null && <>, {num(a.estimate_dkk, 0)} DKK</>}: {a.message.split(": ").slice(1).join(": ")}</span>
      <input value={isin} onChange={(e) => setIsin(e.target.value)} placeholder="ISIN" aria-label={`ISIN of ${a.symbol}`} size={14} />
      <select value={cls} onChange={(e) => setCls(e.target.value)} aria-label={`Class of ${a.symbol}`}>
        <option value="">class: from the ISIN</option>
        {["stock", "pl_fund", "fund", "dk_distributing"].map((c) => <option key={c} value={c}>{CLASS_LABEL[c]}</option>)}
      </select>
      <button type="button" className="btn small" disabled={(!isin && !cls) || save.isPending} onClick={() => save.mutate()}>Save</button>
      {save.isError && <span className="neg">{save.error.message}</span>}
    </div>
  );
}
