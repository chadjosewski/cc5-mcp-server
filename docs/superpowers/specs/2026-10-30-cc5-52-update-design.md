# CC5 5.2 update: design

Date: 2026-10-30.  Author: Claude, from a working session with Chad.

## Intent

Reallusion released Character Creator 5.2 (build 5.20.2228.1, "v5.2 (5.2.2228.1)") on 2026-10-29. Chad installed it on
this machine the same day. The CC5 MCP was built and live-tested on 5.13 (5.13.2031.1). This update keeps every tool
working on 5.2 and adds tools for the 5.2 features Chad picked. The MCP is meant to be published for general use, not
only for the Quest 3 / Unity character pipeline.

Chad's order: check 5.2 live first, fix what breaks, then add the new tools.

## Goals

1. Every existing tool behaves correctly on 5.2 (the live findings below).
2. The MCP knows which CC5 version it is talking to, so replies, docs and workarounds can depend on it.
3. Four new tool groups, all chosen by Chad:
   - AI meshes and skin weights.
   - Cloth types and fit.
   - Mesh statistics and repair.
   - Store search.
4. The docs (CLAUDE.md, README.md, .claude/rules/cc5-dev.md, docs/rlpy-api-reference.md) describe 5.2.

## Non-goals

- Generating AI meshes from the MCP. Generation spends the user's AI Points (100 points = 1 USD). The generator
  (OpenPlugin/ICAiMeshKit) is a compiled, undocumented plugin, and output made on the Free plan is evaluation-only and
  public. The MCP only opens the generator's window and reads and loads its results.
- Automating CC Character Wrap (Create > Wrap into CC5 HD Actor). It is an interactive UI with no API. The MCP may
  open it for the user.
- Re-enabling Headshot from photo or FBX character import, and re-testing the F-92 delete crash or the recovery
  prompt. Chad ruled "Not now": those switches and guards stay as they are.
- GLB import. No RLPy call for it is documented, and no .glb file exists on this machine to test with.

## Anti-goals: these would make the update a failure even if it "works"

- Anything that spends AI Points or submits a generation without the user doing it.
- Using `RICloth.SetClotheType` to change a garment's cloth type. On 5.2 it returns Success but turns Lower, Coat,
  UpperUnderwear, LowerUnderwear and Accessory into Upper (0). Only Shoes, Gloves and Upper stick (live, see below).
- Using `RIAccessory.SetVisible`. On 5.2 it returns Success and changes nothing `IsVisible` reads (live).
- Answering ActorMIXER's overwrite question for the user, or treating "No" as a cancel (it is not; see below).
- Dropping a 5.13 workaround because one 5.2 sample did not reproduce the problem. For example, the first FBX export
  of a session did not crash in 1 of 1 tries, so the `save_character`-first advice stays.
- Breaking 5.13. The MCP is for general use, and 5.13 users exist, so existing tools must keep working on 5.13. Every
  new tool in W5 to W9 requires CC5 5.20 or later (the version check from W1), even where its RLPy calls exist on
  5.13, because it was only checked on 5.2. Untested calls are what crashed CC5 before (Headshot, character import).
  Below 5.20 a new tool refuses with a plain message (Chad). The 5.13 branches are covered by fake-RLPy tests only;
  there is no rollback to 5.13 for a live pass (Chad).

## Constraints (unchanged by 5.2, verified live)

- CC5 5.2 runs Python 3.8.8 and PySide2/shiboken2 5.15.0a1 on Qt 5.15.2. `python310.dll` is loaded too, through
  boost_python310 for the USD libraries, but the plugin runs on 3.8. `tests/py/test_py38_compat.py` stays.
- The plugin entry points are unchanged (`initialize_plugin`, `rl_plugin_info = {"ap": "iClone", "ap_version": "8.0"}`).
  The installed `CC5_MCP_Bridge` folder survived the update byte-identical to the repo.
- `RApplication.GetProductVersion()` reads [5, 20, 2228]. `GetApiVersion()` reads [0, 8, 4], the same as 5.13, so
  the API version cannot tell 5.13 from 5.2.
- RLPy runs only on CC5's main thread. A server.py or main.py change needs `install-plugin.ps1` and a CC5 restart.
  `cc5_api.py` and the extension modules reload with `/reload`.
