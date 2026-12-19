import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, type Portfolio } from "../api/client";
import { num } from "../lib/format";
import { TaxActions } from "./tax/TaxActions";
import { TaxFields } from "./tax/TaxFields";
import { PersonBridge, PoolBridge } from "./tax/TaxBridge";
import { TaxPositions } from "./tax/TaxPositions";
import { TaxReconcile } from "./tax/TaxReconcile";
import { TaxSummary } from "./tax/TaxSummary";
const POOLS: [string, string][] = [
  ["ask_negative_tax", "ASK: negative tax"], ["pension_negative_tax", "Pension: negative tax"],
  ["listed_loss", "Listed-share loss"], ["negative_share_income", "Negative share income"],
];
const PERSON_POOLS = new Set(["listed_loss", "negative_share_income"]);

/** Who owns which account, each person's rate on capital income, and the losses carried in. */
function TaxSettings({ portfolios, onSaved, open, onToggle }: {
  portfolios: Portfolio[]; onSaved: () => void; open: boolean; onToggle: (open: boolean) => void;
}) {
  const persons = useQuery({ queryKey: ["tax-persons"], queryFn: api.taxPersons });
  const openings = useQuery({ queryKey: ["tax-openings"], queryFn: api.taxOpenings });
  const done = () => { persons.refetch(); openings.refetch(); onSaved(); };
  const owner = useMutation({
    mutationFn: ({ p, person }: { p: Portfolio; person: number | null }) => api.editPortfolio(p.id, {
      name: p.name, mode: p.mode, kind: p.kind, dividends: p.dividends, note: p.note, archived: p.archived, tags: p.tags,
      tax_person_id: person }),
    onSuccess: done,
  });
  const depot = useMutation({
    mutationFn: ({ p, d }: { p: Portfolio; d: "dk" | "foreign" | null }) => api.editPortfolio(p.id, {
      name: p.name, mode: p.mode, kind: p.kind, dividends: p.dividends, note: p.note, archived: p.archived, tags: p.tags,
      depot: d }),
    onSuccess: done,
  });
  const rate = useMutation({
    mutationFn: ({ id, name, r }: { id: number; name: string; r: number | null }) =>
      api.editTaxPerson(id, { name, capital_income_rate: r }),
    onSuccess: done,
  });
  const [o, setO] = useState({ year: new Date().getFullYear(), pool: "listed_loss", amount: "", owner: "" });
  const add = useMutation({
    mutationFn: () => api.addTaxOpening({ year: o.year, pool: o.pool as never, amount: Number(o.amount),
      ...(PERSON_POOLS.has(o.pool) ? { tax_person_id: Number(o.owner) } : { portfolio_id: Number(o.owner) }) }),
    onSuccess: () => { setO({ ...o, amount: "" }); done(); },
  });
  const del = useMutation({ mutationFn: api.deleteTaxOpening, onSuccess: done });
  const real = portfolios.filter((p) => p.mode === "real");
  const owners = PERSON_POOLS.has(o.pool) ? (persons.data ?? []).map((p) => [p.id, p.name] as const)
    : real.filter((p) => p.kind === (o.pool.startsWith("ask") ? "ask" : "pension")).map((p) => [p.id, p.name] as const);
  return (
    <details className="card" id="tax-settings" open={open} onToggle={(e) => onToggle(e.currentTarget.open)}>
      <summary><b>Who owns what, rates and losses carried in</b></summary>
      <h3>Accounts</h3>
      <ul className="small">{real.map((p) => (
        <li key={p.id}>{p.name}{" "}
          <select value={p.tax_person_id ?? ""} aria-label={`Owner of ${p.name}`}
            onChange={(e) => owner.mutate({ p, person: e.target.value ? Number(e.target.value) : null })}>
            <option value="">nobody (no estimate)</option>
            {(persons.data ?? []).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </select>
          {p.kind === "frie_midler" && <>{" "}
            <select value={p.depot ?? ""} aria-label={`Depot of ${p.name}`}
              title="Where the account is held: it decides fields 501/505 and 509/503 on the forskuds- and årsopgørelse"
              onChange={(e) => depot.mutate({ p, d: (e.target.value || null) as "dk" | "foreign" | null })}>
              <option value="">depot: not said</option>
              <option value="dk">Danish depot</option>
              <option value="foreign">foreign depot</option>
            </select></>}</li>))}</ul>
      <h3>Rate on capital income</h3>
      <p className="small muted">Your marginal rate on capital income depends on the rest of your income, so the radar
        doesn&apos;t guess it. Leave it empty and capital income is shown without a tax.</p>
      <ul className="small">{(persons.data ?? []).map((x) => (
        <li key={x.id}>{x.name}{" "}
          <input type="number" min={0} max={100} step={0.1} defaultValue={x.capital_income_rate != null ? x.capital_income_rate * 100 : ""}
            aria-label={`${x.name}'s rate on capital income, %`} onBlur={(e) => rate.mutate({ id: x.id, name: x.name,
              r: e.target.value === "" ? null : Number(e.target.value) / 100 })} /> %</li>))}</ul>
      <h3>Losses carried in</h3>
      <p className="small muted">What your årsopgørelse for the year before carries into a year. It replaces the radar&apos;s
        own count from that year, so your latest årsopgørelse is enough; enter 0 if nothing is carried.</p>
      <ul className="small">{(openings.data ?? []).map((x) => (
        <li key={x.id}>{x.year} {POOLS.find(([k]) => k === x.pool)?.[1]}: {num(x.amount, 0)} DKK{" "}
          <button type="button" className="linkish" onClick={() => del.mutate(x.id)}>remove</button></li>))}</ul>
      <div className="tab-bar small">
        <input type="number" value={o.year} aria-label="Carried into year" onChange={(e) => setO({ ...o, year: Number(e.target.value) })} />
        <select value={o.pool} aria-label="Pool" onChange={(e) => setO({ ...o, pool: e.target.value, owner: "" })}>
          {POOLS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
        <select value={o.owner} aria-label="Whose" onChange={(e) => setO({ ...o, owner: e.target.value })}>
          <option value="">choose…</option>
          {owners.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
        </select>
        <input type="number" min={0} value={o.amount} placeholder="DKK" aria-label="Amount in DKK" onChange={(e) => setO({ ...o, amount: e.target.value })} />
        <button type="button" className="btn small" disabled={!o.owner || o.amount === "" || !(Number(o.amount) >= 0) || add.isPending} onClick={() => add.mutate()}>Add</button>
        {add.isError && <span className="neg">{add.error.message}</span>}
      </div>
    </details>
  );
}

/** The tax estimate for an income year, in the order you read it: the tax per pool and how sure it is, what to do
 *  about it, how the result arises (step by step and per security), and each frie midler account against its
 *  broker. An estimate, not tax advice. */
export function TaxTab({ portfolios }: { portfolios: Portfolio[] }) {
  const qc = useQueryClient();
  const now = new Date().getFullYear();
  const first = Math.min(now, ...portfolios.filter((p) => p.first_date).map((p) => Number(p.first_date!.slice(0, 4))));
  const [year, setYear] = useState(now);
  const [settings, setSettings] = useState(false);
  const q = useQuery({ queryKey: ["tax", year], queryFn: () => api.tax(year), retry: false });
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["tax"] });
    qc.invalidateQueries({ queryKey: ["tax-openings"] });
    qc.invalidateQueries({ queryKey: ["transactions"] });
  };
  const openSettings = () => {
    setSettings(true);
    setTimeout(() => document.getElementById("tax-settings")?.scrollIntoView({ behavior: "smooth" }), 0);
  };
  const v = q.data;
  return (
    <section className="group">
      <div className="tab-bar">
        <label className="small">Income year{" "}
          <select value={year} onChange={(e) => setYear(Number(e.target.value))}>
            {Array.from({ length: now - first + 1 }, (_, i) => now - i).map((y) => <option key={y} value={y}>{y}</option>)}
          </select></label>
      </div>
      {q.isError && <p className="neg">{q.error.message}</p>}
      {v && (
        <>
          <div className="notes" role="note">
            <b>{v.disclaimer}</b>{" "}
            {v.rules?.assumed_from ? <span className="warn-text">The rules for {v.year} are assumed to be those of {v.rules.assumed_from}, not checked.</span>
              : v.rules ? <>Rules for {v.year} checked {v.rules.verified} against {v.rules.sources.map((s, i) => (
              <span key={s}>{i > 0 && ", "}<a href={s} target="_blank" rel="noreferrer">{new URL(s).hostname}</a></span>))}.</>
              : <span className="warn-text">No rules for {v.year}: the amounts are shown, no tax.</span>}
          </div>
          <TaxSummary v={v} />
          <TaxActions v={v} onChanged={refresh} onOpenSettings={openSettings} />
          <div className="grid">
            {v.persons.map((p) => <PersonBridge key={p.id} p={p} />)}
            {v.accounts.filter((a) => a.pool).map((a) => <PoolBridge key={a.id} a={a} />)}
          </div>
          {v.persons.map((p) => <TaxPositions key={p.id} p={p} v={v} />)}
          {v.persons.map((p) => <TaxFields key={p.id} p={p} v={v} />)}
          {v.accounts.filter((a) => a.kind === "frie_midler" && a.result).map((a) => <TaxReconcile key={a.id} a={a} year={v.year} />)}
          {v.accounts.some((a) => a.kind === "other" || (a.kind === "frie_midler" && a.person_id == null)) && (
            <ul className="small muted">{v.accounts.filter((a) => a.kind === "other" || (a.kind === "frie_midler" && a.person_id == null))
              .flatMap((a) => a.notes.map((n) => <li key={`${a.id}${n}`}>{a.name}: {n}</li>))}</ul>
          )}
        </>
      )}
      <TaxSettings portfolios={portfolios} onSaved={refresh} open={settings} onToggle={setSettings} />
    </section>
  );
}
