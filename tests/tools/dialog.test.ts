import fs from "node:fs";
import { describe, it, expect, beforeEach } from "vitest";
import {
  registerDialogTools, formatDialog, isAnsweredOnlyInCC5, isFbxFpsWaitingText, isMixerOverwriteQuestion,
  isMixerOverwriteWaitingText, isWindowToClose, userOnlyRefusal, USER_ONLY_TITLES,
} from "../../src/tools/dialog.js";
import { BridgeHttpError, BridgeTimeoutError } from "../../src/cc5-bridge.js";
import { FBX_FPS_RULE, MIXER_OVERWRITE_RULE, SKINGEN_QUESTION_RULE } from "../../src/prompts/content-rules.js";
import type { CC5Dialog } from "../../src/types.js";
import { createMockBridge } from "../helpers/mock-bridge.js";
import type { MockBridge } from "../helpers/mock-bridge.js";
import { createMockServer } from "../helpers/mock-server.js";

let bridge: MockBridge;
let server: ReturnType<typeof createMockServer>;

const LAYER = {
  title: "Character Creator 5",
  text: "The target object layer already exists.\nDo you want to replace the object, or the material only?",
  buttons: ["Replace", "Material Only", "Cancel"],
};
const WELCOME = "CC5's Welcome / What's New page (or another untitled CC5 window) is open - close it in Character " +
  "Creator 5 (tick \"Don't show this again\" so it stays closed).";
/** SkinGen's About box (F-85): its labels hold the licence serial, which the plugin redacts. */
const ABOUT = { title: "CCSkinGen", text: "SkinGen 2.0\nS/N : (serial)\nCopyright Reallusion", buttons: [] };
/** CC5's Export FBX dialog (F-99): one QQuickWidget, whose buttons are QML items the bridge cannot see. */
const EXPORT_FBX = { title: "Export FBX", text: "", buttons: [], buttons_unreadable: true };
/**
 * R28 (live CC5 5.2): the modal window CC5's AI Mesh Generator opens after a generation. Its options are radio buttons,
 * and its only push button is Apply.
 */
const RIGGING = {
  title: "Rigging Options", text: "Complete Generation.\nPlease choose the following option\nRigging Options",
  buttons: ["Apply"], text_read: true,
};
const RIGGING_WORDS = 'CC5 is waiting for an answer to "Rigging Options" - it is CC5\'s AI Mesh Generator choice, ' +
  "which the user makes in Character Creator 5 (pick a rigging option, then Apply; no MCP tool clicks in AI Mesh " +
  "windows).";

beforeEach(() => {
  bridge = createMockBridge();
  server = createMockServer();
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  registerDialogTools(server as any, bridge as any);
});

describe("formatDialog", () => {
  it("says when no dialog is open", () => {
    expect(formatDialog(null)).toBe("No CC5 dialog is open.");
  });

  it("shows the title, question, buttons and waiting job", () => {
    expect(formatDialog(LAYER, "cmd_12")).toBe(
      'CC5 dialog "Character Creator 5":\n' + LAYER.text + "\nButtons: Replace, Material Only, Cancel\n" +
      "Job cmd_12 is waiting on this answer; read its result with job_status after answering.");
  });

  it("names an untitled dialog, and says when no MCP command waits on it", () => {
    expect(formatDialog({ title: "", text: "Apply the preset?", buttons: ["OK", "Cancel"] })).toBe(
      'CC5 dialog "(untitled)":\nApply the preset?\nButtons: OK, Cancel\n' +
      "No MCP command is waiting on this dialog: it may be the user's own, so ask the user before answering it.");
  });

  it("reports a command's progress window as CC5 being busy (F-56)", () => {
    expect(formatDialog({ title: "Exporting", text: "Exporting FBX...", buttons: ["Cancel"], progress: true }, null))
      .toBe('CC5 is busy: progress window "Exporting" (Exporting FBX...). It closes when the command finishes. ' +
        "Do not cancel it unless the user asks; they cancel it in CC5.");
  });
});

// F-94 (live): with CC5's Welcome / What's New page open, a recipe's pre-check said 'CC5 dialog "(untitled)": Buttons:
// none found' and to ask the user before answering it, while the queue guard named the page and said to close it.
describe("formatDialog words a window with no buttons as the queue guard does (F-94)", () => {
  it("an untitled window without text is the Welcome page; no 'then try again': the callers add their own", () => {
    expect(formatDialog({ title: "", text: "", buttons: [] })).toBe(WELCOME);
    expect(formatDialog({ title: "", text: "", buttons: [] }, null)).toBe(WELCOME);
  });

  it("names a titled window by its title only, never by its text", () => {
    const text = formatDialog(ABOUT, null);
    expect(text).toBe('CC5 has a window open with no buttons: "CCSkinGen" - close it in Character Creator 5 (no MCP ' +
      "tool can close it).");
    expect(text).not.toContain("S/N");
    expect(text).not.toContain("Buttons");
  });

  it("names an untitled window by the first non-empty line of its text", () => {
    expect(formatDialog({ title: "", text: "\n   \n  SkinGen 2.0  \nS/N : (serial)", buttons: [] })).toBe(
      'CC5 has a window open with no buttons: "SkinGen 2.0" - close it in Character Creator 5 (no MCP tool can ' +
      "close it).");
  });

  it("cuts the name at 120 characters", () => {
    const named = (title: string) => formatDialog({ title, text: "", buttons: [] });
    expect(named("T".repeat(120))).toBe(`CC5 has a window open with no buttons: "${"T".repeat(120)}" - close it in ` +
      "Character Creator 5 (no MCP tool can close it).");
    expect(named("T".repeat(130))).toBe(`CC5 has a window open with no buttons: "${"T".repeat(117)}..." - close it in ` +
      "Character Creator 5 (no MCP tool can close it).");
  });

  it("says the job waits on that window, and to read job_status once it is closed", () => {
    expect(formatDialog(ABOUT, "cmd_ab12cd34_4")).toBe('CC5 has a window open with no buttons: "CCSkinGen" - close it ' +
      "in Character Creator 5 (no MCP tool can close it).\nJob cmd_ab12cd34_4 is waiting on this window; read its " +
      "result with job_status once it is closed.");
    expect(formatDialog({ title: "", text: "", buttons: [] }, "cmd_ab12cd34_4")).toBe(`${WELCOME}\nJob cmd_ab12cd34_4 ` +
      "is waiting on this window; read its result with job_status once it is closed.");
  });

  it("still reports a progress window without buttons as CC5 being busy", () => {
    expect(formatDialog({ title: "Loading", text: "", buttons: [], progress: true }, null)).toBe(
      'CC5 is busy: progress window "Loading". It closes when the command finishes. Do not cancel it unless the user ' +
      "asks; they cancel it in CC5.");
  });

  it("keeps the crash-recovery prompt a question when its buttons could not be read, as the guard does", () => {
    // Closing it decides about the user's unsaved work, so it is never worded as a window to close.
    const recovery = { title: "Character Creator 5", text: "Unsaved project data found. Would you like to update " +
      "your project with the unsaved changes?", buttons: [] };
    expect(formatDialog(recovery, null)).toBe(`CC5 dialog "Character Creator 5":\n${recovery.text}\nButtons: none ` +
      "found\nNo MCP command is waiting on this dialog: it may be the user's own, so ask the user before answering it.");
  });

  it("isWindowToClose: no buttons, not a progress window, not the crash-recovery prompt", () => {
    expect(isWindowToClose({ title: "", text: "", buttons: [] })).toBe(true);
    expect(isWindowToClose(ABOUT)).toBe(true);
    expect(isWindowToClose({ title: "", text: "Apply the preset?", buttons: ["OK", "Cancel"] })).toBe(false);
    expect(isWindowToClose({ title: "Loading", text: "", buttons: [], progress: true })).toBe(false);
    expect(isWindowToClose({ title: "UNSAVED PROJECT DATA FOUND", text: "", buttons: [] })).toBe(false);
  });

  it("get_cc5_dialog shows the Welcome page as a window to close in CC5", async () => {
    bridge.getDialog.mockResolvedValue({ success: true, dialog: { title: "", text: "", buttons: [] }, waiting_job: null,
      recovery_policy: "cancel" });
    const result = await server.getRegisteredTool("get_cc5_dialog")({});
    expect(result.isError).toBeUndefined();
    expect(result.content[0].text).toBe(WELCOME);
  });
});