- `SERVER_INSTRUCTIONS` is exactly 2,000 characters (a test checks it). Any rule text added there needs a cut
  elsewhere.

## Live findings on 5.2 (2026-10-30, scratch scene, CC5 started in dev mode)

Unchanged from 5.13:

| Area | Check | Result |
|---|---|---|
| Capture undo (F-53) | RenderImage alone; a size change alone; size change + RenderImage in one command | Each is exactly one undo step. Morph -> capture keeps the morph, and undo then reverts it. Remove Boxers -> capture -> undo brings them back. A lone capture changes nothing. |
| F-104 gate | Box_001 load, then capture | The box is kept. A capture after a SkinGen preset hit the 20 s limit once and added CAPTURE_UNDO_SKIPPED (the watch flag then cleared). |
| Dialog lane | Prop load during a SkinGen session | The 5.13 question text, title and buttons are unchanged. `waiting_for_dialog`, `answer_dialog` with `expect`, and `answers` on the job all work. |
| F-91 | Red Velvet .ccSkinGenPreset | Hides all clothing. A later content load ends the session. |
| F-90 | `set_skin_color(0.5…)`, then `GetDiffuseColor` | Still reads the old colour until a render. The bridge's write record stays necessary. |
| OBJ round trip | smoke test | `replace_mesh_from_obj` check_max_cm 0.0 |
| Exports | smoke test | `export_for_unity`, `export_obj`, `export_goz`, `export_textures` and texture_size 1024 have no WARNING notes. The first FBX export of the session did not crash (1 of 1). |
| `bake_skin_textures` | smoke test | Still finds only "Bake All Skin Textures" (`qtBakeAllSkinTextureAction`, disabled). It does not pick QuadRemesher's bake commands. |
| Smoke test | `scripts/live_smoke_test.py` | 100 PASS / 0 FAIL / 3 SKIP, once its FBX import question was answered (see W3). |

Changed in 5.2:

| Area | Finding |
|---|---|
| FBX import | `import_fbx` (kind prop, of the smoke test's own `export_for_unity` FBX, exported mesh-only, which still carries CC5's one-frame "Default" take) opens window "Import Settings". On 5.13 the same window came even for a Blender cube with no animation at all (F-48), so it is likely asked for every FBX import: "FBX Import Settings / fps / (Project fps: 60) / Extreme discrepancies in project and motion file fps may cause fractional timing or loss of animation data. / Import Settings", with buttons Convert All, Cancel. Unanswered, it blocks the queue: later direct calls get 504. Cancel makes the import fail ("LoadFbxFile reported an error status"). |
| Layer question | Loading Eyes_01 -> Eyes_02 -> Eyes_02 on CC4 Kevin asked nothing; 5.13 asked "target object layer already exists … Replace / Material Only / Cancel". Two Lower garments in a row asked nothing either: CC5 replaced the first. The Add / Replace question in the 5.2 manual did not appear for bridge loads. |
| Cloth types | `GetClotheType` now has meaning: Upper 0, Lower 1, Shoes 2, Gloves 3, Accessory 4, Coat 5, UpperUnderwear 6, LowerUnderwear 7. Kevin's Boxers read 7. The custom US_Army_Uniform_Pants read 7 too, so they replace the Boxers and leave Rocker Jeans (1) on: the character wears two pairs of trousers. 5.13 read Boxers as 1. |
| `SetClotheType` | It accepts every value and returns Success. Only Shoes (2), Gloves (3) and Upper (0) stick; everything else becomes Upper (0). |
| Accessory visibility | `RScene.Hide`/`Show` (what `set_item_visible` uses) is read back correctly by `RIAccessory.IsVisible(time)`. `RIAccessory.SetVisible(time, bool)` returns Success and changes nothing. |
| Skin weights | `RIAccessory.TransferSkinWeight("Default")` turns a worn accessory (Hat_Brown) into a skinned garment, which then reads type 0. One undo takes it back. No dialog. |
| ActorMIXER 1.1 | See W6. |
| Content search | `RApplication.SetSearchContext(General, Marketplace, Item)` + `ExecuteSearchByText("cowboy hat")` + `WaitForSearchFinish(10000)` took 2.6 s and found 2,577 hits, 25 per page. Each snapshot has `strDisplayName`, `strContentID`, `bIsInstalled`, `bIsPurchased`, `bIsPack`, `bIsContentTriable` and `strThumbnailUrl`, but no price or store URL. The AI Studio main tab is a different catalog (iClone motions, creatures). |
| RMeshTool | `InspectObjUv` on a CC OBJ export works (17,683 faces, complete UVs). `ComputeMeshInfo` on the same multi-object OBJ returned Failure at once. |
| New menu commands | `qtAiMeshMenuDlgAction` (Create > AI Mesh > AI Mesh Generator), `qtAiMeshTaskListAction` (AI Mesh Task Queue), `qtBodyWrapAction` (Create > Wrap into CC5 HD Actor), `qtSkinWeightTemplateAction` (Modify > Transfer Skin Weights), `qtClothSkinWeightEditorAction` (Modify > Skin Weights), `qtQuadRemesherAction`, `qtAiMeshPolygonReductionAction`, `qtAllClothLevelAction` (Window > Cloth Layer Settings), `qtDeepSearchAction` / `qtGeneralSearchAction` (Plugins > Smart Search). |

