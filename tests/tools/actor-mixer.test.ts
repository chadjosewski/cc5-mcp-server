/**
 * Unit tests for registerActorMixerTools and formatMixerResult (ActorMIXER 1.1, which comes with CC5 5.2).
 *
 * create_actor_mixer starts a bridge job: the plugin fills in CC5's "Create Mixer Assets" window and clicks Cancel (a dry
 * run) or Create in one synchronous command. confirm_create is the safety gate: false => dry run, true => Create once.
 * The tool never answers CC5's overwrite question (Yes / No, no Cancel): the job stops there with MIXER_OVERWRITE_RULE and
 * the user chooses.
 */

import fs from "node:fs";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { z } from "zod";
import { CC5Bridge } from "../../src/cc5-bridge.js";
import { formatMixerResult, registerActorMixerTools } from "../../src/tools/actor-mixer.js";
import { MIXER_OVERWRITE_RULE } from "../../src/prompts/content-rules.js";
import { createMockBridge, mockJobs } from "../helpers/mock-bridge.js";
import type { MockBridge } from "../helpers/mock-bridge.js";
import { createMockServer } from "../helpers/mock-server.js";
import type { CreateActorMixerResult } from "../../src/types.js";

// ── fixtures ────────────────────────────────────────────────────────────────

const CUSTOM = "C:/Users/Public/Documents/Reallusion/Reallusion Custom";
const FILES = [
  `${CUSTOM}/Actor/Avatar Control/2026-10-30-12-00-00_camila_body.ccCustomSlider`,
  `${CUSTOM}/ActorMIXER/Body/Camila_Body.ccMixerPreset`,
  `${CUSTOM}/ActorMIXER/Head/Camila_Head.ccMixerPreset`,
];

const DRY_RUN_RESULT: CreateActorMixerResult = {
  success: true,
  dry_run: true,
  created: false,
  morph_name: "Camila",
  settings: ["morph_name: Camila", "use_parts_folder: true", "head_parts.eyes: true", "save_avatar_presets.enabled: false"],
  notes: [],
};

const CREATED_RESULT: CreateActorMixerResult = {
  success: true,
  dry_run: false,
  created: true,
  morph_name: "Camila",
  files_written: FILES,
  notes: [],
};

/** success true with created false: whether Create's click finishes before it returns is not verified. */
const NO_FILE_RESULT: CreateActorMixerResult = {
  success: true,
  dry_run: false,
  created: false,
  morph_name: "Camila",
  files_written: [],
  notes: [
    `Create returned, but no file appeared or changed in ${CUSTOM}/ActorMIXER or ${CUSTOM}/Actor/Avatar Control.`,
    "Create Mixer Assets was still open when Create returned, so CC5 may still be writing files: check the window in CC5.",
  ],
};

const FAILURE_RESULT: CreateActorMixerResult = {
  success: false,
  error: "Create Mixer Assets did not open.",
  created: false,
  dry_run: true,
};

const TRIAL_RESULT: CreateActorMixerResult = {
  success: false,
  error:
    "Cannot create ActorMIXER assets: the current avatar contains TRIAL content " +
    "(IsTrialContentMode is true). The plugin refuses to generate mixer presets " +
    "from trial content. Replace the trial asset(s) with owned/purchased " +
    "equivalents, or load a non-trial avatar, then retry.",
  trial_content: true,
  created: false,
  dry_run: true,
};

/** ActorMIXER 1.1's overwrite question as the bridge reports it (live, CC5 5.2): no Cancel, and No is not one. */
const OVERWRITE = {
  title: "Character Creator 5",
  text: "A MIXER Preset with the same name already exists in the target location. Do you want to overwrite it?",
  buttons: ["Yes", "No"],
  text_read: true,
};
const JOB = "cmd_ab12cd34_3";
/** The plugin's text for a command waiting in that window (server.py _waiting_dialog_error). */
const overwriteWaiting = (id: string) =>
  'CC5 is waiting for an answer to "A MIXER Preset with the same name already exists in the target location. Do you ' +
  'want to overwrite it?" (the "Character Creator 5" window). Buttons: Yes, No. The command is still running as job ' +
  `${id}: answer it with answer_cc5_dialog (ask the user when it is a real choice), then check its result with ` +
  `job_status("${id}").`;

// ── setup ───────────────────────────────────────────────────────────────────