// F-99 (live): CC5's Export FBX dialog, opened by hand, was shown as 'CC5 dialog "Export FBX" ... Buttons: none found'
// with "ask the user before answering it", and the guard called it a window with no buttons: its buttons are QML items.
describe("formatDialog words a window whose buttons the bridge cannot read as the queue guard does (F-99)", () => {
  it("names it by its title, to answer or close in CC5, not as a question for answer_cc5_dialog", () => {
    const text = formatDialog(EXPORT_FBX, null);
    expect(text).toBe('CC5 has a window open whose buttons this bridge cannot read: "Export FBX" - answer or close it ' +
      "in Character Creator 5 (no MCP tool can click its buttons).");
    expect(text).not.toContain("Buttons: none found");
    expect(text).not.toContain("before answering it");
  });

  it("says the job waits on that window, and to read job_status once it is closed", () => {
    expect(formatDialog(EXPORT_FBX, "cmd_ab12cd34_5")).toBe('CC5 has a window open whose buttons this bridge cannot ' +
      'read: "Export FBX" - answer or close it in Character Creator 5 (no MCP tool can click its buttons).\nJob ' +
      "cmd_ab12cd34_5 is waiting on this window; read its result with job_status once it is closed.");
  });

  it("names an untitled one by its first line, and keeps that wording when the bridge listed a button anyway", () => {
    expect(formatDialog({ title: "", text: "Export settings\nPreset: Unity", buttons: [], buttons_unreadable: true }))
      .toBe('CC5 has a window open whose buttons this bridge cannot read: "Export settings" - answer or close it in ' +
        "Character Creator 5 (no MCP tool can click its buttons).");
    expect(formatDialog({ ...EXPORT_FBX, buttons: ["Help"] })).toBe(formatDialog(EXPORT_FBX));
  });

  it("is answered or closed in CC5: not a window to close, and no tool can answer it", () => {
    expect(isWindowToClose(EXPORT_FBX)).toBe(false);
    expect(isAnsweredOnlyInCC5(EXPORT_FBX)).toBe(true);
  });

  it("an untitled one without text is still CC5's Welcome / What's New page, which the guard names first", () => {
    const blank = { title: "", text: "", buttons: [], buttons_unreadable: true };
    expect(formatDialog(blank)).toBe(WELCOME);
    expect(isWindowToClose(blank)).toBe(true);
  });

  it("get_cc5_dialog shows it as a window to answer or close in CC5", async () => {
    bridge.getDialog.mockResolvedValue({ success: true, dialog: EXPORT_FBX, waiting_job: null, recovery_policy: "cancel" });
    const result = await server.getRegisteredTool("get_cc5_dialog")({});
    expect(result.isError).toBeUndefined();
    expect(result.content[0].text).toBe(formatDialog(EXPORT_FBX));
  });
});

