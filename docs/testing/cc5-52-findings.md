# CC5 5.2 findings: live checks of the MCP server against CC5 5.2

Live checks of the MCP server against Character Creator 5.2 (CharacterCreator.exe 5.20.2228.1, "v5.2 (5.2.2228.1)"),
released 2026-10-29 and installed on Chad's machine the same day. The MCP was built and live-tested on CC5 5.13
(5.13.2030.1, the build named by the live smoke test of commit `664b455`). The design checks and the probes under
Details ran on 2026-10-30 on a scratch scene, with CC5 started in dev mode, through the cc5 MCP `exec_python` tool and
`scripts/live_smoke_test.py`: first the checks of the update's design
(docs/superpowers/specs/2026-10-30-cc5-52-update-design.md, "Live findings on 5.2"), then a probe before each task that
depended on a behaviour only 5.2 has (docs/superpowers/plans/2026-10-30-cc5-52-update.md). The probes used raw RLPy and
Qt calls, because the new plugin code was not installed yet.

The update's own code (Tasks 1-17) was built and tested against the fake RLPy in tests/py only. Task 18 (2026-10-31)
installed it with `install-plugin.ps1`, restarted CC5 in dev mode and ran the checks listed at the end with Chad: the
branch's own MCP tools (through a harness that registers them with a real bridge client, since the session's cc5 tools
ran the main checkout's build), the bridge directly, and `scripts/live_smoke_test.py`. Its results are in the entries
below, marked "Task 18" (the entries under "Found in Task 18" are all its own, from 2026-10-31), and in the tables at
the end. Its fix rounds (`06c863c`, `8b6ae05`, `7a45898`) went in with a second install and CC5 restart, and a short
live re-check then ran the checks in the last table (C1-C4). R28's refusal and its words need a new AI generation and
were not shown (C5). The fix rounds' other branches are covered by tests only: among them `conform_cloth`'s notes for a
value read back other than the one sent and for a setting that read -1 before the change, its head for a value it could
not read, its refusals of an ambiguous name and of a garment whose conforming is off, the non-manifold repair's reply,
the image search refusal, and the MCP side keeping "trial" off a purchased hit from an older plugin.

After the whole-branch review, two more checks ran live on 2026-10-31 (under "Found after the final review"): a
read-only probe of CC5's own cloth conform controls (V-29), and a worn garment's skin-weight transfer through
`transfer_skin_weights` (V-30). The final fix wave that came of them and of the review (`4a05784`, `fb71050`), and the
fixes the last review of that wave asked for (`505afb5`), are covered by tests only: they were not installed, and none
of their changes ran live.

**Kind:** unchanged (behaves as on CC5 5.13) · changed (behaves differently from CC5 5.13) · new (a CC5 5.2 feature or
API, or a call first checked on CC5 5.2).
**Status:** what the update did about it, with its commits, and what Task 18 saw live.

## Summary

| ID | Kind | Status | Finding |
|----|------|--------|---------|
| V-01 | unchanged | no change needed | CC5 5.2 runs the plugin on Python 3.8.8 with PySide2/shiboken2 5.15.0a1 on Qt 5.15.2 |
| V-02 | unchanged | no change needed | The plugin's entry points are unchanged, and the installed plugin survived the update unchanged |
| V-03 | new | version reporting (`4971e58`, `df90963`, `d89c8e6`, `52b4216`); live: PASS | `GetProductVersion` reads [5, 20, 2228]; `GetApiVersion` reads [0, 8, 4] on 5.13 and 5.2 alike |
| V-04 | unchanged | no change needed | A capture is still exactly one undo step (F-53) |
| V-05 | unchanged | no change needed | The F-104 gate keeps a load a capture would have taken back |
| V-06 | unchanged | no change needed | The dialog lane, and CC5's SkinGen-session question, work as on 5.13 |
| V-07 | unchanged | no change needed | A SkinGen preset still hides all clothing until a content load ends its session (F-91) |
| V-08 | unchanged | no change needed | `GetDiffuseColor` still reads a new colour only after a render (F-90) |
| V-09 | unchanged | no change needed | The OBJ round trip still reads 0.00 cm |
| V-10 | unchanged | advice kept | Exports gave no WARNING notes; the first FBX export of a session did not crash (2 of 2 sessions) |
| V-11 | unchanged | no change needed; "skin bake API" wording | `bake_skin_textures` still finds only the disabled "Bake All Skin Textures" |
| V-12 | unchanged | smoke test answers its own question (`613883a`, `b8d8a17`); live: PASS | Smoke test: 100 PASS / 0 FAIL / 3 SKIP once its FBX import question was answered, and again when it answered it itself |
| V-13 | unchanged | `import_fbx` answers by Chad's rule (`d6d3efd`, `53a4c2c`, `b349edc`); live: PASS. FBX 2019.5's second time unit is read too (`fb71050`); a missing stop reads as the template's 0, and a TCDefinition that names the other unit than the file's version under an FBX header older than 1004 reads unknown (`505afb5`): tests only | CC5's "Import Settings" frame-rate question stopped every FBX import tried (3 of 3 files in Task 18), as imports did on 5.13 (F-48) |
| V-14 | changed | no change (the handling stays for 5.13) | The bridge's loads no longer asked "Replace / Material Only" |
| V-15 | changed | cloth types shown and checked (`ba04848`, `ce71a61`, `a67ec41`); live: PASS | `GetClotheType` has a meaning: a garment typed LowerUnderwear replaced the Boxers and left the jeans on |
| V-16 | new | never called | `RICloth.SetClotheType` returns Success but types every garment Upper except Shoes and Gloves |
| V-17 | new | read-back worded (`5f8f02a`, `cbf3a34`); live: PASS | `RIAccessory.IsVisible` reads `RScene.Hide`/`Show` back; `RIAccessory.SetVisible` changes nothing |
| V-18 | new | `transfer_skin_weights` (`0311291`); live: PASS for a worn hat; on a worn garment CC5's transfer worked live after the final review, but the tool's reply was wrong then (V-30: the fix's read-back is live check pending) | `RIAccessory.TransferSkinWeight` turns a worn hat into clothing for any template name; only Gloves and Shoes type it other than Upper |
| V-19 | changed | `create_actor_mixer` for ActorMIXER 1.1 (`d904183`, `06a2059`); live: PASS. A window already open is refused (`4a05784`): tests only | ActorMIXER 1.1: a non-modal window, new controls, a synchronous Create, and an overwrite question whose No is no cancel |
| V-20 | new | `search_store` (`1b4f067`, `d2baf95`), Smart text search (`06c863c`, `7a45898`; ruling R29); live: PASS | CC5's store search finds Marketplace items, but does not search again for the words it searched last; another tab, another mode, or other case and spacing (changed together) is a new search |
| V-21 | new | `mesh_info`, `repair_obj`, `uv_unwrap_obj` (`4791651`, `4158806`; repair texts `06c863c`, `7a45898`); live: PASS | `RMeshTool` reads and writes OBJ files; its count and basic repair fail on quads; both repairs lose the UVs, normals, `g` groups and vertex order, while Uvatlas keeps the groups and the vertices |
| V-22 | new | `open_cloth_layer_settings` (`a67ec41`), `open_ai_mesh_generator`, `list_ai_meshes` (`913727d`); live: PASS. A checked command is left alone for every tool (`4a05784`), with replies that claim only what was seen (`505afb5`): tests only | The four windows the new tools open are menu commands, and none is modal |
| V-23 | new | reference regenerated (`489f4c7`); legend reworded after the Task 19 review | 5.2's RLPy.py has every row the CC5.1 reference listed, and 262 rows that reference lacks |
| V-24 | new | documented: pass `motion_range` | After `apply_pose` with a motion file, an FBX export with motion and no `motion_range` wrote a one-frame take |
| V-25 | unchanged | no change needed | An FBX import's progress window was not taken for a question, and ActorMIXER's five read as progress |
| V-26 | new | `list_ai_meshes` (`913727d`) reads that layout; its texts name the live result | One AI generation was saved in the manual's layout; `Media/Texture/AI Mesh` was not made |
| V-27 | new | refused, and worded as the user's choice (`06c863c`, `7a45898`; ruling R28); live check pending | After a generation, CC5 asks "Rigging Options" in a modal window whose only push button is Apply |
| V-28 | new | `conform_cloth` (`8b6ae05`, `7a45898`); live: PASS | `RICloth.GetClothConformValue` reads five names and -1 for every other name tried; IncreaseSize changes the fit; the sets and the recalculation are one undo step |
| V-29 | new | `conform_cloth` refuses values outside these ranges (`4a05784`; ruling R31): tests only | CC5's own cloth conform controls take Increase Size 0-5, Margin 0-3, Iteration 0-3, Subdivision Level 0-3 and the smooth iterations 0-5 |
| V-30 | new | read back by the item's ID, with CC5's new name (`4a05784`; ruling R32), and a garment's reply claims a transfer only when CC5 renamed or retyped it (`505afb5`): live check pending | A worn garment's skin-weight transfer worked: CC5 renamed the garment and typed it by the template, and one undo put both back |

## Details

### Platform and version

**V-01: Python 3.8.8, PySide2 5.15.0a1** · unchanged
CC5 5.2 runs Python 3.8.8 and PySide2/shiboken2 5.15.0a1 on Qt 5.15.2, as CC5 5.13 did (F-96). It also loads
`python310.dll`, through `boost_python310` for its USD libraries, but the plugin runs on 3.8. So
`tests/py/test_py38_compat.py` stays, and the plugin may still use no Python 3.9+ feature.

**V-02: entry points and the installed plugin** · unchanged
The plugin entry points are unchanged: `initialize_plugin` and `rl_plugin_info = {"ap": "iClone", "ap_version": "8.0"}`,
which Reallusion's own 5.2 plugins use too. The update left the installed `OpenPlugin/CC5_MCP_Bridge` folder as it was:
its eight `.py` files were byte-identical to the repo (`fed767f`). It added the plugins `OpenPlugin/ICAiMeshKit` and
`OpenPlugin/QuadRemesher`.

**V-03: the version CC5 reports** · new
`RApplication.GetProductVersion()` reads [5, 20, 2228]. `GetApiVersion()` reads [0, 8, 4], the same as on 5.13, so the
API version cannot tell 5.13 from 5.2. The update reads the product version (and `GetProductEdition()`) once on CC5's
main thread when the bridge starts and caches it (`cc5_api.remember_cc5_version`, `cc5_version`, `at_least`,
`needs_cc5_52`: `4971e58`, `d89c8e6`). `/health` sends `cc5_version` and `/api` also `cc5_edition` (`df90963`), and
`check_cc5_connection`'s second line shows them (`52b4216`). Versions are compared as integer tuples: 5.2 is minor 20,
5.13 minor 13. Every tool added for 5.2 refuses below 5.20, or when the version could not be read (`NEEDS_CC5_52`).
Task 18: `install-plugin.ps1` installed 10 files, and `scripts/cc5-restart.ps1` with `CC5_DEV_MODE=1` printed "Bridge up
after 46s". `/health` sent `cc5_version` [5, 20, 2228], `/api` the edition CC5PIPE, and `check_cc5_connection`'s second
line read "CC5 version: 5.20.2228 (edition CC5PIPE)." It read the same after the second install and restart.

### Unchanged from 5.13

**V-04: a capture is one undo step (F-53)** · unchanged
`RenderImage` alone, a render-size change alone, and a size change with `RenderImage` in one command were each exactly
one undo step. A morph, then a capture, kept the morph, and one undo then reverted the morph. With the Boxers removed, a
capture, then an undo brought them back. A capture alone changed nothing.

**V-05: the F-104 gate** · unchanged
Box_001 loaded, then a capture: the box stayed. A capture after a SkinGen preset load hit the gate's 20 s limit once
and added `CAPTURE_UNDO_SKIPPED` (the image-load flag then cleared). Task 18: a capture right after a store search took
0.47 s, so the thumbnails CC5's Smart Search panel loads do not hold the gate (V-20).

**V-06: the dialog lane** · unchanged
A prop load during a SkinGen session asked CC5 5.13's question with the same text, title and buttons ("Applying this
content will deactivate the current SkinGen session. Would you like to continue?", window "Character Creator 5", OK
and Cancel). The `waiting_for_dialog` reply, `answer_dialog` with `expect`, and the job's `answers` all worked.

