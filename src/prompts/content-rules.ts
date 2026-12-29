/**
 * The protocol rules Chad set for building characters, shared by the tool descriptions and the MCP server
 * instructions: I-02 (the Reallusion store when nothing installed fits), I-03 (a pick list before loading),
 * F-34 (every content load compared before and after), F-44 (check the fit), I-06 (build in stages) and
 * D1/D3 (a CC5 question stops the run; "Replace / Material Only" has no standing answer).
 *
 * LAYER_RULE and LAYER_STOP_ADVICE follow Chad's answer to what counts as one build (DEC-1, 2026-10-06): one
 * character when building interactively, one batch run in a batch.
 *
 * F-91 (live CC5 5.13, cause found 2026-10-07): a SkinGen or makeup preset (.ccSkinGenPreset) starts what CC5 calls a
 * SkinGen session. While it lasts the viewport hides hair, brows and clothing (still worn, and in an export), until a
 * content load or a delete ends it; a content load during it can first ask SKINGEN_QUESTION (PRESET_RULE,
 * SKINGEN_QUESTION_RULE; batch F review #13: only a prop load was seen asking, and a prop delete ended one silently).
 */

export const PICK_RULE =
  "Pick list first: when the user's ask leaves the choice open ('dress him', 'give him a hat', 'make him look older'), " +
  "show the items you plan to apply (name, file path, what it changes) and wait for the user's go-ahead before loading " +
  "anything; items the user named or already approved need no list.";

export const STORE_RULE =
  "If nothing installed fits, search the Reallusion store (Content Store and Marketplace) on the web and suggest " +
  "options: name, link, price, and whether it works in CC5 (CC4/CC5 compatible, the right content type). Only " +
  "suggest: the user decides, buys or downloads it and says where it was installed; then load it from there.";

/**
 * The no-hit replies of search_content and browse_content. W9 (CC5 5.2): search_store, CC5's own Marketplace search,
 * comes first; its hits have no price or link, so the web search adds those (STORE_RULE, unchanged).
 */
export const STORE_HINT =
  "If nothing installed fits, try search_store first (CC5 5.2 or later: CC5's own Marketplace search), then search " +
  "the Reallusion store (Content Store, Marketplace) on the web and suggest options with name, link, price and CC5 " +
  "fit; the user decides and buys.";

/**
 * F-91: the lip makeup preset (Red Velvet) that "hid hair and brows" had started a SkinGen session, which hides
 * clothing too. Its "reset the skin colour" (F-34, by eye) is left out: in the batch D live check (WP-2 #2) the skin
 * colour read back unchanged after that preset, and its load report had no CHECK line (F-91). Batch F review #13: the
 * live example names both things seen to end the session, a content load (a prop, after OK) and a delete (a prop,
 * without a question); "until a content load ends" left the delete out. Worded as seen, in the past tense, it brings
 * SERVER_INSTRUCTIONS to exactly 2,000 characters.
 */
export const PRESET_RULE =
  "Presets and clothing can change more than they are named for (live: uniform pants removed the Boxers; a SkinGen " +
  "or makeup preset hid hair, brows and clothing until a content load or a delete ended its SkinGen session). Every " +
  "character-content load is compared before and after: show the user its CHECK and NOT CHECKED lines with " +
  "captures and offer undo before the next change.";

/**
 * CC5 5.13's question at a content load during a SkinGen session (F-91, live: in a window titled "Character Creator 5",
 * buttons OK and Cancel). Unchanged on CC5 5.2 (live 2026-10-30, a prop load during a SkinGen session: the same text,
 * title and buttons).
 */
export const SKINGEN_QUESTION =
  "Applying this content will deactivate the current SkinGen session. Would you like to continue?";

/**
 * F-91 (live CC5 5.13, 2026-10-07): after a .ccSkinGenPreset load, the next content load (a prop) asked
 * SKINGEN_QUESTION; after OK the clothing showed again, the makeup stayed and the load finished. Deleting a prop also
 * ended a session, without a question. A load with no session asked nothing. Not tested: whether another SkinGen
 * preset loaded during a session asks. So the rule says a content load can ask, as seen for a prop load, and that a
 * delete ends the session too (batch F review #13: it said CC5 asks at every content load during a session). It goes
 * with a question an MCP command waits in (formatDialog, withSkinGenRule, the recipe and batch reports; batch F
 * review #12) and in answer_cc5_dialog's description.
 */
export const SKINGEN_QUESTION_RULE =
  `CC5 can ask "${SKINGEN_QUESTION}" when content is loaded during a SkinGen session (seen for a prop load). ` +
  "A SkinGen or makeup preset starts one; until a later content load or a delete ends it, the viewport hides " +
  "hair, brows and clothing (live: deleting a prop ended one without a question). For a load the user asked " +
  "for, the question is a plain confirmation: answer OK and say so; OK ends the session (the makeup stays) and " +
  "the load goes on.";

/**
 * Words of CC5 5.2's "Import Settings" window, the frame-rate question every FBX import tried stopped in (live: also a
 * mesh-only FBX and a cube with no take): its text starts "FBX Import Settings", "fps", "(Project fps: 60)", and its
 * buttons are Convert All and Cancel.
 * answerDialog's `expect` is checked against the open dialog's title and text, case and spacing ignored.
 */
