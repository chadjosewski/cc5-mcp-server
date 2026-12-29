/**
 * ActorMIXER 1.1 "Create Mixer Assets" tool for CC5 (ActorMIXER 1.1 comes with CC5 5.2).
 *
 * The plugin fills in CC5's own "Create Mixer Assets" window (qtCreateMixerSliderAction) in-process and clicks Cancel (a dry
 * run) or Create, in one synchronous command on CC5's main thread. So the tool starts it as a bridge job and waits for it:
 * `wait_seconds`, then a job id for job_status. `confirm_create` is a hard safety gate: false is a dry run (every field is
 * set, then Cancel: nothing is written); only true clicks Create, once.
 *
 * CC5's overwrite question (a MIXER preset of that name exists: Yes / No, no Cancel, and No saves the new set as
 * <name>_0) is asked inside Create's click. This tool never answers it: it has no onDialog and never calls answerDialog.
 * The job waits in the question, the reply carries MIXER_OVERWRITE_RULE, and the user chooses (answer_cc5_dialog, or in
 * CC5); job_status then gives the result.
 */

import { z } from "zod";
import type { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import type { CC5Bridge } from "../cc5-bridge.js";
import type { CreateActorMixerOptions, CreateActorMixerResult } from "../types.js";
import { pendingResult, runJob } from "../jobs.js";
import { bridgeErrorResult, errorResult } from "../util.js";
import { MIXER_OVERWRITE_RULE } from "../prompts/content-rules.js";

/** How long the call waits for the job before it hands back a job id, unless `wait_seconds` says otherwise. */
const DEFAULT_WAIT_SECONDS = 180;

const headPartsShape = z
  .object({
    eyes: z.boolean().optional(),
    forehead: z.boolean().optional(),
    chin: z.boolean().optional(),
    mouth: z.boolean().optional(),
    ears: z.boolean().optional(),
    nose: z.boolean().optional(),
    head_shape: z.boolean().optional(),
  })
  .optional()
  .describe("Head-part check boxes under Generate Mixer Sliders (default: all true).");

const bodyPartsShape = z
  .object({
    body_shape: z.boolean().optional().describe("'Body Shape' (qtBodyShapeCheckBox). Default true."),
    body_ratio: z.boolean().optional().describe("'Body Ratio' (qtBodyAdjustCheckBox). Default true."),
    body: z.boolean().optional()
      .describe("ActorMIXER 1.0's name for body_ratio. Still taken, with a note in the reply; use body_ratio."),
    torso: z.boolean().optional()
      .describe("ActorMIXER 1.0's name for body_shape. Still taken, with a note in the reply; use body_shape."),
  })
  .optional()
  .describe("Body-part check boxes under Generate Mixer Sliders (default: body_shape and body_ratio true).");

const savePresetsShape = z
  .object({
    enabled: z.boolean().optional(),
    character: z.boolean().optional(),
    head: z.boolean().optional(),
    head_parts: z.boolean().optional(),
    body: z.boolean().optional(),
    body_parts: z.boolean().optional(),
  })
  .optional()
  .describe("'Save Mixer Presets' group + its check boxes (default: enabled, and character/head/head_parts/body/body_parts all true).");

const saveAvatarPresetsShape = z
  .object({
    enabled: z.boolean().optional(),
    full_body_morph: z.boolean().optional(),
    head_morph_skin: z.boolean().optional(),
    body_morph: z.boolean().optional(),
    full_body_morph_skin: z.boolean().optional(),
    head_morph: z.boolean().optional(),
  })
  .optional()
  .describe("'Save Avatar Presets' group + its five check boxes (default: disabled, all five false).");

const DESCRIPTION =
  "Generate ActorMIXER 1.1 mixer assets (.ccMixerPreset and .ccCustomSlider files) from the open avatar by filling in CC5's 'Create Mixer Assets' window. " +
  "Needs ActorMIXER 1.1, which comes with CC5 5.2: a CC5 older than 5.2 is refused and nothing changes (ActorMIXER 1.0 on CC5 5.2 was not checked: its modal window would hold the job until the user answers or closes it in CC5). " +
  "SAFETY: confirm_create defaults to false, a dry run: the window is filled in, then cancelled, and nothing is written. Set confirm_create=true to click Create once. " +
  `It runs as a background job and waits up to wait_seconds (default ${DEFAULT_WAIT_SECONDS}); after that it returns a job id for job_status. ` +
  "The reply lists the files that appeared or changed in CC5's ActorMIXER and Actor/Avatar Control folders, so a test set can be removed. An avatar that holds trial content is refused. " +
  "If a MIXER preset of that name already exists, CC5 asks whether to overwrite it, and this tool never answers it. " +
  `${MIXER_OVERWRITE_RULE} ` +
  "Read the question with get_cc5_dialog, answer the user's choice with answer_cc5_dialog (button Yes or No, expect 'same name already exists'; or they answer it in CC5), then read the result with job_status.";

/** The strings in `value` when it is an array: the job's record is JSON from the plugin, so anything else is left out. */
function strings(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((v): v is string => typeof v === "string") : [];
}

/**
 * The reply for a create_actor_mixer result: a dry run, a create, a create with no file reported, or a failure. The tool
 * and job_status (for the finished job) use the same words. "Created" is said only when the plugin said created and listed
 * the files: a real create can return success with created false and a note that no file appeared. Live (CC5 5.2,
 * Task 18, ruling R5) Create's click returned only when the create was done; that case stays as a safety net.
 */
export function formatMixerResult(r: CreateActorMixerResult): string {
  const notes = strings(r.notes);
  if (r.success === false) {
    const prefix = r.trial_content ? "Create Mixer Assets blocked (TRIAL content)" : "Create Mixer Assets failed";
    return [`${prefix}: ${typeof r.error === "string" && r.error ? r.error : "unknown error"}`, ...notes].join("\n");
  }
  const name = r.morph_name ? ` for ${r.morph_name}` : "";
  if (r.dry_run === true) {
    const settings = strings(r.settings);
    return ["Dry run: Create Mixer Assets was filled in and cancelled; nothing was created.",
      ...(settings.length ? ["Settings:", ...settings.map((s) => `- ${s}`)] : []), ...notes].join("\n");
  }
  const files = strings(r.files_written);
  if (r.created !== true || files.length === 0) {
    return [`Create was clicked${name}, but CC5 reported no file written.`, ...notes].join("\n");
  }
  return [`Created mixer assets${name}: ${files.length} file${files.length === 1 ? "" : "s"} written:`,
    ...files.map((f) => `- ${f}`), ...notes].join("\n");
}

export function registerActorMixerTools(server: McpServer, bridge: CC5Bridge) {
  server.tool(
    "create_actor_mixer",
    DESCRIPTION,
    {
      morph_name: z.string().max(30).optional()
        .describe("Slider/mixer name (qtSliderNameLineEdit), at most 30 characters, the dialog's limit. Defaults to the open avatar's name."),
      slider_path: z.string().optional()
        .describe("Optional slider path/category (qtSliderPathLineEdit), e.g. 'Path1/Path2'."),
      use_parts_folder: z.boolean().optional()
        .describe("Under parts folder (qtUseUnderPartFolderCheckBox). Default true."),
      head_parts: headPartsShape,
      body_parts: bodyPartsShape,
      save_presets: savePresetsShape,
      save_avatar_presets: saveAvatarPresetsShape,
      confirm_create: z.boolean().default(false)
        .describe("Safety gate. false (default) = fill in the window, then Cancel it (dry run, nothing written). true = click Create once."),
      wait_seconds: z.number().int().min(0).max(300).default(DEFAULT_WAIT_SECONDS)
        .describe("How long to wait for the job, in seconds (0-300, default 180). A create that takes longer returns a job id for job_status; CC5's overwrite question returns at once."),
    },
    async ({ wait_seconds, ...options }) => {
      // The compiler checks the schema above against CreateActorMixerOptions. The job's params are confirm_create (the
      // plugin requires it) and only the fields that were given: the plugin applies the window's own defaults.
      const given: CreateActorMixerOptions = options;
      const params: Record<string, unknown> = {};
      for (const [key, value] of Object.entries({ ...given, confirm_create: given.confirm_create ?? false })) {
        if (value !== undefined) params[key] = value;
      }
      try {
        const out = await runJob(bridge, "create_actor_mixer", params, { waitMs: (wait_seconds ?? DEFAULT_WAIT_SECONDS) * 1000 });
        // Waiting in CC5's overwrite question is a stop for the user to answer: no onDialog, so nothing is ever clicked.
        if (!out.done) return pendingResult(out);
        const raw = out.result;
        const r = (typeof raw === "object" && raw !== null ? raw : {}) as CreateActorMixerResult;
        const failed = out.failed || r.success === false;
        const text = formatMixerResult(failed ? { ...r, success: false } : r);
        return failed ? errorResult(text) : { content: [{ type: "text" as const, text }] };
      } catch (err) {
        return bridgeErrorResult(err);
      }
    }
  );
}