let bridge: MockBridge;
let server: ReturnType<typeof createMockServer>;

beforeEach(() => {
  bridge = createMockBridge();
  server = createMockServer();
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  registerActorMixerTools(server as any, bridge as any);
});

afterEach(() => {
  vi.useRealTimers();
});

const handler = () => server.getRegisteredTool("create_actor_mixer");
const registered = () => server.tool.mock.calls.find((c: unknown[]) => c[0] === "create_actor_mixer") as unknown[];
const schema = () => z.object(registered()[2] as z.ZodRawShape);

// ── registration ─────────────────────────────────────────────────────────────

describe("registerActorMixerTools – registration", () => {
  it("registers exactly 1 tool", () => {
    expect(server.tool).toHaveBeenCalledTimes(1);
  });

  it("registers create_actor_mixer", () => {
    expect(server.tool).toHaveBeenCalledWith(
      "create_actor_mixer",
      expect.any(String),
      expect.any(Object),
      expect.any(Function)
    );
  });

  it("has no bridge client method for the removed /actor_mixer/create route", () => {
    expect(CC5Bridge.prototype).not.toHaveProperty("createActorMixer");
    expect(createMockBridge()).not.toHaveProperty("createActorMixer");
  });
});

// ── schema ───────────────────────────────────────────────────────────────────

describe("create_actor_mixer – schema", () => {
  it("limits morph_name to 30 characters, the dialog's limit", () => {
    expect(schema().safeParse({ morph_name: "x".repeat(30) }).success).toBe(true);
    expect(schema().safeParse({ morph_name: "x".repeat(31) }).success).toBe(false);
  });

  it("takes wait_seconds from 0 to 300 and defaults it to 180", () => {
    expect(schema().parse({}).wait_seconds).toBe(180);
    expect(schema().safeParse({ wait_seconds: 0 }).success).toBe(true);
    expect(schema().safeParse({ wait_seconds: 300 }).success).toBe(true);
    expect(schema().safeParse({ wait_seconds: 301 }).success).toBe(false);
    expect(schema().safeParse({ wait_seconds: -1 }).success).toBe(false);
    expect(schema().safeParse({ wait_seconds: 1.5 }).success).toBe(false);
  });

  it("defaults confirm_create to false (safety gate), and sets no other default", () => {
    // The plugin applies the window's own defaults (use_parts_folder and save_presets.body_parts are on): the body
    // carries only what was given.
    expect(schema().parse({})).toEqual({ confirm_create: false, wait_seconds: 180 });
  });

  it("takes the 1.1 body parts and the 1.0 names, which it describes as old names of body_ratio and body_shape", () => {
    const parsed = schema().parse({ body_parts: { body_shape: true, body_ratio: false, body: true, torso: false } });
    expect(parsed.body_parts).toEqual({ body_shape: true, body_ratio: false, body: true, torso: false });
    const shape = (registered()[2] as Record<string, z.ZodTypeAny>).body_parts as z.ZodOptional<z.ZodObject<Record<string, z.ZodTypeAny>>>;
    const fields = shape.unwrap().shape;
    expect(fields.body.description).toMatch(/1\.0.*body_ratio/);
    expect(fields.torso.description).toMatch(/1\.0.*body_shape/);
  });

  it("takes save_presets.body_parts and the five Save Avatar Presets check boxes", () => {
    const parsed = schema().parse({
      save_presets: { enabled: true, character: true, head: false, head_parts: true, body: false, body_parts: false },
      save_avatar_presets: {
        enabled: true, full_body_morph: true, head_morph_skin: false, body_morph: true, full_body_morph_skin: false,
        head_morph: true,
      },
    });
    expect(parsed.save_presets).toEqual({ enabled: true, character: true, head: false, head_parts: true, body: false, body_parts: false });
    expect(parsed.save_avatar_presets).toEqual({
      enabled: true, full_body_morph: true, head_morph_skin: false, body_morph: true, full_body_morph_skin: false, head_morph: true,
    });
  });

  it("describes the tool: dry run by default, a job, the overwrite rule, never answering; under 2,000 characters", () => {
    const description = registered()[1] as string;
    expect(description.length).toBeLessThan(2000);
    expect(description).toContain("ActorMIXER 1.1");
    expect(description).toContain("confirm_create defaults to false");
    expect(description).toContain("wait_seconds (default 180)");
    expect(description).toContain("job_status");
    expect(description).toContain(MIXER_OVERWRITE_RULE);
    expect(description).toContain("never answers it");
    // The list is what changed in the two folders the plugin watches, and the description says so.
    expect(description).toContain("files that appeared or changed in CC5's ActorMIXER and Actor/Avatar Control folders");
    // How the user's choice is given: the button, and `expect` so the click cannot land on another window.
    expect(description).toContain("button Yes or No, expect 'same name already exists'");
    expect(description).not.toContain("ActorMIXER PRO");
    // A CC5 older than 5.2 is refused before anything is triggered. ActorMIXER 1.0 on CC5 5.2 was not checked live
    // (findings B7): its modal window would hold the job, so the description claims no refusal for it.
    expect(description).toContain("a CC5 older than 5.2 is refused and nothing changes");
    expect(description).toContain("ActorMIXER 1.0 on CC5 5.2 was not checked");
    expect(description).not.toContain("an older one is refused");
  });
});

