/**
 * Unit tests for the bridgeCall utility.
 */

import { describe, it, expect, vi, afterEach } from "vitest";
import { bridgeCall, errorResult, missingActionText } from "../src/util.js";
import { BridgeHttpError, BridgeTimeoutError, BridgeUnreachableError, CC5Bridge } from "../src/cc5-bridge.js";

describe("bridgeCall", () => {
  it("returns formatted success text when the fn resolves", async () => {
    const result = await bridgeCall(
      () => Promise.resolve("raw value"),
      (v) => `Got: ${v}`
    );
    expect(result.content[0].text).toBe("Got: raw value");
    expect(result.content[0].type).toBe("text");
  });

  it("returns CC5 bridge error text when fn rejects with an Error", async () => {
    const result = await bridgeCall(
      () => Promise.reject(new Error("timeout")),
      () => "should not reach"
    );
    expect(result.content[0].text).toContain("CC5 bridge error: timeout");
  });

  it("asks whether CC5 is running only when CC5 could not be reached", async () => {
    const down = await bridgeCall(() => Promise.reject(new BridgeUnreachableError("fetch failed (connect ECONNREFUSED 127.0.0.1:5101)")), () => "no");
    expect(down.content[0].text).toBe(
      "CC5 bridge error: fetch failed (connect ECONNREFUSED 127.0.0.1:5101). Is CC5 running with the MCP Bridge plugin?");
    // C2 (F-21): CC5's own refusal (400), a dialog wait (409) and a timeout (504) keep CC5's text; only transport
    // problems say "CC5 bridge error".
    const refused = await bridgeCall(() => Promise.reject(new BridgeHttpError("No avatar in scene", 400)), () => "no");
    expect(refused.content[0].text).toBe("No avatar in scene");
    expect(refused.isError).toBe(true);
    const waiting = await bridgeCall(() => Promise.reject(new BridgeHttpError(
      'CC5 is waiting for an answer to "Replace?". The command is still running as job cmd_1.', 409)), () => "no");
    expect(waiting.content[0].text).toBe('CC5 is waiting for an answer to "Replace?". The command is still running as job cmd_1.');
    const forbidden = await bridgeCall(() => Promise.reject(new BridgeHttpError("Forbidden", 403)), () => "no");
    expect(forbidden.content[0].text).toBe("CC5 bridge error: Forbidden");
    const busy = await bridgeCall(() => Promise.reject(new BridgeHttpError(
      "CC5 timed out (still running): CC5 is still working on this command. Check the scene before retrying; the command may still complete.", 504)), () => "no");
    expect(busy.content[0].text).not.toContain("Is CC5 running");
    expect(busy.content[0].text).toContain("still running");
  });

  it("keeps CC5's text for a 504, whether the command still runs or was cancelled (C2 review)", async () => {
    const running = "CC5 timed out (still running): CC5 is still working on this command. Check the scene before " +
      "retrying; the command may still complete.";
    const cancelled = "CC5 timed out (cancelled): Timed out before CC5 started the command; it was cancelled and will not run.";
    for (const text of [running, cancelled]) {
      const r = await bridgeCall(() => Promise.reject(new BridgeHttpError(text, 504)), () => "no");
      expect(r.content[0].text).toBe(text);
      expect(r.isError).toBe(true);
    }
  });

  it("shows a client-side timeout as it is, not as a connection fault (C2 review)", async () => {
    const text = "No reply from CC5 within 35s. CC5 may still be running this command; check the scene " +
      "(list_avatars / capture_viewport) before retrying.";
    const r = await bridgeCall(() => Promise.reject(new BridgeTimeoutError(text)), () => "no");
    expect(r.content[0].text).toBe(text);
    expect(r.isError).toBe(true);
  });

  it("puts one period before the question when the message already ends with one", async () => {
    const r = await bridgeCall(() => Promise.reject(new BridgeUnreachableError("fetch failed.")), () => "no");
    expect(r.content[0].text).toBe("CC5 bridge error: fetch failed. Is CC5 running with the MCP Bridge plugin?");
  });

  it("returns CC5 bridge error text when fn rejects with a string", async () => {
    const result = await bridgeCall(
      () => Promise.reject("plain string error"),
      () => "should not reach"
    );
    expect(result.content[0].text).toContain("CC5 bridge error: plain string error");
  });

  it("returns a single content item", async () => {
    const result = await bridgeCall(
      () => Promise.resolve(42),
      (v) => `Value is ${v}`
    );
    expect(result.content).toHaveLength(1);
  });

  it("does not call formatSuccess when fn rejects", async () => {
    let called = false;
    await bridgeCall(
      () => Promise.reject(new Error("err")),
      () => { called = true; return "text"; }
    );
    expect(called).toBe(false);
  });

  it("passes the resolved value to formatSuccess", async () => {
    const data = { id: "av1", name: "Hero" };
    const result = await bridgeCall(
      () => Promise.resolve(data),
      (v) => `Avatar: ${v.name}`
    );
    expect(result.content[0].text).toBe("Avatar: Hero");
  });

  it("handles null as a successful resolved value", async () => {
    const result = await bridgeCall(
      () => Promise.resolve(null),
      (v) => (v === null ? "no value" : "has value")
    );
    expect(result.content[0].text).toBe("no value");
  });

  it("returns content array with type as literal 'text'", async () => {
    const result = await bridgeCall(
      () => Promise.resolve("ok"),
      (v) => v
    );
    expect(result.content[0].type).toBe("text");
  });
});

