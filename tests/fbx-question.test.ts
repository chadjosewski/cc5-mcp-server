/**
 * CC5 5.2's FBX "Import Settings" window (frame-rate question, Convert All / Cancel) and Chad's rule for it: import_fbx
 * clicks Convert All itself only for an FBX without animation, and the user chooses for any other (src/fbx-question.ts).
 * After its one click the handler never clicks again, and a stop after that click names the question it answered.
 */

import { beforeEach, describe, expect, it, vi } from "vitest";
import { fbxFpsDialogHandler } from "../src/fbx-question.js";
import type { FbxAnimation } from "../src/fbx-info.js";
import { awaitJob, runJob, STILL_ASKING_NOTE, withFbxFpsRule } from "../src/jobs.js";
import { isFbxFpsQuestion } from "../src/tools/dialog.js";
import { FBX_FPS_RULE, SERVER_INSTRUCTIONS, SKINGEN_QUESTION, SKINGEN_QUESTION_RULE } from "../src/prompts/content-rules.js";

/** CC5 5.2's window as the bridge reports it (live: every FBX import tried stopped in it, also a mesh-only FBX). */
const FPS = {
  title: "Import Settings",
  text: "FBX Import Settings\nfps\n(Project fps: 60)\nExtreme discrepancies in project and motion file fps may cause " +
    "fractional timing or loss of animation data.\nImport Settings",
  buttons: ["Convert All", "Cancel"],
  text_read: true,
};
const LAYER = {
  title: "Character Creator 5",
  text: "The target object layer already exists.\nDo you want to replace the object, or the material only?",
  buttons: ["Replace", "Material Only", "Cancel"],
};
const APPLY = { title: "", text: "Apply the preset?", buttons: ["OK", "Cancel"] };
const SKINGEN = { title: "Character Creator 5", text: SKINGEN_QUESTION, buttons: ["OK", "Cancel"], text_read: true };
const JOB = "cmd_ab12cd34_7";
/** The plugin's text for a command waiting in that window (server.py _waiting_dialog_error). */
const fpsWaiting = (id: string) => 'CC5 is waiting for an answer to "FBX Import Settings fps (Project fps: 60) Extreme ' +
  "discrepancies in project and motion file fps may cause fractional timing or loss of animation data. Import Settings\" " +
  `(the "Import Settings" window). Buttons: Convert All, Cancel. The command is still running as job ${id}: answer it ` +
  `with answer_cc5_dialog (ask the user when it is a real choice), then check its result with job_status("${id}").`;

/** A job record of an import waiting in the question; `over` replaces fields. */
const job = (over: Record<string, unknown> = {}) => ({
  job_id: JOB, action: "import_fbx", status: "running" as const, dialog: FPS, dialog_message: fpsWaiting(JOB), ...over,
});

describe("FBX_FPS_RULE", () => {
  it("is Chad's rule, on one line, and not in the server instructions (they are full)", () => {
    expect(FBX_FPS_RULE).toBe("CC5's FBX \"Import Settings\" frame-rate question (Convert All / Cancel): import_fbx " +
      "answers Convert All itself for an FBX without animation and says so; for an FBX with animation, or one it could " +
      "not read, show the user the question and let them choose.");
    expect(FBX_FPS_RULE).not.toContain("\n");
    expect(SERVER_INSTRUCTIONS).not.toContain("Convert All");
    expect(SERVER_INSTRUCTIONS.length).toBeLessThanOrEqual(2000);
  });
});