// ── the job call ─────────────────────────────────────────────────────────────

describe("create_actor_mixer handler – job call", () => {
  it("runs as a job and lists the files written", async () => {
    const started = mockJobs(bridge, { create_actor_mixer: CREATED_RESULT });
    const result = await handler()({ confirm_create: true, morph_name: "Camila" });
    expect(started).toHaveLength(1);
    expect(started[0].action).toBe("create_actor_mixer");
    expect(started[0].params).toStrictEqual({ confirm_create: true, morph_name: "Camila" });
    expect(result.isError).toBeUndefined();
    expect(result.content[0].type).toBe("text");
    expect(result.content[0].text).toBe(
      ["Created mixer assets for Camila: 3 files written:", ...FILES.map((f) => `- ${f}`)].join("\n"));
  });

  it("sends confirm_create as a JSON boolean and only the fields that were given", async () => {
    const started = mockJobs(bridge, { create_actor_mixer: DRY_RUN_RESULT });
    await handler()({ confirm_create: false });
    expect(started[0].params).toStrictEqual({ confirm_create: false });
    // Omitted: the zod default is applied by the SDK; a call without it is still a dry run.
    await handler()({});
    expect(started[1].params).toStrictEqual({ confirm_create: false });
    // Fields that are undefined are not sent.
    await handler()({ confirm_create: true, morph_name: undefined, slider_path: undefined, head_parts: undefined });
    expect(started[2].params).toStrictEqual({ confirm_create: true });
  });

  it("forwards the nested options as given, with the 1.1 names", async () => {
    const started = mockJobs(bridge, { create_actor_mixer: CREATED_RESULT });
    const options = {
      confirm_create: true,
      morph_name: "Hero",
      slider_path: "Custom/Heroes",
      use_parts_folder: false,
      head_parts: { eyes: false, nose: true, head_shape: false },
      body_parts: { body_shape: true, body_ratio: false },
      save_presets: { enabled: true, character: true, body_parts: false },
      save_avatar_presets: { enabled: true, full_body_morph: true, head_morph_skin: false },
    };
    await handler()(options);
    expect(started[0].params).toStrictEqual(options);
  });

  it("sends the old body/torso names as given: the plugin maps them", async () => {
    const started = mockJobs(bridge, { create_actor_mixer: DRY_RUN_RESULT });
    await handler()({ confirm_create: false, body_parts: { body: true, torso: false } });
    expect(started[0].params).toStrictEqual({ confirm_create: false, body_parts: { body: true, torso: false } });
  });

  it("waits up to wait_seconds, 180 by default, then hands back the job id", async () => {
    vi.useFakeTimers();
    bridge.startJob.mockResolvedValue({ job_id: JOB });
    bridge.getJob.mockResolvedValue({ job_id: JOB, action: "create_actor_mixer", status: "running" });
    let settled = false;
    const pending = handler()({ confirm_create: true }).then((r) => { settled = true; return r; });
    await vi.advanceTimersByTimeAsync(179_000);
    expect(settled).toBe(false);
    await vi.advanceTimersByTimeAsync(2_000);
    const result = await pending;
    expect(result.isError).toBeUndefined();
    expect(result.content[0].text).toContain(`Still running in CC5 (job ${JOB})`);
    expect(result.content[0].text).toContain("Do not start the same operation again");
  });

  it("uses wait_seconds as the wait, in seconds", async () => {
    vi.useFakeTimers();
    bridge.startJob.mockResolvedValue({ job_id: JOB });
    bridge.getJob.mockResolvedValue({ job_id: JOB, action: "create_actor_mixer", status: "running" });
    let settled = false;
    const pending = handler()({ confirm_create: true, wait_seconds: 5 }).then((r) => { settled = true; return r; });
    await vi.advanceTimersByTimeAsync(4_000);
    expect(settled).toBe(false);
    await vi.advanceTimersByTimeAsync(2_000);
    expect((await pending).content[0].text).toContain(`Still running in CC5 (job ${JOB})`);
  });
});