describe("bridgeCall isError", () => {
  it("flags thrown errors", async () => {
    const r = await bridgeCall(() => Promise.reject(new Error("x")), () => "no");
    expect(r.isError).toBe(true);
  });

  it("flags success:false results", async () => {
    const r = await bridgeCall(() => Promise.resolve({ success: false, error: "bad" }), (v) => `Failed: ${v.error}`);
    expect(r.isError).toBe(true);
    expect(r.content[0].text).toBe("Failed: bad");
  });

  it("does not flag successes", async () => {
    const r = await bridgeCall(() => Promise.resolve({ success: true }), () => "ok");
    expect(r.isError).toBeUndefined();
  });
});

describe("errorResult", () => {
  it("wraps text as an error", () => {
    expect(errorResult("nope")).toEqual({ content: [{ type: "text", text: "nope" }], isError: true });
  });
});

/**
 * missingActionText: the installed CC5 plugin is older than the repo (install-plugin.ps1 was not re-run). server.py answers
 * a job action it does not have with 400 "Action cannot run as a job: <action>" and a POST route it does not have with
 * 404 "Not found: <path>". Either would read as "CC5 bridge error: Not found" without it.
 */
describe("missingActionText", () => {
  const reinstall = (tool: string) =>
    `The installed CC5 plugin predates ${tool}: reinstall it with install-plugin.ps1 (Administrator), then restart CC5.`;

  it("turns a 404 'Not found' (a route the older plugin does not have) into the reinstall text", () => {
    const err = new BridgeHttpError("Not found: /scene/transfer_skin_weights", 404);
    expect(missingActionText(err, "transfer_skin_weights")).toBe(reinstall("transfer_skin_weights"));
  });

  it("turns a 400 'Action cannot run as a job' (a job action the older plugin does not have) into the reinstall text", () => {
    const err = new BridgeHttpError("Action cannot run as a job: create_actor_mixer", 400);
    expect(missingActionText(err, "create_actor_mixer")).toBe(reinstall("create_actor_mixer"));
  });

  it("names the tool it is given", () => {
    const err = new BridgeHttpError("Not found: /x", 404);
    expect(missingActionText(err, "open_ai_mesh_generator")).toContain("predates open_ai_mesh_generator:");
    expect(missingActionText(err, "search_store")).toContain("predates search_store:");
  });

  it("leaves a 404 about a job alone: the job is gone, the plugin is not old", () => {
    expect(missingActionText(new BridgeHttpError("Unknown job: cmd_7", 404), "create_actor_mixer")).toBeNull();
  });

  it("leaves the plugin's own 400 refusals alone", () => {
    for (const text of ["Missing required field(s): item_name", "Hair has no skin-weight transfer in CC5.",
      "No avatar in scene", "Item not found: Hat_Browm. Worn now: Hat_Brown."]) {
      expect(missingActionText(new BridgeHttpError(text, 400), "transfer_skin_weights"), text).toBeNull();
    }
  });

  it("needs the status as well as the words", () => {
    expect(missingActionText(new BridgeHttpError("Not found: /x", 500), "t")).toBeNull();
    expect(missingActionText(new BridgeHttpError("Not found: /x", 400), "t")).toBeNull();
    expect(missingActionText(new BridgeHttpError("Action cannot run as a job: x", 404), "t")).toBeNull();
    expect(missingActionText(new BridgeHttpError("Action cannot run as a job: x", 504), "t")).toBeNull();
  });

  it("leaves every other error alone", () => {
    for (const err of [new Error("Not found: /x"), new BridgeUnreachableError("fetch failed"),
      new BridgeTimeoutError("No reply from CC5 within 35s."), new BridgeHttpError("Forbidden", 403),
      new BridgeHttpError("CC5 rejected the bridge token.", 401), "Not found: /x", null, undefined, { status: 404 }]) {
      expect(missingActionText(err, "t"), String(err)).toBeNull();
    }
  });

  describe("against the errors the real client builds from the plugin's replies", () => {
    afterEach(() => {
      vi.unstubAllGlobals();
    });

    const reply = (status: number, body: unknown) => vi.stubGlobal("fetch", vi.fn().mockResolvedValue({
      ok: status >= 200 && status < 300,
      status,
      json: () => Promise.resolve(body),
      text: () => Promise.resolve(JSON.stringify(body)),
    }));

    it("recognises the 404 an older plugin sends for a route it does not have (server.py do_POST)", async () => {
      reply(404, { error: "Not found: /scene/transfer_skin_weights" });
      const err = await new CC5Bridge("http://localhost:5101").transferSkinWeights("Hat_Brown").catch((e: unknown) => e);
      expect(err).toBeInstanceOf(BridgeHttpError);
      expect(missingActionText(err, "transfer_skin_weights")).toBe(reinstall("transfer_skin_weights"));
    });

    it("recognises the 400 an older plugin sends for a job action it does not have (server.py _start_job)", async () => {
      reply(400, { error: "Action cannot run as a job: create_actor_mixer" });
      const err = await new CC5Bridge("http://localhost:5101").startJob("create_actor_mixer", {}).catch((e: unknown) => e);
      expect(err).toBeInstanceOf(BridgeHttpError);
      expect(missingActionText(err, "create_actor_mixer")).toBe(reinstall("create_actor_mixer"));
    });

    it("does not take a job the plugin forgot for an old plugin (server.py _job_status)", async () => {
      reply(404, { error: "Unknown job: cmd_7" });
      const err = await new CC5Bridge("http://localhost:5101").getJob("cmd_7").catch((e: unknown) => e);
      expect(err).toBeInstanceOf(BridgeHttpError);
      expect(missingActionText(err, "create_actor_mixer")).toBeNull();
    });
  });
});
