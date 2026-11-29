import { useState } from "react";
import type { TaxAccount } from "../../api/client";
import { isNum, num } from "../../lib/format";
import { KV } from "../ui";
import { Dkk } from "./common";

const KINDS = {
  result: "Result this year (incl. unrealised)",
  realised: "Realised this year",
  value: "Account value today",
} as const;
type Kind = keyof typeof KINDS;

function stored(key: string): { kind: Kind; amount: string } {
  try {
    const v = JSON.parse(localStorage.getItem(key) ?? "null");
    if (v && v.kind in KINDS) return v;
  } catch { /* private window or blocked storage: start empty */ }
  return { kind: "result", amount: "" };
}

/** A frie midler account's result for the year as a broker shows it, beside the tax figures and the bridge between
 *  them, with the broker's own figure entered here (kept in this browser only) and where a difference usually comes
 *  from. One account per depot makes each comparable with its own broker. */
export function TaxReconcile({ a, year }: { a: TaxAccount; year: number }) {
  const key = `tax-reconcile:${a.id}:${year}`;
  const [b, setB] = useState(() => stored(key));
  const r = a.result;
  if (!r) return null;
  const save = (n: typeof b) => { setB(n); try { localStorage.setItem(key, JSON.stringify(n)); } catch { /* ignore */ } };
  const ours = b.kind === "result" ? r.result : b.kind === "realised" ? r.realised : r.v_end;
  const theirs = b.amount === "" ? null : Number(b.amount);
  const diff = isNum(ours) && isNum(theirs) ? ours - theirs : null;
  const du = isNum(r.unrealised_end) && isNum(r.unrealised_start) ? r.unrealised_end - r.unrealised_start : null;
  return (
    <details className="card" open={theirs !== null}>
      <summary><b>{a.name}: compare with your broker</b>{" "}
        <span className="muted small">result this year <Dkk v={r.result} signed /></span></summary>
      <p className="small muted">The tax counts a sale against what you paid (the average cost), while a broker&apos;s
        result for the year usually starts from the value on 1 January. So a loss that had already happened by 31
        December is in this year&apos;s tax when you sell, but not in the year&apos;s result, and a gain you still hold is
        the other way round. Cash rows are not in it.</p>
      <KV rows={[
        ["Value now less value on 1 January", <Dkk v={isNum(r.v_end) && isNum(r.v_start) ? r.v_end - r.v_start : null} signed />,
          { hint: `${num(r.v_end, 0)} − ${num(r.v_start, 0)}` }],
        ["less buys, plus sales", <Dkk v={isNum(r.buys) && isNum(r.sales) ? r.sales - r.buys : null} signed />,
          { hint: `sales ${num(r.sales, 0)}, buys ${num(r.buys, 0)}` }],
        ["plus dividends booked", <Dkk v={r.dividends} signed />, { hide: !r.dividends }],
        [<b>Result this year</b>, <Dkk v={r.result} signed bold />],
        ["of which realised (what the tax counts)", <Dkk v={r.realised} signed />],
        ["of which lager on funds", <Dkk v={r.lager} signed />, { hide: !r.lager }],
        ["of which the change in unrealised", <Dkk v={du} signed />,
          { hint: `held at the end ${num(r.unrealised_end, 0)}, at the start ${num(r.unrealised_start, 0)}: a loss that was already there on 1 January counts in realised, not in the result` }],
        ["rest", <Dkk v={r.rest} signed />, { hint: "what the parts don't explain: a trade's own DKK rate against the day's closing rate, a security in two accounts sharing one average, or a missing value", hide: !r.rest || Math.abs(r.rest) < 1 }],
      ]} />
      <div className="tab-bar small">
        <label>Your broker shows{" "}
          <select value={b.kind} onChange={(e) => save({ ...b, kind: e.target.value as Kind })}>
            {Object.entries(KINDS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select></label>
        <input type="number" step="1" value={b.amount} placeholder="DKK, − for a loss" size={14} aria-label="The broker's figure in DKK"
          onChange={(e) => save({ ...b, amount: e.target.value })} />
        {diff !== null && (
          <span className={Math.abs(diff) < 1 ? "pos" : "warn-text"}>
            radar <Dkk v={ours} signed /> · difference <Dkk v={diff} signed />
          </span>
        )}
      </div>
      {diff !== null && Math.abs(diff) >= 1 && (
        <ul className="small">
          <li><b>Not the same trades:</b> rows missing, doubled or in another depot. If this account holds more than one
            depot, split it into one account per depot (Transactions: tick the rows, Move to account) and compare each.</li>
          <li><b>Holdings today differ:</b> compare the Positions tab with the broker, security by security.</li>
          <li><b>Another start:</b> a broker&apos;s realised figure may be against the value on 1 January or by FIFO; the
            tax uses the average cost.</li>
          <li><b>Currency:</b> the radar converts each trade at its day&apos;s rate (or the rate you booked); a broker may
            show it in the security&apos;s own currency.</li>
          <li><b>Dividends and fees</b> not booked here, or booked as cash rows.</li>
        </ul>
      )}
    </details>
  );
}
