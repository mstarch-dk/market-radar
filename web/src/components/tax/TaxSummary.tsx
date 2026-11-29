import type { TaxYearView } from "../../api/client";
import { date, num } from "../../lib/format";
import { Badge } from "../ui";
import { BOUND_LABEL, BoundValue, boundBadge, Dkk } from "./common";

/** One tile per tax pool: the tax as sure as it is (estimate, at most, at least, not known), the base it is on,
 *  and how many things block it. Each links down to what to do. */
export function TaxSummary({ v }: { v: TaxYearView }) {
  const blocks = (pred: (a: TaxYearView["actions"][number]) => boolean) =>
    (v.actions ?? []).filter((a) => a.severity === "blocks" && pred(a)).length;
  return (
    <div className="tiles tax-tiles">
      {v.persons.map((p) => {
        const mine = new Set(v.accounts.filter((a) => a.kind === "frie_midler" && a.person_id === p.id).map((a) => a.id));
        const n = blocks((a) => a.person_id === p.id || (a.portfolio_id != null && mine.has(a.portfolio_id)));
        const ci = p.capital_income;
        return [
          <a key={`s${p.id}`} className="tile" href="#tax-todo">
            <span>{p.name}: share income tax (aktieindkomst)</span>
            <BoundValue b={p.bound} blocked={n ? `blocked by ${n} thing${n > 1 ? "s" : ""} to do` : undefined} />
            <span>
              <Badge kind={boundBadge(p.bound)} title={p.bound?.assumption ? `Assuming ${p.bound.assumption}` : undefined}>
                {BOUND_LABEL[p.bound?.kind ?? "none"]}</Badge>
              {p.bound?.net != null && <> on {num(p.bound.net, 0)} DKK</>}
            </span>
          </a>,
          <a key={`c${p.id}`} className="tile" href="#tax-todo">
            <span>{p.name}: capital income (funds off the list)</span>
            {ci?.base == null ? <span className="muted">not known yet</span>
              : <b><Dkk v={ci.base} signed /></b>}
            <span>{ci?.base == null ? "a holding has no class, or a fund's value is missing"
              : ci.tax != null ? `tax ${num(ci.tax, 0)} DKK at ${num((ci.rate ?? 0) * 100, 1)} %`
                : ci.base < 0 ? "negative: lowers the tax on your other income" : "no tax shown: set your rate"}</span>
          </a>,
        ];
      })}
      {v.accounts.filter((a) => a.kind === "ask" || a.kind === "pension").map((a) => (
        <a key={a.id} className="tile" href="#tax-todo">
          <span>{a.name}: {a.kind === "ask" ? "aktiesparekonto" : "pension, PAL"}{a.pool?.rate != null && <>, {num(a.pool.rate * 100, 1)} % of the return</>}</span>
          <BoundValue b={a.bound} />
          <span>
            <Badge kind={boundBadge(a.bound)} title={a.bound?.assumption ? `Assuming ${a.bound.assumption}` : undefined}>
              {BOUND_LABEL[a.bound?.kind ?? "none"]}</Badge>
            {a.pool?.ret != null && <> on a return of {num(a.pool.ret, 0)} DKK</>}
            {a.kind === "ask" && <> · settled by the bank</>}
          </span>
        </a>
      ))}
      {!v.complete_year && (
        <div className="tile">
          <span>The year isn&apos;t over</span>
          <b>Values as of {date(v.asof)}</b>
          <span>Lager and the year&apos;s result move until 31 December; realised sales are fixed.</span>
        </div>
      )}
    </div>
  );
}