// Review #8: the guard asks the user to answer a window whose text could not be read; get_cc5_dialog called a titled
// one without readable buttons a window to close, and closing the crash-recovery prompt decides about unsaved work.
describe("formatDialog words a window whose text could not be read as the queue guard does (review #8)", () => {
  /** The crash-recovery prompt with neither its labels nor its buttons read: only its title is left. */
  const UNREAD = { title: "Character Creator 5", text: "", buttons: [], text_read: false };

  it("asks the user to answer it in CC5, never to close it", () => {
    expect(formatDialog(UNREAD, null)).toBe('CC5 is waiting for an answer to "Character Creator 5" - its text could ' +
      "not be read, so ask the user to answer it in CC5.");
    expect(isWindowToClose(UNREAD)).toBe(false);
    expect(isAnsweredOnlyInCC5(UNREAD)).toBe(true);
  });

  it("lists no buttons it did read (answer_cc5_dialog refuses such a dialog), and names the job waiting on it", () => {
    expect(formatDialog({ ...UNREAD, buttons: ["OK", "Cancel"] }, "cmd_ab12cd34_6")).toBe('CC5 is waiting for an ' +
      'answer to "Character Creator 5" - its text could not be read, so ask the user to answer it in CC5.\nJob ' +
      "cmd_ab12cd34_6 is waiting on this answer; read its result with job_status once the user has answered it.");
  });

  it("is never the Welcome page, even untitled, nor a window whose buttons the bridge cannot read", () => {
    expect(formatDialog({ title: "", text: "", buttons: [], text_read: false })).toBe('CC5 is waiting for an answer to ' +
      '"a dialog" - its text could not be read, so ask the user to answer it in CC5.');
    expect(formatDialog({ ...UNREAD, buttons_unreadable: true })).toBe(formatDialog(UNREAD));
    expect(isWindowToClose({ title: "", text: "", buttons: [], text_read: false })).toBe(false);
  });

  it("keeps a crash-recovery prompt named in its title a question, as the guard does", () => {
    const recovery = { title: "Unsaved project data found", text: "", buttons: ["OK", "Cancel"], text_read: false };
    expect(formatDialog(recovery)).toBe('CC5 dialog "Unsaved project data found":\nButtons: OK, Cancel\nNo MCP command ' +
      "is waiting on this dialog: it may be the user's own, so ask the user before answering it.");
    expect(isAnsweredOnlyInCC5(recovery)).toBe(false);
  });

  it("words a window whose text was read as before", () => {
    expect(formatDialog({ ...ABOUT, text_read: true })).toBe(formatDialog(ABOUT));
    expect(formatDialog({ ...LAYER, text_read: true }, "cmd_12")).toBe(formatDialog(LAYER, "cmd_12"));
  });
});

// R28 (live CC5 5.2, Task 18): CC5's AI Mesh Generator asks "Rigging Options" after a generation, and the bridge read it
// as a question with the button Apply. No MCP tool clicks in AI Mesh windows (server.py answer_dialog refuses it), so
// get_cc5_dialog and check_cc5_connection send the user to CC5, as the queue guard does.
describe("formatDialog sends the user to CC5 for the AI Mesh Generator's Rigging Options window (R28)", () => {
  it("names it by its title as CC5's AI Mesh Generator choice, and never offers answer_cc5_dialog", () => {
    const text = formatDialog(RIGGING, null);
    expect(text).toBe(RIGGING_WORDS);
    expect(text).not.toContain("answer_cc5_dialog");
    expect(text).not.toContain("Buttons:");
    expect(text).not.toContain("ask the user before answering it");
    expect(formatDialog(RIGGING)).toBe(text);
  });

  it("says the job waits on the user's answer", () => {
    expect(formatDialog(RIGGING, "cmd_ab12cd34_9")).toBe(`${RIGGING_WORDS}\nJob cmd_ab12cd34_9 is waiting on this ` +
      "answer; read its result with job_status once the user has answered it.");
  });

  it("finds the window by its title, case-folded, as the plugin does; the same words in another window do not", () => {
    // A title that holds the words counts too, as server.py _is_user_only reads it: the title is known from one live
    // window only.
    for (const title of ["RIGGING OPTIONS", "rigging options", "AI Mesh Generator - RIGGING Options"]) {
      expect(formatDialog({ ...RIGGING, title })).toBe(RIGGING_WORDS.replace("Rigging Options", title));
      expect(isAnsweredOnlyInCC5({ ...RIGGING, title }), title).toBe(true);
    }
    expect(formatDialog({ ...RIGGING, title: "Character Creator 5" })).toContain("Buttons: Apply\n");
    // A progress window stays CC5 being busy.
    expect(formatDialog({ ...RIGGING, buttons: ["Cancel"], progress: true })).toContain("CC5 is busy: progress window");
  });

  it("is answered only in CC5, and is no window to close", () => {
    expect(isAnsweredOnlyInCC5(RIGGING)).toBe(true);
    expect(isWindowToClose(RIGGING)).toBe(false);
    // With no button the bridge could click (an Apply not yet enabled), it is still the user's choice, not one to close.
    expect(formatDialog({ ...RIGGING, buttons: [] })).toBe(RIGGING_WORDS);
    expect(isWindowToClose({ ...RIGGING, buttons: [] })).toBe(false);
  });

  // windowKind checks the title before whether the text could be read, as the plugin's queue guard and waiting text
  // check _is_user_only before text_read (tests/py/test_dialogs.py), so both sides word this window the same.
  it("stays the user's choice by its title when its text could not be read, as the plugin words it", () => {
    const unread = { ...RIGGING, text: "", text_read: false };
    expect(formatDialog(unread)).toBe(RIGGING_WORDS);
    expect(formatDialog(unread, "cmd_ab12cd34_9")).toBe(formatDialog(RIGGING, "cmd_ab12cd34_9"));
    expect(formatDialog(unread)).not.toContain("its text could not be read");
    expect(isAnsweredOnlyInCC5(unread)).toBe(true);
    expect(isWindowToClose(unread)).toBe(false);
  });

  it("get_cc5_dialog shows it so, with the job waiting on it", async () => {
    bridge.getDialog.mockResolvedValue({ success: true, dialog: RIGGING, waiting_job: null, recovery_policy: "cancel" });
    const own = await server.getRegisteredTool("get_cc5_dialog")({});
    expect(own.isError).toBeUndefined();
    expect(own.content[0].text).toBe(RIGGING_WORDS);
    bridge.getDialog.mockResolvedValue({ success: true, dialog: RIGGING, waiting_job: "cmd_ab12cd34_9",
      recovery_policy: "cancel" });
    const waiting = await server.getRegisteredTool("get_cc5_dialog")({});
    expect(waiting.content[0].text).toBe(formatDialog(RIGGING, "cmd_ab12cd34_9"));
    expect(bridge.answerDialog).not.toHaveBeenCalled();
  });
});