The RLPy diff of 5.2's `RLPy.py` against `docs/rlpy-api-reference.md` (a CC5.1 snapshot, so some additions may
predate 5.2) removes nothing and adds 23 classes and 36 global functions. Details are in
`.omc/research/2026-10-30-rlpy-51-to-52-diff.json`, and the full research is in
`.omc/research/2026-10-30-cc5-52-impact.json`. The 5.2 `RLPy.py` itself is kept at `.omc/cc5-52-snapshot/RLPy.py`.

## Decisions Chad made

- Order: check live, then fix, then add tools.
- New tool groups: all four (AI meshes & skin weights, Cloth types & fit, Mesh stats & repair, Store search).
- FBX import fps question: when the FBX has no animation, Claude answers Convert All and says so. When it has
  animation, Claude shows the question and lets the user choose.
- Cloth types: show them, flag a load whose type looks wrong, and add a tool that opens Window > Cloth Layer Settings
  so the user can fix a type.
- Risky re-tests (Headshot, character import, F-92, recovery prompt): not now.
- ActorMIXER: one real test create was allowed. It ran, and its 48 files were moved out of the library afterwards (see W6).
- Live checks with side effects during the build: Claude asks Chad before each one. These are the ActorMIXER creates
  (each writes about 24 files into Reallusion Custom; use a `ZZ_` test name, list the files, and move them out
  afterwards) and one Smart-mode store search (stop if it asks for a login or AI Points). Everything else in the live
  check lists below runs on a scratch scene without asking.
- 5.13: existing tools keep working on 5.13, covered by fake-RLPy tests; every new tool requires 5.20+ (see Anti-goals).
- ActorMIXER versions: `create_actor_mixer` supports ActorMIXER 1.1 only, and refuses an older one with a clear
  message to update ActorMIXER in the Reallusion Hub.
- Mesh statistics: separate OBJ tools; `check_quest_budget` stays as it is (W8).

## Work

### W1. Version reporting (foundation)

- `/health` and `check_cc5_connection` report CC5's product version and edition (`GetProductVersion`,
  `GetProductEdition`). `/health` stays unauthenticated; only the version numbers are added there. (My call: the version
  is not a secret, and the restart scripts can print it.)
- A plugin helper `cc5_version()` returns (major, minor, build), and an `at_least(5, 20)` gate is used by the items
  below. The TypeScript side reads the version once per session for its own wording.
- server.py change: reinstall and restart.

### W2. FBX import fps question (Chad's policy)

- `import_fbx` recognises the "Import Settings" window by its "FBX Import Settings" text and Convert All / Cancel
  buttons.
- An FBX without animation: the MCP answers Convert All itself and says so in the reply. An FBX with animation: the
  call stops like any CC5 question (`waiting_for_dialog` and a job id), and Claude shows the user the question.
- Deciding whether an FBX has animation is left to the builder. It must be reliable, and an FBX that cannot be judged
  is treated as animated (it goes to the user). It is unverified whether the window appears at all for a mesh-only FBX:
  check that live first (export with `export_motion` false, then import).
- The same rule goes in the `import_fbx` description and the `answer_cc5_dialog` description. `SERVER_INSTRUCTIONS`
  gets it only if room is made.

### W3. Smoke test on 5.2

