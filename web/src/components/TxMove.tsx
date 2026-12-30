import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, type Portfolio, type TxMoveResult } from "../api/client";
import { PORTFOLIO_KEYS } from "./TxForm";

export function undoMove(r: TxMoveResult) {
  return api.undoTx(r.previous);
}

function TxMoveUndoError({ error }: { error: Error | null }) {
  return error ? <span className="neg small" role="alert">{error.message}</span> : null;
}

export function TxMoveUndo({ result, name, pending, error, onUndo, onDismiss }: {
  result: TxMoveResult;
  name: (id: number) => string;
  pending: boolean;
  error: Error | null;
  onUndo: () => void;
  onDismiss: () => void;
}) {
  return (
    <div className="notes undo" role="status">
      Moved {result.moved.length} row{result.moved.length === 1 ? "" : "s"}
      {result.moved[0] && <> to {name(result.moved[0].portfolio_id)}</>}.{" "}
      <button type="button" className="btn small" onClick={onUndo} disabled={pending}>Undo</button>
      <button type="button" className="linkish small" onClick={onDismiss}>dismiss</button>
      <TxMoveUndoError error={error} />
    </div>
  );
}

/** Move the ticked transactions to another account in one go (one account per depot, say), with undo: each row
 *  goes back to the account it came from. */
export function TxMoveBar({ selected, accounts, onClear }: { selected: Set<number>; accounts: Portfolio[]; onClear: () => void }) {
  const qc = useQueryClient();
  const [to, setTo] = useState("");
  const [last, setLast] = useState<TxMoveResult | null>(null);
  const refresh = () => PORTFOLIO_KEYS.forEach((k) => qc.invalidateQueries({ queryKey: k }));
  const undo = useMutation({
    mutationFn: undoMove,
    onSuccess: () => { setLast(null); refresh(); },
  });
  const move = useMutation({
    mutationFn: () => api.moveTx([...selected], Number(to)),
    onSuccess: (r) => { setLast(r); undo.reset(); onClear(); refresh(); },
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
      {last && <TxMoveUndo result={last} name={name} pending={undo.isPending} error={undo.error}
        onUndo={() => undo.mutate(last)} onDismiss={() => setLast(null)} />}
    </>
  );
}