// R28: a plugin from before R28 clicks Apply in CC5's AI Mesh Generator choice like any question's button, so
// answer_cc5_dialog reads the open dialog first and refuses that window itself, in the plugin's words. A dialog read that
// fails, or finds another window, leaves the answer to the plugin, whose own checks stay the authority.
describe("answer_cc5_dialog refuses the AI Mesh Generator's Rigging Options window before it asks CC5 (R28)", () => {
  /** server.py answer_dialog's refusal (tests/py/test_dialogs.py); the plugin answers it with 400, its text as it is. */
  const refused = (title: string) => `"${title}" is CC5's AI Mesh Generator choice, which the user makes in Character ` +
    "Creator 5 (pick a rigging option, then Apply): no MCP tool clicks in AI Mesh windows.";
  const answer = (args: { button: string; expect?: string }) => server.getRegisteredTool("answer_cc5_dialog")(args);

  it("refuses it in the plugin's words and sends no click, with or without expect, whatever the title's case", async () => {
    for (const title of ["Rigging Options", "RIGGING OPTIONS", "AI Mesh Generator - RIGGING Options"]) {
      bridge.getDialog.mockResolvedValue({ success: true, dialog: { ...RIGGING, title }, waiting_job: "cmd_ab12cd34_9",
        recovery_policy: "cancel" });
      for (const args of [{ button: "Apply" }, { button: "apply", expect: "Please choose the following option" }]) {
        const r = await answer(args);
        expect(r.isError).toBe(true);
        expect(r.content[0].text).toBe(refused(title));
      }
    }
    expect(userOnlyRefusal("Rigging Options")).toBe(refused("Rigging Options"));
    expect(bridge.answerDialog).not.toHaveBeenCalled();
    // A quick look, as the other checks for an open dialog take: a busy CC5 must not hold the answer for long.
    expect(bridge.getDialog).toHaveBeenCalledWith(3_000);
  });

  it("refuses it so with no button read and with text that could not be read, as get_cc5_dialog words it", async () => {
    for (const dialog of [{ ...RIGGING, buttons: [] }, { ...RIGGING, text: "", text_read: false }]) {
      bridge.getDialog.mockResolvedValue({ success: true, dialog, waiting_job: null });
      expect((await answer({ button: "Apply" })).content[0].text).toBe(refused("Rigging Options"));
    }
    expect(bridge.answerDialog).not.toHaveBeenCalled();
  });

  it("leaves the answer to the plugin when the dialog read fails, or finds no such window", async () => {
    bridge.answerDialog.mockResolvedValue({ success: true, clicked: "Material Only", dialog: LAYER });
    const reads = [
      () => bridge.getDialog.mockRejectedValue(new BridgeTimeoutError("No reply from CC5 within 3s.")),
      () => bridge.getDialog.mockRejectedValue(new BridgeHttpError("CC5 rejected the bridge token.", 401)),
      () => bridge.getDialog.mockResolvedValue({ success: false, error: "boom" }),
      () => bridge.getDialog.mockResolvedValue(undefined),
      () => bridge.getDialog.mockResolvedValue({ success: true, dialog: null, waiting_job: null }),
      () => bridge.getDialog.mockResolvedValue({ success: true, dialog: LAYER, waiting_job: "cmd_3" }),
      // The same words under another title are a question; a progress window stays CC5 being busy.
      () => bridge.getDialog.mockResolvedValue({ success: true, dialog: { ...RIGGING, title: "Character Creator 5" } }),
      () => bridge.getDialog.mockResolvedValue({ success: true, dialog: { ...RIGGING, buttons: ["Cancel"], progress: true } }),
    ];
    for (const read of reads) {
      read();
      bridge.answerDialog.mockClear();
      const r = await answer({ button: "Material Only" });
      expect(r.content[0].text).toBe('Clicked "Material Only" in CC5\'s "Character Creator 5".');
      expect(bridge.answerDialog).toHaveBeenCalledWith("Material Only");
    }
  });

  it("still gives the plugin's own refusal when its dialog read failed", async () => {
    bridge.getDialog.mockRejectedValue(new BridgeTimeoutError("No reply from CC5 within 3s."));
    bridge.answerDialog.mockRejectedValue(new BridgeHttpError(refused("Rigging Options"), 400));
    const r = await answer({ button: "Apply" });
    expect(r.isError).toBe(true);
    expect(r.content[0].text).toBe(refused("Rigging Options"));
    expect(bridge.answerDialog).toHaveBeenCalledWith("Apply");
  });
});

describe("isAnsweredOnlyInCC5", () => {
  it("is every window answer_cc5_dialog cannot answer, and no question, progress window or recovery prompt", () => {
    for (const d of [ABOUT, EXPORT_FBX, { title: "", text: "", buttons: [] }, { ...LAYER, text_read: false }, RIGGING]) {
      expect(isAnsweredOnlyInCC5(d)).toBe(true);
    }
    for (const d of [LAYER, { title: "Loading", text: "", buttons: [], progress: true },
      { title: "Character Creator 5", text: "Unsaved project data found.", buttons: [] }]) {
      expect(isAnsweredOnlyInCC5(d)).toBe(false);
    }
  });
});