export const FBX_FPS_EXPECT = "FBX Import Settings";
/** The button import_fbx clicks for an FBX without animation. */
export const FBX_FPS_BUTTON = "Convert All";

/**
 * Chad's rule for that question (W2): import_fbx clicks Convert All itself only for an FBX without animation, and says
 * so; for an FBX with animation, or one it could not read, the user is shown the question and chooses. It goes with the
 * question an MCP command waits in (formatDialog, withFbxFpsRule: pendingResult and job_status) and in import_fbx's
 * description, and answer_cc5_dialog's description points to it. Not in SERVER_INSTRUCTIONS, which have no room.
 */
export const FBX_FPS_RULE =
  "CC5's FBX \"Import Settings\" frame-rate question (Convert All / Cancel): import_fbx answers Convert All itself for " +
  "an FBX without animation and says so; for an FBX with animation, or one it could not read, show the user the " +
  "question and let them choose.";

/**
 * Words of ActorMIXER 1.1's overwrite question (CC5 5.2, live: window "Character Creator 5"): "A MIXER Preset with the same
 * name already exists in the target location. Do you want to overwrite it?", buttons Yes and No. The reply and
 * job_status recognise it by these words, case and spacing ignored (isMixerOverwriteQuestion).
 */
export const MIXER_OVERWRITE_EXPECT = "A MIXER Preset with the same name already exists";

/**
 * The rule for that question (W6): it has no Cancel, and No is not one: it saves another full set as <name>_0 (live). So it
 * is a real choice, and create_actor_mixer never answers it (it has no onDialog): the job waits in the question and the
 * user picks. It goes with the question a create waits in (formatDialog, withMixerOverwriteRule: pendingResult and
 * job_status) and in create_actor_mixer's description. Not in answer_cc5_dialog's description, which has no room, and not in
 * SERVER_INSTRUCTIONS, which are full.
 */
export const MIXER_OVERWRITE_RULE =
  "ActorMIXER's overwrite question has no Cancel: Yes overwrites the existing MIXER presets of that name; No keeps " +
  "them and saves the new set as <name>_0. Show the user both meanings and let them choose.";

export const FIT_RULE =
  "After clothing, shoes, hats or hair, run check_fit and show the user every view: a single capture missed a " +
  "scalp poking through a hat.";

/**
 * Depends on Chad's Q1 (what counts as one build); written for the recommended option. A Cancel is never carried
 * (RB-6, DEC-7): it rejects one item, so the next identical question goes to the user again.
 */
export const LAYER_RULE =
  "Replace / Material Only has no standing answer: the user answers the first one in a build (one character, or " +
  "one batch run); answer later ones in that build with that choice (not a Cancel) and say so, never in another build.";

export const BUILD_RULE =
  "Build stage by stage: body and face first, then skin, makeup and eye presets and hair, then clothing, shoes and " +
  "accessories; a fully dressed template is only an alternative. When a load, recipe or batch stops on a CC5 " +
  "question, run nothing else until it is answered: answer a plain confirmation of exactly what the user asked for " +
  "yourself and say so; for a real choice show the question and buttons with your recommendation and let the user " +
  "pick; then go on with the call the report gives. " + LAYER_RULE;

export const BATCH_RULE =
  "Before starting a batch, show the user every variant (name, assets, settings) and wait for the go-ahead unless " +
  "the user wrote the recipes; nothing is checked visually during the run, so first build one variant with " +
  "apply_character_recipe and check it.";

export const NOT_A_CHECK =
  "A step reported OK means CC5 ran it, not that the result looks right: check with captures.";

/**
 * RB-6: layer_answer takes only Replace and Material Only (a Cancel rejects one item and is never carried), so after
 * a Cancel the run goes on without it.
 */
export const CANCEL_NOT_CARRIED =
  "If the user picked Cancel, go on with continue_after and no layer_answer: a Cancel is not carried, and the next " +
  "identical question goes to the user again.";

/** Depends on Chad's Q1 (what counts as one build); written for the recommended option. */
export const LAYER_STOP_ADVICE =
  "This is a real choice. Unless the user already chose Replace or Material Only for this character earlier in this " +
  "build (then use that choice and say so), show the user the question and buttons with your recommendation and let " +
  "them pick. Answer it with answer_cc5_dialog and expect 'target object layer already exists', then go on with " +
  `layer_answer set to that button. ${CANCEL_NOT_CARRIED}`;

/**
 * Sent as the MCP server instructions. Claude Code cuts server instructions at about 2,000 characters, so this stays
 * at or under 2,000 (a test checks it; since batch F review #13 it is exactly 2,000, so any addition needs a cut). If
 * an edit goes over, shorten PRESET_RULE's live example; never drop a rule. SKINGEN_QUESTION_RULE is not among them:
 * it goes with the dialog tools (src/tools/dialog.ts) and the replies about a job waiting in that question.
 */
export const SERVER_INSTRUCTIONS =
  "Rules for every Character Creator 5 (CC5) session:" +
  [PICK_RULE, STORE_RULE, PRESET_RULE, FIT_RULE, BUILD_RULE, NOT_A_CHECK].map((rule) => `\n- ${rule}`).join("");
