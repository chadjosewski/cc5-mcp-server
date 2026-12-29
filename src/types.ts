/**
 * Type definitions for CC5 MCP Server.
 */

export interface CC5Avatar {
  name: string;
  id: string;
  type: string;
}

export interface MorphEntry {
  id: string;
  display_name: string;
}

export interface MorphCatalog {
  [category: string]: MorphEntry[];
}

export interface MorphSetRequest {
  morph_id: string;
  /** Morph blend weight. Valid range: -1..1 (negative values shrink the feature, positive enlarge it). */
  value: number;
}

export interface AvatarInfo {
  name: string;
  id: string;
  active_morphs: Record<string, number>;
}

export interface CC5Response<T = unknown> {
  result?: T;
  error?: string;
}

/**
 * GET /health (no token). `version` is the bridge's API version, not CC5's. `cc5_version` is CC5's
 * [major, minor, build] as integers (CC5 5.2 reads [5, 20, 2228], 5.13 reads minor 13), or null when CC5 gave none;
 * a plugin older than version reporting sends no such key.
 */
export interface HealthInfo {
  status: string;
  service?: string;
  version?: string;
  cc5_version?: number[] | null;
}

/**
 * GET /api (needs the token). `cc5_edition` is CC5's edition text (for example "CC5PIPE"), or null when CC5 gave none;
 * a plugin older than version reporting sends neither `cc5_version` nor `cc5_edition`.
 */
export interface ApiInfo {
  service?: string;
  version?: string;
  cc5_version?: number[] | null;
  cc5_edition?: string | null;
}

export interface OperationResult {
  success: boolean;
  error?: string;
}

export interface CreateAvatarResult extends OperationResult {
  name?: string;
}

export interface DeleteAvatarResult extends OperationResult {
  removed?: string[];
  /** Set when CC5's selection was cleared before the delete, or could not be (F-92). */
  notes?: string[];
}

export interface CaptureResult extends OperationResult {
  path?: string;
  base64?: string;
  /** Set when the plugin wrote the file but did not send it (over its 10 MB limit). */
  warning?: string;
  /** The plugin's notes on the capture, e.g. a WARNING that its undo took back more than the render (F-104). */
  notes?: string[];
}

export interface CameraInfo {
  name: string;
  position: { x: number; y: number; z: number };
  focal_length: number;
  error?: string;
}

export interface FocalLengthResult extends OperationResult {
  focal_length?: number;
}

export interface LightInfo {
  name: string;
  id: number;
  type: string;
}

export interface LightColorResult extends OperationResult {
  light?: string;
}

export interface LightDetailInfo {
  name: string;
  type: string;
  color: { r: number; g: number; b: number } | null;
  multiplier: number | null;
  active?: boolean | null;
  cast_shadow?: boolean | null;
  darken_shadow_strength?: number | null;
  range?: number | null;
  error?: string;
}

export interface LightMultiplierResult extends OperationResult {
  light?: string;
  multiplier?: number;
}

export interface LightActiveResult extends OperationResult {
  light?: string;
  active?: boolean;
}

export interface LightShadowResult extends OperationResult {
  light?: string;
  cast_shadow?: boolean;
  darken_shadow_strength?: number;
}

export interface VisualSettings extends OperationResult {
  ambient?: { r: number; g: number; b: number } | null;
  ibl_enabled?: boolean | null;
  /** The IBL image set_ibl loaded in this CC5 session; RLPy cannot say which image is loaded (null: none, or by hand). */
  ibl_image_loaded_by_bridge?: string | null;
}

export interface SetAmbientResult extends OperationResult {
  ambient?: { r: number; g: number; b: number };
}

export interface SetIblResult extends OperationResult {
  ibl_enabled?: boolean;
  loaded_image?: string | null;
}

export interface ExpressionInfo {
  [group: string]: string[];
}

export interface ExpressionItem {
  name: string;
  weight: number;
}