// ── dry run (confirm_create=false) ───────────────────────────────────────────

describe("create_actor_mixer handler – dry run", () => {
  it("says nothing was created and lists the settings", async () => {
    mockJobs(bridge, { create_actor_mixer: DRY_RUN_RESULT });
    const result = await handler()({ confirm_create: false });
    expect(result.isError).toBeUndefined();
    expect(result.content[0].text).toBe([
      "Dry run: Create Mixer Assets was filled in and cancelled; nothing was created.",
      "Settings:",
      "- morph_name: Camila",
      "- use_parts_folder: true",
      "- head_parts.eyes: true",
      "- save_avatar_presets.enabled: false",
    ].join("\n"));
    expect(result.content[0].text).not.toContain("Created");
  });

  it("shows the plugin's notes, such as an old option name that was mapped", async () => {
    const mapped = "body_parts.torso is now body_parts.body_shape (ActorMIXER 1.1)";
    mockJobs(bridge, { create_actor_mixer: { ...DRY_RUN_RESULT, notes: [mapped] } });
    const result = await handler()({ confirm_create: false, body_parts: { torso: true } });
    const lines = result.content[0].text.split("\n");
    expect(lines.at(-1)).toBe(mapped);
    expect(lines[0]).toBe("Dry run: Create Mixer Assets was filled in and cancelled; nothing was created.");
  });
});

// ── real create (confirm_create=true) ────────────────────────────────────────

describe("create_actor_mixer handler – create", () => {
  it("shows the plugin's notes after the files written", async () => {
    const note = `CC5 did not give its Custom data path, so the files were looked for under ${CUSTOM}.`;
    mockJobs(bridge, { create_actor_mixer: { ...CREATED_RESULT, notes: [note] } });
    const result = await handler()({ confirm_create: true });
    expect(result.content[0].text).toBe(
      ["Created mixer assets for Camila: 3 files written:", ...FILES.map((f) => `- ${f}`), note].join("\n"));
  });

  it("says one file, not '1 files'", async () => {
    mockJobs(bridge, { create_actor_mixer: { ...CREATED_RESULT, files_written: [FILES[1]] } });
    const result = await handler()({ confirm_create: true });
    expect(result.content[0].text).toBe(`Created mixer assets for Camila: 1 file written:\n- ${FILES[1]}`);
  });

  it("does not say Created when CC5 reported no file written, and shows the notes", async () => {
    mockJobs(bridge, { create_actor_mixer: NO_FILE_RESULT });
    const result = await handler()({ confirm_create: true });
    const text = result.content[0].text;
    expect(text).not.toContain("Created");
    expect(text.split("\n")[0]).toBe("Create was clicked for Camila, but CC5 reported no file written.");
    for (const note of NO_FILE_RESULT.notes ?? []) expect(text).toContain(note);
    // The plugin reported success: this is not a failure, and it lists no files.
    expect(result.isError).toBeUndefined();
    expect(text).not.toContain("files written:");
  });
});

// ── CC5's overwrite question ─────────────────────────────────────────────────