describe("isFbxFpsQuestion", () => {
  it("recognises 5.2's Import Settings window", () => {
    expect(isFbxFpsQuestion(FPS)).toBe(true);
  });

  it("folds case and whitespace in the text and drops the & of a button's mnemonic", () => {
    expect(isFbxFpsQuestion({ ...FPS, text: "fbx   IMPORT\nSettings\nfps", buttons: ["&Convert All", "  CANCEL "] })).toBe(true);
    expect(isFbxFpsQuestion({ ...FPS, buttons: ["Cancel", "Convert All"] })).toBe(true);
    expect(isFbxFpsQuestion({ title: "Import Settings", text: FPS.text, buttons: FPS.buttons })).toBe(true);  // text_read absent
  });

  it("leaves a progress window alone", () => {
    expect(isFbxFpsQuestion({ ...FPS, progress: true })).toBe(false);
    expect(isFbxFpsQuestion({ ...FPS, buttons: [] })).toBe(false);
    expect(isFbxFpsQuestion({ title: "Importing FBX file", text: "Importing FBX file ...", buttons: ["Cancel"], progress: true })).toBe(false);
  });

  it("is not another window, nor this one with other buttons, an unread text or no dialog at all", () => {
    expect(isFbxFpsQuestion(null)).toBe(false);
    expect(isFbxFpsQuestion(undefined)).toBe(false);
    expect(isFbxFpsQuestion(LAYER)).toBe(false);
    expect(isFbxFpsQuestion(APPLY)).toBe(false);
    expect(isFbxFpsQuestion({ ...FPS, buttons: ["Convert All", "Cancel", "Help"] })).toBe(false);
    expect(isFbxFpsQuestion({ ...FPS, buttons: ["Convert All"] })).toBe(false);
    expect(isFbxFpsQuestion({ ...FPS, buttons: ["Convert", "Cancel"] })).toBe(false);
    expect(isFbxFpsQuestion({ ...FPS, buttons: ["Convert All", "Convert All"] })).toBe(false);
    expect(isFbxFpsQuestion({ ...FPS, text_read: false })).toBe(false);
    expect(isFbxFpsQuestion({ ...FPS, text: "Import Settings\nfps" })).toBe(false);
    expect(isFbxFpsQuestion({ ...FPS, text: "" })).toBe(false);
  });

  it("reads a malformed record (the job's record is JSON from the plugin) without an exception", () => {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    expect(isFbxFpsQuestion({ title: "Import Settings", text: FPS.text, buttons: "Convert All" } as any)).toBe(false);
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    expect(isFbxFpsQuestion({ title: "Import Settings", buttons: FPS.buttons } as any)).toBe(false);
  });
});