// F-91 (live, 2026-10-07): a content load during a SkinGen session asked this; after OK the hidden clothing showed again.
// Batch F review #12: the rule (answer OK for a load the user asked for) goes only with a question an MCP command waits
// in, as for a waiting load (withSkinGenRule); one no MCP command waits in may come from the user's own load in CC5.
describe("formatDialog explains CC5's SkinGen session question (F-91)", () => {
  const SKINGEN = { title: "Character Creator 5", text: "Applying this content will deactivate the current SkinGen " +
    "session. Would you like to continue?", buttons: ["OK", "Cancel"] };

  it("adds the rule on the line after the question", () => {
    expect(formatDialog(SKINGEN, "cmd_ab12cd34_8")).toBe(['CC5 dialog "Character Creator 5":', SKINGEN.text,
      SKINGEN_QUESTION_RULE, "Buttons: OK, Cancel",
      "Job cmd_ab12cd34_8 is waiting on this answer; read its result with job_status after answering."].join("\n"));
  });

  it("finds the words whatever their case or line breaks", () => {
    const split = { ...SKINGEN, text: "Applying this content will DEACTIVATE the current\nSkinGen  session.\nContinue?" };
    expect(formatDialog(split, "cmd_ab12cd34_8"))
      .toContain(`${split.text}\n${SKINGEN_QUESTION_RULE}\nButtons: OK, Cancel\n`);
  });

  it("adds no rule when no MCP command waits in it: it may be the user's own load (batch F review #12)", () => {
    const own = ['CC5 dialog "Character Creator 5":', SKINGEN.text, "Buttons: OK, Cancel",
      "No MCP command is waiting on this dialog: it may be the user's own, so ask the user before answering it."]
      .join("\n");
    expect(formatDialog(SKINGEN)).toBe(own);
    expect(formatDialog(SKINGEN, null)).toBe(own);
  });

  it("adds nothing to other questions", () => {
    expect(formatDialog(LAYER, "cmd_12")).not.toContain(SKINGEN_QUESTION_RULE);
    expect(formatDialog({ ...SKINGEN, text: "Apply the preset?" }, "cmd_ab12cd34_8"))
      .not.toContain(SKINGEN_QUESTION_RULE);
  });

  it("get_cc5_dialog gives the rule only when an MCP command waits in the question (batch F review #12)", async () => {
    bridge.getDialog.mockResolvedValue({ success: true, dialog: SKINGEN, waiting_job: null,
      recovery_policy: "cancel" });
    const own = await server.getRegisteredTool("get_cc5_dialog")({});
    expect(own.content[0].text).toBe(formatDialog(SKINGEN));
    expect(own.content[0].text).not.toContain(SKINGEN_QUESTION_RULE);
    expect(own.content[0].text).toContain("it may be the user's own, so ask the user before answering it.");

    bridge.getDialog.mockResolvedValue({ success: true, dialog: SKINGEN, waiting_job: "cmd_ab12cd34_8",
      recovery_policy: "cancel" });
    const waiting = await server.getRegisteredTool("get_cc5_dialog")({});
    expect(waiting.content[0].text).toBe(formatDialog(SKINGEN, "cmd_ab12cd34_8"));
    expect(waiting.content[0].text).toContain(`${SKINGEN.text}\n${SKINGEN_QUESTION_RULE}\n`);
  });

  it("answer_cc5_dialog's description gives the rule", () => {
    const description = server.tool.mock.calls.find((c: unknown[]) => c[0] === "answer_cc5_dialog")?.[1] as string;
    expect(description).toContain(SKINGEN_QUESTION_RULE);
  });
});

// CC5 5.2 stopped every FBX import tried in its "Import Settings" window. Chad's rule (FBX_FPS_RULE) goes with the
// question an MCP command waits in, as the SkinGen rule does; a question no MCP command waits in may be the user's own
// import in CC5.
describe("formatDialog explains CC5's FBX frame-rate question", () => {
  const FPS = {
    title: "Import Settings",
    text: "FBX Import Settings\nfps\n(Project fps: 60)\nExtreme discrepancies in project and motion file fps may cause " +
      "fractional timing or loss of animation data.\nImport Settings",
    buttons: ["Convert All", "Cancel"],
    text_read: true,
  };

  it("adds the rule on the line after the question when a job waits in it", () => {
    expect(formatDialog(FPS, "cmd_ab12cd34_9")).toBe(['CC5 dialog "Import Settings":', FPS.text, FBX_FPS_RULE,
      "Buttons: Convert All, Cancel",
      "Job cmd_ab12cd34_9 is waiting on this answer; read its result with job_status after answering."].join("\n"));
  });

  it("adds no rule when no MCP command waits in it: it may be the user's own import", () => {
    const own = ['CC5 dialog "Import Settings":', FPS.text, "Buttons: Convert All, Cancel",
      "No MCP command is waiting on this dialog: it may be the user's own, so ask the user before answering it."].join("\n");
    expect(formatDialog(FPS)).toBe(own);
    expect(formatDialog(FPS, null)).toBe(own);
  });

  it("adds nothing to other questions, to this window as a progress window or to one with other buttons", () => {
    expect(formatDialog(LAYER, "cmd_12")).not.toContain(FBX_FPS_RULE);
    expect(formatDialog({ ...FPS, text: "Apply the preset?" }, "cmd_12")).not.toContain(FBX_FPS_RULE);
    expect(formatDialog({ ...FPS, buttons: ["Convert All", "Cancel", "Help"] }, "cmd_12")).not.toContain(FBX_FPS_RULE);
    expect(formatDialog({ ...FPS, buttons: ["Cancel"], progress: true }, "cmd_12")).not.toContain(FBX_FPS_RULE);
  });

  it("get_cc5_dialog gives the rule only when an MCP command waits in the question", async () => {
    bridge.getDialog.mockResolvedValue({ success: true, dialog: FPS, waiting_job: null, recovery_policy: "cancel" });
    const own = await server.getRegisteredTool("get_cc5_dialog")({});
    expect(own.content[0].text).toBe(formatDialog(FPS));
    expect(own.content[0].text).not.toContain(FBX_FPS_RULE);

    bridge.getDialog.mockResolvedValue({ success: true, dialog: FPS, waiting_job: "cmd_ab12cd34_9", recovery_policy: "cancel" });
    const waiting = await server.getRegisteredTool("get_cc5_dialog")({});
    expect(waiting.content[0].text).toBe(formatDialog(FPS, "cmd_ab12cd34_9"));
    expect(waiting.content[0].text).toContain(`${FPS.text}\n${FBX_FPS_RULE}\nButtons: Convert All, Cancel\n`);
  });

  it("answer_cc5_dialog's description points to import_fbx's rule and stays under 2,000 characters", () => {
    const description = server.tool.mock.calls.find((c: unknown[]) => c[0] === "answer_cc5_dialog")?.[1] as string;
    expect(description).toContain("import_fbx");
    expect(description).toContain("For CC5's FBX frame-rate question, follow import_fbx's rule (Convert All only for an " +
      "FBX without animation).");
    // The pointer, not the rule: the rule itself is import_fbx's, and this description has no room for it.
    expect(description).not.toContain(FBX_FPS_RULE);
    // The rules before it are still there.
    expect(description).toContain(SKINGEN_QUESTION_RULE);
    expect(description).toContain("After answering, read the waiting command's result with job_status.");
    expect(description.length).toBeLessThan(2000);
  });
});