export interface ExpressionSetResult extends OperationResult {
  applied?: ExpressionItem[];
  skipped?: (string | null)[];
}

export interface ExpressionResetResult extends OperationResult {
  /** Sliders that were not at 0 before the reset (all of them when CC5 could not be read first). */
  reset_count?: number;
  /** Their names (at most 50). */
  reset?: string[];
  /** Every expression slider the character has. */
  slider_count?: number;
  /** The sliders it reset, by name, with the weights they had (F-88): set_expression takes them to set it again. */
  reset_weights?: Record<string, number>;
}

export interface ResetMorphsResult extends OperationResult {
  reset_count?: number;
}

export interface MaterialInfo {
  success?: boolean;
  meshes: Record<string, string[]>;
}

export interface DiffuseColor {
  r: number;
  g: number;
  b: number;
  error?: string;
}

export interface SetDiffuseColorResult extends OperationResult {
  mesh?: string;
  material?: string;
}

export interface MaterialProperties {
  mesh: string;
  material: string;
  opacity?: number;
  glossiness?: number;
  specular?: number;
  error?: string;
}

export interface SetMaterialPropertyResult extends OperationResult {
  mesh?: string;
  material?: string;
  opacity?: number;
  glossiness?: number;
  specular?: number;
}

export interface ShaderParameters extends OperationResult {
  mesh?: string;
  material?: string;
  shader?: string | null;
  /** The settable parameters only (F-69): name -> current values. */
  parameters?: Record<string, number[]>;
  /** F-69: parameters CC5 returns no value for ([]), so they cannot be set. Absent from older plugins. */
  no_value?: string[];
  /** F-69: the shader's padding entries ('padding1', 'padding Last4'): filler, not settings. Absent from older plugins. */
  filler?: string[];
  /** F-69: parameters CC5 could not read, or read as something other than finite numbers. Absent from older plugins. */
  unreadable?: string[];
}

export interface SetShaderParameterResult extends OperationResult {
  mesh?: string;
  material?: string;
  parameter?: string;
  values?: number[];
}

// --- Content Management (Tier 1) ---

export interface ClothingItem {
  name: string;
  id: number;
  type: string;
  /** CC5 5.2's cloth type by name (Upper, Lower, Shoes, ..., LowerUnderwear); absent on 5.13 and for a type with no name. */
  type_name?: string;
}

export interface HairItem {
  name: string;
  id: number;
  type: string;
}

export interface AccessoryItem {
  name: string;
  id: number;
}

export interface RemoveItemResult extends OperationResult {
  removed?: string;
}

// --- Convenience Color Shortcuts (Tier 3) ---

export interface ColorResult extends OperationResult {
  applied_to?: string[];
}

// --- Visibility & Scene (Tier 4) ---

export interface SetVisibleResult extends OperationResult {
  item?: string;
  visible?: boolean;
  /**
   * CC5's read-back agreed (true), disagreed (false), or there is none (null): the item has no IsVisible (worn clothing
   * and hair, lights and the camera; whether a worn accessory has one before CC5 5.2 was not checked), or CC5 could not
   * read it. The plugin's note in `notes` says which.
   */
  verified?: boolean | null;
  notes?: string[];
}

export interface SceneObject {
  name: string;
  id: number;
  type: string;
}

export interface SelectionResult extends OperationResult {
  /** What CC5 has selected after the call (also on a failed select, when CC5 could be read). */
  selected?: SceneObject[];
}

export interface SetSkinShaderResult extends OperationResult {
  parameter?: string;
  /** The skin materials that took the value. */
  materials?: string[];
  /** The value read back from CC5. */
  values?: number[];
  /** Materials without the parameter (or with another value count), left unchanged. */
  skipped?: string[];
}

export interface DeleteObjectResult extends OperationResult {
  /** The items CC5 removed (checked by reading the scene back). */
  deleted?: SceneObject[];
}