describe("fbxFpsDialogHandler", () => {
  let b: { answerDialog: ReturnType<typeof vi.fn>; getDialog: ReturnType<typeof vi.fn> };
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const handler = (animation: FbxAnimation = "static") => fbxFpsDialogHandler(b as any, animation);
  const answered = { kind: "answered", button: "Convert All" };
  const noDialog = { success: true, dialog: null, waiting_job: null };
  const again = {
    kind: "stop",
    note: "import_fbx already answered it with 'Convert All'; CC5 is asking again or did not take that click",
  };
  /** The stop after a first click that failed: it may have landed all the same, and CC5's refusal or the error follows. */
  const notClicked = (reason: string) => ({
    kind: "stop",
    note: `import_fbx's answer 'Convert All' may not have been clicked (${reason}); answer it in CC5 or with answer_cc5_dialog`,
  });

  beforeEach(() => {
    b = { answerDialog: vi.fn().mockResolvedValue({ success: true, clicked: "Convert All" }), getDialog: vi.fn() };
  });

  it("clicks Convert All once per job for an FBX without animation", async () => {
    const h = handler();
    expect(await h(job())).toEqual(answered);
    expect(b.answerDialog).toHaveBeenCalledTimes(1);
    expect(b.answerDialog).toHaveBeenCalledWith("Convert All", "FBX Import Settings");
    // Its record still shows the question, lagging behind the click: not a stop, and never a second click.
    b.getDialog.mockResolvedValue(noDialog);
    expect(await h(job())).toEqual({ kind: "wait" });
    expect(b.answerDialog).toHaveBeenCalledTimes(1);
    // Each job has its own click.
    expect(await h(job({ job_id: "cmd_ab12cd34_8" }))).toEqual(answered);
    expect(b.answerDialog).toHaveBeenCalledTimes(2);
  });

  it("never clicks for an animated FBX, nor for one it could not read", async () => {
    for (const animation of ["animated", "unknown"] as const) {
      const h = handler(animation);
      expect(await h(job())).toEqual({ kind: "stop" });
      expect(await h(job())).toEqual({ kind: "stop" });
    }
    expect(b.answerDialog).not.toHaveBeenCalled();
    expect(b.getDialog).not.toHaveBeenCalled();
  });

  it("stops without a click on another question, a progress window, no record or a job queued behind a question", async () => {
    const h = handler();
    for (const over of [
      { dialog: LAYER }, { dialog: APPLY }, { dialog: SKINGEN }, { dialog: { ...FPS, progress: true } },
      { dialog: { ...FPS, buttons: ["Convert All", "Cancel", "Help"] } }, { dialog: { ...FPS, text_read: false } },
      { dialog: undefined }, { status: "queued" as const, blocked_by: "cmd_ab12cd34_6" },
    ]) {
      expect(await h(job(over))).toEqual({ kind: "stop" });
    }
    expect(b.answerDialog).not.toHaveBeenCalled();
  });

  it("waits while the job's record still shows the question it answered, however the live check comes out", async () => {
    const h = handler();
    expect(await h(job())).toEqual(answered);
    b.getDialog.mockResolvedValue(noDialog);
    expect(await h(job())).toEqual({ kind: "wait" });  // the import went on: no dialog is open any more
    b.getDialog.mockResolvedValue({ success: true, dialog: FPS, waiting_job: "cmd_ab12cd34_1" });  // another job's
    expect(await h(job())).toEqual({ kind: "wait" });
    b.getDialog.mockResolvedValue({ success: true, dialog: { title: "Importing", text: "Importing FBX file ...",
      buttons: ["Cancel"], progress: true }, waiting_job: null });  // the import's own progress window
    expect(await h(job())).toEqual({ kind: "wait" });
    b.getDialog.mockResolvedValue({ success: true, dialog: LAYER, waiting_job: JOB });  // a newer question: the record will show it
    expect(await h(job())).toEqual({ kind: "wait" });
    b.getDialog.mockRejectedValue(new Error("No reply from CC5 within 3s."));  // CC5 may be busy finishing the import
    expect(await h(job())).toEqual({ kind: "wait" });
    b.getDialog.mockResolvedValue({ success: false, error: "No CC5" });
    expect(await h(job())).toEqual({ kind: "wait" });
    expect(b.answerDialog).toHaveBeenCalledTimes(1);
  });

  it("stops, naming the click, when CC5 asks the same question again for this job, and still never clicks twice", async () => {
    const h = handler();
    expect(await h(job())).toEqual(answered);
    b.getDialog.mockResolvedValue({ success: true, dialog: FPS, waiting_job: JOB });
    expect(await h(job())).toEqual(again);
    expect(await h(job())).toEqual(again);
    expect(b.answerDialog).toHaveBeenCalledTimes(1);
  });

  it("stops on a record that shows another question after the click, with no second click", async () => {
    const h = handler();
    expect(await h(job())).toEqual(answered);
    expect(await h(job({ dialog: APPLY }))).toEqual({ kind: "stop" });
    expect(await h(job({ dialog: LAYER }))).toEqual({ kind: "stop" });
    expect(await h(job({ blocked_by: "cmd_ab12cd34_6" }))).toEqual({ kind: "stop" });
    expect(b.answerDialog).toHaveBeenCalledTimes(1);
  });

  it("stops when the first click is refused, fails or cannot be made, says why, and that the user answers it", async () => {
    b.answerDialog.mockResolvedValueOnce({ success: false, error: "No CC5 dialog is open" });
    expect(await handler()(job())).toEqual(notClicked("No CC5 dialog is open"));
    b.answerDialog.mockRejectedValueOnce(new Error("fetch failed"));
    expect(await handler()(job())).toEqual(notClicked("fetch failed"));
    b.answerDialog.mockRejectedValueOnce("socket hang up");
    expect(await handler()(job())).toEqual(notClicked("socket hang up"));
    b.answerDialog.mockResolvedValueOnce(undefined);
    expect(await handler()(job())).toEqual(notClicked("the bridge did not confirm the click"));
    b.answerDialog.mockResolvedValueOnce({ success: false });
    expect(await handler()(job())).toEqual(notClicked("the bridge did not confirm the click"));
    expect(b.answerDialog).toHaveBeenCalledTimes(5);
    expect(b.getDialog).not.toHaveBeenCalled();
  });

  it("counts a click that threw as made: it may have landed, so the job is never clicked twice", async () => {
    const h = handler();
    b.answerDialog.mockRejectedValueOnce(new Error("No reply from CC5 within 35s."));
    expect(await h(job())).toEqual(notClicked("No reply from CC5 within 35s"));
    b.getDialog.mockResolvedValue(noDialog);
    expect(await h(job())).toEqual({ kind: "wait" });
    b.getDialog.mockResolvedValue({ success: true, dialog: FPS, waiting_job: JOB });
    expect((await h(job())).kind).toBe("stop");
    expect(b.answerDialog).toHaveBeenCalledTimes(1);
  });
});