**V-07: a SkinGen session hides clothing (F-91)** · unchanged
`Red Velvet.ccSkinGenPreset` hid all clothing, and a later content load ended the session.

**V-08: colours read late (F-90)** · unchanged
After `set_skin_color(0.5, ...)`, `GetDiffuseColor` still read the old colour until a render. The bridge's record of
the colours it wrote stays necessary.

**V-09: OBJ round trip** · unchanged
In the smoke test, `replace_mesh_from_obj` read the unedited OBJ back with `check_max_cm` 0.0.

**V-10: exports** · unchanged
In the smoke test, `export_for_unity`, `export_obj`, `export_goz`, `export_textures` and a `texture_size` of 1024 gave
no WARNING notes. The first FBX export of the session did not crash, in the one session tried. Task 18: after the
restart and the version checks, the smoke test exported FBX first (`export_fbx`) and passed, so a second session's first
FBX export did not crash either. Two samples do not retire a 5.13 workaround, so the advice to save before a session's
first FBX export stays.

**V-11: the skin bake command** · unchanged
`bake_skin_textures` still found only "Bake All Skin Textures" (`qtBakeAllSkinTextureAction`), disabled, and did not
take the bake commands of the new QuadRemesher plugin. CC5 5.2's RLPy has a mesh-to-mesh texture bake
(`RMeshTool.BakeTexture`), which is not SkinGen's skin bake, so the docs now say CC5 has no skin bake API.

**V-12: the smoke test** · unchanged
`scripts/live_smoke_test.py` gave 100 PASS / 0 FAIL / 3 SKIP once its FBX import question (V-13) was answered. Before
that, its `job()` helper went on polling a job that waited in the question instead of stopping, and the run hung for 25
minutes. Task 6 makes `job()` answer that one question for its own imports with Convert All, at most once per job, and
stop the run on any other window with a STOP line, a FAIL for the step and exit code 2 (`613883a`, `b8d8a17`).
Task 18: `py -3 -u scripts/live_smoke_test.py` gave 100 PASS / 0 FAIL / 3 SKIP and exit code 0 (the skips need optional
inputs: wrinkle data, a facial profile, a clothing FBX). It answered its own import's question ("import_fbx: CC5 asked
'FBX Import Settings'; answered 'Convert All'") and printed no STOP line, and no short window after the click stopped it.

**V-13: the FBX import frame-rate question** · unchanged
`import_fbx` (kind prop) of the smoke test's own `export_for_unity` FBX, exported mesh-only, which still carries CC5's
one-frame "Default" take, opened a window titled "Import Settings": "FBX Import Settings / fps / (Project fps: 60) /
Extreme discrepancies in project and motion file fps may cause fractional timing or loss of animation data. / Import
Settings", buttons Convert All and Cancel. CC5 5.13 asked the same for a Blender cube with no animation at all (F-48).
Unanswered, it blocks the queue: later direct calls got 504. Cancel makes the import fail ("LoadFbxFile reported an error
status").
Chad's rule (2026-10-30): for an FBX without animation Claude answers Convert All and says so; for an FBX with
animation the user is shown the question and chooses. The update reads a binary FBX's take lengths without loading it
(`src/fbx-info.ts`, `d6d3efd`, `53a4c2c`; a file it cannot judge counts as animated), and `import_fbx` clicks Convert
All itself only for a file without animation, once per job (`src/fbx-question.ts`, `b349edc`).
Task 18: every FBX import tried asked the question, 3 of 3 files: the smoke test's mesh-only `LiveTest.fbx` (a one-frame
take), `C:\CC5Test\inputs\box_01.fbx` (a Blender cube with no AnimationStack; asked after 1.27 s), and a 61-frame export
(V-24) that imported as the prop LiveAnim60. `import_fbx` of `LiveTest.fbx` answered Convert All itself and replied
"Imported LiveTest.fbx as prop / Answered CC5's Import Settings frame-rate question with Convert All (the FBX has no
animation)." in 9.1 s. For the 61-frame FBX it clicked nothing: its reply was an error with CC5's question and
`FBX_FPS_RULE`, and the job waited. Chad picked Convert All, `answer_cc5_dialog` clicked it, and `job_status` said
"Still running" (no stale question), then "Finished (import_fbx)" with Convert All in the job's `answers`. box_01.fbx's
question was answered through the bridge's `/dialog/answer`, to time the job's record: the record dropped the question
within 0.12 s of the click, so `answer_dialog` needs no change (ruling R20), and the import finished 18.3 s after the
click, behind a progress window (V-25). Which button that click was is not recorded, but the import went on, which
Cancel would have failed. No import crashed after its question was answered (F-51's crash on 5.13 came right after a
Convert All click); none of them was the session's first FBX operation.
The whole-branch review found that the reader counted every take in FbxTime's older unit (1/46,186,158,000 s), while
FBX 2019.5 added a second one (1/141,120,000 s), which a file names in FBXHeaderExtension > OtherFlags > TCDefinition
(0 the new unit, 127 the old one; without it, the new unit from FBX version 8000). A take in the new unit read about 327
times shorter, so an animated file could read static and `import_fbx` would click Convert All for it. `fb71050` reads
the unit the file names, takes the longer of a take's local span (LocalStart to LocalStop) and reference span
(ReferenceStart to ReferenceStop), and reads as unknown, which counts as animated, a TCDefinition other than one int32
0 or 127, two that disagree, an Objects record that holds no list of records (ruling R18), and an FBXHeaderExtension
record that holds none (the same rule, added in the final review).
No FBX file on Chad's machine uses the new unit (every one that names its unit names 127, and none is FBX 8000), so the
new unit is tested on synthetic files only; over 3,682 real binary FBX files the new reader gives the old one's answers.
The last review of that fix found two cases that still leaned toward static, and `505afb5` makes both fail toward
animated. A span with no stop read as 0 frames, even from a negative start; now a start or stop left out takes the
FbxAnimStack template's default, 0, so a take from a negative start with no stop runs to 0, and one from a start past 0
with no stop ends before it starts and reads unknown. And a TCDefinition counted at any FBXHeaderVersion, while
Blender 5.2's importer reads one only from FBXHeaderVersion 1004, the version that added it, and below that keeps the
unit of the file's version; now one that names the other unit than the file's version counts only from
FBXHeaderVersion 1004, and below that, with none, or with one that is not one int32, the file reads unknown, while one
that names the version's own unit changes nothing. Tests cover both on synthetic files; neither ran live.