export interface ObjectTransformValues {
  /** Position in centimetres (x, y, z). */
  position: [number, number, number];
  scale: [number, number, number];
}

export interface ObjectTransformResult extends OperationResult, Partial<ObjectTransformValues> {
  name?: string;
  before?: ObjectTransformValues;
  after?: ObjectTransformValues;
}

/**
 * transfer_skin_weights (CC5 5.2). A transfer: `group` is where CC5 lists the item afterwards, read back by the item's ID,
 * since CC5 can rename it (ruling R32): "clothing" once it is among the character's clothes, "accessory" (with a WARNING in
 * `notes`) while it still is one, and absent, with a WARNING, when that could not be confirmed. `renamed_to` is the name
 * CC5 gave the item, only when it renamed it (live, the worn Slim Jeans became Slim_Jeans), and `cloth_type_name` the CC5
 * cloth type of the garment. `before` comes only for an item that was already a garment: its name and, when CC5 gave one,
 * its cloth type, read before the call, since "clothing" afterwards shows no transfer for it (CC5 reports Success for any
 * template name, ruling R9). With open_window nothing is transferred: `command` is the text of the CC5 menu command
 * (`object_name` its QAction name), `already_open` is true when CC5 showed that command as checked and it was left alone
 * in case it is a toggle whose window is open (ruling R12: live only Cloth Layer Settings' command was seen to toggle its
 * panel shut, and whether this one toggles was not recorded), and there is no group or template. A failure comes back as
 * HTTP 400, which the client throws with the plugin's own text.
 */
export interface TransferSkinWeightsResult extends OperationResult {
  item?: string;
  template?: string;
  group?: "clothing" | "accessory";
  renamed_to?: string;
  cloth_type_name?: string;
  before?: { name: string; cloth_type_name?: string };
  command?: string;
  object_name?: string;
  already_open?: boolean;
  notes?: string[];
}

/**
 * open_cloth_layer_settings (CC5 5.2). The plugin triggers CC5's Cloth Layer Settings menu command only while it is not
 * checked: the command is a toggle, and a trigger on an open panel would close it. `already_open` is true when the command
 * was found checked and left alone. `command` is the text of the menu command (`object_name` its QAction name). A failure
 * comes back as HTTP 400, which the client throws with the plugin's own text.
 */
export interface OpenClothLayerSettingsResult extends OperationResult {
  already_open?: boolean;
  command?: string;
  object_name?: string;
}

/**
 * conform_cloth's settings (CC5 5.2): the cloth conform names CC5's API read a value for live (cc5_scene.py
 * VERIFIED_CONFORM_NAMES), each a finite number in the range of CC5's own control for it (ruling R31, cc5_scene.py
 * CONFORM_BOUNDS: IncreaseSize 0-5, Margin 0-3, Iteration 0-3, SubdivisionLevel 0-3 and Smooth 0-5, the last three whole
 * numbers). Live only IncreaseSize was seen to change the fit (3 loosened Slim Jeans); the other four were only read back.
 */
export interface ConformValues {
  IncreaseSize?: number;
  Iteration?: number;
  Margin?: number;
  Smooth?: number;
  SubdivisionLevel?: number;
}

/**
 * conform_cloth (CC5 5.2). `before` and `after` give what CC5 reads for each of the five settings before the change and after
 * the recalculation, rounded to 4 decimals: null for a read that is not a finite number, and for every setting when the read
 * after the change failed (with a WARNING in `notes`). A setting CC5 reads back with another value than the one asked gets a
 * WARNING in `notes`. A failure comes back as HTTP 400, which the client throws with the plugin's own text.
 */
export interface ConformClothResult extends OperationResult {
  item?: string;
  before?: { [K in keyof ConformValues]?: number | null };
  after?: { [K in keyof ConformValues]?: number | null };
  notes?: string[];
}