- `scripts/live_smoke_test.py` answers the fps question for its own import (it imports its own export), and prints
  with `flush=True`. Its `job()` helper stops waiting and FAILs a step whose job reports a dialog nobody expected,
  instead of polling to the timeout. The 25-minute hang today came from exactly that.

### W4. Visibility read-back for worn accessories

- `set_item_visible` keeps `RScene.Show`/`Hide`. For a worn accessory it now reads the result back with
  `RIAccessory.IsVisible(time)` and reports a disagreement as a WARNING. Clothing and hair still have no read-back.
  Update F-24's wording in the docstring and the docs. Never call `RIAccessory.SetVisible`.
- (Plan-time correction:) `_visibility_result` already reads back any object that has `IsVisible`, and on 5.2
  RIAccessory has it, so the read-back already happens. W4 is wording and tests that pin the behaviour.

### W5. Cloth types: show, flag, open the window (Chad's decision)

- `list_clothes` shows each garment's cloth type by name (Upper, Lower, Shoes, Gloves, Accessory, Coat,
  UpperUnderwear, LowerUnderwear) on CC5 5.20 and later. On older versions it keeps hiding the number, which meant
  nothing there (src/tools/content.ts:80 explains why).
- Change report (`cc5_changes.py`, `src/change-report.ts`): when a clothing load removes a worn item, the CHECK line
  names both items' cloth types. A load whose new item is typed as underwear while it came from a non-underwear folder
  (Pants, Shirts, Coats…) gets a CHECK line that says so and points to the Cloth Layer Settings tool. The live example is
  US_Army_Uniform_Pants (LowerUnderwear) replacing the Boxers and leaving the jeans on. The exact rule is left to the
  builder, but that example must be caught. The cloth type must be read in the same main-thread command as the before
  and after reads.
- New tool `open_cloth_layer_settings`: triggers `qtAllClothLevelAction` and says what to do in the window. Before
  wording the reply, check live whether the window is modal, QML or docked, and what `get_cc5_dialog` reports while it is
  open.
- `PRESET_RULE`'s example ("uniform pants removed the Boxers") still happens on 5.2, but because of the pants' type. It
  can stay; reword it only if the cut is free.
- Cloth conform for fit corrections (`RICloth.SetClothConformingEnable`, `SetClothConformValue(name, value)`,
  `CalculateCollision`) is part of this group, but the value names are undocumented. Explore them live. If no useful
  name works, drop the conform tool and record why. It is not a blocker for the rest of W5.

### W6. ActorMIXER 1.1 (`create_actor_mixer`)

Live on 5.2, these were the dialog's controls (all found by objectName; the window is a plain QWidget titled "Create
Mixer Assets", not modal, so the queue guard and `get_dialog` do not see it):

- Morph Name: `qtSliderNameLineEdit` ("Maximum 30 Characters"). Set Path: `qtSliderPathLineEdit` ("Path1/Path2").
  Under parts folder: `qtUseUnderPartFolderCheckBox`, checked by default.
- Generate Mixer Sliders: `qtPartGroupBoxWidget`. It is not checkable; it is always on.
- Head: `qtEyeCheckBox`, `qtBrowCheckBox` (Forehead), `qtChinCheckBox`, `qtMouthCheckBox`, `qtEarCheckBox`,
  `qtNoseCheckBox` and `qtHeadAdjustCheckBox` (Head Shape), all checked by default.
- Body: `qtBodyShapeCheckBox` ("Body Shape") and `qtBodyAdjustCheckBox` ("Body Ratio"), both checked by default. The
  current code sets `qtUserBodyAdjustCheckBox` and `qtTorsoCheckBox`, which no longer exist.
- Save Mixer Presets: `qtSavePresetGroupBox`, checkable and checked by default. It holds Body, Head Parts, Head,
  Character (`qtFullBodyPresetCheckBox`) and Body Parts (`qtBodyPartsPresetCheckBox`, now checked by default).
- Save Avatar Presets: `qtSaveAvatarPresetGroupBox`, checkable and unchecked by default. It holds Full Body Morph,
  Head Morph & Skin, Body Morph, Full Body Morph & Skin and Head Morph, all disabled until the group is checked.
- `qtCreatePushButton` is disabled until a name is typed. `qtCancelPushButton`.

What one create wrote, with defaults and a new name:

- 12 files `Reallusion Custom\ActorMIXER\<Part>\<name>_<Part>.ccMixerPreset`, for Body, Body Ratio, Body Shape,
  Character, Head, Head Shape, Eyes, Forehead, Chin, Mouth, Ears and Nose.