describe("create_actor_mixer handler – CC5's overwrite question", () => {
  it("stops the call with the rule and no click", async () => {
    vi.useFakeTimers();
    bridge.startJob.mockResolvedValue({ job_id: JOB });
    // Create is running; one poll later CC5 asks the question.
    bridge.getJob
      .mockResolvedValueOnce({ job_id: JOB, action: "create_actor_mixer", status: "running" })
      .mockResolvedValue({ job_id: JOB, action: "create_actor_mixer", status: "running", dialog: OVERWRITE,
        dialog_message: overwriteWaiting(JOB) });
    const pending = handler()({ confirm_create: true, morph_name: "Camila" });
    await vi.advanceTimersByTimeAsync(1_000);
    const result = await pending;
    expect(result.isError).toBe(true);
    expect(result.content[0].text).toContain(MIXER_OVERWRITE_RULE);
    // Exactly the plugin's text and the rule: no note says this run answered anything.
    expect(result.content[0].text).toBe(`${overwriteWaiting(JOB)}\n${MIXER_OVERWRITE_RULE}`);
    expect(bridge.answerDialog).not.toHaveBeenCalled();
    expect(bridge.getDialog).not.toHaveBeenCalled();
    expect(bridge.getJob).toHaveBeenCalledTimes(2);
  });

  it("says what Yes and No do, and that there is no Cancel, so the user can choose", async () => {
    bridge.startJob.mockResolvedValue({ job_id: JOB });
    bridge.getJob.mockResolvedValue({ job_id: JOB, action: "create_actor_mixer", status: "running", dialog: OVERWRITE,
      dialog_message: overwriteWaiting(JOB) });
    const text = (await handler()({ confirm_create: true, morph_name: "Camila" })).content[0].text;
    expect(text).toContain("has no Cancel");
    expect(text).toContain("Yes overwrites the existing MIXER presets of that name");
    // No is not a cancel: it saves another full set.
    expect(text).toContain("No keeps them and saves the new set as <name>_0");
    expect(text).toContain("Show the user both meanings and let them choose.");
  });

  it("finds the question in the waiting text when the job's record has no dialog", async () => {
    bridge.startJob.mockResolvedValue({ job_id: JOB });
    bridge.getJob.mockResolvedValue({ job_id: JOB, action: "create_actor_mixer", status: "running",
      dialog_message: overwriteWaiting(JOB) });
    const result = await handler()({ confirm_create: true });
    expect(result.isError).toBe(true);
    expect(result.content[0].text).toBe(`${overwriteWaiting(JOB)}\n${MIXER_OVERWRITE_RULE}`);
    expect(bridge.answerDialog).not.toHaveBeenCalled();
  });

  it("gives the rule to a create queued behind the question too", async () => {
    const queued = `Job ${JOB} has not started: it is queued behind job cmd_ab12cd34_2. ${overwriteWaiting("cmd_ab12cd34_2")} ` +
      `Job ${JOB} runs after that answer; read its result with job_status("${JOB}").`;
    bridge.startJob.mockResolvedValue({ job_id: JOB });
    bridge.getJob.mockResolvedValue({ job_id: JOB, action: "create_actor_mixer", status: "queued", blocked_by: "cmd_ab12cd34_2",
      dialog: OVERWRITE, dialog_message: queued });
    const result = await handler()({ confirm_create: true });
    expect(result.isError).toBe(true);
    expect(result.content[0].text).toBe(`${queued}\n${MIXER_OVERWRITE_RULE}`);
  });
});

// ── error handling ───────────────────────────────────────────────────────────

describe("create_actor_mixer handler – error handling", () => {
  it("returns a failure message when the plugin returns success:false", async () => {
    mockJobs(bridge, { create_actor_mixer: FAILURE_RESULT });
    const result = await handler()({ confirm_create: false });
    expect(result.isError).toBe(true);
    expect(result.content[0].text).toBe("Create Mixer Assets failed: Create Mixer Assets did not open.");
  });

  it("returns 'unknown error' when failure has no error string", async () => {
    mockJobs(bridge, { create_actor_mixer: { success: false, created: false, dry_run: true } });
    const result = await handler()({ confirm_create: false });
    expect(result.isError).toBe(true);
    expect(result.content[0].text).toBe("Create Mixer Assets failed: unknown error");
  });

  it("shows the plugin's refusal for an older CC5 or ActorMIXER as it is", async () => {
    // MIXER_NEEDS_11 is one line of cc5_api.py: the tool must not reword it.
    const plugin = fs.readFileSync(new URL("../../cc5-plugin/cc5_api.py", import.meta.url), "utf-8");
    const needs11 = /^MIXER_NEEDS_11 = "([^"]*)"/m.exec(plugin)?.[1] ?? "";
    expect(needs11).toContain("ActorMIXER 1.1");
    mockJobs(bridge, { create_actor_mixer: { success: false, error: needs11, created: false, dry_run: false } });
    const result = await handler()({ confirm_create: true });
    expect(result.isError).toBe(true);
    expect(result.content[0].text).toBe(`Create Mixer Assets failed: ${needs11}`);
  });

  it("shows a failure's notes after its error", async () => {
    mockJobs(bridge, { create_actor_mixer: { ...FAILURE_RESULT, notes: ["a note"] } });
    const result = await handler()({ confirm_create: false });
    expect(result.content[0].text).toBe("Create Mixer Assets failed: Create Mixer Assets did not open.\na note");
  });

  it("returns bridge error text when the bridge throws (does not propagate)", async () => {
    bridge.startJob.mockRejectedValue(new Error("CC5 not connected"));
    const result = await handler()({ confirm_create: true });
    expect(result.isError).toBe(true);
    expect(result.content[0].text).toContain("CC5 bridge error: CC5 not connected");
  });
});