### Changed in 5.2

**V-14: no "Replace / Material Only" question** · changed
Loading Eyes_01, Eyes_02, then Eyes_02 again on CC4 Kevin asked nothing; CC5 5.13 asked "The target object layer already
exists ... Replace / Material Only / Cancel". Two Lower garments in a row asked nothing either: CC5 replaced the first.
The Add / Replace question in CC5 5.2's manual did not appear for the bridge's loads. The recipes' and batches' handling
of the question (D1, D3) stays for CC5 5.13 and for any load that does ask.

**V-15: cloth types** · changed
`RICloth.GetClotheType` now has a meaning: Upper 0, Lower 1, Shoes 2, Gloves 3, Accessory 4, Coat 5, UpperUnderwear 6,
LowerUnderwear 7. CC4 Kevin's Boxers read 7 (CC5 5.13 read them as 1, and Slim Jeans as 1 too). The custom
US_Army_Uniform_Pants read 7 as well, so they replaced the Boxers and left Rocker Jeans (1) on: the character wore two
pairs of trousers. The update shows each garment's type in `list_clothes` from 5.20 (`ba04848`); a clothing load's
change report reads the types in the same command as the load, names a swap's type ("both are LowerUnderwear"), and has
a CHECK line for a garment typed as underwear that was not loaded from an Underwear folder (`ce71a61`);
`open_cloth_layer_settings` opens the panel where the user fixes a type (`a67ec41`, V-22).
Task 18: after `load_asset` of CC4 Kevin.ccAvatar (11.1 s), `list_clothes` listed "- Boxers (ID: ..., type:
LowerUnderwear)". `load_asset` of `US_Army_Uniform_Pants.ccCloth` (13.2 s) reported exactly "CHECK Pants is typed
LowerUnderwear in CC5, but it was loaded from the Pants folder: it replaces underwear instead of being worn over it. Fix
its type in Window > Cloth Layer Settings (open_cloth_layer_settings)." and "CHECK removed Boxers (clothing): CC5 swapped
it out for this item (both are LowerUnderwear)". So `GetClotheType` reads the right type in the same command as
`LoadFile`, while CC5 goes on loading after it returns.

**V-16: `RICloth.SetClotheType`** · new
It accepts every value and returns Success, but only Upper (0), Shoes (2) and Gloves (3) stick; everything else becomes
Upper. Nothing in the plugin calls it (a test checks that no plugin file does), and the type is set by the user in
Window > Cloth Layer Settings.

**V-17: worn-accessory visibility** · new
`RScene.Hide`/`Show`, which `set_item_visible` uses, is read back correctly by `RIAccessory.IsVisible(time)`, which 5.2's
RLPy has and the CC5.1 reference does not list (that reference also lacks calls CC5.1 had, V-23, so whether 5.13 has it
is not known). `RIAccessory.SetVisible(time, bool)` returns Success and changes nothing `IsVisible` reads, so it is never
called. `set_item_visible` already read back any object that has `IsVisible`; the update pins that and words it: CC5
confirms props and, on CC5 5.2, accessories, while worn clothing, hair, lights and the camera cannot be read back
(`5f8f02a`, `cbf3a34`; Flight 01's F-24 note). Those commits said "accessories (from CC5 5.2)", which the docs review
changed to "on CC5 5.2", since whether 5.13 has the call is not known.
Task 18 (ruling R22): `set_item_visible` on the worn hat Hat_1 replied "hidden (CC5 confirms)", then "visible (CC5
confirms)", and the captures agreed.

**V-18: skin-weight transfer** · new
Design check: `RIAccessory.TransferSkinWeight("Default")` turned a worn accessory (Hat_Brown) into a skinned garment,
which then read type 0 (Upper). One undo took it back. No dialog came.
Probe before Task 13: `TransferSkinWeight` returned Success for every template name tried, also "NoSuchTemplate"; the hat
became clothing each time, and one undo restored it. "Gloves" typed it 3 and "Shoes" 2; "Default", "Dress", "Cloak",
"Other", "Cloth", "Hat" and "NoSuchTemplate" all typed it 0 (Upper).
Ruling R9: CC5 does not check the name, so `transfer_skin_weights` accepts only the templates with a visible, checkable
effect, `VERIFIED_TEMPLATES` = Default, Gloves and Shoes; Dress, Cloak and Other cannot be told apart from an invalid
name. `RICloth.TransferSkinWeight` on a worn garment was not run live (`0311291`).
Task 18: the hat `Hat_Brown.ccAcc` is worn as Hat_1, and `item_name` "Hat_Brown" gave "Item not found: Hat_Brown. Worn
now: Hat_1, Pants." With "Hat_1" and Default (9.3 s) the reply was "Skin weights were transferred ... It is listed as
clothing, type Upper." with the Upper note, and `list_clothes` listed Hat_1 as Upper. A capture showed the hat drawn
normally, with no `ObjectModified` call, and one undo put Hat_1 back as an accessory. With `open_window` the menu-bar
walk found `qtSkinWeightTemplateAction` (Transfer Skin Weights); the tool selected Hat_1 and triggered it, no modal
dialog came, and Chad saw a CC5 window or panel open and closed it without applying. A worn garment was not tried in
Task 18; it was after the final review (V-30), which changed how the tool reads the item back (ruling R32).

**V-19: ActorMIXER 1.1** · changed
The window "Create Mixer Assets" is a plain QWidget (objectName `CreateMixerSliderDlg`), not modal, so the queue guard
and `get_dialog` do not see it; ActorMIXER 1.0's was modal. Its controls, found by objectName:
- Morph Name `qtSliderNameLineEdit` ("Maximum 30 Characters"); Set Path `qtSliderPathLineEdit` ("Path1/Path2"); Under
  parts folder `qtUseUnderPartFolderCheckBox`, checked by default.
- Generate Mixer Sliders `qtPartGroupBoxWidget`: not checkable, always on.
- Head: `qtEyeCheckBox`, `qtBrowCheckBox` (Forehead), `qtChinCheckBox`, `qtMouthCheckBox`, `qtEarCheckBox`,
  `qtNoseCheckBox` and `qtHeadAdjustCheckBox` (Head Shape), all checked by default.
- Body: `qtBodyShapeCheckBox` ("Body Shape") and `qtBodyAdjustCheckBox` ("Body Ratio"), both checked by default. The 1.0
  controls the old code set, `qtUserBodyAdjustCheckBox` and `qtTorsoCheckBox`, no longer exist.
- Save Mixer Presets `qtSavePresetGroupBox`, checkable and checked by default: Body, Head Parts, Head, Character
  (`qtFullBodyPresetCheckBox`) and Body Parts (`qtBodyPartsPresetCheckBox`, now checked by default).
- Save Avatar Presets `qtSaveAvatarPresetGroupBox`, checkable and unchecked by default: Full Body Morph, Head Morph &
  Skin, Body Morph, Full Body Morph & Skin and Head Morph, all disabled until the group is checked.
- `qtCreatePushButton`, disabled until a name is typed (`setText('ZZ_MCP_Test52')` on the name field enabled it), and
  `qtCancelPushButton`.