- 12 files `Reallusion Custom\Actor\Avatar Control\<yyyy-mm-dd-hh-mm-ss>_<name lowercased>_<part>.ccCustomSlider`.
- Progress windows came first ("Validating Mixer Slider Settings...", "Loading stream ..."); the dialog then closed by
  itself.

A second create with the same name asked, in window "Character Creator 5": "A MIXER Preset with the same name already
exists in the target location. Do you want to overwrite it?", with buttons Yes and No. **No does not cancel.** It saved
another full set under `<name>_0`. So this is a real choice for the user: Yes overwrites, and No keeps both under a new
name. The tool stops on it the way recipes stop on questions (D1) and shows both meanings.

Fixes:
0. Version: only ActorMIXER 1.1 is supported (Chad). Detecting 1.0 vs 1.1 is left to the builder, for example by
   the 1.1 controls (`qtBodyShapeCheckBox`, `qtSaveAvatarPresetGroupBox`) or a modal vs non-modal window. An older
   ActorMIXER gets a refusal that names the update path (Reallusion Hub) and changes nothing. Before 1.1 the dialog
   was modal; that is why `_PLUGIN_DRIVEN_TITLES` in server.py lists "Create Mixer Assets". Keep that entry, so a 1.0
   window is still left to its own tool rather than answered.
1. Map the options to the 1.1 controls: `body_parts.body_shape` and `body_parts.body_ratio` replace `body` and
   `torso`. By objectName, the old `body` (`qtUserBodyAdjustCheckBox`) maps to `body_ratio` (`qtBodyAdjustCheckBox`,
   "Body Ratio"), and the old `torso` (`qtTorsoCheckBox`) to `body_shape` ("Body Shape"). Add `save_presets.body_parts` with its new default, `use_parts_folder` defaulting to true, and the Save
   Avatar Presets group. Keep the old option names as aliases for one release, each with a note. (My call.)
2. The confirmed defects from the research review:
   - It replies before its dialog chain has run. Run it as a job and reply when the chain ends.
   - Its trial-box fallback clicks OK on any visible QMessageBox. Match the trial box by its text, and never click
     anything else.
   - Its `new_presets` diff walks a folder ActorMIXER does not write to. Diff the two folders above.
3. The overwrite question: never answered by the tool, and its reply explains Yes and No as above.
4. The result lists every file written (from the before/after diff), so the user can remove a test set.

### W7. AI meshes and skin weights

- `open_ai_mesh_generator` (`qtAiMeshMenuDlgAction`, or `qtAiMeshTaskListAction` for the queue): opens the window for
  the user. It never fills in or submits anything. Its reply says generation spends the user's AI Points. As with W5,
  check live how the window shows up for `get_cc5_dialog` (modal, QML or docked) before wording the replies.
- `list_ai_meshes`: reads the generator's output folders from disk. The 5.2 manual says
  `Reallusion Custom/Props/AI Mesh/<Mesh Type>/<n + name>` (AI Mesh.json, .iProp, .fbx, .glb) and concept images under
  `Reallusion Custom/Media/Texture/AI Mesh`. This is unverified until one generation exists. Chad is asked to run one
  generation in CC5 (his AI Points, his choice) before this tool is finalised. Until then the tool says what it looked
  for. Loading a result is the existing `load_asset` of its .iProp.
- `transfer_skin_weights(item, template="Default")`: `RIAccessory.TransferSkinWeight` (verified with "Default") or
  `RICloth.TransferSkinWeight` on a worn item, in one undo step. It reports the item's new group (accessory -> clothing)
  and cloth type, and notes that it may come out as Upper (0), so the W5 tools apply. Template strings other than
  "Default" are unverified: accept a documented list only after each is checked live, and return CC5's status
  otherwise.
- `open_transfer_skin_weights` (`qtSkinWeightTemplateAction`, which needs the item selected) for the manual path: a thin
  wrapper. It could also be an option of `transfer_skin_weights`; left to the builder.

### W8. Mesh statistics and repair (RMeshTool, 5.2 only; separate OBJ tools, Chad)