// ── trial-content precondition ───────────────────────────────────────────────

describe("create_actor_mixer handler – trial content precondition", () => {
  it("returns a TRIAL-content message when the avatar has trial content", async () => {
    mockJobs(bridge, { create_actor_mixer: TRIAL_RESULT });
    const result = await handler()({ confirm_create: true });
    expect(result.isError).toBe(true);
    expect(result.content[0].text).toContain("blocked (TRIAL content)");
    expect(result.content[0].text).toContain("IsTrialContentMode is true");
  });

  it("surfaces the actionable guidance to replace/swap the trial asset", async () => {
    mockJobs(bridge, { create_actor_mixer: TRIAL_RESULT });
    const result = await handler()({ confirm_create: false });
    expect(result.content[0].text).toContain("Replace the trial asset");
    expect(result.content[0].text).toContain("non-trial avatar");
  });

  it("does NOT report a generic 'failed' prefix when trial_content is set", async () => {
    mockJobs(bridge, { create_actor_mixer: TRIAL_RESULT });
    const result = await handler()({ confirm_create: true });
    expect(result.content[0].text).not.toContain("Create Mixer Assets failed:");
  });

  it("falls back to the normal failure prefix when trial_content is false/absent", async () => {
    mockJobs(bridge, { create_actor_mixer: FAILURE_RESULT });
    const result = await handler()({ confirm_create: false });
    expect(result.content[0].text).toContain("Create Mixer Assets failed");
    expect(result.content[0].text).not.toContain("TRIAL content");
  });
});

// ── formatMixerResult ────────────────────────────────────────────────────────

describe("formatMixerResult", () => {
  it("words a dry run, a create, a create with no file reported and a failure", () => {
    expect(formatMixerResult(DRY_RUN_RESULT).split("\n")[0])
      .toBe("Dry run: Create Mixer Assets was filled in and cancelled; nothing was created.");
    expect(formatMixerResult(CREATED_RESULT).split("\n")[0]).toBe("Created mixer assets for Camila: 3 files written:");
    expect(formatMixerResult(NO_FILE_RESULT).split("\n")[0])
      .toBe("Create was clicked for Camila, but CC5 reported no file written.");
    expect(formatMixerResult(FAILURE_RESULT)).toBe("Create Mixer Assets failed: Create Mixer Assets did not open.");
  });

  it("never says Created unless the plugin said created and listed files", () => {
    expect(formatMixerResult({ ...CREATED_RESULT, created: false })).not.toContain("Created");
    expect(formatMixerResult({ ...CREATED_RESULT, files_written: [] })).not.toContain("Created");
    expect(formatMixerResult({ success: true, dry_run: false })).not.toContain("Created");
  });

  it("leaves out the name when the plugin sent none", () => {
    expect(formatMixerResult({ ...CREATED_RESULT, morph_name: undefined }).split("\n")[0])
      .toBe("Created mixer assets: 3 files written:");
    expect(formatMixerResult({ ...NO_FILE_RESULT, morph_name: undefined }).split("\n")[0])
      .toBe("Create was clicked, but CC5 reported no file written.");
  });

  it("reads a malformed record without an exception (the job's record is JSON from the plugin)", () => {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const odd = { success: true, dry_run: true, settings: "morph_name: x", notes: 42 } as any;
    expect(formatMixerResult(odd)).toBe("Dry run: Create Mixer Assets was filled in and cancelled; nothing was created.");
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    expect(formatMixerResult({ success: true, files_written: [1, null], notes: [null, "kept"], created: true } as any))
      .toBe("Create was clicked, but CC5 reported no file written.\nkept");
  });
});
