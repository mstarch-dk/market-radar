import type { ReactNode } from "react";
import type { TaxBound } from "../../api/client";
import { isNum, num, type Maybe } from "../../lib/format";

export const CLASS_LABEL: Record<string, string> = {
  stock: "share", pl_fund: "positive-list fund", fund: "fund off the list", dk_distributing: "Danish distributing fund",
  unknown: "unknown",
};

/** An amount in DKK, signed as it counts (a loss is negative); missing shows as "–" with the reason on hover. */
export function Dkk({ v, why = "Unknown: see What to do", signed = false, bold = false }: {
  v: Maybe; why?: string; signed?: boolean; bold?: boolean;
}) {
  if (!isNum(v)) return <span className="muted" title={why}>–</span>;
  const text = `${signed && v > 0 ? "+" : ""}${num(v, 0)} DKK`;
  const cls = signed ? (v > 0 ? "pos" : v < 0 ? "neg" : "") : "";
  return bold ? <b className={cls}>{text}</b> : <span className={cls}>{text}</span>;
}

export const BOUND_LABEL: Record<TaxBound["kind"], string> = {
  exact: "Estimate", at_most: "At most", at_least: "At least", none: "Not known yet",
};

/** The tax figure as sure as it is: exact, at most / at least with the assumption, or blocked. */
export function BoundValue({ b, blocked }: { b: TaxBound | null | undefined; blocked?: ReactNode }) {
  if (!b || b.kind === "none" || !isNum(b.tax)) return <span className="muted">{blocked ?? "not known yet"}</span>;
  return (
    <span title={b.assumption ? `Assuming ${b.assumption}` : undefined}>
      {b.kind === "at_most" ? "at most " : b.kind === "at_least" ? "at least " : ""}<b>{num(b.tax, 0)} DKK</b>
    </span>
  );
}

/** The badge colour for how sure a figure is. */
export const boundBadge = (b: TaxBound | null | undefined): "pos" | "warn" | "neg" =>
  !b || b.kind === "none" ? "neg" : b.kind === "exact" ? "pos" : "warn";
