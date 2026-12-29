/**
 * CC5 5.2 stopped every FBX import tried in its "Import Settings" window (live: a mesh-only export with a one-frame
 * take, a Blender cube with no take and a 61-frame animation), a frame-rate question with the buttons Convert All and
 * Cancel. Chad's rule for it (FBX_FPS_RULE, W2): import_fbx clicks Convert All itself only for an FBX without
 * animation, and says so; for an FBX with animation, or one it could not read, the question goes to the user, who
 * chooses with answer_cc5_dialog or in CC5.
 */

import type { CC5Bridge } from "./cc5-bridge.js";
import type { FbxAnimation } from "./fbx-info.js";
import type { DialogDecision } from "./jobs.js";
import type { JobStatus } from "./types.js";
import { openDialog } from "./build-session.js";
import { isFbxFpsQuestion } from "./tools/dialog.js";
import { FBX_FPS_BUTTON, FBX_FPS_EXPECT } from "./prompts/content-rules.js";

/** The line import_fbx's reply carries after its click: the user did not click it, and the FBX was read as static. */
export const FBX_FPS_ANSWERED =
  "Answered CC5's Import Settings frame-rate question with Convert All (the FBX has no animation).";

const ASKED_AGAIN =
  `import_fbx already answered it with '${FBX_FPS_BUTTON}'; CC5 is asking again or did not take that click`;
/** The bridge answered the click without a success and without CC5's reason. */
const NOT_CONFIRMED = "the bridge did not confirm the click";

/**
 * The stop's note after a click that failed, with CC5's refusal or the error (its last period dropped). A click whose
 * answer was lost may still have landed, so it "may not have been clicked".
 */
function notClicked(reason: string): string {
  const why = reason.replace(/\.$/, "");
  return `import_fbx's answer '${FBX_FPS_BUTTON}' may not have been clicked (${why}); answer it in CC5 or with ` +
    "answer_cc5_dialog";
}

/**
 * The wait's onDialog for import_fbx. It clicks Convert All, once per job, when the FBX has no animation (`animation`
 * is "static": readFbxAnimation never calls a file it cannot read static) and the job's record shows CC5's frame-rate
 * question, alone and not queued behind another job's question. Every other case stops the wait at the question, for the
 * user to answer: an FBX with animation or an unknown one, any other question, a progress window, a queued job.
 *
 * A job's record can still show the question after the click. The plugin refreshes it only on a nested timer tick
 * (server.py _note_command_dialog), which the import may not give while it works, so it lags. A later call for the
 * same job therefore reads the live dialog instead of the record: it never clicks again, waits when the live dialog is
 * not this question for this job (it is gone, a progress window, a newer question the record will show, or the check
 * failed: awaitJob stops at its deadline if the record still shows a question then), and stops, naming the click, when
 * CC5 asks this question again. A click that fails stops at once, and counts as made (a click that threw may have
 * landed), so no job is clicked twice.
 */
export function fbxFpsDialogHandler(
  bridge: Pick<CC5Bridge, "answerDialog" | "getDialog">,
  animation: FbxAnimation,
): (job: JobStatus) => Promise<DialogDecision> {
  const clicked = new Set<string>();
  return async (job: JobStatus): Promise<DialogDecision> => {
    if (job.blocked_by || !isFbxFpsQuestion(job.dialog)) return { kind: "stop" };
    if (clicked.has(job.job_id)) {
      const live = await openDialog(bridge);
      if (!live || !isFbxFpsQuestion(live.dialog) || live.waiting_job !== job.job_id) return { kind: "wait" };
      return { kind: "stop", note: ASKED_AGAIN };
    }
    if (animation !== "static") return { kind: "stop" };
    clicked.add(job.job_id);
    let reason: string;
    try {
      const r = await bridge.answerDialog(FBX_FPS_BUTTON, FBX_FPS_EXPECT);
      if (r?.success) return { kind: "answered", button: FBX_FPS_BUTTON };
      reason = typeof r?.error === "string" && r.error ? r.error : NOT_CONFIRMED;
    } catch (err) {
      reason = err instanceof Error ? err.message : String(err);
    }
    return { kind: "stop", note: notClicked(reason) };
  };
}
