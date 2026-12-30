import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, expect, it, vi } from "vitest";
import { ApiError, type TxMoveResult } from "../api/client";
import { TxMoveUndo, undoMove } from "./TxMove";

const result: TxMoveResult = { moved: [], previous: { "11": 1, "12": 2, "13": 1 } };

afterEach(() => vi.unstubAllGlobals());

it("undoes a move from several accounts in one request", async () => {
  const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ moved: [], previous: {} }), { status: 200 }));
  vi.stubGlobal("fetch", fetchMock);

  await undoMove(result);

  expect(fetchMock).toHaveBeenCalledTimes(1);
  const request = fetchMock.mock.calls[0];
  expect(request?.[0]).toBe("/api/portfolio/transactions/move/undo");
  expect(JSON.parse(request?.[1]?.body as string)).toEqual({ previous: result.previous });
});

it("shows the reason when an undo is refused", async () => {
  const reason = "Not moved: S3: sold 4 on 2026-01-01 but held 0 (split or missing buy?)";
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({
    detail: { message: reason, issues: [] },
  }), { status: 422 })));

  const error = await undoMove(result).then(() => null, (e: unknown) => e);

  expect(error).toBeInstanceOf(ApiError);
  if (!(error instanceof Error)) throw new Error("The refused undo did not return an error");
  const html = renderToStaticMarkup(<TxMoveUndo result={result} name={(id) => `Account ${id}`} pending={false}
    error={error} onUndo={() => {}} onDismiss={() => {}} />);
  expect(html).toContain("Undo");
  expect(html).toContain('role="alert"');
  expect(html).toContain(reason);
});