// ActorMIXER 1.1 (CC5 5.2) asks before it overwrites a MIXER preset of the same name: Yes / No, in a window titled
// "Character Creator 5". There is no Cancel, and No is not one: it saves another full set as <name>_0. The rule
// (MIXER_OVERWRITE_RULE) goes with the question create_actor_mixer waits in, as the SkinGen and FBX rules do; a question no
// MCP command waits in may be the user's own create in CC5.
describe("formatDialog explains ActorMIXER's overwrite question", () => {
  const OVERWRITE = {
    title: "Character Creator 5",
    text: "A MIXER Preset with the same name already exists in the target location. Do you want to overwrite it?",
    buttons: ["Yes", "No"],
    text_read: true,
  };

  it("adds the rule on the line after the question when a job waits in it", () => {
    expect(formatDialog(OVERWRITE, "cmd_ab12cd34_9")).toBe(['CC5 dialog "Character Creator 5":', OVERWRITE.text,
      MIXER_OVERWRITE_RULE, "Buttons: Yes, No",
      "Job cmd_ab12cd34_9 is waiting on this answer; read its result with job_status after answering."].join("\n"));
  });

  it("adds no rule when no MCP command waits in it: it may be the user's own create", () => {
    const own = ['CC5 dialog "Character Creator 5":', OVERWRITE.text, "Buttons: Yes, No",
      "No MCP command is waiting on this dialog: it may be the user's own, so ask the user before answering it."].join("\n");
    expect(formatDialog(OVERWRITE)).toBe(own);
    expect(formatDialog(OVERWRITE, null)).toBe(own);
  });

  it("adds nothing to other questions, to this window as a progress window or to one with other buttons", () => {
    expect(formatDialog(LAYER, "cmd_12")).not.toContain(MIXER_OVERWRITE_RULE);
    expect(formatDialog({ ...OVERWRITE, text: "Apply the preset?" }, "cmd_12")).not.toContain(MIXER_OVERWRITE_RULE);
    expect(formatDialog({ ...OVERWRITE, buttons: ["Yes", "No", "Cancel"] }, "cmd_12")).not.toContain(MIXER_OVERWRITE_RULE);
    expect(formatDialog({ ...OVERWRITE, buttons: ["OK", "Cancel"] }, "cmd_12")).not.toContain(MIXER_OVERWRITE_RULE);
    expect(formatDialog({ ...OVERWRITE, buttons: ["Cancel"], progress: true }, "cmd_12")).not.toContain(MIXER_OVERWRITE_RULE);
    // An FBX or SkinGen question gets its own rule only.
    expect(formatDialog({ ...OVERWRITE, text: "FBX Import Settings", buttons: ["Convert All", "Cancel"] }, "cmd_12"))
      .toContain(FBX_FPS_RULE);
    expect(formatDialog({ ...OVERWRITE, text: "FBX Import Settings", buttons: ["Convert All", "Cancel"] }, "cmd_12"))
      .not.toContain(MIXER_OVERWRITE_RULE);
  });

  it("get_cc5_dialog gives the rule only when an MCP command waits in the question", async () => {
    bridge.getDialog.mockResolvedValue({ success: true, dialog: OVERWRITE, waiting_job: null, recovery_policy: "cancel" });
    const own = await server.getRegisteredTool("get_cc5_dialog")({});
    expect(own.content[0].text).toBe(formatDialog(OVERWRITE));
    expect(own.content[0].text).not.toContain(MIXER_OVERWRITE_RULE);

    bridge.getDialog.mockResolvedValue({ success: true, dialog: OVERWRITE, waiting_job: "cmd_ab12cd34_9", recovery_policy: "cancel" });
    const waiting = await server.getRegisteredTool("get_cc5_dialog")({});
    expect(waiting.content[0].text).toBe(formatDialog(OVERWRITE, "cmd_ab12cd34_9"));
    expect(waiting.content[0].text).toContain(`${OVERWRITE.text}\n${MIXER_OVERWRITE_RULE}\nButtons: Yes, No\n`);
    expect(bridge.answerDialog).not.toHaveBeenCalled();
  });

  it("answer_cc5_dialog's description is left as it was: the rule reaches the user by the waiting reply, not there", () => {
    const description = server.tool.mock.calls.find((c: unknown[]) => c[0] === "answer_cc5_dialog")?.[1] as string;
    expect(description).not.toContain(MIXER_OVERWRITE_RULE);
    expect(description).not.toMatch(/mixer/i);
    // It had 1,995 of its 2,000 characters when the FBX pointer went in; nothing was added since.
    expect(description.length).toBeLessThanOrEqual(1995);
  });
});

describe("isMixerOverwriteQuestion", () => {
  const OVERWRITE = {
    title: "Character Creator 5",
    text: "A MIXER Preset with the same name already exists in the target location. Do you want to overwrite it?",
    buttons: ["Yes", "No"],
    text_read: true,
  };

  it("recognises ActorMIXER 1.1's overwrite question", () => {
    expect(isMixerOverwriteQuestion(OVERWRITE)).toBe(true);
  });

  it("folds case and whitespace in the text and drops the & of a button's mnemonic, in either button order", () => {
    expect(isMixerOverwriteQuestion({ ...OVERWRITE, text: "a MIXER preset   with the same\nname ALREADY exists in the target " +
      "location.", buttons: ["&Yes", "  NO "] })).toBe(true);
    expect(isMixerOverwriteQuestion({ ...OVERWRITE, buttons: ["No", "Yes"] })).toBe(true);
    const { text_read: _read, ...unflagged } = OVERWRITE;   // text_read absent: an older plugin
    expect(isMixerOverwriteQuestion(unflagged)).toBe(true);
  });

  it("needs exactly the buttons Yes and No: it has no Cancel, and a window with another set is not it", () => {
    for (const buttons of [["Yes", "No", "Cancel"], ["Yes"], ["No"], ["OK", "Cancel"], ["Yes", "Yes"], ["Yes", "Cancel"], []]) {
      expect(isMixerOverwriteQuestion({ ...OVERWRITE, buttons })).toBe(false);
    }
  });

  it("is not another window, a progress window, an unread text or no dialog at all", () => {
    expect(isMixerOverwriteQuestion(null)).toBe(false);
    expect(isMixerOverwriteQuestion(undefined)).toBe(false);
    expect(isMixerOverwriteQuestion(LAYER)).toBe(false);
    expect(isMixerOverwriteQuestion({ ...OVERWRITE, text: "Do you want to overwrite it?" })).toBe(false);
    expect(isMixerOverwriteQuestion({ ...OVERWRITE, text: "" })).toBe(false);
    expect(isMixerOverwriteQuestion({ ...OVERWRITE, progress: true })).toBe(false);
    expect(isMixerOverwriteQuestion({ ...OVERWRITE, text_read: false })).toBe(false);
    // Only the dialog's text holds the question: a window that merely carries the words as its title is not it.
    expect(isMixerOverwriteQuestion({ ...OVERWRITE, title: OVERWRITE.text, text: "" })).toBe(false);
  });

  it("reads a malformed record (the job's record is JSON from the plugin) without an exception", () => {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    expect(isMixerOverwriteQuestion({ title: "x", text: OVERWRITE.text, buttons: "Yes" } as any)).toBe(false);
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    expect(isMixerOverwriteQuestion({ title: "x", buttons: OVERWRITE.buttons } as any)).toBe(false);
  });

  it("is read from the plugin's waiting text too, for a job status that comes without the dialog", () => {
    const waiting = 'CC5 is waiting for an answer to "A MIXER Preset with the same name already exists in the target ' +
      'location. Do you want to overwrite it?" (the "Character Creator 5" window). Buttons: Yes, No. The command is ' +
      'still running as job cmd_ab12cd34_9: answer it with answer_cc5_dialog (ask the user when it is a real choice), ' +
      'then check its result with job_status("cmd_ab12cd34_9").';
    expect(isMixerOverwriteWaitingText(waiting)).toBe(true);
    expect(isMixerOverwriteWaitingText(waiting.replace("Buttons: Yes, No", "buttons: no,  YES"))).toBe(true);
    expect(isMixerOverwriteWaitingText(waiting.replace("Buttons: Yes, No", "Buttons: Yes, No, Cancel"))).toBe(false);
    expect(isMixerOverwriteWaitingText(waiting.replace("Buttons: Yes, No", "Buttons: OK, Cancel"))).toBe(false);
    // The window's name alone, without the buttons that make it this question, is no reason for the rule.
    expect(isMixerOverwriteWaitingText('CC5 has a window open with no buttons: "A MIXER Preset with the same name ' +
      'already exists" - close it in Character Creator 5 (no MCP tool can close it).')).toBe(false);
    expect(isMixerOverwriteWaitingText(undefined)).toBe(false);
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    expect(isMixerOverwriteWaitingText(42 as any)).toBe(false);
  });
});

