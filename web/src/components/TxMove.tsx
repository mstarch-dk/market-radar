import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, type Portfolio, type TxMoveResult } from "../api/client";
import { PORTFOLIO_KEYS } from "./TxForm";

/** Move the ticked transactions to another account in one go (one account per depot, say), with undo: each row
 *  goes back to the account it came from. */
export function TxMoveBar({ selected, accounts, onClear }: { selected: Set<number>; accounts: Portfolio[]; onClear: () => void }) {
  const qc = useQueryClient();
  const [to, setTo] = useState("");
  const [last, setLast] = useState<TxMoveResult | null>(null);
  const refresh = () => PORTFOLIO_KEYS.forEach((k) => qc.invalidateQueries({ queryKey: k }));
  const move = useMutation({
    mutationFn: () => api.moveTx([...selected], Number(to)),
    onSuccess: (r) => { setLast(r); onClear(); refresh(); },
  });
  const undo = useMutation({
    mutationFn: async (r: TxMoveResult) => {
      const back = new Map<number, number[]>();
      for (const [id, pid] of Object.entries(r.previous)) back.set(pid, [...(back.get(pid) ?? []), Number(id)]);
      for (const [pid, ids] of back) await api.moveTx(ids, pid);
    },
    onSuccess: () => { setLast(null); refresh(); },
  });
  const name = (id: number) => accounts.find((a) => a.id === id)?.name ?? `#${id}`;
  return (
    <>
      {selected.size > 0 && (
        <div className="notes tab-bar" role="status">
          <b>{selected.size} selected</b>
          <label className="small">Move to{" "}
            <select value={to} onChange={(e) => setTo(e.target.value)} aria-label="Account to move the rows to">
              <option value="">choose an account…</option>
              {accounts.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
            </select></label>
          <button type="button" className="btn small primary" disabled={!to || move.isPending} onClick={() => move.mutate()}>Move</button>
          <button type="button" className="linkish small" onClick={onClear}>clear</button>
          <span className="small muted">The tax is unchanged when both are frie midler of the same person (one average per
            person); each account can then be compared with its own broker on the Tax tab.</span>
          {move.isError && <span className="neg small">{move.error.message}</span>}
        </div>
      )}
      {last && (
        <div className="notes undo" role="status">
          Moved {last.moved.length} row{last.moved.length === 1 ? "" : "s"}
          {last.moved[0] && <> to {name(last.moved[0].portfolio_id)}</>}.{" "}
          <button type="button" className="btn small" onClick={() => undo.mutate(last)} disabled={undo.isPending}>Undo</button>
          <button type="button" className="linkish small" onClick={() => setLast(null)}>dismiss</button>
        </div>
      )}
    </>
  );
}