One create with the defaults and a new name (Chad allowed one real test create) wrote 12 files
`Reallusion Custom\ActorMIXER\<Part>\<name>_<Part>.ccMixerPreset`, for Body, Body Ratio, Body Shape, Character, Head,
Head Shape, Eyes, Forehead, Chin, Mouth, Ears and Nose, and 12 files
`Reallusion Custom\Actor\Avatar Control\<yyyy-mm-dd-hh-mm-ss>_<name lowercased>_<part>.ccCustomSlider`. Progress windows
came first ("Validating Mixer Slider Settings...", "Loading stream ..."); the window then closed by itself. A second
create with the same name asked, in a window titled "Character Creator 5", "A MIXER Preset with the same name already
exists in the target location. Do you want to overwrite it?", buttons Yes and No. No does not cancel: it saved another
full set as `<name>_0`. The 48 files were moved out of the library afterwards.
Probe before Task 11 (ruling R5): `trigger()` of `qtCreateMixerSliderAction`, called directly, returned in 0.75 s with
`CreateMixerSliderDlg` already visible (no `processEvents` needed), not modal, with the 1.1 controls; Cancel closed it.
The update drives the 1.1 window in one synchronous job and never answers the overwrite question (`d904183`,
`06a2059`).
Task 18 (with Chad's go-ahead): a dry run took 1.4 s: the window was filled in with the 1.1 defaults and cancelled, and
no dialog was left after it, so Cancel after field edits asks nothing. A real create named ZZ_MCP_Test52b replied "24
files written" after 30 s: 12 `.ccMixerPreset` under `ActorMIXER/<Part>` and 12 `.ccCustomSlider` under `Actor/Avatar
Control`. So Create's `click()` returns only when the create is done (ruling R5). Its progress windows read as progress
(V-25). A repeat with the same name stopped in the overwrite question ("Character Creator 5": "A MIXER Preset ... Do
you want to overwrite it?", Yes and No) with `MIXER_OVERWRITE_RULE`, and the tool clicked nothing. Chad picked Yes,
`answer_cc5_dialog` clicked it, and `job_status` gave "Finished (create_actor_mixer): Created mixer assets for
ZZ_MCP_Test52b: 24 files written": the 12 presets were written again over the first ones, and 12 new sliders under new
timestamps beside the first 12, so the test made 36 files in all. All 36 were moved out of the library (to
`.omc/mixer-test-files-20261031`, untracked). Not checked: where Save Avatar Presets writes (the group is off by default
and was not turned on), and whether the default morph name is cut at 30 characters.
The whole-branch review found that a Create Mixer Assets window the user had opened in CC5 before the call would be
filled in and then cancelled (or Created): the window is not modal, so neither the queue guard nor `get_cc5_dialog`
sees it. `create_actor_mixer` now refuses while that window is open ("Create Mixer Assets is already open in CC5: ask
the user to finish or close it there, then try again. Nothing was changed.", `MIXER_ALREADY_OPEN`), and with Save
Avatar Presets on it notes that those files are not listed (`MIXER_AVATAR_PRESETS_NOTE`) (`4a05784`). Neither ran live.

### New in 5.2

**V-20: CC5's store search** · new
Design check: `RApplication.SetSearchContext(General, Marketplace, Item)`, `ExecuteSearchByText("cowboy hat")` and
`WaitForSearchFinish(10000)` took 2.6 s and found 2,577 hits, 25 per page. Each snapshot entry has `strDisplayName`,
`strContentID`, `bIsInstalled`, `bIsPurchased`, `bIsPack`, `bIsContentTriable` and `strThumbnailUrl`, but no price and no
store URL. The AI Studio main tab is a different catalog (iClone motions, creatures). 5.2's RLPy.py gives
`SetSearchContext` the main tab AIStudio by default, so the Marketplace tab must be passed.
Probe before Task 17: a new query finished in 1.2-1.4 s (the wait returned True) with 25 hits in the snapshot
("leather jacket": 2,303 hits in 93 pages; "leather boots": 2,503 in 101). The same query again did not search again:
the wait returned False after the full 10 s, and the snapshot was unchanged. `SetSearchPage(n)` changed `nPage`, but no
change of hits could be shown. A leftover state from earlier read a page size of 50. The search also shows CC5's
Smart Search dock (OnlineContentExploreV2).
Ruling R11: `search_store` lists the first page only, with the total, page count and page size, and takes no page.
Rulings R25 and R26 build on the repeat-query finding: the plugin keeps its last search (the words, mode and tab; the
snapshot's identity, its total and first 5 content IDs, or none when that search did not finish; whether its hits were
held), so the same words read what CC5 holds instead of waiting 10 s for a search CC5 will not run, and such hits are
marked held. Ruling R7 refused the Smart mode and image search, which may need a login or AI Points, until one Smart
search with Chad's go-ahead in Task 18 (`1b4f067`, `d2baf95`).
Task 18: "cowboy hat" found 2,577 hits in 104 pages of 25 in about 2 s, the session's first search, and the same words
at once again reused the snapshot (1 s, no 10 s wait). The same words on the Pack tab were a new search (2,463 pack
hits), and so was "Cowboy  Hat", in another case and spacing (2 s). A new search starts at `nPage` 0, which the reply
calls the first page. An installed hit carries its path ("Punk Leather Jacket.ccCloth ... installed:
.../Templates/Cloth/Coats/CC3/..."), but that purchased hit was also marked "trial": CC5 flags it triable too
(`bIsContentTriable` stays True), so a purchased hit is never marked trial now (`06c863c`). A capture right after a
search took 0.47 s (V-05). Ruling R26's held case, live: Chad searched "cowboy boots" in CC5's Smart Search panel, then
`search_store("cowboy boots")` gave `STORE_TIMEOUT` after 10.1 s, and the next call returned the 2,723 hits CC5 held,
marked held, in 1.0 s. Whether `WaitForSearchFinish` pumps Qt events was not checked.
Smart mode (ruling R29): with Chad's go-ahead, two Smart text searches ran: "red cowboy hat with a feather" (6,874 hits
in 1.84 s) and "weathered brown leather cowboy boots" (7,413 hits in 1.68 s). Neither showed a login or AI Points prompt
or any dialog, and an `REventCallback` with `OnRefreshAccountPoints` and `OnRefreshDAPoints`, registered during the
second, recorded no event in the 20 s after it, nor when the AI Mesh windows were opened. Chad cannot see a points
balance. His decision ("Measure first", and enable it if nothing drops): Smart text search is enabled (`06c863c`), and
the reply names Smart mode (`7a45898`); image search stays refused ("Image search is not enabled (it may need a login or
AI Points)."). That a Smart search costs nothing was not proven. After the second install, "denim jacket" found 1,341
hits in General mode and 7,572 in Smart mode (2 s), so the mode is part of CC5's same-search check too, and the reply's
head read "CC5's Smart Marketplace search"; "leather jacket" listed "Punk Leather Jacket.ccCloth ... - purchased,
installed: ..." with no "trial".

**V-21: RMeshTool** · new
Design check: `InspectObjUv` on a CC5 OBJ export worked (17,683 faces, complete UVs); `ComputeMeshInfo` on the same
multi-object OBJ returned Failure at once.
Probe before Task 16: `ComputeMeshInfo` and `RunBasicRepair` failed on OBJs with quads (a cube with quads, and CC5's own
multi-object export) and worked on a triangulated OBJ (a cube: 8 vertices, 12 faces, 18 edges, two-manifold, complete
UVs). `InspectObjUv` worked on both. `RunFixNonManifoldPoly` worked on quads, but its output had lost all UVs and the
vertex order. `RunBasicRepair`'s output had also lost the UVs and the vertex order, and it had flipped all 12 faces; its
report JSON held merged_vertices, removed_degenerate_faces, connected_component_count, flipped_components and
flipped_faces. `Uvatlas` worked on quads and kept the vertex count and order, writing new `vt` and `vn` lines. A new
`RUvatlasOption` holds Quality 1, MaxStretch 0.16667, GutterWidth 4.0, Width and Height 2048 and PreservePolygons True.
5.2's RLPy.py rebinds `RMeshTool.ComputeMeshInfo`, `InspectObjUv` and `PrecheckBakeTexture` to return a plain tuple
`(RStatus, result)`.
Ruling R10: `mesh_info` reads the UVs from the file and the counts from a copy with each polygon split into triangles
(counts labelled as triangles); `repair_obj` runs the basic repair on such a copy and the non-manifold fix on the file
as it is, and every repair reply says what the output loses (the UVs, the vertex order) and that it cannot come back
through `replace_mesh_from_obj`; `uv_unwrap_obj` uses Uvatlas. Ruling R23: `uv_unwrap_obj` sets only the options given,
so CC5's own values above apply to the rest, and `quality` goes by name, never by number (`4791651`, `4158806`).
Task 18, on CC5's own multi-object export `live.obj` (6 groups, 18,135 vertices, 17,683 quad faces): `mesh_info` took
1.0 s (UVs complete, 35,366 triangles, two-manifold), so `ComputeMeshInfo` takes the triangulated copy; a broken OBJ gave
"Not read: the counts (... CC5 reported an error status)", not zero counts. `repair_obj` basic took 1.0 s; its report:
62 vertices merged, 4 degenerate faces removed, 54 components, 6 components and 872 faces flipped; the output had 18,073
vertices. `repair_obj` non_manifold took 1.0 s and wrote a report too (0 removed, 0 split, the counts unchanged). Both
outputs had lost every `vt`, `vn`, `g` and `usemtl` line and the vertex order (checked on the files). The replies named
the UVs, the vertex order and, for basic, the materials, but not the lost `g` groups (for non_manifold not the `usemtl`
lines either), which `replace_mesh_from_obj` finds a mesh by, so the notes and the description now name all of them
(`06c863c`, `7a45898`). After the second install the basic reply named the lost `g` groups, UVs and normals, the vertex
order, the merged vertices and the flipped faces, and a repair to an `out_path` that exists gave "... already exists:
choose a new file name; nothing was written." `uv_unwrap_obj` took 11.2 s on the whole character. CC5's own quality read
back 1, which is `EUvatlasQuality_Fast` (the reply named it "quality 1 (fast)"), and Uvatlas kept the 6 `g` group names,
the vertex count and order and the `mtllib` and `usemtl` lines, so `replace_mesh_from_obj` finds each mesh in its output.
Whether CC5 then uses the new UVs after a replace was not checked.

**V-22: the new windows** · new
New menu commands: `qtAiMeshMenuDlgAction` (Create > AI Mesh > AI Mesh Generator), `qtAiMeshTaskListAction` (AI Mesh Task
Queue), `qtBodyWrapAction` (Create > Wrap into CC5 HD Actor), `qtSkinWeightTemplateAction` (Modify > Transfer Skin
Weights), `qtClothSkinWeightEditorAction` (Modify > Skin Weights), `qtQuadRemesherAction`,
`qtAiMeshPolygonReductionAction`, `qtAllClothLevelAction` (Window > Cloth Layer Settings), and `qtDeepSearchAction` /
`qtGeneralSearchAction` (Plugins > Smart Search).
Probe before Tasks 14 and 15: `qtAllClothLevelAction` is a checkable command that toggles a dock named "Cloth Layer
Settings" (objectName `:/plugin/ICClothFitting/AllClothLevel.ui`) beside the viewport, not modal.
`qtAiMeshMenuDlgAction` shows the dock "AI Mesh Generator" (`:/plugin/ICAiMesh/ICAiMeshDlg.ui`); it was already
visible, so the trigger opened nothing new; not modal. `qtAiMeshTaskListAction` opens a non-modal QML window "Task Queue"
(`IC::CAiMeshQmlTaskListDlg`, objectName TaskList) with no QPushButtons. None is modal, so `get_cc5_dialog` never sees
them and `answer_cc5_dialog` cannot click in them. The probes found these three by walking the menu bar.
Ruling R12: no plugin change for a modal AI Mesh window is needed. The generator's reply says it "opened (or brought up)"
the panel, and the queue's that it opened the window; `open_cloth_layer_settings` checks `isChecked()` first and does
not trigger an open panel's command, since that would close it (`a67ec41`, `913727d`).
Task 18: the menu-bar walk (`_find_menu_action`) also found `qtSkinWeightTemplateAction`, which `transfer_skin_weights`'
`open_window` triggers, and its window or panel was not modal (V-18), so no `findChildren(QAction)` fallback is needed.
`open_cloth_layer_settings` opened the panel; a second call said it is already open and did not trigger the command;
after Chad closed the panel by its X, a third call opened it again, so closing the dock unchecks the command.
`open_ai_mesh_generator`, called twice, left the panel open: its command does not toggle. The window CC5 shows after a
generation is modal (V-27), but it is not one a tool opens.
After the whole-branch review, `trigger_menu_action` leaves a checked command alone for every caller, as
`open_cloth_layer_settings` already did, and the menu walk skips an entry it cannot read, so one bad entry hides no
other command (`4a05784`, tests only). Only the Cloth Layer Settings command was seen to toggle its panel shut (A10),
the generator's was seen not to toggle (A8), and whether the Task Queue and Transfer Skin Weights commands toggle was
not recorded, so the helper leaves a checked command alone in case it is such a toggle; it suits commands that open a
window or panel, not a checkable option, which it would never switch off. `open_ai_mesh_generator` and
`transfer_skin_weights`' `open_window` replied that the window or panel was already open and that running the command
again would close it; after the last review they say the command is checked and was not run again in case it is a
toggle whose window or panel is open, and `open_cloth_layer_settings` passes on the helper's `already_open` too
(`505afb5`, tests only).

**V-23: RLPy** · new
5.2's `Bin64/RLPy.py` has every row the CC5.1 reference (commit `9f0f6d3`) listed. Regenerated in the same format by
`scripts/gen_rlpy_reference.py` (`489f4c7`), docs/rlpy-api-reference.md now names CC5 5.20.2228 and counts 227 classes,
1,242 constants and 323 functions. 262 rows are marked new since CC5.1: 31 contents entries (12 enum groups, 18
classes, the RMeshTool function group), 46 enum rows, 8 non-enum rows, 2 vector types, 139 methods and 36 functions.
Eight rows changed: `REventCallback.OnRefreshDAPoints`, `RFileIO.SaveProject`, `RGlobal.RemoveAllAnimations`,
`RIMotionDirectorManager.RemoveTriggeredByAnimation` and `RUi.CreateRDockWidget`, three of them also as global functions.
The plugin calls none of the changed ones.
A mark says only that the CC5.1 reference does not list the row (or lists it otherwise), never in which release the row
came: that reference also lacks calls CC5.1 had, such as `ECameraLocationType` and `RICamera.SetCameraLocation`, which
`frame_camera` ran live on CC5 5.10.1723 (`05fb303`) and on 5.13 (F-45). The first legend said a marked row came after
CC5.1; after the Task 19 review it says neither mark dates the row.

### Found in Task 18 (2026-10-31)

**V-24: an FBX export after `apply_pose` with a motion file** · new
`apply_pose` with `Breathe_1.rlMotion`, then `export_fbx` with `export_motion` true and no `motion_range`, wrote a take
one frame long (LocalStop 769,769,300 ticks, 1/60 s), which `readFbxAnimation` reads as static: `apply_pose` leaves the
project timeline that short (F-82: it sets the project length and the end time to 0), and the export's default range
is all of it. With `motion_range` [0, 60] the take was 61 frames (46,955,927,300 ticks) and read as animated. So an
export of a motion applied with `apply_pose` needs `motion_range`; README.md and CLAUDE.md say so.
`_one_frame_timeline_for_export` lengthens only a mesh-only export's timeline, and leaves an export with motion alone.

**V-25: progress windows** · unchanged
While `box_01.fbx` imported after its question was answered (V-13), a modal progress window titled "Character Creator
5" showed for about 18 s; the bridge did not record it as a question (no waiting job), and `/dialog` reads stalled for
about 14 s while the import held CC5's main thread. During the real ActorMIXER create, its progress windows (Please
wait, Converting data, Validating Mixer Slider Settings, Creating Mixer Sliders, Loading stream) all read
`progress: true` with no waiting job, so `get_cc5_dialog` says CC5 is busy, never that a window is to be closed.

**V-26: where the AI Mesh Generator saves** · new
Before a generation `list_ai_meshes` gave an empty list and named the manual's two folders. Chad then ran one
generation himself (his AI Points; ruling R7), and `list_ai_meshes` listed "20261031083922_Chad (type Character)" from
`Props/AI Mesh/Character/20261031083922_Chad/` with its `Chad.iprop`, `.fbx`, `.glb` and `AI Mesh.json`: the manual's
layout. The folder also held `Chad.json` (export settings), a `Chad.fbm` texture folder, `InputData/Dataset` (Front,
Back, Left and Right PNGs) and `InputData/Source` (the source images and an FBX), which the tool does not list.
`Media/Texture/AI Mesh` did not exist, so no concept image was listed; the input images in `InputData` could be listed
later. The generation loaded as the prop "Chad".

**V-27: the Rigging Options window** · new
After the generation, CC5 asked in a modal window titled "Rigging Options": "Complete Generation. Please choose the
following option / Rigging Options". Its options, Body Wrap, AccuRIG and Load in Viewport (No Rigging), are radio
buttons, and its only push button is Apply. Its text was read and it is no progress window, so the bridge reported it
as a question that `answer_cc5_dialog` could answer by clicking Apply, against the rule that no tool clicks in an AI Mesh
window. Chad was advised to pick Load in Viewport (No Rigging) and click Apply himself.
Ruling R28 (`06c863c`, `7a45898`): the window is the user's choice, made in CC5. server.py matches it by its title
(`_USER_ONLY_TITLES`, case-folded; `USER_ONLY_TITLES` in src/tools/dialog.ts, compared by a test). `answer_dialog`
refuses it; the queue guard and a waiting command's text name it as CC5's AI Mesh Generator choice, which the user makes
in Character Creator 5; `formatDialog` words it the same for `get_cc5_dialog`, `check_cc5_connection` and the open-dialog
checks; `answer_cc5_dialog` first reads the open dialog (at most 3 s) and refuses it itself when that read finds the
window, while a read that fails or finds another window leaves the click to the plugin, so a plugin older than R28 can
still get it; and a recipe or batch stopped in it asks the user to make the choice in CC5. It is a server.py change,
installed with the second install and restart. Only tests have checked the refusal and the words: showing them live
needs a new generation, which spends AI Points.

**V-28: cloth conform values** · new
Step 8 (design W5d), on Slim Jeans worn by CC4 Kevin (type Lower; `IsClothConformingEnable()` True):
`RICloth.GetClothConformValue(name)` read a value for exactly five names, IncreaseSize 0.0, Iteration 1.0, Margin 0.1,
Smooth 0.0 and SubdivisionLevel 2.0, and -1.0 for every other name tried: an unknown one ("NoSuchSetting"), every name
with spaces (the plan's "Increase Size", "Subdivision Level" and the like), and others such as CloseFitting, names
starting Shrink and TuckIn, Range and Offset. So -1 is what CC5 reads for a name it does not know.
`SetClothConformValue("IncreaseSize", 3.0)` with `CalculateCollision()` made the jeans visibly looser in a capture, and
0.0 put the capture back. `BeginAction("Conform Cloth")` around the sets and the recalculation was one undo step: one
undo restored IncreaseSize 0.0, Margin 0.1 and the shape. Only IncreaseSize was seen to change the fit.
So `conform_cloth` was built (`8b6ae05`, `7a45898`): it sends only those five names (`VERIFIED_CONFORM_NAMES`), each a
finite number, refuses accessories, hair, an ambiguous name and a garment whose conforming is not on, and reads all five
back; a value read back other than the one sent gets a WARNING note, and so does a setting sent that read -1 before the
change. After the second install, `{IncreaseSize: 3}` on Slim Jeans replied "CC5 set the cloth conform values ... in
one undo step ...: - IncreaseSize: 0 -> 3" in 77 ms, a capture showed the jeans loose, and undo restored them;
`{Margin: 0.1}`, the value it had, replied that CC5 kept every value sent and nothing changed; on Hat_1, an accessory:
"Cloth conform works on clothing only ... Nothing was changed."
The whole-branch review found that the tool sent any finite number, while Iteration and SubdivisionLevel are counts
that scale CC5's recalculation on its main thread. Each value must now lie in the range of CC5's own control for it
(V-29, ruling R31).

### Found after the final review (2026-10-31)

**V-29: CC5's own cloth conform controls** · new
A read-only Qt probe read the ranges of CC5's own conform controls in `qtClothFittingWidget` and
`qtCollisionSettingsGroupBox`, and set nothing: "Increase Size" (`qtDoubleSpinBox`) 0.0-5.0, with 2 decimals;
`qtCollisionMarginDoubleSpinBoxEx` 0.0-3.0; `qtCollisionIterationSpinBoxEx` 0-3; `qtCollisionDensitySpinboxEx`
(Subdivision Level) 0-3; `qtSmoothIterationSpinBoxEx` and `qtTaubinSmoothIterationSpinBoxEx` 0-5.
Ruling R31: `conform_cloth` takes each value only in the range of CC5's own control for it (`CONFORM_BOUNDS` in
cc5_scene.py, the same in the tool's schema): IncreaseSize 0-5, Margin 0-3, Iteration 0-3, SubdivisionLevel 0-3 and
Smooth 0-5, the last three whole numbers. Any other value is refused before CC5 is asked anything ("Iteration must be a
whole number from 0 to 3, the range of CC5's own conform control for it, not 1000. Nothing was changed.") (`4a05784`).
The refusal is covered by tests only.

**V-30: a worn garment's skin-weight transfer** · new
Task 18's addition A7, run through `transfer_skin_weights` on the worn Slim Jeans with the Gloves template:
`RICloth.TransferSkinWeight` worked. CC5 renamed the garment from "Slim Jeans" to "Slim_Jeans", with the same ID
(3270511805952), and typed it Gloves; one undo put back both the name and its type, Lower. The tool then looked for a
garment named "Slim Jeans", found none and warned so, but its reply's first line still said the item was listed as
clothing.
Ruling R32: `transfer_skin_weights` keeps worn garments, now checked live. It reads the item back by the ID it had
before the call, among the character's clothes and then its accessories (when no item has that ID, the one garment with
the old name), names CC5's new name ("It is listed as clothing, renamed by CC5 to Slim_Jeans, type Gloves."), and says
where CC5 lists the item only when it read that: otherwise "CC5 reported success for <item> (template <template>), but
where CC5 lists it now was not confirmed." (`4a05784`).
The last review found that a garment was clothing before the call too, so "listed as clothing" shows no transfer for
it, while the reply still began "Skin weights were transferred" on CC5's Success alone, which CC5 gives for any template
name (R9). The plugin now also returns a garment's name and cloth type from before the call, and the reply says the
weights were transferred only when CC5 renamed the garment or typed it otherwise; else "CC5 reported success for <item>
(template <template>); it is listed as clothing, type <type>." The WARNING for a read-back that found no item by its ID
and not exactly one garment with the old name now counts them ("2 garments named <item>"), where it said the character
wore none (`505afb5`). Live check pending: neither the read-back by ID nor these replies have run live, and whether a
hat keeps its ID when it becomes a garment was not recorded.

## Not re-tested on CC5 5.2

Chad put these off (2026-10-30, the design's "Not now"), so the 5.13 switches and guards stay as they are:
- `headshot_from_photo`: switched off, since it crashed CC5 5.13.
- `import_fbx` with kind `character`: switched off, since it crashed CC5 5.13.
- The F-92 delete crash: deleting a character while one of its worn items with its own shaping morphs is selected. (In
  Task 18 an ordinary `delete_avatar`, with an imported prop selected, cleared the selection first and deleted the
  character.)
- The crash-recovery prompt's text: `answer_dialog`'s refusal and the `CC5_RECOVERY_ANSWER` auto-answer match "Unsaved
  project data found" (`_RECOVERY_PROMPT` in server.py), CC5 5.13's text.

## Rulings cited in the code and docs

The update's rulings were made in its working ledger, which is not in the repo; the code, its tests and these docs
cite some by number. Each one cited is here, with the findings it rests on where there are any:

- **R1, R14** (V-03): the plugin reads CC5's version on its main thread when the bridge starts and keeps it; the HTTP
  threads only read that copy. R14 replaced R1's "never read again once unknown": `needs_cc5_52` reads an unknown
  version once more before it refuses, and a read that fails keeps a version already known.
- **R3**: every tool added for CC5 5.2 answers a plugin installed before it (a 404, or "Action cannot run as a job")
  with the reinstall text, `missingActionText`, and each tool file has a test for it.
- **R5** (V-19): the ActorMIXER 1.1 window is visible when `trigger()` returns, so the driver runs synchronously;
  Task 18's create showed that Create's click is synchronous too.
- **R6** (V-18 to V-22): the probes before Tasks 11 and 13-17 ran on a dev-mode scratch session through the cc5 MCP
  `exec_python` tool, with raw RLPy and Qt calls, since the new plugin code was not installed yet.
- **R7** (V-20, V-22, V-26): what needs Chad mid-plan moves to Task 18: one Smart store search (Smart and image search
  ship refused) and one AI generation for `list_ai_meshes` (which ships with the manual's folder layout). Task 18 ran
  both.
- **R9** (V-18): `VERIFIED_TEMPLATES` = Default, Gloves, Shoes.
- **R10** (V-21): the OBJ tools as shipped: triangulated copies for the count and the basic repair, and replies that
  state what a repair loses.
- **R11** (V-20): `search_store` lists the first page only.
- **R12** (V-22): no modal window among those the new tools open, so no plugin change for one; the generator "opened (or
  brought up)" the panel; `open_cloth_layer_settings` leaves a checked command alone, as its command toggles the panel
  (after the final review, `trigger_menu_action` does so for every command it runs, in case it is such a toggle: live,
  only that command was seen to toggle, A10, and the generator's was seen not to, A8). Task 18 then met the modal
  Rigging Options window CC5 shows after a generation (V-27), which led to R28.
- **R16** (V-13): after `import_fbx`'s one click in a job, a later poll of that job reads the live dialog, as the job's
  record can lag behind the click: it never clicks again, and stops with a note when CC5 asks again or the click failed.
- **R17** (V-13): a stop after the wait's own click names the question answered by its button: Convert All, the FBX
  Import Settings question; any other button, Replace / Material Only.
- **R18** (V-13): `readFbxAnimation` keeps the misreads of damaged files that Task 4's review named (an end offset moved
  to another record's end can hide a take); of its two cheap closes, an Objects record that holds no list of records
  reads unknown (`fb71050`, which applies the same rule to FBXHeaderExtension, beyond R18), and the AnimationStack
  count is not checked against Definitions.
- **R20** (V-13): no server.py change for the job's record after `import_fbx`'s own click; Task 18 saw the record drop
  the question within 0.12 s.
- **R22** (V-17): the read-back sentence names accessories (from CC5 5.2), props, and what cannot be read back; Task 18
  saw a worn hat read back through the tool. The docs review reworded "from CC5 5.2" to "on CC5 5.2", as whether 5.13
  has the call is not known.
- **R23** (V-21): `uv_unwrap_obj` sets only the options given; CC5's own values apply to the rest.
- **R24** (V-21): the OBJ tools' review minors fixed at once: the notes say a basic repair's output has no materials,
  the triangulation reads comments and continued lines, an existing `out_path` is refused, and each folder or option
  object that cannot be made gets a worded failure (`repair_obj`'s temporary folder from `4a05784`).
- **R25, R26** (V-20): `search_store` keeps its last search's key, snapshot identity and held flag, and reads what CC5
  holds for words CC5 will not search again; Task 18 saw the held case live.
- **R28** (V-27): `answer_dialog` refuses CC5's AI Mesh "Rigging Options" window, and every text names it as the user's
  choice in CC5.
- **R29** (V-20): Smart text search is enabled and image search stays refused; that a Smart search costs nothing was not
  proven.
- **R30** (V-27, V-28): the second Task 18 fix round took that review's minors that change what an agent is told or
  done (m1, m2, m4, m5, m7-m9, m15: the Rigging Options stop advice, the repair description, `conform_cloth`'s undo
  promise and its note on a -1 read, `answer_cc5_dialog`'s own refusal, Smart named), added tests for m10-m14, and
  accepted m3 (the caveat wording) and m6 (R28 matches the title only); comments still cite some of these m-numbers.
- **R31** (V-29): `conform_cloth` takes each value only in the range of CC5's own control for it (`CONFORM_BOUNDS`).
- **R32** (V-30): `transfer_skin_weights` keeps worn garments, reads the item back by its ID and names CC5's new name;
  where it could not confirm the item's group, it claims none.

## Task 18 live checks

Task 18 (2026-10-31) installed the update's plugin, restarted CC5 in dev mode, and ran these checks with Chad. Each
result is in its row. The fixes it led to went in as `06c863c`, `8b6ae05` and `7a45898`, each after `npm test`,
`npm run test:py` and `npm run build`; a second install and restart put them in CC5 for the checks in the last table.

### The plan's Task 18 steps

| # | Check | Result |
|---|-------|--------|
| 1 | Chad saves and closes CC5; `install-plugin.ps1` (Administrator); `$env:CC5_DEV_MODE='1'; scripts/cc5-restart.ps1`. Expected: "Bridge up after Ns", and `/health` shows `cc5_version: [5, 20, 2228]` | PASS: 10 files installed; "Bridge up after 46s"; `/health` `cc5_version` [5, 20, 2228], `/api` edition CC5PIPE |
| 2 | `check_cc5_connection`: its second line reads "CC5 version: 5.20.2228 (edition CC5PIPE)." | PASS: exactly that line |
| 3 | `py -3 -u scripts/live_smoke_test.py`. Expected: 0 FAIL, the import step answers the frame-rate question itself, no STOP line | PASS: 100 PASS / 0 FAIL / 3 SKIP, exit 0; "import_fbx: CC5 asked 'FBX Import Settings'; answered 'Convert All'"; no STOP line |
| 4a | `import_fbx` of the smoke test's `LiveTest.fbx`: it answers Convert All and says so | PASS: "Imported LiveTest.fbx as prop / Answered CC5's Import Settings frame-rate question with Convert All (the FBX has no animation)." in 9.1 s |
| 4b | `import_fbx` of `C:\CC5Test\inputs\box_01.fbx` (a Blender cube, no AnimationStack): Convert All, or no question at all. Record which | The question came, after 1.27 s. It was answered through the bridge's `/dialog/answer`, to time the record (A2); which button is not recorded, but the import went on, which Cancel would have failed, and finished 18.3 s after the click |
| 4c | `import_fbx` of an FBX exported with `export_fbx` (Mesh and Motion) after `apply_pose` with a motion file longer than one frame: the question goes to the user. Record the answer path | PASS, with a finding (V-24): without `motion_range` the export's take was one frame long (static); with `motion_range` [0, 60] it was 61 frames. For that FBX `import_fbx` clicked nothing and replied with the question and `FBX_FPS_RULE`; Chad picked Convert All, `answer_cc5_dialog` clicked it, and `job_status` said "Still running", then "Finished (import_fbx)", `answers` [Convert All] |
| 5a | `list_clothes` on CC4 Kevin shows `type: LowerUnderwear` for the Boxers | PASS: "- Boxers (ID: ..., type: LowerUnderwear)" |
| 5b | Loading `US_Army_Uniform_Pants.ccCloth` gives the underwear CHECK line and the "(both are LowerUnderwear)" swap line | PASS: both lines, word for word (V-15), in 13.2 s |
| 6a | ActorMIXER (ask Chad first): a dry run writes nothing and closes the window | PASS: 1.4 s, filled in with the 1.1 defaults and cancelled; no dialog left |
| 6b | One real create named `ZZ_MCP_Test52b`: the reply lists 24 files | PASS: "24 files written" after 30 s (12 `.ccMixerPreset`, 12 `.ccCustomSlider`) |
| 6c | A same-name repeat: the overwrite question comes back with `MIXER_OVERWRITE_RULE`. Chad picks the button; Yes keeps the test to its own files | PASS: the question with `MIXER_OVERWRITE_RULE`, and nothing clicked. Chad picked Yes: the 12 presets were written again, and 12 new sliders were written under new timestamps |
| 6d | The test files are moved out of `Reallusion Custom` afterwards and listed for Chad | PASS: all 36 moved to `.omc/mixer-test-files-20261031` (untracked); none left in the library |
| 7a | `transfer_skin_weights` (Hat_Brown, template Default), then `undo` | PASS: the hat is worn as Hat_1 ("Hat_Brown" was refused with "Worn now: Hat_1, Pants."); Default (9.3 s): clothing, type Upper, with the Upper note; one undo: an accessory again |
| 7b | `open_cloth_layer_settings`, `open_ai_mesh_generator` (open only; never click inside it), `list_ai_meshes` | PASS: see A8 and A10; `list_ai_meshes` was empty before Chad's generation and listed it afterwards (V-26) |
| 7c | `mesh_info` on an `export_obj` file, then `repair_obj` and `uv_unwrap_obj` | PASS: see A11 and V-21 |
| 7d | `search_store("cowboy hat")`: about 2,577 hits in total, 25 per page | PASS: 2,577 hits in 104 pages of 25, about 2 s |
| 8 | Cloth conform (W5d), one session at most: on Slim Jeans read `GetClothConformValue(name)` for Increase Size, Iteration, Subdivision Level, Margin, Close-fitting, Smooth, Shrink Settings Weight, Range and Tuck-in Blend Range. If a name reads a non-default value and `SetClothConformValue` plus `CalculateCollision` changes the capture, `conform_cloth` is built as its own TDD task; otherwise the names tried and the results are recorded here | Built: IncreaseSize, Iteration, Margin, Smooth and SubdivisionLevel read values and every other name tried -1, names with spaces too; IncreaseSize 3 loosened the jeans, in one undo step, so `conform_cloth` was built (`8b6ae05`; V-28) |

### Added by the update's rulings and reviews

| # | Check | Result |
|---|-------|--------|
| A1 | Hide and show a worn accessory with `set_item_visible`, and compare its "CC5 confirms" with a capture: does `RIAccessory.IsVisible` follow `RScene.Hide` through the tool? | PASS: Hat_1 "hidden (CC5 confirms)", then "visible (CC5 confirms)"; the captures agree |
| A2 | Right after an import's own Convert All click, read `/jobs/status` and `get_cc5_dialog`: does the job's record still show the answered question? If it does, `answer_dialog` drops the job's dialog record after its click (a server.py fix) | PASS: the record dropped the question within 0.12 s of the click, so no fix was needed (R20); after Chad's answer in 4c, `job_status` said "Still running" with no question |
| A3 | Watch for a short window after the click (Flight 01 saw "Updating user interface ...", with no buttons) that would stop the smoke test; if one comes, the smoke test stops only on the same unexpected window over 2-3 polls | PASS: none stopped the smoke test; box_01's progress window (about 18 s) was not recorded as a question (V-25) |
| A4 | Does the menu-bar walk (`_find_menu_action`) find every command the new tools trigger? `qtAllClothLevelAction`, `qtAiMeshMenuDlgAction` and `qtAiMeshTaskListAction` were found live; `qtSkinWeightTemplateAction` (`transfer_skin_weights`' `open_window`) was never looked up. If it is not in the menu bar, add a `findChildren(QAction)` fallback | PASS: it found `qtSkinWeightTemplateAction` too; no fallback needed |
| A5 | During the real ActorMIXER create, its progress windows ("Validating Mixer Slider Settings...", "Loading stream ...") read as progress (`get_cc5_dialog`: CC5 is busy), never as a window to close | PASS: all five (Please wait, Converting data, Validating Mixer Slider Settings, Creating Mixer Sliders, Loading stream) read `progress: true`, with no waiting job |
| A6 | ActorMIXER: (a) does Create's `click()` return only when the create is done (R5)? (b) does Cancel after field edits close the window with no discard question? (c) where does Save Avatar Presets write (one create with the group on; widen the folders the result lists if needed)? (d) is the default morph name cut at 30 characters? | (a) PASS: yes; the reply listed the 24 files. (b) PASS: no discard question. (c) Not checked: the group was not turned on; since `4a05784` a call with it on notes that those files are not listed. (d) Not checked |
| A7 | After `transfer_skin_weights`, does the viewport refresh without `ObjectModified`? Does `RICloth.TransferSkinWeight` work on a worn garment? Is `qtSkinWeightTemplateAction` in the menu bar, and is its window modal? | Viewport: PASS, the hat was drawn normally. Worn garment: not checked in Task 18; checked after the final review (2026-10-31, V-30): it worked, CC5 renamed the garment and typed it by the template, and one undo put both back, but the tool's reply claimed clothing on a name it could not find (ruling R32's fix, and the garment reply of `505afb5`: live check pending). Menu bar: yes. Modal: no; Chad saw a window or panel open and closed it without applying |
| A8 | Trigger `open_ai_mesh_generator` twice: does the dock stay open? (R12's probe found it already visible and recorded no checkable flag; if it toggles, it needs `open_cloth_layer_settings`' `isChecked()` guard.) Confirm the AI Mesh folder layout with Chad's one generation (R7) | PASS: the panel stayed open, so no guard is needed; the layout is the manual's (V-26) |
| A9 | After the user presses Generate, does a modal confirmation appear (`get_cc5_dialog` would see it; the ask-the-user rule covers it)? Check the real folder layout and names against `list_ai_meshes` | Finding: after the generation CC5 asked "Rigging Options" in a modal window that `answer_cc5_dialog` could have answered (V-27; ruling R28). Layout and names: PASS (V-26) |
| A10 | Call `open_cloth_layer_settings` twice, close the dock by its X, and call again: does CC5 uncheck `qtAllClothLevelAction` when the dock is closed by its X? If not, a closed panel reads "already open" | PASS: the second call said "already open" and left it; after the X, the third call said "Opened" |
| A11 | Do `ComputeMeshInfo` and `RunBasicRepair` accept a triangulated copy of CC5's multi-object export? Run times on a full character OBJ. Does `RunFixNonManifoldPoly` write a report? Which `EUvatlasQuality` is the default value 1? Does Uvatlas keep the `g`/`o` group names (which `replace_mesh_from_obj` reads)? Does a failed read show as an error status rather than zero counts? | PASS: both take the triangulated copy; `mesh_info` 1.0 s, both repairs 1.0 s each, `uv_unwrap_obj` 11.2 s; `RunFixNonManifoldPoly` writes a report; value 1 is `EUvatlasQuality_Fast`; Uvatlas kept the 6 `g` names; a broken OBJ gives "Not read: the counts (... CC5 reported an error status)" |
| A12 | `search_store`: the same words on another tab (does CC5 search again?), case and spacing, whether a new search starts on page 1, an installed pack's path, the time of the first search after CC5 starts, and whether `WaitForSearchFinish` pumps events. Do the Smart Search panel's thumbnail loads fire `OnImageAsyncLoadStart` (if so, the F-104 gate would hold a capture up to 20 s after a search)? Start with words other than the probes' last ones ("leather boots") | Another tab: a new search (2,463 Pack hits). Another case and spacing: a new search (2 s). A new search starts at `nPage` 0, the first page. An installed item's path came with its hit (an installed pack was not tried). First search after the restart: about 2 s ("cowboy hat"). `WaitForSearchFinish` and events: not checked. Thumbnails: a capture right after a search took 0.47 s, so they do not hold the gate |

### Also noted for Task 18

| # | Check | Result |
|---|-------|--------|
| B1 | Is the cloth type CC5 gives right when it is read in the same command as `LoadFile` (CC5 goes on loading after `LoadFile` returns, F-104)? | PASS: step 5b's lines came from types read in that command |
| B2 | Chad: a real ActorMIXER create that reports success with `created: false` is not an error reply, since a retry could duplicate files or meet the overwrite question. Confirm | Not checked (no answer from Chad is recorded); the creates reported their files (6b, 6c), so the case did not come up |
| B3 | Copying the changed `cc5_scene.py` and `/reload` registers its new routes without a CC5 restart | Not checked: both installs used `install-plugin.ps1` and a CC5 restart |
| B4 | The user searches some words in CC5's Smart Search panel, then `search_store` runs twice with the same words: the first call gives `STORE_TIMEOUT`, the second the held hits at once | PASS: "cowboy boots": `STORE_TIMEOUT` after 10.1 s, then the 2,723 held hits in 1.0 s |
| B5 | One Smart store search with Chad's go-ahead (R7): stop if CC5 asks for a login or AI Points; Smart mode and image search are offered only if it costs nothing | Two Smart text searches: no prompt and no dialog; a points-event callback, registered during the second, recorded no event; Chad cannot see a balance. Ruling R29: Smart text search enabled, image search still refused; that it costs nothing was not proven (V-20) |
| B6 | An FBX that holds animation curves but no take span reads as static, so `import_fbx` would click Convert All for it: try one such file if one is at hand | Not checked |
| B7 | ActorMIXER 1.0 on CC5 5.2 would block in `trigger()` until the user closes its modal window (Task 11), and the call would then end with "Create Mixer Assets did not open."; `answer_cc5_dialog` refuses that window as ActorMIXER's own, for the user to answer or close in CC5 (`4a05784`) | Not checked: it cannot be run while ActorMIXER 1.1 is installed |
| B8 | Does CC5's OBJ reader accept lines continued with a backslash? `_triangulate_into` joins them for the faces it fans, and a line it does not fan keeps its backslash | Not checked |

### The fixes, checked live again

| # | Check | Result |
|---|-------|--------|
| C1 | After the second install and restart (bridge up after 46 s), `check_cc5_connection` | PASS: "CC5 version: 5.20.2228 (edition CC5PIPE)." |
| C2 | `conform_cloth` on Slim Jeans (a change, and a value as it was) and on Hat_1 | PASS (V-28) |
| C3 | `search_store` in Smart mode, and a purchased hit's marks | PASS: "denim jacket" found 1,341 hits in General mode and 7,572 in Smart mode, with the head "CC5's Smart Marketplace search"; "Punk Leather Jacket.ccCloth ... - purchased, installed: ..." with no "trial" |
| C4 | `repair_obj`'s reply, and a repair to an `out_path` that exists | PASS: the reply names the lost `g` groups, UVs and normals, the vertex order, the merged vertices and the flipped faces; "... already exists: choose a new file name; nothing was written." |
| C5 | R28: `answer_dialog`'s refusal of the Rigging Options window, and `answer_cc5_dialog`'s own check of it | Live check pending: showing them needs a new generation, which spends AI Points; tests cover both |