/**
 * open_ai_mesh_generator (CC5 5.2). The plugin only triggers CC5's menu command for the AI Mesh Generator panel (`queue`
 * false) or its Task Queue window (`queue` true): nothing is filled in, clicked or started. `command` is the text of the
 * menu command (`object_name` its QAction name), `already_open` is true when CC5 showed that command as checked and it was
 * left alone in case it is a toggle whose window is open (ruling R12: live only Cloth Layer Settings' command was seen to
 * toggle its panel shut; the generator's command did not toggle, A8, and whether the Task Queue's does was not recorded),
 * and `notes` hold the plugin's fixed texts (generating spends the user's AI Points; the window is not a dialog the bridge
 * can read). A failure comes back as HTTP 400, which the client throws with the plugin's own text.
 */
export interface OpenAiMeshGeneratorResult extends OperationResult {
  queue?: boolean;
  command?: string;
  object_name?: string;
  already_open?: boolean;
  notes?: string[];
}

/**
 * One result of the AI Mesh Generator found on disk: the folder Props/AI Mesh/<type>/<name>, and the files it holds. A key is
 * there only for a file the folder holds (`json` is AI Mesh.json); a result still being made may hold none.
 */
export interface AiMesh {
  type: string;
  name: string;
  folder: string;
  iprop?: string;
  fbx?: string;
  glb?: string;
  json?: string;
}

/**
 * list_ai_meshes (CC5 5.2): the generator's results and concept images, read from disk by the plugin. A folder that is not
 * there gives empty lists, never an error; `looked_in` always names the folders that were read, and `notes` hold how the
 * Custom data folder was found and any kind of file a folder holds more than once. A failure comes back as HTTP 400.
 */
export interface ListAiMeshesResult extends OperationResult {
  meshes?: AiMesh[];
  images?: string[];
  looked_in?: string[];
  notes?: string[];
}

export interface CC5Dialog {
  title: string;
  /** The dialog's question: a message box's text, or the visible labels of CC5's own dialogs. */
  text: string;
  /** Labels of the visible, enabled buttons. */
  buttons: string[];
  /** True for a command's own progress window (only button Cancel): not a question (F-56). */
  progress?: boolean;
  /**
   * True for a window whose buttons the bridge cannot read (F-99: a QML dialog such as CC5's Export FBX): the user
   * answers or closes it in CC5. Absent from older plugins.
   */
  buttons_unreadable?: boolean;
  /** False when the dialog's labels could not be read: it may be the crash-recovery prompt. Absent from older plugins. */
  text_read?: boolean;
}

export interface DialogResult extends OperationResult {
  /** The open dialog, or null when none is open. */
  dialog?: CC5Dialog | null;
  /** Job id of the command waiting inside the dialog, if a command opened it. */
  waiting_job?: string | null;
  /** answer_cc5_dialog: the button that was clicked. */
  clicked?: string;
  /** How this CC5 answers "Unsaved project data found" (CC5_RECOVERY_ANSWER): "cancel", "ok" or "ask". */
  recovery_policy?: string;
  /** Recovery prompts the plugin answered by itself, oldest first. */
  recovery_answered?: Array<{ time: string; button: string; text: string }>;
}

export interface LoadAssetResult extends OperationResult {
  path?: string;
  /** The character that character content (.ccEye, .ccCloth, ...) was applied to. */
  target?: string;
}

// --- Mesh-to-MetaHuman pipeline ---

export interface ExportFbxOptions {
  target_tool?: "UE5" | "Default" | "Maya" | "Unity" | "Unreal" | "Blender";
  sub_d_level?: 0 | 1 | 2;
  include_current_pose?: boolean;
  delete_hidden_faces?: boolean;
  use_smooth_mesh?: boolean;
  remove_eyelash?: boolean;
  remove_tearline_occlusion?: boolean;
  /** "Embed Textures" — bundle textures into the FBX. */
  embed_textures?: boolean;
  /** FBX Options: true = "Mesh and Motion" (default), false = "Mesh" only. */
  export_motion?: boolean;
  /** Include Motion frame rate (e.g. 30). Maps to RLPy.RFps.Fps{n}. */
  fps?: number;
  /** Include Motion frame range [start, end]. Omit for "All". */
  motion_range?: [number, number];
  /** "Convert Image Format" (TIF -> PNG). The bridge refuses it: CC5 5.13 crashes right after a scripted export with it. */
  convert_image_format?: boolean;
  /** "Max Texture Size" in pixels (0 = original). */
  texture_size?: number;
}

