import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError, isStepUpRequired, saveFile, setStepUpHandler } from "./api";

const reply = (status: number, body: unknown) =>
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } })));

afterEach(() => { vi.unstubAllGlobals(); setStepUpHandler(null); });

describe("api error handling", () => {
  it("keeps plain text details readable", async () => {
    reply(409, { detail: "Only confirmed medicines can be scheduled" });
    await expect(api("/x")).rejects.toMatchObject({ message: "Only confirmed medicines can be scheduled", status: 409, code: null });
  });

  it("turns the step-up object into a message and a code instead of [object Object]", async () => {
    reply(401, { detail: { code: "step_up_required", scope: "export", message: "Re-enter your password to continue (export)" } });
    const err = await api("/x").catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as Error).message).toBe("Re-enter your password to continue (export)");
    expect(isStepUpRequired(err)).toBe(true);
  });

  it("joins validation errors from FastAPI", async () => {
    reply(422, { detail: [{ msg: "field required" }, { msg: "bad value" }] });
    await expect(api("/x")).rejects.toMatchObject({ message: "field required; bad value", status: 422 });
  });

  it("returns undefined for 204 and parsed JSON otherwise", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(null, { status: 204 })));
    expect(await api("/x")).toBeUndefined();
    reply(200, { ok: true });
    expect(await api("/x")).toEqual({ ok: true });
  });
});

const stepUpBody = { detail: { code: "step_up_required", scope: "export", message: "Re-enter your password to continue (export)" } };
const sequence = (...rs: Response[]) => { const f = vi.fn(async () => rs.shift()!); vi.stubGlobal("fetch", f); return f; };
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

describe("step-up handling", () => {
  it("asks the handler once with the scope, then retries the request once", async () => {
    const f = sequence(json(401, stepUpBody), json(200, { ok: 1 }));
    const handler = vi.fn(async () => true);
    setStepUpHandler(handler);
    expect(await api("/profiles/p/exports/lab")).toEqual({ ok: 1 });
    expect(handler).toHaveBeenCalledWith("export");
    expect(f).toHaveBeenCalledTimes(2);
  });

  it("does not retry when the user cancels", async () => {
    const f = sequence(json(401, stepUpBody));
    setStepUpHandler(async () => false);
    await expect(api("/x")).rejects.toMatchObject({ code: "step_up_required", scope: "export" });
    expect(f).toHaveBeenCalledTimes(1);
  });

  it("never loops: a second step-up response after retry is surfaced", async () => {
    const f = sequence(json(401, stepUpBody), json(401, stepUpBody));
    setStepUpHandler(async () => true);
    await expect(api("/x")).rejects.toBeInstanceOf(ApiError);
    expect(f).toHaveBeenCalledTimes(2);
  });

  it("saveFile surfaces errors instead of saving them as a file", async () => {
    sequence(json(409, { detail: "Nothing confirmed to export" }));
    await expect(saveFile("/x", "x.pdf")).rejects.toMatchObject({ message: "Nothing confirmed to export" });
  });
});