/** A bridge whose job reads as `statuses` in order (the last one repeats), with the dialog calls as mocks. */
function bridgeWith(statuses: Array<Record<string, unknown>>) {
  let i = 0;
  return {
    startJob: vi.fn().mockResolvedValue({ job_id: JOB }),
    getJob: vi.fn().mockImplementation(() => Promise.resolve(statuses[Math.min(i++, statuses.length - 1)])),
    answerDialog: vi.fn().mockResolvedValue({ success: true, clicked: "Convert All", dialog: FPS }),
    getDialog: vi.fn().mockResolvedValue({ success: true, dialog: null, waiting_job: null }),
  };
}
const ASKING = { job_id: JOB, status: "running", dialog: FPS, dialog_message: fpsWaiting(JOB) };
const CLICKED = [{ button: "Convert All", title: "Import Settings" }];

describe("fbxFpsDialogHandler in a job wait", () => {
  it("answers the question, ignores the record that lags behind the click, and hands the button back with the result", async () => {
    const b = bridgeWith([ASKING, ASKING, ASKING, { status: "done", result: { success: true }, answers: CLICKED }]);
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const out = await runJob(b as any, "import_fbx", { file_path: "C:/a/Box.fbx", kind: "prop" },
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      { waitMs: 5_000, pollMs: 1, onDialog: fbxFpsDialogHandler(b as any, "static") });
    expect(out).toEqual({ done: true, failed: false, result: { success: true }, answered: "Convert All", answers: CLICKED });
    expect(b.answerDialog).toHaveBeenCalledTimes(1);
    expect(b.answerDialog).toHaveBeenCalledWith("Convert All", "FBX Import Settings");
  });

  it("stops for an FBX with animation, or one it could not read, with the question and without a click", async () => {
    for (const animation of ["animated", "unknown"] as const) {
      const b = bridgeWith([ASKING]);
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const out = await awaitJob(b as any, JOB, { waitMs: 5_000, pollMs: 1, onDialog: fbxFpsDialogHandler(b as any, animation) });
      expect(out).toEqual({ done: false, job_id: JOB, dialog: fpsWaiting(JOB), question: FPS });
      expect(b.answerDialog).not.toHaveBeenCalled();
    }
  });

  it("names the click by the question it answered when the record never refreshes and the wait runs out", async () => {
    const b = bridgeWith([ASKING]);
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const out = await awaitJob(b as any, JOB, { waitMs: 30, pollMs: 1, onDialog: fbxFpsDialogHandler(b as any, "static") });
    expect(out).toEqual({
      done: false, job_id: JOB, question: FPS, answered: "Convert All",
      dialog: `${fpsWaiting(JOB)} (${STILL_ASKING_NOTE}; this run already answered CC5's FBX Import Settings ` +
        "frame-rate question in this job with 'Convert All')",
    });
    expect(b.answerDialog).toHaveBeenCalledTimes(1);
  });

  it("stops with the click named when CC5 shows the question again", async () => {
    const b = bridgeWith([ASKING]);
    b.getDialog.mockResolvedValue({ success: true, dialog: FPS, waiting_job: JOB });
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const out = await awaitJob(b as any, JOB, { waitMs: 5_000, pollMs: 1, onDialog: fbxFpsDialogHandler(b as any, "static") });
    expect(out).toEqual({
      done: false, job_id: JOB, question: FPS, answered: "Convert All",
      dialog: `${fpsWaiting(JOB)} (import_fbx already answered it with 'Convert All'; CC5 is asking again or did not ` +
        "take that click)",
    });
    expect(b.answerDialog).toHaveBeenCalledTimes(1);
  });

  it("stops at a later question with the click named by the question it answered", async () => {
    const apply = 'CC5 is waiting for an answer to "Apply the preset?". Buttons: OK, Cancel.';
    const b = bridgeWith([ASKING, { job_id: JOB, status: "running", dialog: APPLY, dialog_message: apply }]);
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const out = await awaitJob(b as any, JOB, { waitMs: 5_000, pollMs: 1, onDialog: fbxFpsDialogHandler(b as any, "static") });
    expect(out).toEqual({
      done: false, job_id: JOB, question: APPLY, answered: "Convert All",
      dialog: `${apply} (this run already answered CC5's FBX Import Settings frame-rate question in this job with 'Convert All')`,
    });
  });
});