// Review #10: formatDialog's window sentences are the queue guard's (server.py _modal_dialog_error) less its "then try
// again", and the plugin's waiting text repeats them; read from server.py, so the two sides cannot drift apart.
describe("formatDialog's window sentences match server.py's (review #10)", () => {
  /** server.py with the string literals Python joins across lines ("a "\n    "b") joined and escaped quotes unescaped. */
  const SERVER_PY = fs.readFileSync(new URL("../../cc5-plugin/server.py", import.meta.url), "utf-8")
    .replace(/(['"])\s*\n\s*[rbfu]{0,2}(['"])/gi, "")
    .replace(/\\(["'])/g, "$1");
  const NAME = "@@NAME@@";
  /** formatDialog's sentence for `dialog` (no waiting job), its final period dropped, split around the window's name. */
  const parts = (dialog: CC5Dialog) => formatDialog(dialog).replace(/\.$/, "").split(NAME);

  it("the window with no buttons", () => {
    const [before, after] = parts({ title: NAME, text: "", buttons: [] });
    expect(before).toBe('CC5 has a window open with no buttons: "');
    expect(after).toBe('" - close it in Character Creator 5 (no MCP tool can close it)');
    expect(SERVER_PY).toContain(before);
    expect(SERVER_PY).toContain(after);
  });

  it("the Welcome / What's New page", () => {
    const [sentence] = parts({ title: "", text: "", buttons: [] });
    expect(sentence).toBe(WELCOME.replace(/\.$/, ""));
    expect(SERVER_PY).toContain(sentence);
  });

  it("the window whose buttons the bridge cannot read (F-99)", () => {
    const [before, after] = parts({ title: NAME, text: "", buttons: [], buttons_unreadable: true });
    expect(before).toBe('CC5 has a window open whose buttons this bridge cannot read: "');
    expect(after).toBe('" - answer or close it in Character Creator 5 (no MCP tool can click its buttons)');
    expect(SERVER_PY).toContain(before);
    expect(SERVER_PY).toContain(after);
  });

  it("the window whose text could not be read (review #8)", () => {
    const [before, after] = parts({ title: NAME, text: "", buttons: [], text_read: false });
    expect(before).toBe('CC5 is waiting for an answer to "');
    expect(SERVER_PY).toContain(before);
    // The guard builds this one from its question and an action: the action is the fixed part.
    expect(SERVER_PY).toContain(after.replace(/^" - /, ""));
  });

  it("the AI Mesh Generator's Rigging Options window (R28), and the titles the user answers in CC5", () => {
    const [before, after] = formatDialog(RIGGING).replace(/\.$/, "").split(RIGGING.title);
    expect(before).toBe('CC5 is waiting for an answer to "');
    expect(after).toBe('" - it is CC5\'s AI Mesh Generator choice, which the user makes in Character Creator 5 (pick ' +
      "a rigging option, then Apply; no MCP tool clicks in AI Mesh windows)");
    expect(SERVER_PY).toContain(before);
    expect(SERVER_PY).toContain(after);
    const titles = /^_USER_ONLY_TITLES = \(([^)]*)\)/m.exec(SERVER_PY)?.[1] ?? "";
    expect([...titles.matchAll(/"([^"]*)"/g)].map((m) => m[1])).toEqual([...USER_ONLY_TITLES]);
    expect([...USER_ONLY_TITLES]).toEqual(["rigging options"]);
  });

  it("answer_cc5_dialog's refusal of that window (R28): server.py answer_dialog's", () => {
    const [before, after] = userOnlyRefusal(NAME).split(NAME);
    expect(before).toBe('"');
    expect(after).toBe('" is CC5\'s AI Mesh Generator choice, which the user makes in Character Creator 5 (pick a ' +
      "rigging option, then Apply): no MCP tool clicks in AI Mesh windows.");
    expect(SERVER_PY).toContain(`f'"{described["title"]}${after}`);
  });
});

// isFbxFpsWaitingText and isMixerOverwriteWaitingText read the button list of the plugin's waiting text, for a job
// status that comes without the dialog. A change to that list's format in server.py would silently drop FBX_FPS_RULE and
// MIXER_OVERWRITE_RULE from those replies, so the format is read from server.py.
describe("the button list of the plugin's waiting text, which the waiting-text readers parse", () => {
  const SERVER = fs.readFileSync(new URL("../../cc5-plugin/server.py", import.meta.url), "utf-8");
  const waitingError = /^def _waiting_dialog_error\([\s\S]*?(?=^def )/m.exec(SERVER)?.[0] ?? "";
  const FPS = {
    title: "Import Settings",
    text: "FBX Import Settings\nfps\n(Project fps: 60)\nExtreme discrepancies in project and motion file fps may cause " +
      "fractional timing or loss of animation data.\nImport Settings",
    buttons: ["Convert All", "Cancel"],
  };
  const OVERWRITE = {
    title: "Character Creator 5",
    text: "A MIXER Preset with the same name already exists in the target location. Do you want to overwrite it?",
    buttons: ["Yes", "No"],
  };
  /** The waiting text as server.py builds it for a question whose text was read. */
  const built = (d: { title: string; text: string; buttons: string[] }, id: string) =>
    `CC5 is waiting for an answer to "${d.text.trim().split(/\s+/).join(" ")}" (the "${d.title}" window). ` +
    `Buttons: ${d.buttons.join(", ")}. The command is still running as job ${id}: answer it with answer_cc5_dialog ` +
    `(ask the user when it is a real choice), then check its result with job_status("${id}").`;

  it("is server.py's: the buttons joined by a comma and a space, after \"Buttons: \" and before a period", () => {
    expect(waitingError).toContain('buttons = ", ".join(dialog.get("buttons") or [])');
    expect(waitingError).toContain(". Buttons: {buttons}. ");
  });

  it("is read from a text built that way", () => {
    expect(isFbxFpsWaitingText(built(FPS, "cmd_ab12cd34_9"))).toBe(true);
    expect(isMixerOverwriteWaitingText(built(OVERWRITE, "cmd_ab12cd34_9"))).toBe(true);
    expect(isFbxFpsWaitingText(built(OVERWRITE, "cmd_ab12cd34_9"))).toBe(false);
    expect(isMixerOverwriteWaitingText(built(FPS, "cmd_ab12cd34_9"))).toBe(false);
  });
});

describe("dialog tools", () => {
  it("registers get_cc5_dialog and answer_cc5_dialog", () => {
    expect(server.tool).toHaveBeenCalledTimes(2);
    expect(server.getRegisteredTool("get_cc5_dialog")).toBeTypeOf("function");
    expect(server.getRegisteredTool("answer_cc5_dialog")).toBeTypeOf("function");
  });

  it("get_cc5_dialog shows the open dialog", async () => {
    bridge.getDialog.mockResolvedValue({ success: true, dialog: LAYER, waiting_job: "cmd_3" });
    const result = await server.getRegisteredTool("get_cc5_dialog")({});
    expect(result.content[0].text).toContain("Buttons: Replace, Material Only, Cancel");
    expect(result.content[0].text).toContain("Job cmd_3 is waiting");
  });

  it("answer_cc5_dialog clicks the named button", async () => {
    bridge.answerDialog.mockResolvedValue({ success: true, clicked: "Material Only", dialog: LAYER });
    const result = await server.getRegisteredTool("answer_cc5_dialog")({ button: "material only" });
    expect(bridge.answerDialog).toHaveBeenCalledWith("material only");
    expect(result.content[0].text).toBe('Clicked "Material Only" in CC5\'s "Character Creator 5".');
  });

  it("answer_cc5_dialog passes the expected question on", async () => {
    bridge.answerDialog.mockResolvedValue({ success: true, clicked: "Replace", dialog: LAYER });
    await server.getRegisteredTool("answer_cc5_dialog")({ button: "Replace", expect: "layer already exists" });
    expect(bridge.answerDialog).toHaveBeenCalledWith("Replace", "layer already exists");
  });

  it("answer_cc5_dialog reports a refusal as an error", async () => {
    bridge.answerDialog.mockResolvedValue({ success: false, error: "No CC5 dialog is open" });
    const result = await server.getRegisteredTool("answer_cc5_dialog")({ button: "OK" });
    expect(result.isError).toBe(true);
    expect(result.content[0].text).toBe("Failed: No CC5 dialog is open");
  });

  it("tells the agent the answering rules", () => {
    const description = server.tool.mock.calls.find((c: unknown[]) => c[0] === "answer_cc5_dialog")?.[1] as string;
    expect(description).toContain("plain confirmation");
    expect(description).toContain("real choice");
    expect(description).toContain("Unsaved project data found");
  });

  it("says how a stopped recipe or batch goes on after the answer (D1, D3), keeping the earlier rules", () => {
    const description = server.tool.mock.calls.find((c: unknown[]) => c[0] === "answer_cc5_dialog")?.[1] as string;
    expect(description).toContain("When a recipe or batch stopped on the question, go on with the call its report gives; " +
      "for Replace / Material Only pass the user's button as layer_answer (it then answers that question for the rest of " +
      "that run only).");
    // RB-6: layer_answer accepts only Replace and Material Only, so a Cancel goes on without it.
    expect(description).toContain("If the user picked Cancel, go on with continue_after and no layer_answer: a Cancel " +
      "is not carried, and the next identical question goes to the user again.");
    expect(description).toContain("progress window");
    expect(description).toContain("A dialog no MCP command is waiting on");
    expect(description).toContain("After answering, read the waiting command's result with job_status.");
    for (const call of server.tool.mock.calls) expect((call[1] as string).length).toBeLessThan(2000);
  });
});

describe("recovery prompt answered by the plugin (F-52)", () => {
  it("get_cc5_dialog reports each automatic answer, so it is never silent", async () => {
    bridge.getDialog.mockResolvedValue({ success: true, dialog: null, waiting_job: null, recovery_policy: "cancel",
      recovery_answered: [{ time: "2026-10-05 16:01:00", button: "Cancel", text: "Unsaved project data found." }] });
    const r = await server.getRegisteredTool("get_cc5_dialog")({});
    expect(r.content[0].text).toBe("No CC5 dialog is open.\nWhen CC5 started, its \"Unsaved project data found\" prompt "
      + "was answered Cancel automatically (2026-10-05 16:01:00, local time): the auto-saved changes were discarded.");
  });
});