`check_quest_budget` and every batch variant's budget already count vertices, polygons, triangles and materials from
the scene (`get_mesh_stats` in cc5_pipeline.py, `evaluateExportBudget` in src/tools/unity.ts). They stay as they are.
RMeshTool reads and writes OBJ files only, never the FBX that ships, so its tools stand on their own:

- `mesh_info(obj_path)`:
  - `InspectObjUv` gives UV completeness: faces, usable UV faces, missing or invalid UVs (verified on a CC OBJ export).
  - `ComputeMeshInfo` gives vertex, face and edge counts, boundary and non-manifold counts, and two-manifoldness. It
    failed at once on a multi-object CC OBJ. Find out what it accepts, for example a single-mesh OBJ, and include its
    fields only once that works. Until then the reply says which fields were not read and why.
- `repair_obj(in, out)` (`RunBasicRepair`, `RunFixNonManifoldPoly`, each with its report JSON), and
  `uv_unwrap_obj(in, out, options)` (`Uvatlas`). They read and write files only and are untested. Each becomes a tool
  only after a live check shows it runs and writes its output. Run them as jobs, since their runtime is unknown. They
  never change the scene; bringing a repaired OBJ back is the existing `replace_mesh_from_obj` with its checks.
- Every RMeshTool call is guarded with `hasattr(RLPy, "RMeshTool")` and the 5.20 gate.

### W9. Store search

- `search_store(query, tab="Marketplace", mode="General"|"Smart", sub_tab="Item"|"Pack"|"PackItems", page=0)` uses
  `RApplication.SetSearchContext`, `ExecuteSearchByText` (or `ExecuteSearchByImage(path)`), `WaitForSearchFinish`,
  `SetSearchPage`, `GetSearchPaginationInfo` and `GetSearchResultSnapshot`.
- It returns, per hit: the name, content ID, and the installed, purchased, pack and trial flags, plus the thumbnail URL.
  For installed hits it adds the file path from `GetFilePathByContentID`, so `load_asset` can use it directly.
- It runs as a job: `WaitForSearchFinish` blocks CC5's main thread (2.6 s live). It may change what CC5's own Content
  Manager panel shows; say so in the description.
- The hits carry no price or store link, so `STORE_RULE`'s web search stays for price, link and CC5 compatibility.
  `search_store` comes first, and the web adds the details. Whether Smart mode needs a login or AI Points is unknown.
  One Smart search is run live with Chad's go-ahead, and stops if CC5 asks for a login or points. Smart mode is offered
  only if that check shows it costs nothing; otherwise `search_store` ships with General (keyword) mode only.
  `ExecuteSearchByImage` falls under the same rule.

### W10. Docs and references

- docs/rlpy-api-reference.md: regenerate from 5.2's `RLPy.py`, with the same format and generator approach as
  9f0f6d3. Note which entries are new since the CC5.1 snapshot.
- Update the CLAUDE.md, README.md and cc5-dev.md texts that state 5.13 as the current baseline. Record the 5.2 live
  findings from this document. Keep the 5.13 findings as history.
- "CC5 has no bake API" becomes "CC5 has no skin bake API" (5.2 has `RMeshTool.BakeTexture` for mesh-to-mesh bakes).
- Tool and test counts as tests/index-wiring.test.ts requires.

## Left to the builder

- How each tool is split across files and modules, following the existing patterns (extension modules with
  ACTIONS/POST_ROUTES/REQUIRED_PARAMS, tools/*.ts, types.ts, cc5-bridge.ts).
- The exact wording of the new replies, within the existing style of this repo's texts.
- How to tell whether an FBX has animation (W2), and the exact rule for W5's underwear CHECK line, within the
  constraints given there.
- Test design. Python tests use the fake RLPy in tests/py, which must return the shapes 5.2 returns (for example
  `RMeshInfoResult.first/second`, and `RStatus` values compared to `RLPy.RStatus.Success`).

## Deferred (not in this update)

- Headshot from photo, FBX character import, the F-92 delete re-test, and the recovery-prompt text check on 5.2
  (Chad: not now).
- AI mesh generation from the MCP, Body Wrap automation, and GLB import.
- New RFileIO calls (`ExportUsdFile`, `LoadProject`, `LoadFacialProfile` with `bRecordStep`), viewport labels, exact
  check_fit camera views (`RICamera.SetWorldView`/`SetProjectMode`), and the load-failure events
  (`REventCallback.OnFileLoadFail`). They are useful, but nobody asked for them in this round.