describe("withFbxFpsRule", () => {
  const waiting = fpsWaiting(JOB);

  it("adds the rule once, on its own line after the text", () => {
    const once = withFbxFpsRule(waiting, FPS);
    expect(once).toBe(`${waiting}\n${FBX_FPS_RULE}`);
    expect(withFbxFpsRule(once, FPS)).toBe(once);
    expect(once.split(FBX_FPS_RULE)).toHaveLength(2);
  });

  it("finds the question in the waiting text alone, whatever its case or line breaks", () => {
    expect(withFbxFpsRule(waiting)).toBe(`${waiting}\n${FBX_FPS_RULE}`);
    expect(withFbxFpsRule(waiting, null)).toBe(`${waiting}\n${FBX_FPS_RULE}`);
    const queued = `Job cmd_ab12cd34_9 has not started: it is queued behind job ${JOB}. ${waiting} Job cmd_ab12cd34_9 ` +
      'runs after that answer; read its result with job_status("cmd_ab12cd34_9").';
    expect(withFbxFpsRule(queued)).toBe(`${queued}\n${FBX_FPS_RULE}`);
    const folded = waiting.replace("FBX Import Settings", "fbx  import\nSETTINGS").replace("Buttons: Convert All", "buttons: convert  all");
    expect(withFbxFpsRule(folded)).toBe(`${folded}\n${FBX_FPS_RULE}`);
    // Either one is enough: the question given or the question the text names.
    expect(withFbxFpsRule("CC5 is busy.", FPS)).toBe(`CC5 is busy.\n${FBX_FPS_RULE}`);
    expect(withFbxFpsRule(waiting, SKINGEN)).toBe(`${waiting}\n${FBX_FPS_RULE}`);
  });

  it("adds nothing to another question, a window answered only in CC5 or a text that is no text", () => {
    const layer = 'CC5 is waiting for an answer to "The target object layer already exists. ..." Buttons: Replace, Material Only, Cancel.';
    expect(withFbxFpsRule(layer, LAYER)).toBe(layer);
    expect(withFbxFpsRule(layer)).toBe(layer);
    const skinGen = `CC5 is waiting for an answer to "${SKINGEN_QUESTION}". Buttons: OK, Cancel.`;
    expect(withFbxFpsRule(skinGen, SKINGEN)).toBe(skinGen);
    // The window's name alone, without the buttons that make it this question, is no reason for the rule.
    const named = 'CC5 has a window open with no buttons: "FBX Import Settings" - close it in Character Creator 5 (no MCP tool can close it).';
    expect(withFbxFpsRule(named)).toBe(named);
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    expect(withFbxFpsRule(42 as any, FPS)).toBe(42);
  });

  it("leaves room for a second rule after it: the rules chain, and each is added once", () => {
    const chained = `${withFbxFpsRule(waiting, FPS)}\nA second rule.`;
    expect(withFbxFpsRule(chained, FPS)).toBe(chained);
    expect(withFbxFpsRule(`${withFbxFpsRule(waiting, FPS)}\n${SKINGEN_QUESTION_RULE}`, FPS).split(FBX_FPS_RULE)).toHaveLength(2);
  });
});