export interface ExportFbxResult extends OperationResult {
  path?: string;
  flags?: number;
  flags2?: number;
  flags3?: number;
  flags_applied?: boolean;
  notes?: string[];
  target_tool?: string;
  /** HD Character Subdivision Level actually applied (SetExportLevel). */
  export_level?: number;
  /** Whether motion was included ("Mesh and Motion"). */
  export_motion?: boolean;
  /** Motion frame rate actually applied. */
  fps?: number;
  /** Motion frame range actually applied. */
  motion_range?: [number, number];
  /** Max texture size actually applied. */
  texture_size?: number;
  /** Whether textures were embedded. */
  embed_textures?: boolean;
  /** Whether image format conversion was applied. */
  convert_image_format?: boolean;
}

export interface ExportObjResult extends OperationResult {
  path?: string;
  /** The ExportObjFile call form CC5 took. */
  signature?: string;
  notes?: string[];
  /** F-88: the expression sliders not at 0 when the OBJ was written, by name with their weights (the OBJ carries them). */
  expression_weights?: Record<string, number>;
}

export interface ReplaceMeshFromObjResult extends OperationResult {
  mesh?: string;
  /** The character's pose (a motion clip of at most one frame) was removed before the replace (F-83). */
  pose_removed?: boolean;
  /** How far the mesh is from the OBJ after the replace, in cm (null: not checked). */
  check_max_cm?: number | null;
  notes?: string[];
  /** F-88: the expression sliders not at 0 when the replace ran, by name with their weights. */
  expression_weights?: Record<string, number>;
}

export interface BakeSkinResult extends OperationResult {
  resolution?: number;
  triggered_action?: string;
  /**
   * F-87: what the command CC5 was asked to run is, by its name. A "bake" command bakes rather than opening a panel
   * and has not yet been seen running; "apply_skin" and "skin_editor" open a panel where the user bakes.
   */
  command_kind?: "bake" | "apply_skin" | "skin_editor";
  manual_step_required?: boolean;
  instructions?: string;
  notes?: string[];
  /** F-84: CC5's skin-related commands the plugin looked at (at most 20), whether it could run them or not. */
  candidates_inspected?: Array<{ text: string; objectName: string }>;
  /** F-87: the bake, apply-skin and skin-editor commands CC5 has disabled right now; none of them was run. */
  disabled_candidates?: Array<{ text: string; objectName: string }>;
}

export interface ExportHeadMetaHumanResult extends OperationResult {
  triggered_action?: string;
  manual_step_required?: boolean;
  instructions?: string;
  output_dir?: string;
  character_name?: string;
  gender?: string;
  notes?: string[];
}

// --- ActorMIXER PRO: Create Mixer Assets ---

/** Head-part checkboxes under Generate Mixer Sliders on the Create Mixer Assets window (default: all true). */
export interface MixerHeadParts {
  eyes?: boolean;
  forehead?: boolean;
  chin?: boolean;
  mouth?: boolean;
  ears?: boolean;
  nose?: boolean;
  head_shape?: boolean;
}

/** Body-part checkboxes under Generate Mixer Sliders (ActorMIXER 1.1; default: body_shape and body_ratio true). */
export interface MixerBodyParts {
  /** 'Body Shape'. */
  body_shape?: boolean;
  /** 'Body Ratio'. */
  body_ratio?: boolean;
  /** ActorMIXER 1.0's name for body_ratio: the plugin still takes it, once, and says so in a note. */
  body?: boolean;
  /** ActorMIXER 1.0's name for body_shape: the plugin still takes it, once, and says so in a note. */
  torso?: boolean;
}

