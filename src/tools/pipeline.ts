/**
 * Pipeline tools: poses, saving, and DCC round-trips (Blender, Substance Painter, ZBrush).
 */

import path from "node:path";
import { z } from "zod";
import type { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import type { CC5Bridge } from "../cc5-bridge.js";
import {
  bridgeCall, bridgeErrorResult, errorResult, missingActionText, warningNotes, type ToolResult,
} from "../util.js";
import { isLocalAbsolute, TIMELINE_LEFT_LINE, TIMELINE_NOT_RESTORED_PREFIX, TIMELINE_USABLE_LINE } from "./unity.js";
import { setExpressionAgainLine } from "./expression.js";
import { shaderValue } from "./material.js";
import { runJob, runJobTool, pendingResult, type JobResult } from "../jobs.js";
import { readFbxAnimation } from "../fbx-info.js";
import { FBX_FPS_ANSWERED, fbxFpsDialogHandler } from "../fbx-question.js";
import { FBX_FPS_BUTTON, FBX_FPS_RULE } from "../prompts/content-rules.js";

/** Local absolute path (no '..', no UNC/network or device path), extension in the allowed set. Returns an error message or null. */
export function checkFile(filePath: string, allowed: string[]): string | null {
  if (filePath.includes("..")) return "Path traversal ('..') is not allowed";
  if (!isLocalAbsolute(filePath)) return `Path must be a local absolute path (no network/UNC or device paths): ${filePath}`;
  const ext = path.extname(filePath).toLowerCase();
  if (!allowed.includes(ext)) return `Unsupported file type ${ext || "(none)"}. Allowed: ${allowed.join(", ")}`;
  return null;
}

// Keep in sync with POSE_EXTENSIONS in cc5-plugin/cc5_pipeline.py.
export const POSE_EXTENSIONS = [".rlmotion", ".imotion", ".rlpose", ".ipose", ".imotionplus", ".ccpose", ".ccmotion"];

// Keep in sync with TEXTURE_CHANNELS and IMAGE_EXTENSIONS in cc5-plugin/cc5_pipeline.py.
export const TEXTURE_CHANNELS = ["diffuse", "normal", "roughness", "metallic", "ao", "opacity",
  "displacement", "specular", "glow", "bump", "diffuse_blend"] as const;
export const IMAGE_EXTENSIONS = [".png", ".jpg", ".jpeg", ".tga", ".bmp", ".tif", ".tiff"];

/** "A, B or C". */
function inWords(names: string[]): string {
  return names.length > 1 ? `${names.slice(0, -1).join(", ")} or ${names[names.length - 1]}` : names.join("");
}

// F-68: the image types in words, from IMAGE_EXTENSIONS ("PNG, JPG, JPEG, TGA, BMP, TIF or TIFF"). If BMP or TIFF fail
// to load live, drop them from IMAGE_EXTENSIONS here and in cc5_pipeline.py together (load_texture and
// apply_skin_overlay both hand the file to LoadImageToTexture); never narrow unity.ts IMAGE_EXT, which reads exports.
export const IMAGE_TYPES_TEXT = inWords(IMAGE_EXTENSIONS.map((ext) => ext.slice(1).toUpperCase()));

// F-77: what a .ccAvatar does not keep. The pose is not read back, so this static text names it with the expression.
const NOT_IN_CCAVATAR = "A .ccAvatar keeps neither the facial expression nor the pose: after loading it the face is " +
  "neutral and the body is back in its default pose; re-apply them with set_expression and apply_pose, or with " +
  "expression and pose_file steps in each batch variant.";

type SaveCharacterResult = JobResult & { path?: string; expression_not_saved?: Array<{ name: string; weight: number }> };

/** save_character's reply: the path, and the facial expression sliders the .ccAvatar did not keep. */
function savedText(r: SaveCharacterResult, outputPath: string): string {
  const saved = `Saved ${r.path ?? outputPath}`;
  const unsaved = r.expression_not_saved;
  if (unsaved === undefined) return `${saved}\n${NOT_IN_CCAVATAR}`;  // an older plugin, or the expression was unreadable
  if (!unsaved.length) return saved;
  const count = `${unsaved.length} slider${unsaved.length === 1 ? "" : "s"}`;
  const sliders = unsaved.map((e) => `${e.name} ${e.weight}`).join(", ");
  return `${saved}\nNot saved: the facial expression (${count}: ${sliders}). A .ccAvatar keeps neither the facial ` +
    `expression nor the pose: to keep this expression, give each batch variant this expression step: ${JSON.stringify(unsaved)}`;
}

// F-83 (live CC5 5.13): CC5 reads an OBJ as the mesh in the character's current pose, and no OBJ export writes that
// pose: export_obj writes CC5's T-pose, the pose a character with no motion clip stands in, and replace_mesh_from_obj
// removes the character's pose before it replaces.
// TS-8 (DT-3): replace_mesh_from_obj checks the OBJ against a Y-up T-pose export of the character and refuses a Z-up
// OBJ (an export_obj with y_up false), naming the axis (cc5_pipeline.replace_mesh_from_obj). What it needs:
export const OBJ_Y_UP = "a Y-up OBJ (export with y_up true, and save Y-up from the sculpting tool)";

// F-88 (live CC5 5.13): an OBJ carries the facial expression the character shows, and a replace with the expression
// set made it part of the mesh, with the expression applied on top again. export_obj warns, its note starting with
// OBJ_EXPRESSION_PREFIX, and replace_mesh_from_obj refuses while an expression is set; both replies, and
// reset_expression's, end with every slider's weight as one line to set the expression again (review #5:
// setExpressionAgainLine). Keep in step with OBJ_EXPRESSION_PREFIX and EXPRESSION_REFUSED in
// cc5-plugin/cc5_pipeline.py. What the round trip needs:
export const OBJ_NEUTRAL_FACE =
  "a neutral face (reset_expression before export_obj; set the expression again after the replace)";
/** Starts export_obj's note on the facial expression the OBJ carries (= OBJ_EXPRESSION_PREFIX in cc5_pipeline.py). */
export const OBJ_EXPRESSION_PREFIX = "WARNING: the OBJ carries the facial expression: ";

export const EXPORT_OBJ_DESCRIPTION =
  "Export the current character as OBJ in CC5's T-pose (arms horizontal), for sculpting in ZBrush or Blender. Keep " +
  `the pose while sculpting, then bring the mesh back with replace_mesh_from_obj, which needs ${OBJ_Y_UP} and ` +
  `${OBJ_NEUTRAL_FACE}.`;

// DEC-9 (Chad, 2026-10-06): replace_mesh_from_obj removes a pose (a motion clip of at most one frame) but refuses
// an animation, which it would have to delete for good. Keep in step with ANIMATION_REFUSED and _clips_to_remove in
// cc5-plugin/cc5_pipeline.py.
export const REPLACE_MESH_ANIMATION_RULE =
  "It refuses a character with an animation (a motion clip longer than one frame): the animation would have to be " +
  "deleted and cannot be restored, so the user removes it in Character Creator 5 first.";

export const REPLACE_MESH_DESCRIPTION =
  "Replace one of the character's meshes with an edited OBJ from export_obj (same topology, in CC5's T-pose), e.g. a " +
  `ZBrush or Blender sculpt of CC_Base_Body. It needs ${OBJ_Y_UP} and ${OBJ_NEUTRAL_FACE}. CC5 reads the OBJ in the ` +
  "character's current pose, so the tool first removes the character's pose (it then stands in a T-pose; apply_pose " +
  `puts a pose back). ${REPLACE_MESH_ANIMATION_RULE} It also refuses, changing nothing, an OBJ whose mesh has a ` +
  "different vertex count, another pose (an OBJ from an older export_obj is in the bind pose) or another vertex " +
  "order, and a Z-up OBJ (an export_obj with y_up false). After the replace it checks the mesh against the OBJ and " +
  "undoes the replace if CC5 read it differently or did not apply it; one CC5 read differently is tried once more " +
  "after 3 s (right after an undo of a texture load CC5 can read the OBJ in the old pose). Runs as a background job; " +
  "a slow replacement returns a job id for job_status.";

/**
 * F-101 (live CC5 5.13, 2026-10-07): a replace that started a fraction of a second after an undo of a texture load
 * (load_texture, then undo) read the OBJ in the character's old pose: the mesh came out 95.44 cm off, the plugin's
 * check caught it and undid the replace. Two or three seconds later the same replace matched (0.00 cm). CC5 reloads the
 * old texture after such an undo at a moment the bridge's queue gate (F-104) cannot see, so the tool runs a replace CC5
 * read differently once more after this wait. Only that failure: a refusal, or a replace CC5 did not apply, is final.
 */
export const REPLACE_RETRY_MS = 3_000;
const READ_DIFFERENTLY =
  /^CC5 did not read .+ as expected \(the mesh differs by up to [\d.]+ cm from the OBJ\); the replace was undone\.$/;

export const EXPORT_GOZ_DESCRIPTION =
  "Export the current character as GoZ files for ZBrush (open them in ZBrush, sculpt, then export an OBJ and bring " +
  "the changes back with replace_mesh_from_obj). replace_mesh_from_obj needs the mesh in CC5's T-pose: export with " +
  "pose 'tpose' (the default) and export the OBJ from ZBrush without changing the pose. Whether ZBrush's GoZ T-pose " +
  "matches CC5's is untested: replace_mesh_from_obj refuses a mismatch.";

/** A plugin result's notes, in their order (strings only). */
function resultNotes(result: unknown): string[] {
  const notes = typeof result === "object" && result !== null ? (result as { notes?: unknown }).notes : undefined;
  return Array.isArray(notes) ? notes.filter((n): n is string => typeof n === "string") : [];
}

type ReplaceMeshResult = JobResult & { mesh?: string; pose_removed?: boolean; check_max_cm?: number | null; notes?: string[] };

/** replace_mesh_from_obj's reply (F-83): the replace, its check against the OBJ, and the notes (the pose removed). */
function replacedText(r: ReplaceMeshResult, meshName: string, objPath: string): string {
  const lines = [`Replaced ${meshName} with ${path.basename(objPath)}`];
  if (typeof r.check_max_cm === "number") lines.push(`Checked: the mesh matches the OBJ (max ${r.check_max_cm.toFixed(2)} cm).`);
  return [...lines, ...resultNotes(r)].join("\n");
}

// Chad's ruling (2026-10-03): switched off. Live in CC5 5.13 (Task 18), a whole-character FBX import stopped in CC5's
// "Create Asset(s)" dialog and crashed CC5. Keep the text in sync with IMPORT_CHARACTER_DISABLED in
// cc5-plugin/cc5_pipeline.py.
export const IMPORT_CHARACTER_DISABLED =
  "import_fbx with kind 'character' is switched off because it crashed Character Creator 5. Import the whole " +
  "character by hand instead: use File > Import in Character Creator 5. Importing a 'prop' or 'clothing' " +
  "still works.";

// W8 (CC5 5.2): mesh_info, repair_obj and uv_unwrap_obj read and write OBJ files with CC5 5.2's RMeshTool and never touch
// the scene. Live (the controller's probes, ruling R10): ComputeMeshInfo and RunBasicRepair failed on OBJs with quads and
// worked on a triangulated one, so the plugin gives them a copy with each polygon split into triangles; both repairs'
// output had lost all UVs and the vertex order (Task 18: also the normals and every g group and usemtl line), and basic
// had flipped faces; Uvatlas kept the vertex count and order. The plugin's notes say so in every result (cc5_pipeline.py
// MESH_COUNTS_NOTE, REPAIR_BASIC_NOTE, REPAIR_NON_MANIFOLD_NOTE, UV_UNWRAP_NOTE), so job_status shows them too, and the
// replies show them after their own lines.

/** repair_obj's modes (= REPAIR_MODES in cc5-plugin/cc5_pipeline.py). */
export const REPAIR_MODES = ["basic", "non_manifold"] as const;
type RepairMode = (typeof REPAIR_MODES)[number];
/** uv_unwrap_obj's qualities, sent to CC5 by name, never by number (= UV_QUALITIES in cc5_pipeline.py). */
export const UV_QUALITIES = ["default", "fast", "quality"] as const;
/** uv_unwrap_obj's options, in the order its reply lists them (= UV_OPTION_FIELDS in cc5_pipeline.py). */
export const UV_OPTIONS = ["quality", "max_stretch", "gutter", "width", "height", "preserve_polygons"] as const;
type UvOption = (typeof UV_OPTIONS)[number];
/** uv_unwrap_obj's bounds (= UV_SIZE_RANGE, UV_GUTTER_RANGE and UV_MAX_STRETCH_RANGE in cc5_pipeline.py). */
export const UV_SIZE_RANGE = [64, 16384] as const;
export const UV_GUTTER_RANGE = [0, 64] as const;
export const UV_MAX_STRETCH_RANGE = [0, 1] as const;

export const MESH_INFO_DESCRIPTION =
  "Read an OBJ file's UVs and mesh counts with CC5 5.2's mesh tools (RMeshTool); needs CC5 5.2 or later. It never " +
  "changes the scene or the OBJ. The UVs are read from the file as it is: faces, faces with usable UVs, face corners " +
  "without UVs, invalid UV indices, and whether the UVs are complete. The counts (vertices, faces, edges, boundary " +
  "edges and loops, non-manifold edges and vertices, and whether the mesh is two-manifold) are of a copy with each " +
  "polygon split into triangles, made in a temporary folder and deleted afterwards, as CC5 5.2's count failed on OBJs " +
  "with quads: faces are triangles there, and edges are that triangle mesh's edges. What CC5 could not read is listed " +
  "with the reason. To count the character in the scene, use check_quest_budget. Runs as a background job; a slow " +
  "read returns a job id for job_status.";

export const REPAIR_OBJ_DESCRIPTION =
  "Repair an OBJ file into a new OBJ with CC5 5.2's mesh tools (RMeshTool); needs CC5 5.2 or later. It reads and " +
  "writes files only and never changes the scene. Mode basic (the default) runs CC5's RunBasicRepair, whose report " +
  "counts merged vertices, removed degenerate faces, connected components, and flipped components and faces; as it " +
  "failed on OBJs with quads live, it repairs a copy with each polygon split into triangles, so its output has " +
  "triangles only. Mode non_manifold runs RunFixNonManifoldPoly on the file as it is. Live on CC5 5.2 the output of " +
  "both had lost all UVs and normals, the vertex order, and every g group and usemtl line, and basic had flipped " +
  "faces, so a repaired OBJ cannot come back through replace_mesh_from_obj, which finds the mesh by its g group and " +
  "needs the same vertex count and order. The reply gives the counts of CC5's report. out_path must be a new .obj " +
  "file, not in_path. Runs as a background job; a slow repair returns a job id for job_status.";

export const UV_UNWRAP_DESCRIPTION =
  "Unwrap an OBJ file's UVs into a new OBJ with CC5 5.2's Uvatlas (RMeshTool); needs CC5 5.2 or later. It reads and " +
  "writes files only and never changes the scene. Only the options given are set; the others keep CC5's own values " +
  "(live on CC5 5.2: quality value 1, max_stretch 0.16667, gutter 4, width and height 2048, preserve_polygons true). " +
  "The reply lists the values CC5 used, read back from its option object. Live on CC5 5.2 Uvatlas kept the vertex " +
  "count and order, which replace_mesh_from_obj needs to bring the OBJ back, and wrote new UVs and normals; whether " +
  "CC5 then uses the new UVs was not checked. out_path must be a new .obj file, not in_path. Runs as a background " +
  "job; a slow unwrap returns a job id for job_status.";

const OUT_PATH_TEXT = "Absolute path of the new .obj to write (not in_path)";

type MeshInfoResult = JobResult & {
  uv?: { faces?: number; usable_uv_faces?: number; missing_uv_face_corners?: number; invalid_uv_indices?: number;
    complete?: boolean };
  counts?: { vertices?: number; faces?: number; edges?: number; boundary_edges?: number; boundary_loops?: number;
    non_manifold_edges?: number; non_manifold_vertices?: number; two_manifold?: boolean };
  not_read?: unknown;
};
type RepairObjResult = JobResult & { path?: string; report?: unknown };
type UvUnwrapResult = JobResult & { path?: string; options?: unknown };

/** The strings in `value` when it is an array: a job result is JSON from the plugin, so anything else is left out. */
function stringList(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((v): v is string => typeof v === "string") : [];
}

/** An OBJ path argument's error, naming the argument: it must be a local absolute .obj path. */
function objPathError(name: string, filePath: string): string | null {
  const err = checkFile(filePath, [".obj"]);
  return err === null ? null : `${name}: ${err}`;
}

/**
 * mesh_info's reply: the UVs of the file as it is, the counts of its triangulated copy (R10: faces are triangles), what
 * CC5 could not read and why, then the plugin's notes (what the counts are of).
 */
function meshInfoText(r: MeshInfoResult, objPath: string): string {
  const lines = [`Mesh info for ${path.basename(objPath)}:`];
  const uv = r.uv;
  if (uv) {
    lines.push(`UVs: ${uv.faces} faces, ${uv.usable_uv_faces} with usable UVs, ${uv.missing_uv_face_corners} face ` +
      `corners without UVs, ${uv.invalid_uv_indices} invalid UV indices; the UVs are ${uv.complete ? "" : "not "}complete.`);
  }
  const c = r.counts;
  if (c) {
    lines.push(`Counts of the triangulated copy: ${c.vertices} vertices, ${c.faces} triangles, ${c.edges} edges, ` +
      `${c.boundary_edges} boundary edges in ${c.boundary_loops} boundary loops, ${c.non_manifold_edges} non-manifold ` +
      `edges, ${c.non_manifold_vertices} non-manifold vertices; ${c.two_manifold ? "" : "not "}two-manifold.`);
  }
  for (const reason of stringList(r.not_read)) lines.push(`Not read: ${reason}.`);
  return [...lines, ...resultNotes(r)].join("\n");
}

/**
 * repair_obj's reply: what was repaired into which file by which CC5 call, the entries of CC5's report, then the
 * plugin's notes (R10: what the live 5.2 output loses, and a report CC5 did not write).
 */
function repairedText(r: RepairObjResult, inPath: string, outPath: string, mode: RepairMode): string {
  const call = mode === "basic" ? "RunBasicRepair" : "RunFixNonManifoldPoly";
  const lines = [`Repaired ${path.basename(inPath)} into ${r.path ?? outPath} (mode ${mode}: CC5's ${call}).`];
  const report = typeof r.report === "object" && r.report !== null && !Array.isArray(r.report)
    ? Object.entries(r.report) : [];
  if (report.length) lines.push(`CC5's report: ${report.map(([key, value]) => `${key} ${value}`).join(", ")}.`);
  return [...lines, ...resultNotes(r)].join("\n");
}

/**
 * One option as uv_unwrap_obj's reply lists it: the value read back from CC5's RUvatlasOption (a number to 4 decimals
 * at most, as CC5 keeps float32), the quality with its name when the plugin matched it to an RLPy constant, else
 * "not read".
 */
function uvOptionText(options: Record<string, unknown>, name: UvOption): string {
  const value = options[name];
  if (typeof value === "number") {
    const named = name === "quality" && typeof options.quality_name === "string" ? ` (${options.quality_name})` : "";
    return `${shaderValue(value)}${named}`;
  }
  return typeof value === "boolean" ? String(value) : "not read";
}

/**
 * uv_unwrap_obj's reply: the unwrap, the option values read back from CC5's option object, which of them this call set
 * (`given`) and which are CC5's own (R23), then the plugin's note (what was and was not checked live).
 */
function unwrappedText(r: UvUnwrapResult, inPath: string, outPath: string, given: readonly UvOption[]): string {
  const options = (typeof r.options === "object" && r.options !== null ? r.options : {}) as Record<string, unknown>;
  const values = UV_OPTIONS.map((name) => `${name} ${uvOptionText(options, name)}`).join(", ");
  const own = UV_OPTIONS.filter((name) => !given.includes(name));
  return [
    `Unwrapped ${path.basename(inPath)} into ${r.path ?? outPath} with CC5's Uvatlas.`,
    `Options, read back from CC5's RUvatlasOption: ${values}.`,
    `Set by this call: ${given.length ? given.join(", ") : "none"}${own.length ? `; CC5's own: ${own.join(", ")}` : ""}.`,
    ...resultNotes(r),
  ].join("\n");
}

/**
 * Runs one OBJ mesh tool's action as a bridge job, as runJobTool does (a job that outlasts the wait gives its id, a
 * failure is an error result), except that an installed plugin older than the tool, which answers /jobs/start with 400
 * "Action cannot run as a job", gets the reinstall text (missingActionText, R3).
 */
async function runObjToolJob<R extends JobResult>(
  bridge: CC5Bridge,
  tool: string,
  params: Record<string, unknown>,
  formatOk: (result: R) => string,
): Promise<ToolResult> {
  try {
    const out = await runJob(bridge, tool, params);
    if (!out.done) return pendingResult(out);
    const raw = out.result;
    const r = (typeof raw === "object" && raw !== null ? raw : {}) as R;
    if (out.failed || r.success === false) return errorResult(`Failed: ${r.error ?? "unknown error"}`);
    return { content: [{ type: "text" as const, text: formatOk(r) }] };
  } catch (err) {
    const missing = missingActionText(err, tool);
    return missing === null ? bridgeErrorResult(err) : errorResult(missing);
  }
}

export function registerPipelineTools(server: McpServer, bridge: CC5Bridge) {
  server.tool(
    "apply_pose",
    "Apply a pose or motion file (.rlMotion, .rlPose, .iMotion, .iPose, .iMotionPlus, .ccPose, .ccMotion) to the current character, e.g. a supine pose before export. Use browse_content('pose') or browse_content('motion') to find files. Runs as a background job; a slow load returns a job id for job_status.",
    { file_path: z.string().describe("Absolute path to the pose/motion file") },
    async ({ file_path }) => {
      const err = checkFile(file_path, POSE_EXTENSIONS);
      if (err) return errorResult(err);
      // Jobs, not direct calls, for anything that can outlast the bridge's 30 s limit for direct calls.
      return runJobTool(bridge, "apply_pose", { file_path },
        (r: JobResult & { method?: string }) => `Applied pose ${path.basename(file_path)} (${r.method})`);
    }
  );

  server.tool(
    "save_character",
    `Save the current character as a .ccAvatar file (used as the clean base for batch generation). Runs as a background job; a slow save returns a job id for job_status. ${NOT_IN_CCAVATAR}`,
    { output_path: z.string().describe("Absolute path ending in .ccAvatar") },
    async ({ output_path }) => {
      const err = checkFile(output_path, [".ccavatar"]);
      if (err) return errorResult(err);
      return runJobTool(bridge, "save_character", { output_path },
        (r: SaveCharacterResult) => savedText(r, output_path));
    }
  );

  server.tool(
    "export_obj",
    EXPORT_OBJ_DESCRIPTION,
    {
      output_path: z.string().describe("Absolute path ending in .obj"),
      y_up: z.boolean().default(true).describe(`Y-up axis. Keep true for ZBrush, Maya and Blender (Blender's OBJ importer converts Y-up to Z-up); replace_mesh_from_obj needs ${OBJ_Y_UP}. false only for a tool that expects Z-up OBJ: replace_mesh_from_obj refuses that OBJ`),
    },
    async ({ output_path, y_up }) => {
      const err = checkFile(output_path, [".obj"]);
      if (err) return errorResult(err);
      let warnings: string[] = [];
      const res = await bridgeCall(() => bridge.exportObj(output_path, y_up), (r) => {
        if (!r.success) return `Failed: ${r.error}`;
        // F-88: the note on the facial expression the OBJ carries is no option CC5 failed to apply: the export ran as
        // asked, and the OBJ may be wanted for other uses.
        const expression = warningNotes(r).filter((n) => n.startsWith(OBJ_EXPRESSION_PREFIX));
        warnings = warningNotes(r).filter((n) => !n.startsWith(OBJ_EXPRESSION_PREFIX));
        // Review #5: every slider's weight (the note names three), to set the expression again after the round trip.
        const again = setExpressionAgainLine(r, "expression_weights");
        const weights = again === undefined ? [] : [again];
        // The plugin's notes say the OBJ is in CC5's T-pose (F-83), and which expression it carries (F-88).
        if (!warnings.length) return [`Exported ${r.path}`, ...resultNotes(r), ...weights].join("\n");
        // A weaker call form drops the axis, part and material options, and its OBJ may not be in CC5's T-pose:
        // replace_mesh_from_obj would refuse it, or read it wrong.
        return [`Exported ${r.path} with ${r.signature}, not as asked:`, ...warnings,
          "Do not sculpt on this OBJ or bring it back with replace_mesh_from_obj.", ...expression, ...weights].join("\n");
      });
      return warnings.length ? errorResult(res.content[0].text) : res;
    }
  );

  server.tool(
    "export_goz",
    EXPORT_GOZ_DESCRIPTION,
    {
      output_dir: z.string().describe("Absolute folder for the GoZ files"),
      pose: z.enum(["current", "tpose", "apose"]).default("tpose"),
    },
    async ({ output_dir, pose }) => {
      if (!isLocalAbsolute(output_dir)) return errorResult("output_dir must be a local absolute path without '..' (no network/UNC paths)");
      try {
        const out = await runJob(bridge, "export_goz", { output_dir, pose });
        if (!out.done) return pendingResult(out);
        const r = out.result as { success: boolean; error?: string; folder?: string; files?: unknown[]; pose_applied?: boolean };
        if (out.failed || !r.success) return errorResult(`GoZ export failed: ${r.error ?? "unknown error"}`);
        const warn = r.pose_applied === false ? `\nWARNING: pose '${pose}' was NOT applied (RExportGoZMeshOption took no pose); files use the character's current pose.` : "";
        return { content: [{ type: "text" as const, text: `GoZ files written to ${r.folder} (${r.files?.length ?? 0} files)${warn}` }] };
      } catch (e) {
        return bridgeErrorResult(e);
      }
    }
  );

  server.tool(
    "import_fbx",
    "Import an FBX made in Blender, Maya or another tool: as a 'prop' (placed at the origin; move it with set_object_transform, remove it with delete_object), or as 'clothing' fitted to a character (target, else the selected character, else the first). Kind 'character' is switched off (it crashed Character Creator 5) and fails at once: ask the user to import a whole character by hand with File > Import in Character Creator 5. " +
    // CC5 5.2 stopped every FBX import tried in this question (W2): Chad's rule, then how the user's choice is given.
    `${FBX_FPS_RULE} Read the question with get_cc5_dialog and answer it with answer_cc5_dialog, then job_status. ` +
    "Live CC5 5.13 once crashed on the first FBX import of a fresh session: make sure the user's work is saved first.",
    {
      file_path: z.string().describe("Absolute path to the .fbx"),
      kind: z.enum(["prop", "character", "clothing"]).describe("'prop' or 'clothing'; 'character' is switched off"),
      target: z.string().min(1).max(256).optional().describe("Character to dress (a list_avatars name); clothing only"),
    },
    async ({ file_path, kind, target }) => {
      if (kind === "character") return errorResult(IMPORT_CHARACTER_DISABLED);  // Chad's ruling: never calls CC5
      if (target !== undefined && kind !== "clothing") return errorResult("target is only for kind 'clothing'");
      const err = checkFile(file_path, [".fbx"]);
      if (err) return errorResult(err);
      // FBX_FPS_RULE: Convert All is clicked here only for an FBX without animation, and a file that cannot be read
      // counts as animated (its question goes to the user).
      const animation = readFbxAnimation(file_path);
      try {
        const out = await runJob(bridge, "import_fbx", target === undefined ? { file_path, kind } : { file_path, kind, target },
          { onDialog: fbxFpsDialogHandler(bridge, animation) });
        // The click is Claude's, not the user's: every reply after it says so.
        const clicked = out.answered === FBX_FPS_BUTTON ? FBX_FPS_ANSWERED : undefined;
        if (!out.done) {
          return pendingResult(out, clicked ?? "If CC5 shows its Import Settings dialog, read it with get_cc5_dialog, which gives the rule for answering it, and answer it with answer_cc5_dialog: the import waits for it.");
        }
        const r = out.result as { success: boolean; error?: string; signature?: string; notes?: string[] };
        const said = clicked === undefined ? "" : `\n${clicked}`;
        if (out.failed || !r.success) return errorResult(`Import failed: ${r.error ?? "unknown error"}${said}`);
        const done = `Imported ${path.basename(file_path)} as ${kind}`;
        const warnings = warningNotes(r);
        // Not an error result: the import ran, and repeating it would add the content a second time.
        return { content: [{ type: "text" as const, text: (warnings.length
          ? `${done} (${r.signature}), with warnings:\n${warnings.join("\n")}\nThe import ran: check the scene before importing again.`
          : done) + said }] };
      } catch (e) {
        return bridgeErrorResult(e);
      }
    }
  );

  server.tool(
    "list_meshes",
    "List the current character's mesh names (needed for replace_mesh_from_obj and load_texture).",
    {},
    async () => bridgeCall(() => bridge.listMeshes(),
      (r) => r.success ? (r.meshes ?? []).join("\n") : `Failed: ${r.error}`)
  );

  server.tool(
    "replace_mesh_from_obj",
    REPLACE_MESH_DESCRIPTION,
    {
      mesh_name: z.string().min(1).max(256).describe("Mesh to replace, from list_meshes"),
      obj_path: z.string().describe("Absolute path to the edited .obj (from export_obj, sculpted in the same pose, saved Y-up)"),
    },
    async ({ mesh_name, obj_path }) => {
      const err = checkFile(obj_path, [".obj"]);
      if (err) return errorResult(err);
      // runJobTool's failure text, plus review #5's line: a refusal over a set facial expression (F-88) carries every
      // slider's weight, to set the expression again after the round trip.
      try {
        let out = await runJob(bridge, "replace_mesh_from_obj", { mesh_name, obj_path });
        if (!out.done) return pendingResult(out);
        let r = (out.result ?? {}) as ReplaceMeshResult;
        // F-101: a replace CC5 read differently (and the plugin undid) is run once more after REPLACE_RETRY_MS.
        const firstTry: string[] = [];
        if ((out.failed || r.success === false) && READ_DIFFERENTLY.test(r.error ?? "")) {
          firstTry.push(`First try: ${r.error} CC5 can still be busy for a moment after an undo of a texture load ` +
            `(F-101), so the replace ran once more ${REPLACE_RETRY_MS / 1000} s later.`);
          await new Promise((resolve) => setTimeout(resolve, REPLACE_RETRY_MS));
          out = await runJob(bridge, "replace_mesh_from_obj", { mesh_name, obj_path });
          if (!out.done) {
            const pending = pendingResult(out);
            const text = pending.content[0]?.type === "text" ? pending.content[0].text : "";
            return { ...pending, content: [{ type: "text" as const, text: [...firstTry, text].join("\n") }] };
          }
          r = (out.result ?? {}) as ReplaceMeshResult;
        }
        if (out.failed || r.success === false) {
          const again = setExpressionAgainLine(r, "expression_weights");
          return errorResult([...firstTry, `Failed: ${r.error ?? "unknown error"}`, ...(again === undefined ? [] : [again])]
            .join("\n"));
        }
        return { content: [{ type: "text" as const, text: [...firstTry, replacedText(r, mesh_name, obj_path)].join("\n") }] };
      } catch (e) {
        return bridgeErrorResult(e);
      }
    }
  );

  server.tool(
    "load_texture",
    "Load an image into one texture channel of one material (e.g. a new iris, a normal map from Substance or ZBrush). Use get_material_info for mesh/material names. For diffuse_blend (a layer blended over the diffuse) the tool also sets the layer's strength, default 100: CC5 shows a Diffuse Blend image only above 0. For skin overlays use apply_skin_overlay.",
    {
      mesh_name: z.string().min(1).max(256),
      material_name: z.string().min(1).max(256),
      channel: z.enum(TEXTURE_CHANNELS),
      image_path: z.string().describe("Absolute path to the image"),
      strength: z.number().min(0).max(100).optional()
        .describe("diffuse_blend only: blend strength 0-100 (default 100). CC5 shows a Diffuse Blend image only above 0"),
    },
    async ({ mesh_name, material_name, channel, image_path, strength }) => {
      if (strength !== undefined && channel !== "diffuse_blend") return errorResult("strength is only for channel 'diffuse_blend'");
      const err = checkFile(image_path, IMAGE_EXTENSIONS);
      if (err) return errorResult(err);
      const loaded = `Loaded ${path.basename(image_path)} into ${material_name}`;
      let strengthNotSet = false;
      // Four arguments without a strength: the plugin then uses its own default (100 for diffuse_blend).
      const res = await bridgeCall(() => strength === undefined
        ? bridge.loadTexture(mesh_name, material_name, channel, image_path)
        : bridge.loadTexture(mesh_name, material_name, channel, image_path, strength),
      (r) => {
        if (!r.success) return `Failed: ${r.error}`;
        if (channel !== "diffuse_blend") return `${loaded} (${channel})`;
        if (typeof r.strength !== "number") {
          // TS-7 (X-4): the plugin reports the strength it set on every diffuse_blend load since F-66. A plugin
          // installed before that set none, so the layer may still be at 0: no percentage, and an error.
          strengthNotSet = true;
          return `${loaded} (diffuse_blend), but the installed CC5 plugin predates the strength fix and did not set ` +
            "the layer's strength, so the image may not show (CC5 shows a Diffuse Blend image only above 0). " +
            "Reinstall the plugin with install-plugin.ps1.";
        }
        // The strength set, never CC5's read (which lags until CC5 renders).
        return `${loaded} (diffuse_blend) at ${Math.round(r.strength * 100)}%` +
          (r.stale ? " (CC5 reads the strength back only after it renders)" : "");
      });
      return strengthNotSet ? errorResult(res.content[0].text) : res;
    }
  );

  server.tool(
    "load_substance_textures",
    "Apply a Substance Painter texture export folder to the current character (CC5's built-in Substance import). Runs as a background job; a slow import returns a job id for job_status.",
    { folder: z.string().describe("Absolute path of the Substance Painter export folder") },
    async ({ folder }) => {
      if (!isLocalAbsolute(folder)) return errorResult("folder must be a local absolute path without '..' (no network/UNC paths)");
      return runJobTool(bridge, "load_substance_textures", { folder }, () => `Applied Substance textures from ${folder}`);
    }
  );

  server.tool(
    "export_textures",
    "Export the character as FBX plus its texture images (in their source formats) into <output_dir>/<character_name>/ — the starting point for texturing in Substance Painter. CC5 5.13 often crashes on the first FBX export after it starts: call save_character before the session's first FBX export, so the character is not lost.",
    {
      output_dir: z.string().describe("Absolute folder"),
      character_name: z.string().regex(/^[A-Za-z0-9_-]{1,64}$/),
    },
    async ({ output_dir, character_name }) => {
      if (!isLocalAbsolute(output_dir)) return errorResult("output_dir must be a local absolute path without '..' (no network/UNC paths)");
      try {
        const out = await runJob(bridge, "export_textures", { output_dir, character_name });
        if (!out.done) return pendingResult(out);
        const r = out.result as { success: boolean; error?: string; folder?: string; files?: unknown[]; notes?: string[] };
        const warnings = warningNotes(r);
        // X-2: the note on CC5's timeline, set to one frame for this mesh-only export (F-82) and not set back, is no
        // export setting CC5 failed to apply: the FBX is right. Its line calls the FBX usable only when nothing else
        // went wrong (TIMELINE_USABLE_LINE); beside a failure or settings CC5 did not apply it is TIMELINE_LEFT_LINE.
        const timelineNotRestored = warnings.some((n) => n.startsWith(TIMELINE_NOT_RESTORED_PREFIX));
        const settingWarnings = warnings.filter((n) => !n.startsWith(TIMELINE_NOT_RESTORED_PREFIX));
        const timelineLeft = timelineNotRestored ? [TIMELINE_LEFT_LINE] : [];
        if (out.failed || !r.success) {
          const failed = [`Texture export failed: ${r.error ?? "unknown error"}`, ...settingWarnings, ...timelineLeft];
          return errorResult(failed.join("\n"));
        }
        const exported = `Exported mesh and ${r.files?.length ?? 0} files to ${r.folder}`;
        if (settingWarnings.length) {
          const notApplied = [`${exported}, but CC5 did not apply every export setting:`, ...settingWarnings, ...timelineLeft];
          return errorResult(notApplied.join("\n"));
        }
        const done = [exported, ...(timelineNotRestored ? [TIMELINE_USABLE_LINE] : [])];
        return { content: [{ type: "text" as const, text: done.join("\n") }] };
      } catch (e) {
        return bridgeErrorResult(e);
      }
    }
  );

  server.tool(
    "mesh_info",
    MESH_INFO_DESCRIPTION,
    { obj_path: z.string().describe("Absolute path to the .obj to read") },
    async ({ obj_path }) => {
      const err = objPathError("obj_path", obj_path);
      if (err) return errorResult(err);
      return runObjToolJob(bridge, "mesh_info", { obj_path }, (r: MeshInfoResult) => meshInfoText(r, obj_path));
    }
  );

  server.tool(
    "repair_obj",
    REPAIR_OBJ_DESCRIPTION,
    {
      in_path: z.string().describe("Absolute path to the .obj to repair"),
      out_path: z.string().describe(OUT_PATH_TEXT),
      mode: z.enum(REPAIR_MODES).default("basic")
        .describe("basic (the default): CC5's RunBasicRepair on a triangulated copy. non_manifold: RunFixNonManifoldPoly on the file as it is"),
    },
    async ({ in_path, out_path, mode }) => {
      const err = objPathError("in_path", in_path) ?? objPathError("out_path", out_path);
      if (err) return errorResult(err);
      return runObjToolJob(bridge, "repair_obj", { in_path, out_path, mode },
        (r: RepairObjResult) => repairedText(r, in_path, out_path, mode));
    }
  );

  server.tool(
    "uv_unwrap_obj",
    UV_UNWRAP_DESCRIPTION,
    {
      in_path: z.string().describe("Absolute path to the .obj to unwrap"),
      out_path: z.string().describe(OUT_PATH_TEXT),
      quality: z.enum(UV_QUALITIES).optional()
        .describe("Uvatlas quality, passed to CC5 by name: default, fast or quality. Omit to keep CC5's own (live on CC5 5.2: value 1, which is fast)"),
      width: z.number().int().min(UV_SIZE_RANGE[0]).max(UV_SIZE_RANGE[1]).optional()
        .describe(`Texture width in pixels, ${UV_SIZE_RANGE[0]}-${UV_SIZE_RANGE[1]}. Omit to keep CC5's own (2048 live)`),
      height: z.number().int().min(UV_SIZE_RANGE[0]).max(UV_SIZE_RANGE[1]).optional()
        .describe(`Texture height in pixels, ${UV_SIZE_RANGE[0]}-${UV_SIZE_RANGE[1]}. Omit to keep CC5's own (2048 live)`),
      gutter: z.number().min(UV_GUTTER_RANGE[0]).max(UV_GUTTER_RANGE[1]).optional()
        .describe(`Space between UV islands in pixels, ${UV_GUTTER_RANGE[0]}-${UV_GUTTER_RANGE[1]}. Omit to keep CC5's own (4 live)`),
      max_stretch: z.number().min(UV_MAX_STRETCH_RANGE[0]).max(UV_MAX_STRETCH_RANGE[1]).optional()
        .describe("Most UV stretch allowed, from 0 (none) to 1 (any). Omit to keep CC5's own (0.16667 live)"),
      preserve_polygons: z.boolean().optional()
        .describe("CC5's PreservePolygons option. Omit to keep CC5's own (true live)"),
    },
    async ({ in_path, out_path, ...options }) => {
      const err = objPathError("in_path", in_path) ?? objPathError("out_path", out_path);
      if (err) return errorResult(err);
      // R23: only the options given go to CC5, so the plugin leaves every other RUvatlasOption field as CC5 made it.
      const given = UV_OPTIONS.filter((name) => options[name] !== undefined);
      const params: Record<string, unknown> = { in_path, out_path };
      for (const name of given) params[name] = options[name];
      return runObjToolJob(bridge, "uv_unwrap_obj", params,
        (r: UvUnwrapResult) => unwrappedText(r, in_path, out_path, given));
    }
  );
}