/**
 * 'Save Mixer Presets' groupbox + children. `enabled` toggles the groupbox itself.
 * Default (ActorMIXER 1.1): enabled with character/head/head_parts/body/body_parts all on.
 */
export interface MixerSavePresets {
  enabled?: boolean;
  character?: boolean;
  head?: boolean;
  head_parts?: boolean;
  body?: boolean;
  body_parts?: boolean;
}

/** 'Save Avatar Presets' groupbox + its five children (default: disabled, all five off). */
export interface MixerSaveAvatarPresets {
  enabled?: boolean;
  full_body_morph?: boolean;
  head_morph_skin?: boolean;
  body_morph?: boolean;
  full_body_morph_skin?: boolean;
  head_morph?: boolean;
}

/** What create_actor_mixer sends the plugin as the job's params; only the fields that were given. */
export interface CreateActorMixerOptions {
  morph_name?: string;
  slider_path?: string;
  /** Default (the window's own): true. */
  use_parts_folder?: boolean;
  head_parts?: MixerHeadParts;
  body_parts?: MixerBodyParts;
  save_presets?: MixerSavePresets;
  save_avatar_presets?: MixerSaveAvatarPresets;
  /** Safety gate. Only a JSON true clicks Create once; false (default) fills in the window and cancels it (dry run). */
  confirm_create?: boolean;
}

/**
 * The create_actor_mixer job's result (cc5_api.create_actor_mixer). A dry run: {dry_run: true, created: false, settings,
 * notes}. A real create: {dry_run: false, created, files_written, notes}; `created` is false (with a note) when no file
 * appeared or changed while Create ran, which can happen on success (a safety net: live, CC5 5.2, Task 18, ruling R5,
 * Create's click returned only when the create was done). A failure: {success: false, error, created: false, dry_run}.
 */
export interface CreateActorMixerResult extends OperationResult {
  morph_name?: string;
  created?: boolean;
  dry_run?: boolean;
  /** A dry run: one "<option>: <value>" per control the window was filled in with. */
  settings?: string[];
  /** A real create: every file that appeared or changed in the two output folders, sorted, forward slashes. */
  files_written?: string[];
  notes?: string[];
  /** True when the open avatar holds trial content; ActorMIXER refuses to run. */
  trial_content?: boolean;
}

export interface JobStatus {
  job_id: string;
  action: string;
  status: "queued" | "running" | "done" | "failed";
  result?: unknown;
  /** Set while the job waits on a CC5 dialog it opened (a confirmation or a choice), or is queued behind one. */
  dialog?: CC5Dialog;
  /** Ready-to-show text: the question, the buttons, and how to answer. */
  dialog_message?: string;
  /** A queued job: the job whose dialog it waits behind (it starts after that answer). */
  blocked_by?: string;
  /** The buttons answer_cc5_dialog clicked while this job waited, oldest first, with the dialog's title. */
  answers?: { button: string; title?: string }[];
}

/**
 * `faces` counts polygons (RIMesh.GetFacesCount; CC characters are quads). `triangles` is what Unity and the
 * Quest budget count; `approximate` marks a mesh whose triangles were estimated as 2 per polygon. Plugins
 * older than the triangle count send no `triangles`.
 */
export interface MeshStat {
  object: string; kind: "body" | "clothing" | "hair" | "accessory"; mesh: string;
  vertices: number; faces: number; triangles?: number; approximate?: boolean; materials: number;
}
export interface MeshStatsResult {
  success: boolean; error?: string; meshes: MeshStat[];
  totals: { vertices: number; faces: number; triangles?: number; materials: number };
}
export interface MeshListResult { success: boolean; meshes?: string[]; error?: string }
