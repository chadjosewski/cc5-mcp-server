# CC5 MCP Server

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![MCP SDK](https://img.shields.io/badge/MCP%20SDK-1.29-green.svg)](https://github.com/modelcontextprotocol/sdk)

An MCP (Model Context Protocol) server that lets LLMs like Claude control **Reallusion Character Creator 5** through natural language. Adjust facial features, apply body presets, capture viewport screenshots, load assets, and export FBX files -- all via conversational commands.

This project started from Yuki Tsuruoka's [cc5-mcp-server](https://github.com/mackatwentytsuru/cc5-mcp-server) (v1.1.0, October 2026), released under the MIT license. Chad Josewski added the pipeline tools (Unity export, the Quest budget check, character variants, skin, sculpt and texture round trips), ActorMIXER assets, CC5 dialog handling, bridge jobs and CC5 5.2 support, and most of the current code.

## Architecture

```
┌─────────────┐     stdio      ┌──────────────────┐    HTTP :5101    ┌──────────────────┐     RLPy     ┌─────┐
│  LLM Client │ ◄────────────► │  MCP Server      │ ◄──────────────► │  CC5 Plugin      │ ◄──────────► │ CC5 │
│  (Claude)   │                │  (Node.js / TS)  │                  │  (Python / Qt)   │              │     │
└─────────────┘                └──────────────────┘                  └──────────────────┘              └─────┘
```

The MCP server communicates with Claude via **stdio** transport and forwards commands over **HTTP** to a Python plugin running inside CC5. The plugin executes all RLPy API calls on the main thread via a QTimer-driven command queue, ensuring thread safety.

## Features

### MCP Tools (98)

The MCP server provides 98 tools across 25 modules for controlling CC5. The tables below cover the core tools; the pipeline tools are listed under [New tools](#new-tools):

#### Scene & Avatar Management
| Tool | Description |
|------|-------------|
| `check_cc5_connection` | Verify CC5 is running and the bridge plugin is active, say which CC5 version (and edition) the plugin read, as "CC5 version: 5.20.2228 (edition ...)." (live on CC5 5.2: "CC5 version: 5.20.2228 (edition CC5PIPE)."; an older installed plugin reports none, and the reply says to reinstall it), and report an open dialog or progress window that holds other commands |
| `list_avatars` | List all avatars in the current scene |
| `get_scene_objects` | List all scene objects (avatars, props, lights, cameras) |
| `get_avatar_info` | Get avatar details including all non-zero morph values |
| `create_avatar` | Create a new CC3+ base avatar in the scene |
| `describe_character` | Natural language description of current character appearance |

#### Morph Controls
| Tool | Description |
|------|-------------|
| `search_morphs` | Search morph catalog by keyword. CC5 lists morphs only for a loaded character, so with no match and no character in the scene the reply says so instead of "No morphs found" |
| `adjust_morph` | Adjust a single morph slider (-1.0 to 1.0) |
| `adjust_multiple_morphs` | Batch-adjust multiple morph sliders at once |
| `get_morph_value` | Query the current value of a morph slider |
| `reset_morphs` | Reset all morphs to zero |
| `apply_body_preset` | Apply a body type preset (athletic, muscular, slim, heavy, average) |

#### Content & Assets
| Tool | Description |
|------|-------------|
| `list_clothes` | List the clothing (shoes and socks included) the current avatar wears, by name and ID, and on CC5 5.2 or later each garment's cloth type (Upper, Lower, Shoes, Gloves, Accessory, Coat, UpperUnderwear or LowerUnderwear; CC5 5.13's number meant no garment kind and is not shown); "No clothes are applied." when it wears none, "No avatar in the scene." when the scene has no character |
| `list_hair` | List the hair the current avatar wears; "No hair is applied.", or "No avatar in the scene." when the scene has no character |
| `list_accessories` | List the accessories the current avatar wears; "No accessories are applied.", or "No avatar in the scene." when the scene has no character |
| `remove_scene_item` | Remove clothing, hair, or accessories by name |
| `browse_content` | Browse CC5 content by category (clothing, shoes, accessories, hair, eye presets, poses, makeup, SkinGen, characters, image libraries). The user's own content from CC5's Custom tab (`Reallusion Custom`; `Shared Custom` and `Shared Templates` when they hold content) is listed first, then CC5's templates. In the hair category, the Lite Hair hairstyles (CC5's low-poly mobile versions, in its "Lite Hair ..." folders) come after the others, labelled "Lite Hair: low-poly mobile version, only as a fallback". Finding nothing (also when CC5 resolves no folder for the category) is not an error: the reply suggests `search_content`, then `search_store` first (CC5 5.2 or later: CC5's own Marketplace search) and a web search of the Reallusion store (the agent only suggests store items; the user decides and buys) |
| `load_asset` | Load a CC5 asset file (.iAvatar, .ccm, .iClothes, .rlHair, .ccSkinGenPreset, etc.); character content (.ccEye, .ccCloth, ...) goes to `target`, else the selected character, else the first. Runs as a bridge job: when CC5 asks a question (e.g. Replace / Material Only), the reply shows it with the job id. Every character-content load is compared before and after: CHECK lines name what changed besides what the load was for (an item removed or swapped, the skin colour reset, an overlay gone), Applied lines what it was for (for an eye preset, also its own settings on the eye, such as the cornea's opacity), NOTE lines what CC5 does after it (a SkinGen preset starts a SkinGen session, see Known issues), NOT CHECKED lines what the comparison cannot see (the fit, hair, brows or clothing hidden in the viewport). On CC5 5.2 or later a clothing load (clothing, shoes or gloves) also reads each garment's cloth type: a garment it took off for one of the same type gets "CC5 swapped it out for this item (both are LowerUnderwear)", and a garment typed UpperUnderwear or LowerUnderwear that was not loaded from an Underwear folder gets a CHECK line saying it replaces underwear instead of being worn over it, with the fix: Window > Cloth Layer Settings (`open_cloth_layer_settings`; see Known issues). CC5 reports a material's colour as it was when it last rendered, so a colour or opacity this bridge set since then is compared from the value it set, not from CC5's late read. When CC5 still reports the colour from before the bridge set it, a NOT CHECKED line says that colour was not checked; until the next capture, colour and opacity differences on a character that was in the scene at an `undo` or `redo`, or whose earlier load met such a colour, get such a line too (CC5 may report them late). When the load's CC5 question was answered Cancel with `answer_cc5_dialog`, the reply (and `job_status`'s) says the load was cancelled in CC5, as an error, in a recipe's words (see [CC5 dialogs](#cc5-dialogs)). Before a `.ccProject` load, which replaces the scene, it clears CC5's selection and reads it again: the reply names what it cleared, or warns that the selection stayed set or could not be read (the load runs either way; see Known issues). `CC5_CHANGE_CHECK=0` in CC5's environment switches the comparison off |
| `export_fbx` | Export the current avatar as an FBX file. Mirrors the CC5 "Export FBX" dialog: `target_tool` preset, `export_motion` ("Mesh and Motion"), `sub_d_level` (HD subdivision), `embed_textures`, `fps`, `motion_range`, `texture_size` (`convert_image_format` is refused: CC5 5.13 crashes right after a scripted export with it). A bare filename exports into `D:\CC5Export` (override via `CC5_EXPORT_DIR`). A mesh-only export (`export_motion` false) of a character whose timeline is 0 frames long (after `apply_pose`) runs with a one-frame timeline, restored afterwards, so the FBX's animation take is not empty; if CC5 cannot set the timeline back, the FBX is still right: the replies (also of `export_for_unity`, `export_textures`, `job_status` and a batch) say to set the timeline's length in Character Creator 5, and never count it as an export setting CC5 did not apply. After `apply_pose` with a motion file, pass the motion's `motion_range` (for example `[0, 60]`): live on CC5 5.2, an export with motion and no range held a take one frame long, as `apply_pose` leaves the timeline that short, and `[0, 60]` gave 61 frames |
| `create_actor_mixer` | Generate ActorMIXER 1.1 mixer assets (.ccMixerPreset and .ccCustomSlider files) from the open avatar by filling in the "Create Mixer Assets" window. Needs ActorMIXER 1.1, which comes with CC5 5.2: a CC5 older than 5.2 is refused and nothing changes (ActorMIXER 1.0 on CC5 5.2 was not checked: its modal window would hold the call until the user answers or closes it in CC5). `confirm_create` gates a dry run (false: the window is filled in, then cancelled, and nothing is written) from a real create (true: Create is clicked once). A Create Mixer Assets window that is already open is the user's: the call is refused ("Create Mixer Assets is already open in CC5: ask the user to finish or close it there, then try again. Nothing was changed.") and nothing in it is touched. It runs as a bridge job: the call waits up to `wait_seconds` (default 180), then returns a job id for `job_status`. The reply lists the files that appeared or changed in CC5's ActorMIXER and Actor/Avatar Control folders, so a test set can be removed; when CC5 reports no file written, it says so and never says "Created". When a MIXER preset of that name exists, CC5 asks whether to overwrite it (Yes / No, no Cancel: No keeps the existing presets and saves the new set as `<name>_0`). The tool never answers that question: the reply shows both meanings, and the user answers it with `answer_cc5_dialog` or in CC5. The options follow the 1.1 window: `body_parts` takes `body_shape` and `body_ratio` (the 1.0 names `body` and `torso` are still taken, with a note), `use_parts_folder` and `save_presets.body_parts` are on by default, and `save_avatar_presets` takes its five check boxes; with that group on, the reply notes that its avatar preset files are not listed, since where ActorMIXER saves them was not checked. Live on CC5 5.2 (2026-10-31): a dry run took 1.4 s; a real create returned when it was done, after 30 s, listing 24 files (12 presets, 12 sliders); its progress windows read as CC5 busy; a create with the same name stopped in the overwrite question, and Yes wrote the 12 presets again and 12 new sliders under new timestamps. Not checked: where Save Avatar Presets writes, whether the default morph name (the avatar's name) is cut at 30 characters, and the refusal of a window already open and the Save Avatar Presets note, which came later (tests cover them) |

#### Materials & Colors
| Tool | Description |
|------|-------------|
| `get_material_info` | Get mesh and material names |
| `get_shader_parameters` | Get a material's Digital Human shader parameters (skin roughness, SSS, micronormal, ...), each a list of values, shown to at most 4 decimals without trailing zeros, as `set_shader_parameter` and `set_skin_shader` echo them (CC5 keeps float32, so 0.02 reads back as 0.019999999552965164). Entries that are not settings (CC5 returns no value for them, the shader's padding entries, or values CC5 could not read) are listed apart in a "Left out (not settings)" line |
| `get_diffuse_color` | Get diffuse color of a material. CC5 reports a colour only after it next renders, so a colour this bridge set since then comes from the bridge's own record, with a note saying so. Any other colour is CC5's read; on a character that was in the scene at an `undo` or `redo`, or whose load met a colour CC5 still reported from before the bridge set it, a note says that read may be late: capture, then read again |
| `set_diffuse_color` | Set diffuse color (RGB, 0.0-1.0) |
| `set_eye_color` | Set eye color (convenience shortcut) |
| `set_hair_color` | Set hair color (convenience shortcut) |
| `set_lip_color` | Set lip color (convenience shortcut) |

#### Visibility & Display
| Tool | Description |
|------|-------------|
| `set_item_visible` | Show or hide scene items. CC5 confirms props and, on CC5 5.2, worn accessories (live: a hat hidden, then shown, as the captures showed; whether CC5 5.13 can read an accessory back was not checked): the reply says "CC5 confirms", or warns when CC5 reads the item otherwise. Worn clothing, hair, lights and the camera cannot be read back, and the reply says to check them with `capture_viewport` |

#### Selection
| Tool | Description |
|------|-------------|
| `select_objects` | Select scene items by name (characters, worn items, props, lights, cameras); replace or add to the selection |
| `get_selection` | List what is selected in CC5 |
| `clear_selection` | Deselect everything |

#### CC5 dialogs
| Tool | Description |
|------|-------------|
| `get_cc5_dialog` | Show the dialog CC5 has open (title, question, buttons) and the job waiting on it, or that CC5 is busy with a command's progress window, or a window with no buttons (CC5's Welcome page, an About box) as one to close in Character Creator 5, or a window whose buttons the bridge cannot read (a QML dialog such as CC5's Export FBX) as one to answer or close there, or a window whose text could not be read as one for the user to answer there. After CC5's question "Applying this content will deactivate the current SkinGen session. Would you like to continue?" it adds how to answer it when a command of this server waits in it: for a load the user asked for, OK, saying so. With none waiting, the question may come from the user's own load in CC5, and the reply says to ask the user. In the same way, with a command of this server waiting in it, CC5 5.2's FBX "Import Settings" frame-rate question gets its rule (`import_fbx` answers Convert All itself only for an FBX without animation; otherwise the user chooses), and ActorMIXER 1.1's overwrite question what Yes and No do (the user chooses). CC5 5.2's AI Mesh "Rigging Options" window, which comes after a generation, is named as CC5's AI Mesh Generator choice, which the user makes in Character Creator 5 (pick a rigging option, then Apply) |
| `answer_cc5_dialog` | Click a dialog button by its label; the "Unsaved project data found" prompt only with the button `CC5_RECOVERY_ANSWER` names; a progress window's Cancel is refused (it would abort the running command), and so is a window whose text or buttons the bridge cannot read, and CC5's AI Mesh "Rigging Options" window, the user's choice in Character Creator 5 (the plugin refuses it, and so does the tool itself when its read of the open dialog, at most 3 s, finds that window; a read that fails or finds another window leaves the click to the plugin, so a plugin installed before that refusal, a `server.py` change, can still get it: reinstall the plugin), and so is a modal "Create Mixer Assets" window, ActorMIXER's own, which the user answers or closes in Character Creator 5 (`create_actor_mixer` fills in only ActorMIXER 1.1's window, which is not modal). Its description points to `import_fbx`'s rule for CC5 5.2's FBX frame-rate question (`import_fbx` answers Convert All itself only for an FBX without animation; for any other FBX the user chooses); the tool itself checks no FBX and clicks whichever button it is given. When a recipe or batch stopped on the question, go on with the `continue_after` call its report gives, with the user's button as `layer_answer` for Replace / Material Only (after a Cancel, without `layer_answer`: a Cancel is not carried) |

When a command opens a CC5 dialog (a confirmation, or a choice such as "Replace / Material Only / Cancel"), the call fails within about a second with the question, the buttons and a job id. The command keeps running: answer the dialog with `answer_cc5_dialog`, then read the command's result with `job_status`. When the question is CC5's "Applying this content will deactivate the current SkinGen session. Would you like to continue?", that reply (and `job_status`'s, and the report of a recipe or batch stopped on it) adds how to answer it: for a load the user asked for, OK, saying so. CC5 5.2's FBX "Import Settings" frame-rate question (Convert All / Cancel) is answered Convert All by `import_fbx` itself, only for an FBX without animation, and its reply says so; for any other FBX the call stops on the question like any other, with the rule that the user chooses. ActorMIXER 1.1's overwrite question is never answered by `create_actor_mixer`: its reply says what Yes and No do, and the user chooses. CC5 5.2's AI Mesh "Rigging Options" window, after a generation, is the user's choice and nothing answers it: a command waiting in it, or held behind it, is told to have the user pick a rigging option and click Apply in Character Creator 5, and a recipe or batch stopped in it says so too, with "Ask the user to make the choice in Character Creator 5 first" for a `continue_after` sent while it is open. When the command waits in a window `answer_cc5_dialog` cannot click (one with no buttons, or with buttons the bridge cannot read), the reply says instead to close it, or answer it, in Character Creator 5, and to read the result with `job_status` once it is closed. A recipe (`apply_character_recipe`) or a batch (`batch_generate_variants`) that meets such a question stops there: nothing after it is sent to CC5, and its report gives the question and the call to go on with (`continue_after`); for such a window it says to close (or answer) it in CC5, and a `continue_after` sent while the window is still open replies "Answer or close it first"; for a question whose text could not be read (it may be CC5's crash-recovery prompt) it says to ask the user to answer it in CC5, and `continue_after` replies "Ask the user to answer it in CC5 first". A step that a window kept from running goes on once that window is answered or closed in CC5. It stops the same way when a step's wait ends while CC5 still reports a question for that step (it may be a newer window), and when a carried answer's click failed and CC5 could not be checked for an open dialog: CC5 may still be asking. Replace / Material Only has no standing answer: the user answers the first one in a build (one character built with the `create_character` prompt, or one batch call), and later identical questions in that build are answered with that choice, never in another build. Passed as `layer_answer` with `continue_after`, the user's button answers them for the rest of that recipe call and its continuations, or for the rest of that batch. A Cancel is not carried: after a Cancel, go on with `continue_after` and no `layer_answer`, and the next identical question goes to the user again. A step whose question was answered Cancel with `answer_cc5_dialog` is reported CANCELLED, never OK, and counted apart from the steps that succeeded (a Cancel clicked in CC5 itself is not seen). Its line says CC5 applied nothing only for a load whose before/after comparison ran in full and found nothing; otherwise it says what CC5 still changed, or that CC5 may not have done it (for a recipe's base step, also that the characters in the scene had already been deleted). `job_status` labels any job answered Cancel "Cancelled in CC5" and replies with an error: a load in those same words, an FBX export with a line to check the FBX before using it, any other job with a line that CC5 may not have done what was asked. A recipe, a batch and `check_fit` do not start while CC5 shows a dialog or a progress window: they refuse and send CC5 nothing.

Messages that show a dialog's text (a blocked or waiting command's error, `job_status`, `get_cc5_dialog`, `check_cc5_connection`) replace licence serials and keys with `(serial)`, also a serial shown in a label of its own beside its "Serial Number" label. A window with no buttons (live: SkinGen's About box) is named by its title, else its first line, never its whole text, and CC5's untitled Welcome / What's New page by that name: a command blocked by it fails and asks for it to be closed in Character Creator 5, since no MCP tool can close it, and a command waiting in it gets the same words with its job id. A window whose buttons are QML items the bridge can neither read nor click (live: CC5's Export FBX dialog) is named the same way, to be answered or closed in Character Creator 5. `get_cc5_dialog`, `check_cc5_connection`, and a recipe, batch or `check_fit` that does not start because of such a window word it the same way. A window whose text could not be read is never one to close: it goes to the user to answer in CC5, since it may be the crash-recovery prompt, which stays a question, even when its buttons could not be read. These are plugin `server.py` changes, as are the refusals of the Rigging Options window and of a modal Create Mixer Assets window: re-run `install-plugin.ps1` and restart CC5 to get them.

#### Camera & Lighting
| Tool | Description |
|------|-------------|
| `get_camera_info` | Get camera position and focal length |
| `set_camera_focal_length` | Set camera focal length |
| `get_lights` | List all lights in the scene |
| `set_light_color` | Set light color (RGB) |

#### Expression & Animation
| Tool | Description |
|------|-------------|
| `get_expression_info` | Get available expression groups and sliders |

#### Rendering & Export
| Tool | Description |
|------|-------------|
| `capture_viewport` | Capture a screenshot of the CC5 3D viewport. CC5 records each render as an undo step, which the capture takes back at once; a render made while CC5 was still loading a file's images took the load back with it. So a capture waits until CC5 has finished the previous command: 0.3 s after it, and until CC5 has loaded those images in the background (at most 20 s). If its own undo still changed the scene, it redoes once and the reply says so; while CC5 is still loading images after those 20 s, it leaves its own undo step in place and says so. A failed capture's error includes these warnings (see Known issues) |
| `set_subdivision_level` | Set HD subdivision level (0 = base, 1 = medium, 2 = HD) |

#### Edit & History
| Tool | Description |
|------|-------------|
| `undo` | Undo the last operation (CC5 does not report an undo with nothing left to undo). Live, after an FBX export an undo did not take back a light's intensity change made before the export, and still reported success; morph and skin changes undo normally across exports |
| `redo` | Redo an undone operation; refused when a viewport capture taken after the undo replaced CC5's redo history, but not after a capture whose own redo failed: CC5 then still holds the change to redo |

#### Advanced Features
| Tool | Description |
|------|-------------|
| `exec_python` | Execute Python/RLPy code in CC5 (needs `CC5_DEV_MODE=1` or `CC5_ALLOW_EXEC=1` on the bridge) |
| `export_head_metahuman` | Mesh to MetaHuman head export (File > Export > Export Head); CC5 asks for the output path and gender |
| `bake_skin_textures` | Runs CC5's own skin bake command when it is enabled: a Bake command, else an Apply Skin or Skin Editor command, which opens a panel where the user sets the size and bakes. CC5 has no skin bake API (CC5 5.2's mesh-to-mesh texture bake, `RMeshTool.BakeTexture`, is not one), so the texture size cannot be passed to a Bake command and its result is not checked: check it with captures and `get_cc5_dialog`. CC5 5.13's command is "Bake All Skin Textures" (Character menu), and it was disabled in every state tried; on CC5 5.2 the tool still found only that command, disabled, and did not take QuadRemesher's bake commands. While it is disabled the tool runs nothing, names the disabled command, says that CC5 enables it once the character has SkinGen layers applied in the Appearance Editor, and returns the manual steps and the skin-related commands it looked at (see Known issues). A bake command needs the word skin or SkinGen in its name, so CC5's "Bake All Substance Textures" is not taken. Runs as a bridge job |

#### CC5 5.2 tools

These tools need CC5 5.2 (5.20) or later. On an older CC5, or when the plugin could not read CC5's version, they change nothing and reply "This tool needs Character Creator 5.2 or later (CC5 5.20+); this CC5 reports <version>. Update CC5 in the Reallusion Hub." With a plugin installed before the tool existed, the reply says to reinstall the plugin with `install-plugin.ps1` and restart CC5. Most of what these tools rely on was probed live on CC5 5.2 before they were written (see [docs/testing/cc5-52-findings.md](docs/testing/cc5-52-findings.md)); `list_ai_meshes`' folder layout came from Reallusion's manual, and the window `transfer_skin_weights`' `open_window` opens was not seen then. Task 18 (2026-10-31) ran every tool here live on CC5 5.2 with Chad, and with them what the update changed in older tools: `check_cc5_connection`'s CC5 version line, the cloth types in `list_clothes` and in a load's report, `set_item_visible`'s read-back of worn accessories, `import_fbx`'s own Convert All answer, `create_actor_mixer`'s ActorMIXER 1.1 driver and the smoke test's own answer to the import question. The rows, and [docs/testing/cc5-52-findings.md](docs/testing/cc5-52-findings.md), give the results. Not run live: the refusal of CC5's AI Mesh "Rigging Options" window (showing it needs a new generation, which spends AI Points; tests cover it); and the FBX frame-rate and ActorMIXER overwrite rules in `get_cc5_dialog`'s, `check_cc5_connection`'s and `job_status`'s replies while a job waits in those questions (live, only `import_fbx`'s and `create_actor_mixer`'s own replies showed them). After the final review a worn garment's skin-weight transfer ran live too (2026-10-31); the fixes made after that review (`conform_cloth`'s bounds, `transfer_skin_weights`' read-back by ID and its reply for a garment, `create_actor_mixer`'s refusal of a window already open, and a menu command that CC5 shows as checked left alone) are covered by tests only.

| Tool | Description |
|------|-------------|
| `transfer_skin_weights` | Turn a worn accessory (a hat, live) into skinned clothing with CC5's skin-weight transfer, or transfer a worn garment's weights again, as one CC5 undo step: `undo` puts the item back as it was. `item_name` must name exactly one worn item: a name several worn items share is refused with the matches listed (the tool never picks one), and hair is refused. `template` is `Default`, `Gloves` or `Shoes`: live, CC5 returned Success for every template name tried, a made-up one too, and typed the hat Upper unless the template was Gloves or Shoes, so no other name can be checked and any other is refused. The reply reads back where CC5 lists the item afterwards, found by the ID it had before the call, since CC5 can rename it: clothing with its cloth type and, when CC5 renamed it, its new name (for Upper it says to fix a wrong type in Window > Cloth Layer Settings), still an accessory, or, when that cannot be confirmed, no place at all but a warning to check `list_clothes` and `list_accessories`. A worn garment is clothing before the call too, and CC5 reports success for any template name, so for a garment the reply says the weights were transferred only when CC5 renamed it or changed its cloth type; otherwise it says only that CC5 reported success, and where CC5 lists it. Live on CC5 5.2 (2026-10-31) a worn hat became clothing typed Upper and was drawn normally, and one undo made it an accessory again; after the final review the Gloves template on the worn Slim Jeans renamed them Slim_Jeans and typed them Gloves, and one undo put back both (the read-back by ID and the garment wording came after that run, and tests cover them). `open_window: true` transfers nothing: it selects the item and runs CC5's Modify > Transfer Skin Weights command, for the user to work in the window or panel it opens (live: one opened, not a modal dialog; what it offers was not recorded); when CC5 shows that command as checked, it is not run again, in case it is a toggle whose window or panel is open (whether it toggles was not recorded), and the reply says so |
| `open_cloth_layer_settings` | Open CC5's Cloth Layer Settings panel (Window > Cloth Layer Settings) beside the viewport, where the user sets each garment's cloth type: CC5's API cannot set it (`RICloth.SetClotheType` reports success but types the garment Upper for any type other than Shoes or Gloves), so this tool changes no garment. Use it when `list_clothes`, a load's CHECK line or `transfer_skin_weights` shows a wrong type, then check the type again with `list_clothes`. The menu command is a toggle: when the panel is already open it is left open (running the command again would close it), and the reply says so; live, closing the panel by its X unchecks the command, so the next call opens it again. The panel is not a modal dialog, so `get_cc5_dialog` does not report it and `answer_cc5_dialog` cannot click in it |
| `conform_cloth` | Set a worn garment's cloth conform values and let CC5 recalculate its fit (`RICloth.CalculateCollision`), as one undo step ("Conform Cloth"). `item_name` must name exactly one worn garment: accessories and hair are refused, and so is a garment whose cloth conforming is not on in CC5 (the tool never switches it on). `settings` takes one or more of `IncreaseSize`, `Iteration`, `Margin`, `Smooth` and `SubdivisionLevel`: live on CC5 5.2 these were the only names CC5 read a value for (on Slim Jeans 0, 1, 0.1, 0 and 2), and every other name tried read -1, names with spaces too, so any other name is refused. Each value must lie in the range of CC5's own conform control for it (read from CC5's controls on 2026-10-31): `IncreaseSize` 0-5, `Margin` 0-3, `Iteration` 0-3, `SubdivisionLevel` 0-3 and `Smooth` 0-5, the last three whole numbers; any other value is refused before CC5 is asked anything. Only `IncreaseSize` was seen to change the fit (3 made the jeans visibly looser); for the other four only the read-back was checked. Every value is read back: the reply lists before -> after for each setting sent, says "in one undo step (undo takes it back)" only when a value changed, says when CC5 kept every value sent (nothing changed) or when a value could not be read, and warns when CC5 holds another value than the one asked and when a setting sent read -1 before the change. Live (2026-10-31) `IncreaseSize` 0 -> 3 took 77 ms, and one undo restored the jeans (in the probe before the tool was built, one undo also put the values back). Check the fit afterwards with `check_fit` |
| `open_ai_mesh_generator` | Open CC5's AI Mesh Generator panel beside the viewport, or with `queue: true` its Task Queue window, for the user. It only runs CC5's menu command: nothing is typed, clicked or started, and this MCP never starts a generation, which spends the user's AI Points (100 points = 1 USD; output made on the Free plan is for evaluation only and public). Neither window is a modal dialog, so the dialog tools cannot see or click in them; live, calling the tool again left the panel open, so the generator's command does not toggle (whether the Task Queue's does was not recorded). A command that CC5 shows as checked is not run again, in case it is a toggle whose window is open (only the Cloth Layer Settings command was seen to toggle), and the reply says so. After a generation CC5 asks "Rigging Options" in a modal window (Body Wrap, AccuRIG or Load in Viewport (No Rigging), then Apply): that is the user's choice, made in CC5, and `answer_cc5_dialog` refuses it. When a generation has finished, `list_ai_meshes` lists it |
| `list_ai_meshes` | List what the AI Mesh Generator saved, read from disk below CC5's Custom data folder: each result under `Props/AI Mesh/<Mesh Type>/<entry>` with its `AI Mesh.json`, `.iProp`, `.fbx` and `.glb`, and the concept images under `Media/Texture/AI Mesh`. Nothing is sent to CC5's generator and no AI Points are spent: the plugin only reads CC5's Custom data path and those folders. A folder that is not there gives an empty list, not an error, and the reply names the folders it looked in. That layout is taken from Reallusion's manual; live on CC5 5.2 (2026-10-31) one generation was saved as it says, as `Props/AI Mesh/Character/<time>_<name>` with its `.iProp`, `.fbx`, `.glb` and `AI Mesh.json`, and no `Media/Texture/AI Mesh` folder was made (the input images stay in the entry's `InputData` folder, which is not listed). Load a result with `load_asset` on its `.iProp` |
| `mesh_info` | Read an OBJ file's UVs and mesh counts with CC5's mesh tools (RMeshTool), without touching the scene or the file: the UVs of the file as it is (faces, faces with usable UVs, face corners without UVs, invalid UV indices, complete or not), and the vertex, triangle, edge, boundary and non-manifold counts and whether the mesh is two-manifold, of a copy with each polygon split into triangles (CC5's count failed on OBJs with quads live). What CC5 could not read is listed with the reason (live, a broken OBJ gave "Not read: the counts (... CC5 reported an error status)", not zero counts). Live, CC5's OBJ export of a whole character (18,135 vertices) took 1.0 s. To count the character in the scene, use `check_quest_budget`. Runs as a bridge job |
| `repair_obj` | Repair an OBJ into a new OBJ with CC5's mesh tools, without touching the scene. Mode `basic` (the default) runs CC5's basic repair on a copy with each polygon split into triangles (it failed on quads live), so its output has triangles only and no material assignments; mode `non_manifold` runs CC5's non-manifold fix on the file as it is. The reply gives the entries of CC5's repair report (live: merged vertices, removed degenerate faces, connected components, flipped components and faces; the non-manifold fix writes one too). Live on CC5 5.2, both outputs had lost all UVs and normals, the vertex order, and every `g` group and `usemtl` line, and the basic repair had merged vertices (62 of a character's 18,135) and flipped faces, so a repaired OBJ cannot come back through `replace_mesh_from_obj`, which finds a mesh by its `g` group; the reply says so. Each took 1.0 s on a whole character. `out_path` must be a new `.obj` file: not `in_path`, and not a file that exists ("... already exists: choose a new file name; nothing was written."). Runs as a bridge job |
| `uv_unwrap_obj` | Unwrap an OBJ's UVs into a new OBJ with CC5's Uvatlas, without touching the scene. Only the options given are set (`quality` default, fast or quality; `width` and `height` 64-16384; `gutter` 0-64; `max_stretch` 0-1; `preserve_polygons`); the others keep CC5's own values (live: quality fast, which is value 1, max stretch 0.16667, gutter 4, 2048 x 2048, preserve polygons on), and the reply lists the values CC5 used. Live, Uvatlas kept the vertex count and order and the `g` group names, which `replace_mesh_from_obj` needs, and the `usemtl` lines, and wrote new UVs and normals (11.2 s on a whole character); whether CC5 then uses the new UVs was not checked. `out_path` must be a new `.obj` file. Runs as a bridge job |
| `search_store` | Search the Reallusion Marketplace catalog with CC5's own store search: keywords, the result tab `Item` (default), `Pack` or `PackItems`, and the mode `General` (keywords, the default) or `Smart` (CC5's meaning-based search of the same catalog). The reply lists the first page of hits (25 in the live checks) with the total and the page count: each hit's name and content ID, and whether it is a pack, purchased, can be tried, or installed, with an installed hit's file path for `load_asset` when CC5 gives one. A purchased hit is never marked as one to try (live, CC5 flagged a purchased hit triable too). A Smart search is named so in the reply. CC5 gives no prices or store links: look those up on the web before suggesting an item. The search shows CC5's Smart Search panel and changes what it shows. CC5 does not search again for the words it searched last (live, also words searched in that panel), so the same words again give the hits CC5 still holds without a new search, or, when no new search finishes within 10 s, the hits it holds, marked as held (they may be from an earlier search). Live, other words, another tab, another mode, and the same words in another case and spacing (both changed at once) each started a new search. A first search for new words that does not finish within 10 s fails, and calling again with the same words then gives the held hits at once (live: 10.1 s, then 1.0 s). Smart mode: live on CC5 5.2, two Smart text searches showed no login or AI Points prompt and no dialog, and a callback for CC5's account-points events, registered during the second, recorded none; that it costs nothing was not proven. Image search is refused, since it may need a login or AI Points. Runs as a bridge job: the search holds CC5 for up to 10 s (live, a new search took about 2 s) |

### MCP Resources

| Resource URI | Description |
|-------------|-------------|
| `cc5://morphs/catalog` | Complete catalog of all morph sliders grouped by category |
| `cc5://avatar/current` | Current avatar state with all active morph values |

## New tools

Pipeline tools for building characters and their variants and moving them between CC5, Unity, Blender, ZBrush and Substance Painter.

| Tool | Description |
|------|-------------|
| `job_status` | Check a long-running operation (export, load, import, batch step) started earlier; returns its result when finished. A finished `load_asset` shows the same before/after lines as `load_asset` itself; a finished `export_for_unity` or `export_textures` with WARNING lines is an error (a CC5 timeline left at one frame after the export is not: it gets a line of its own); any other finished job with WARNING lines is labelled "Finished with warnings". A job whose CC5 question was answered Cancel with `answer_cc5_dialog` is labelled "Cancelled in CC5" and is an error: a load says it was cancelled in CC5, an FBX export says to check the FBX before using it, any other job that CC5 may not have done what was asked. While the job waits in CC5's SkinGen-session question, the reply adds how to answer it, and in the same way the rule for CC5 5.2's FBX "Import Settings" frame-rate question (`import_fbx` answers Convert All only for an FBX without animation; otherwise the user chooses) and what Yes and No do in ActorMIXER 1.1's overwrite question. A finished `create_actor_mixer` job is shown as the tool itself shows it: the files it wrote, not its JSON |
| `export_for_unity` | Export the current character as FBX with CC5's Unity preset into `<unity_dir>/<character_name>/`. `unity_dir` must be inside the `Assets` folder of an existing Unity project (`ProjectSettings\ProjectVersion.txt` beside `Assets`); anywhere else the call is refused before anything is exported. Runs as a bridge job and waits up to `wait_seconds` (default 120, the maximum) before it returns a job id for `job_status`. An FBX carries no skin overlays or skin conditions: pass `damage` (`bake`, `separate` or `omit`) as the user chose for this character. There is no default: a character that has them and no choice is not exported, and the reply lists them. The reply always lists what the FBX does not carry; see [Skin overlays and skin conditions in Unity](#skin-overlays-and-skin-conditions-in-unity). `remove_tearline_occlusion` leaves the tear line and eye occlusion meshes out (fewer materials; the eyes lose their wet edge and soft shadow). With `include_current_pose`, the pose is a one-frame animation clip in the FBX, and Unity shows the imported model in that pose with a Generic or Humanoid rig; for a Humanoid rig, copy the avatar from an unposed export of the same character (Copy From Other Avatar). Without it, a posed character is exported with a one-frame timeline (restored afterwards), so the FBX's animation take is not empty |
| `check_quest_budget` | Check the current character against the Quest 3 per-character budget (triangles, materials, and, given an export folder, texture size and estimated GPU memory). Over the material limit, a hint names materials an export wrote several times with byte-identical textures and the count after merging them in Unity. `remove_tearline_occlusion` (pass what the export used) leaves the tear line and eye occlusion out of the counts; see [Budget defaults](#budget-defaults) |
| `apply_pose` | Apply a pose or motion file (`.rlMotion`, `.rlPose`, `.iMotion`, `.iPose`, `.iMotionPlus`, `.ccPose`, `.ccMotion`) to the current character |
| `save_character` | Save the current character as a `.ccAvatar` file (the clean base for batch generation). A `.ccAvatar` keeps neither the facial expression nor the pose. When the character has a facial expression, the reply lists the sliders the file did not keep, with the expression step that sets them again in a batch variant, and says the pose is not kept either; the pose itself is not read back |
| `export_obj` | Export the current character as OBJ in CC5's T-pose (arms horizontal), for sculpting in ZBrush or Blender; keep that pose while sculpting and bring the mesh back with `replace_mesh_from_obj`, which needs a Y-up OBJ (`y_up` true, the default, and the sculpt saved Y-up from the sculpting tool) and a neutral face (`reset_expression` before `export_obj`, whose reply lists every slider it reset with its weight; set the expression again after the replace). An OBJ exported while a facial expression is set carries it: the export still runs, and the reply adds a WARNING that names the sliders and says never to bring that OBJ back with `replace_mesh_from_obj`, not even after `reset_expression` (the expression would become part of the mesh, and the replace's checks would pass); for a round trip, reset the expression, export again and edit that OBJ. The reply ends with the `set_expression` call that sets every slider again. With `y_up` false the OBJ is Z-up, for a tool that expects that, and the reply says it cannot come back |
| `export_goz` | Export the current character as GoZ files for ZBrush (pose `tpose` by default, which `replace_mesh_from_obj` needs). Whether ZBrush's GoZ T-pose matches CC5's is untested: `replace_mesh_from_obj` refuses a mismatch |
| `import_fbx` | Import an FBX from Blender, Maya or another tool as a prop, or as clothing fitted to the current character (a garment must be skinned to the character's armature). Kind `character` is switched off (it crashed CC5) and fails at once: import a whole character by hand with File > Import in Character Creator 5. CC5 5.2 stops an FBX import in its Import Settings window, a frame-rate question with Convert All / Cancel (live for every FBX import tried: a mesh-only export, a Blender cube with no take and a 61-frame animation; see Known issues). `import_fbx` reads the binary FBX first (each take's length in the time unit the file names, as FBX 2019.5 added a second one, and by the longer of the take's local and reference spans) and answers Convert All by itself only for an FBX without animation (no take, or a one-frame take such as CC5's own pose), once per import, and says so in its reply; for an FBX with animation, or one it could not read (an ASCII FBX, a time unit it does not know or that Blender's importer would read otherwise, or a take that ends before it starts, say), the import waits until the question is answered, in CC5 or with `answer_cc5_dialog` |
| `list_meshes` | List the current character's mesh names (for `replace_mesh_from_obj` and `load_texture`) |
| `replace_mesh_from_obj` | Replace one of the character's meshes with an edited OBJ from `export_obj` (same topology, in CC5's T-pose, Y-up: export with `y_up` true and save the sculpt Y-up from the sculpting tool). The OBJ's object or group named like the mesh is read by the vertices its faces use, so an OBJ that names each object before its vertices (Blender) reads like CC5's own. CC5 reads an OBJ in the character's current pose, so the tool first removes the character's pose (it then stands in a T-pose; `apply_pose` puts a pose back) and refuses a character with an animation (a motion clip longer than one frame), which would have to be deleted for good. It refuses, changing nothing, while the character's facial expression is set or cannot be read: an OBJ exported with the expression set carries it, and the replace would bake it into the mesh. The refusal names the sliders and says what to do for an OBJ exported with that expression (run `reset_expression`, export the OBJ again and make the edit on that one) and for one exported with a neutral face (run `reset_expression` and replace again), and ends with the `set_expression` call that sets every slider again after the replace. It also refuses, changing nothing, an OBJ with another vertex count, in another pose (an OBJ from an older `export_obj` is in the bind pose) or with another vertex order, and a Z-up OBJ, which it names as such. After the replace it checks the mesh against the OBJ (within 0.05 cm) and undoes the replace when CC5 read it differently, or did not apply it at all ("CC5 did not apply ..."). Like a capture, it waits until CC5 has finished the previous command and the image loading after it: a replace started while CC5 still loaded a texture's images read the OBJ about 95 cm off and was undone. Right after an undo of a texture load CC5 can still read it that way, so a replace CC5 read differently is tried once more after 3 s, and the reply says so. Runs as a bridge job |
| `load_texture` | Load an image into one texture channel of one material. For `diffuse_blend` it also sets the layer's strength (`strength` 0-100, default 100): CC5 shows a Diffuse Blend image only above 0. A plugin installed before that fix sets no strength: the reply is then an error that asks to reinstall the plugin, without a percentage |
| `load_substance_textures` | Apply a Substance Painter texture export folder to the current character |
| `export_textures` | Export the character as FBX plus its texture images (in their source formats), the starting point for texturing in Substance Painter |
| `apply_skin_overlay` | Blend an image laid out on the CC skin UVs over the skin (bruising, abrasions, dirt, dried blood): PNG, JPG, JPEG, TGA, BMP, TIF or TIFF. The reply gives the strength CC5 reads back; CC5 reads a new strength only after it renders, so while its read still differs the reply says so (`capture_viewport` shows the overlay) |
| `remove_skin_overlay` | Remove skin overlays added with `apply_skin_overlay`, and set the layer's strength back to 0, so an image loaded there later does not show at the old strength. That reset runs on the region's skin materials without an image too: a call that removed no image but reset a strength says so, as one CC5 undo step. When CC5 refuses a material, the error still names what was removed and reset |
| `set_skin_condition` | Tint the skin toward a skin condition: pale (lighter and less saturated, through the Digital Human skin shader), cyanotic, flushed, jaundiced (colour tints), or back to normal |
| `set_wrinkle_strength` | Set the strength of CC5's expression wrinkles (0 = none, 1 = full): the creases that show while an expression is active. It does not age a resting face (use morphs or a SkinGen preset for that), and CC5 cannot read the value back |
| `search_content` | Search installed CC5 content by file-name keywords (clothing, shoes, hairstyles, eye presets, accessories, characters, poses, makeup, skin layers, textures): CC5's templates and the user's own content from CC5's Custom tab (`Reallusion Custom`, listed first in each category). Lite Hair hairstyles (CC5's low-poly mobile versions) are labelled "Lite Hair: low-poly mobile version, only as a fallback" and listed after the other hairstyles, so a `limit` cuts them first; hits of other categories keep their places. No match is not an error: the reply suggests other words and `browse_content`, then `search_store` first (CC5 5.2 or later: CC5's own Marketplace search) and a web search of the Reallusion store (the agent only suggests; the user decides and buys). A category CC5 could not search is named in the reply; when none could be searched (an unknown category, say), the reply is an error with CC5's own answer and no store hint |
| `headshot_from_photo` | Switched off (it crashed CC5): fails at once and does nothing in CC5. Make a head from a photo by hand with the Headshot plugin inside Character Creator 5 |
| `load_facial_profile` | Load a facial profile file (expression set) onto the character |
| `apply_character_recipe` | Build or modify a character in one call from a recipe. Use it for body and face; load presets, hair and clothing one at a time with `load_asset`, each shown with captures and an undo offer. Steps run in one fixed order: base, body preset, morphs, facial profile, skin, makeup and eye presets and hairstyles, skin colour, skin condition, textures, damage overlays, clothing, shoes, accessories and other assets, wrinkle strength, expression, pose. So the recipe's skin colour wins over a preset's, and a preset's skin-colour CHECK line that a later step sets again shows as a NOTE (only for a preset that went to the first character, the one those steps change; a load that went to another character says so). Every step is reported, content loads are compared before and after, and a failed step does not stop the rest, with one exception: when `delete_avatar` refuses to delete the character in the scene because CC5's selection could not be cleared, the recipe ends at its base step, sends nothing more to CC5 and says to run `clear_selection` (or deselect everything in CC5) and the whole recipe again. The base step's line shows what `delete_avatar` noted (the selection it cleared first). A step whose question was answered Cancel is reported CANCELLED and counted apart from the steps that succeeded, worded by what is known (see [CC5 dialogs](#cc5-dialogs)). A CC5 question nobody has answered stops the recipe, also when a step's wait ends while CC5 still reports a question, or when a carried answer's click failed and CC5 could not be checked for an open dialog: nothing after it is sent to CC5, and the report gives the question and the `continue_after` call with the remaining recipe; after a Replace / Material Only question, `layer_answer` passes the user's button (after a Cancel, go on without it). An empty recipe, and a base file that does not exist, are refused before anything changes; a recipe does not start while CC5 shows a dialog |
| `batch_generate_variants` | Generate many character variants from one saved base character; each is exported to Unity, budget-checked, and recorded in `variants_manifest.json`. The base file and the Unity project (`ProjectSettings\ProjectVersion.txt`) are checked before anything is sent to CC5. A CC5 question stops the batch, also one CC5 still reports when a step's wait ends: nothing more is sent to CC5, and `continue_after` finishes the stopped variant from where it stopped, then runs the variants not started (`layer_answer` for Replace / Material Only; none after a Cancel). A variant with an empty recipe needs `export_base_unchanged: true` (a control character). `damage` applies to the whole batch, and a variant's own `damage` overrides it; a batch with an damaged variant and no choice is refused before CC5 is touched. The manifest keeps the entries of earlier batches in the same folder; a variant run again replaces its own entry. The reply notes the variants with no expression step (exported with a neutral face), and a variant whose content loads changed more than they were for is a FAIL: exported, but check with the user. Under each variant's line the reply names each question the batch answered itself and with what, each failed or cancelled step and why, what `delete_avatar` noted when it cleared the scene, and what the export did with the damage. A variant whose recipe step (other than its base step) or export question was answered Cancel is exported but not OK; for an export, check the FBX before using it. A variant whose base load (the batch's own load of the base character, or its recipe's base step) failed or was answered Cancel is not exported, and the batch goes on with the next variant, also when that load finished after the batch had stopped on its question (`continue_after`). When `delete_avatar` refuses to clear the scene (or a variant recipe's base step) because CC5's selection could not be cleared, the batch stops before that variant, with no `continue_after`: clear the selection, then run the variants not finished again |
| `check_fit` | Frames the character from several views (default face, left, right, back, front), captures each and returns every image with a reading rubric; it detects nothing by itself and never reports a fit as clean; refused while a recipe or batch runs or a CC5 dialog is open. A capture's warning (its undo took back more than the render, or it left its own undo step in place) is shown under that view |

| Prompt | Description |
|--------|-------------|
| `create_character` | Stage-by-stage workflow for any character (body and face, then details and hair, then clothing) with a pick list and a check at each stage; Lite Hair only as a fallback. Asks where the character goes (Unity, Unreal, Blender, another tool, or no export) and for any budget; for Unity asks how damage reaches it; saves before the session's first FBX export; exports with the target's preset; checks a budget only when the user named one (the Quest 3 defaults only for Quest, otherwise `check_quest_budget` with the user's limits) |

## Prerequisites

- **Node.js** 18+ and npm
- **Reallusion Character Creator 5** (CC5). Built and tested live on CC5 5.13 and checked live on CC5 5.2 (5.20.2228); the [CC5 5.2 tools](#cc5-52-tools) and `create_actor_mixer` (ActorMIXER 1.1) need CC5 5.2 or later, and the other tools keep working on 5.13 (what the update changed in them was checked on 5.13 with the plugin's test fakes only)
- **Windows** (CC5 is Windows-only)

## Quick Start

### 1. Build the MCP Server

```bash
git clone <repo-url> cc5-mcp-server
cd cc5-mcp-server
npm install
npm run build
```

### 2. Install the CC5 Plugin

Run in an **Administrator PowerShell**:

```powershell
powershell -ExecutionPolicy Bypass -File install-plugin.ps1
```

This copies every `cc5-plugin/*.py` module plus `config.json` and `config.xml` from the script's own folder into CC5's `OpenPlugin\CC5_MCP_Bridge` directory, replacing any older install. Re-run it after changing the plugin. It also prints where the bridge writes its access token (`%LOCALAPPDATA%\CC5_MCP_Bridge\token`); the MCP server reads that file automatically.

Without administrator rights the script changes nothing and exits with "Open PowerShell with Run as administrator and run this again". If a delete or copy fails, or a file is missing afterwards, it prints `Install FAILED` and exits with code 1; only a complete install prints the green `Plugin installed to: ...` line. If CC5 is installed somewhere other than `C:\Program Files\Reallusion\Character Creator 5`, set `CC5_ROOT` to its folder first.

### 3. Configure Claude Code

Add to your `~/.claude.json` under `mcpServers`:

```json
{
  "cc5": {
    "command": "node",
    "args": ["<path-to-project>/build/index.js"],
    "env": {
      "CC5_BRIDGE_URL": "http://127.0.0.1:5101"
    }
  }
}
```

Replace `<path-to-project>` with the absolute path to this repository.

### 4. Start the Bridge

**Option A: Automatic (recommended)** -- Launch CC5. The plugin loads automatically from `OpenPlugin/CC5_MCP_Bridge/`. Enable it in Plugin Manager if needed.

**Option B: Manual** -- In CC5, go to Script > Load Python and select `start_bridge.py`.

### 5. Verify Connection

Ask Claude: *"Check if CC5 is connected"* -- it will call `check_cc5_connection` and report the status.

## Usage Examples

### Create and customize a character

> "Create a new avatar and make them athletic with a slightly larger nose"

Claude will call:
1. `create_avatar` -- adds a base avatar
2. `apply_body_preset` with `preset: "athletic"`
3. `adjust_morph` with `morph_id: "Nose_Size"`, `value: 0.6`

### Describe and adjust

> "What does my character look like? Make the jaw wider."

Claude will call:
1. `describe_character` -- reads current morph state
2. `adjust_morph` with `morph_id: "Jaw_Width"`, `value: 0.7`

### Batch modifications

> "Give the character a rounder face with softer features"

Claude will call `adjust_multiple_morphs` with an array of morph adjustments for cheeks, jaw, chin, etc.

### Export for game engine

> "Export this character as FBX to my project folder"

Claude will call `export_fbx` with the specified output path.

The tool reproduces the CC5 "Export FBX (InstaLOD)" dialog. The recommended Unreal (UE5 Skeleton) call is:

```jsonc
{
  "output_path": "character.fbx",   // bare filename -> D:\CC5Export\character.fbx
  "target_tool": "UE5",             // Target Tool Preset: Unreal (UE5 Skeleton)
  "export_motion": true,            // FBX Options: Mesh and Motion
  "sub_d_level": 0,                  // HD Character Subdivision Level: SubD 0
  "embed_textures": true,           // Texture Settings: Embed Textures = ON
  "fps": 30                          // Include Motion: Frame Rate = 30 (Current Animation = All)
}
```

Passing a bare filename (no directory component) exports into `D:\CC5Export` by default — override the folder with the `CC5_EXPORT_DIR` environment variable. Absolute paths are used as-is. Omitting `motion_range` keeps the dialog default "All".

## Configuration

| Environment Variable | Default | Description |
|---------------------|---------|-------------|
| `CC5_BRIDGE_URL` | `http://127.0.0.1:5101` | Full URL of the CC5 bridge HTTP server |
| `CC5_BRIDGE_PORT` | `5101` | Port for the bridge server (set in `cc5-plugin/main.py`) |
| `CC5_DEV_MODE` | `0` | Plugin development only: `1` enables hot-reload (`/reload`), `exec_python` and full `/api` discovery. Read by the bridge plugin. |
| `CC5_ALLOW_EXEC` | *(unset)* | `1` enables `exec_python` (`/exec/python`) without dev mode. Read by the bridge plugin. |
| `CC5_BRIDGE_TOKEN` | *(unset)* | Overrides the token file `$LOCALAPPDATA/CC5_MCP_Bridge/token`. Read by both the plugin and the MCP server, so set it in both environments. |
| `CC5_REQUEST_TIMEOUT_MS` | `35000` | HTTP request timeout in milliseconds (MCP server side); keep it above the bridge's 30 s command timeout |
| `CC5_ROOT` | `C:\Program Files\Reallusion\Character Creator 5` | CC5 installation path (used for default avatar loading) |
| `CC5_EXPORT_DIR` | `D:\CC5Export` | Default output folder for `export_fbx` when given a bare filename (no directory). Read by the bridge plugin. |
| `CC5_CHANGE_CHECK` | *(unset = on)* | `0`, `false`, `no` or `off` switch off the before/after comparison of character-content loads (`load_asset`, recipe and batch loads). Read by the bridge plugin, so set it in CC5's environment before launch. Only for a person debugging the plugin: Claude and `scripts/cc5-restart.ps1` never set it, and while it is set every load reports that the comparison is off. |

## Long batches

`batch_generate_variants` runs one recipe, export and budget check per variant, so one call can take many minutes. Claude Code (v2.1.203 and later) ends a call to a stdio MCP server that sends nothing back for 30 minutes: its MCP idle timeout. When Claude Code asks for progress updates, the batch sends one after every recipe step and variant, and each one restarts that timer. To be safe with long batches, add a `timeout` in milliseconds to the server's entry in your MCP configuration. It is a hard limit per tool call and also the shortest idle time Claude Code will wait, so `7200000` allows a two-hour batch:

```json
{
  "cc5": {
    "command": "node",
    "args": ["<path-to-project>/build/index.js"],
    "timeout": 7200000
  }
}
```

Or raise the idle window for one session (milliseconds; `0` turns the check off). In PowerShell:

```powershell
$env:CLAUDE_CODE_MCP_TOOL_IDLE_TIMEOUT = "7200000"; claude
```

In Git Bash: `CLAUDE_CODE_MCP_TOOL_IDLE_TIMEOUT=7200000 claude`. Leave `MCP_TOOL_TIMEOUT` unset: unset, it already allows about 28 hours, and it does not change the idle timeout.

Cancelling the call (Esc, or Claude Code giving up) stops the batch before its next CC5 command. Finished variants stay in place, and `variants_manifest.json` says which variants never started. One `batch_generate_variants`, `apply_character_recipe` or `check_fit` runs at a time; another is refused until it finishes, because they use the same scene. A CC5 question nobody has answered stops the batch: nothing more is sent to CC5, the manifest says where it stopped, and a call with `continue_after` (the same settings, the stopped variant first and unchanged, then the variants not started) finishes that variant from where it stopped after the answer. A batch also stops, without `continue_after`, when `delete_avatar` refuses to clear the scene because CC5's selection could not be cleared: clear the selection, then run the variants not finished again. `variants_manifest.json` keeps the entries of earlier batches in the same folder, and a variant run again replaces its own entry (an earlier FBX stays listed under `earlier_export` when the new run did not export it). If the manifest cannot be written (Unity or a scanner holding the file, a full disk), the reply says that it does not show this run, and a stop the batch made is kept, so `continue_after` still works.

Long operations run as bridge jobs: `load_asset`, `export_for_unity`, `export_goz`, `import_fbx`, `export_textures`, `apply_pose`, `save_character`, `replace_mesh_from_obj`, `load_substance_textures`, `bake_skin_textures`, `create_actor_mixer`, `mesh_info`, `repair_obj`, `uv_unwrap_obj` and `search_store`. If one is still running when the tool stops waiting, it returns a job id to poll with `job_status`; do not start the same operation again. If CC5 restarts, an old job id is reported as not found and its result is lost.

## Budget defaults

`check_quest_budget` (and the per-variant check in `batch_generate_variants`) compares a character against these Quest 3 per-character limits. The environment variables (set on the MCP server) change the defaults for both tools; `check_quest_budget` also takes per-call overrides (`max_faces`, `max_materials`, `max_texture_px`, `max_texture_gpu_mb`):

| Environment Variable | Default | Limit |
|---------------------|---------|-------|
| `CC5_BUDGET_MAX_FACES` | `65000` | Triangles across the character's meshes, counted the way Unity counts them. CC5's own face count is polygons (its characters are quads, about 2 triangles each), so the check counts each face's corners. `max_faces` is the same triangle limit. |
| `CC5_BUDGET_MAX_MATERIALS` | `20` | Material slots |
| `CC5_BUDGET_MAX_TEXTURE_PX` | `2048` | Longest texture edge, in pixels |
| `CC5_BUDGET_MAX_TEXTURE_GPU_MB` | `66` | Estimated texture GPU memory on Quest, in MiB (ASTC 6x6 plus mips, after clamping to the px limit). File size on disk is reported but not limited. |

The defaults are a starting point for one character on a Quest 3 headset. Set the limits your own project uses.

The scene stats count the base mesh. An FBX exported with `sub_d_level` 1 or 2 holds about 4 or 16 times as many triangles when the character has HD data, so pass the same `sub_d_level` to `check_quest_budget`: the triangle line is then reported as NOT CHECKED instead of passing (a base-mesh fail still fails).

The material limit counts material slots. When a character is over it, `check_quest_budget` looks in the export folder for materials the export wrote several times with byte-identical textures (CC5 names the copies' textures `<material>_<channel>_0001`, `_0002`, ...; live, the US Army uniform's shirt, pants and boots) and adds a hint per material with the count after merging its copies in Unity, and the count with all of them merged. The copies' CC5 settings can differ (e.g. glossiness), so check the look after a merge.

`remove_tearline_occlusion: true` leaves the tear line and eye occlusion meshes out of the FBX (CC5's RemoveTearLineAndOcclusion): fewer materials, but the eyes lose their wet edge and soft shadow. Pass the flag to `export_for_unity` and the same value to `check_quest_budget`, which then leaves those meshes out of its counts. Without the flag, an over-budget check whose scene has them suggests it. `batch_generate_variants` has no such flag.

## Skin overlays and skin conditions in Unity

An FBX carries neither a Diffuse Blend image (`apply_skin_overlay`, or `load_texture` into `diffuse_blend` on any material) nor the Digital Human skin shader's pallor offsets (`set_skin_condition` `pale`), and CC5's FBX export has no option that bakes Diffuse Blend. So `export_for_unity` checks the character before it exports: every material of every mesh (worn items too) for a Diffuse Blend image, and the skin materials for pallor offsets and a skin colour. With an overlay or pallor and no `damage` choice it exports nothing and lists what it found ("Not exported: ..."). Its reply always lists what the FBX does not carry. The choice is made per character and per export; there is no default:

- `bake`: burned into this export's `<material>_Diffuse` images (pallor as desaturate and brighten, then the overlay blended with Multiply at its strength). Unity shows them with no extra setup, and they cannot be turned off there. Each bake checks its painted pixels against the formula. A material it cannot bake surely keeps its file as CC5 wrote it, with a WARNING line: no single diffuse image for its name, a diffuse image with an alpha channel (a bake would fill its transparent parts: use `separate` for that character), an overlay of unknown strength or an image that cannot be read or is not known (see below), a Brightness below 0 or a Saturation above 0, or painted pixels that differ from the formula. For an overlay of unknown strength, run `capture_viewport` and export again.
- `separate`: the textures stay as CC5 wrote them. Each overlay image goes to `<character_name>/Damage/<Material>_DiffuseBlend.<ext>`, and `<character_name>_damage.json` beside the FBX holds the values a Unity material needs to blend them.
- `omit`: exported without them; the Unity character has no damage or skin condition.

Every export removes the damage files an earlier export left in its folder (the sidecar and the images it lists), so a Unity material never blends an old overlay over a new export. `separate` first writes its own over the earlier files of the same names, so those keep their Unity `.meta` files (GUIDs and import settings), and then removes only the earlier files it did not write again. The overlay images an export names are the ones this bridge last loaded (`apply_skin_overlay`, `load_texture`): a change made in CC5 itself is not seen. After an `undo` or `redo`, or when CC5 shows an overlay the bridge last set to 0%, which image CC5 shows is not known: the export counts that overlay at the strength CC5 reads, and `separate` and `bake` leave it out with a WARNING line (apply it again, then export again). Skin colours read from CC5 with no capture since an `undo` or `redo`, or since a load after which CC5 still reported a colour from before the bridge set it, may be late too: the reply then adds a WARNING note, since the skin colours it lists and writes to the sidecar may be wrong or missing (run `capture_viewport`, then export again).

`<character_name>_damage.json` (format 1):

| Field | Content |
|-------|---------|
| `format` | `1` |
| `character`, `fbx` | The character name and `<character_name>.fbx` |
| `created` | When it was written (local time, ISO 8601) |
| `blend` | How the overlays blend over the diffuse: `Multiply` |
| `overlays` | One entry per material with an overlay: `mesh`, `material`, `image` (path relative to the character folder), `strength` (0-1, or `null` when it is unknown), `diffuse` (that material's diffuse image in this export, or `null`) |
| `pallor` | One entry per skin material with pallor offsets: `mesh`, `material`, `brightness`, `saturation` |
| `tints` | One entry per skin material whose diffuse colour is not white: `mesh`, `material`, `rgb` (0-1). CC5 reports a colour only after it next renders, so a colour this bridge set since then is taken from the bridge's own record |

Calibration: the bake formula has not been fitted to CC5's look yet, so a reply that baked anything says to compare the Unity result with a CC5 capture, and the damage question says so for `bake`. A skin colour (`set_skin_color`, or the cyanotic, flushed and jaundiced conditions) is written into the FBX as the material colour; whether Unity shows it has not been checked, so it is reported as "Not verified to reach Unity" on every export, never baked, and never stops an export.

Batches: `batch_generate_variants` takes `damage` for the whole batch, and a variant's own `damage` overrides it. A batch with a variant that adds an overlay, a `diffuse_blend` texture or a pale skin condition, and no choice for it, is refused before CC5 is touched. A variant whose export still finds overlays or pallor without a choice (from the saved base) stops the batch there, and the reply asks for the choice. The manifest's `damage` lines say what each variant's export did, and the reply sums them up in one line under each variant (for `separate`, how many overlay images and which sidecar were written beside the FBX).

A bake or a copy that fails keeps the export and shows as WARNING lines ("WARNING: damage not carried: ..."): the reply is an error that names what the Unity character is missing, `job_status` treats such a finished export as an error, and a batch marks the variant FAIL.

## Known issues

Found in live testing on CC5 5.13 (5.13.2030.1), and checked again on CC5 5.2 (5.20.2228.1, 2026-10-30 and 2026-10-31) where a bullet says so; the bullets marked CC5 5.2 were found there ([docs/testing/cc5-52-findings.md](docs/testing/cc5-52-findings.md)). None of them can be fixed from the bridge:

- **The first FBX export after CC5 starts often crashes CC5** (CC5 5.13). In testing, CC5 closed on about three in four sessions' first FBX export (`export_fbx`, `export_for_unity`, `export_textures`, a batch), whatever the settings, folder or call route. Once one FBX export had worked, every later FBX export in that session worked (22 of 22). On CC5 5.2 the first export of each of the two sessions tried did not crash, which is too few to retire the advice. Save your scene before the first export: the export tools and the `create_character` prompt tell the agent to call `save_character` first. If CC5 crashes, start it again, answer its "Unsaved project data found" question (OK restores your unsaved work), and run the export again. Started through `scripts/cc5-restart.ps1`, CC5 gets `CC5_RECOVERY_ANSWER=cancel` and the plugin answers that question Cancel by itself (pass `-RecoveryAnswer ok` to restore instead, or `ask` to answer it yourself).
- **`headshot_from_photo` is switched off.** It crashed CC5 5.13 in both Headshot modes with the test photo (not tried again on CC5 5.2). The tool, and a recipe's `headshot_photo` step, now fail at once with a message and never call CC5. Make the head by hand with the Headshot plugin inside Character Creator 5.
- **`import_fbx` with kind `character` is switched off.** A whole-character import stopped in CC5's "Create Asset(s)" dialog and crashed CC5 5.13 (not tried again on CC5 5.2). It now fails at once with a message and never calls CC5. Import a whole character by hand with File > Import in Character Creator 5. Kinds `prop` and `clothing` still work.
- **`import_fbx` can wait for CC5's own import dialog** ("Import Settings" for the frame rate: "FBX Import Settings ... (Project fps: 60) ...", buttons Convert All and Cancel). CC5 5.2 asked it on every FBX import tried (the smoke test's own mesh-only export, which carries CC5's one-frame take; a Blender cube with no take; a 61-frame animation), and CC5 5.13 asked it for a Blender cube without animation. Unanswered, it holds every later command; Cancel makes the import fail. `import_fbx` answers Convert All by itself only for an FBX without animation, and says so in its reply. For an FBX with animation, or one it could not read, the import waits: answer the question in CC5 (or tell Claude your choice, which it clicks with `answer_cc5_dialog`) and the import finishes. CC5 5.13 once crashed right after Convert All was clicked in this question, when the import was the session's first FBX operation (F-51; not seen again: on CC5 5.2 four imports went on after the question was answered, none of them a session's first FBX operation), so save your work before an FBX import.
- **Convert Image Format is refused**: every scripted export with it crashed CC5 5.13. Exported textures keep their source formats.
- **CC5's skin bake command is disabled.** CC5 has no skin bake API, and its own command, "Bake All Skin Textures" (Character menu), was disabled in every state tried on CC5 5.13 (no character, CC4 Kevin, Kevin wearing a SkinGen preset) and in CC5 5.2's smoke test, so nobody has seen it run. CC5 enables it once the character has SkinGen layers applied in the Appearance Editor. While it is disabled, `bake_skin_textures` runs nothing, names the disabled command, says when CC5 enables it, and returns the manual steps (bake the skin by hand in SkinGen) and the skin-related commands it looked at. It never runs SkinGen's About, Online Manual, Video Tutorial or Remove SkinGen Data, nor a bake that is not a skin bake, such as "Bake All Substance Textures".
- **An undo after an FBX export did not take back a light's intensity change made before the export** (CC5 5.13), and `undo` still said it succeeded. Morph and skin changes made before an export undo normally.
- **Deleting a character while one of its worn items with its own shaping morphs is selected can crash CC5** (CC5 5.13, live: the custom US Army uniform, which `load_asset` leaves selected after loading it; not tried again on CC5 5.2). `delete_avatar` clears CC5's selection first, reads it again, and deletes only when nothing is selected, naming what it cleared; otherwise (the selection stayed set, or could not be read) it deletes nothing and says to run `clear_selection` (or deselect everything in Character Creator 5), then delete again. A recipe's base step and a batch's scene clear go through it: the recipe report and the batch reply show what it noted, and its refusal ends the recipe or stops the batch. `load_asset` also clears the selection before a `.ccProject` load, which replaces the scene, as a precaution, and warns when the selection stayed set or could not be read after the clear (the load still runs). When you delete such a character in Character Creator 5 yourself, deselect first.
- **A SkinGen or makeup preset hides hair, brows and clothing in CC5's viewport.** Loading a `.ccSkinGenPreset` starts what CC5 calls a SkinGen session: until a later content load or a delete ends it (deleting a prop ended one without a question), the viewport hides hair, brows and clothing, which stay on the character and in an export (`set_item_visible` does not bring them back). A content load during the session can ask "Applying this content will deactivate the current SkinGen session. Would you like to continue?" (seen for a prop load): OK shows them again, keeps the makeup and goes on with the load. The preset's load report says so in a NOTE line, and for a load the user asked for the agent answers that question OK and says so. Found on CC5 5.13; on CC5 5.2 the preset hid all clothing too, a later content load ended the session, and the question came with the same text, title and buttons.
- **A capture right after a load could take the load back** (CC5 5.13). CC5 records each render as an undo step, which `capture_viewport` takes back at once, and CC5 goes on loading a file's images after the load command returns: a render made then got no step of its own, so the capture's undo took the load with it (live: a loaded prop was gone). The bridge now holds `capture_viewport` and `replace_mesh_from_obj` until 0.3 s after the previous command and until CC5 has loaded those images (at most 20 s), and a capture whose own undo still changed the scene redoes once and says so; if that redo fails, the reply says `redo` can bring the change back. That check sees characters, worn items, props, lights and cameras, not a material, texture, preset or morph change, so a capture that runs while CC5 is still loading images (after those 20 s) does not undo its own step at all and says so: the next undo may then take back only the capture's step. A failed capture's error includes these warnings. On CC5 5.2 a render was still exactly one undo step, a capture right after a prop load kept the prop, a capture right after a SkinGen preset load once waited out the 20 s and left its own undo step in place, with that warning, and a capture right after a store search took 0.47 s (the search panel's thumbnails do not hold it).
- **CC5 grows in memory and slows down in a long session** (CC5 5.13, live: 5.9 GB when a delete took over 30 s and a SkinGen preset load about 3.5 minutes). The bridge cannot free CC5's memory: when commands slow down or time out, save your work and restart CC5.
- **An FBX carries no skin overlays or skin conditions.** `export_for_unity` asks how they should reach Unity (`bake`, `separate` or `omit`); see [Skin overlays and skin conditions in Unity](#skin-overlays-and-skin-conditions-in-unity).
- **A garment typed as underwear replaces the underwear instead of being worn over it** (CC5 5.2). From CC5 5.2 every garment has a cloth type that decides what it replaces. Live, the custom US Army uniform pants are typed LowerUnderwear: loaded on CC4 Kevin they replaced his Boxers (also LowerUnderwear) and left his jeans on, so he wore two pairs of trousers. `list_clothes` shows each garment's type, and a clothing load's report has a CHECK line for a garment typed as underwear that was not loaded from an Underwear folder. Fix a wrong type by hand in CC5's Cloth Layer Settings (`open_cloth_layer_settings` opens it): CC5's API cannot set a type, since `RICloth.SetClotheType` reports success and types the garment Upper unless the type is Shoes or Gloves.
- **CC5 5.2 did not ask "Replace / Material Only" for this bridge's loads.** Loading the same eye preset twice asked nothing, and a second Lower garment replaced the first without a question; nor did the Add / Replace question in CC5 5.2's manual appear. The recipes and batches still handle that question, which CC5 5.13 asks.
- **An FBX export with motion after `apply_pose` holds one frame of the motion** (CC5 5.2). `apply_pose` leaves the project timeline that short, so `export_fbx` with `export_motion` and no `motion_range` wrote a take one frame long (live: `Breathe_1.rlMotion`). Pass the motion's range: `motion_range: [0, 60]` gave 61 frames.
- **After an AI mesh generation, CC5 asks "Rigging Options" in a modal window** (CC5 5.2): Body Wrap, AccuRIG or Load in Viewport (No Rigging), then Apply. It is the user's choice, made in Character Creator 5: `answer_cc5_dialog` refuses it, and a command sent while it is open waits, then fails after 5 s with a message asking for that choice (`get_cc5_dialog` still answers). The refusal and these words are covered by tests; showing them live needs a new generation.

## Development

### Build

```bash
npm run build        # Compile TypeScript
npm run dev          # Watch mode (recompiles on change)
```

### Test

```bash
npm test             # TypeScript tests (vitest)
npm run test:watch   # Watch mode
npm run test:coverage # With coverage report
npm run test:py      # Python plugin tests (fake RLPy), including the Python 3.8 check
```

CC5 5.13 and 5.2 run the plugin under their own Python 3.8.8 (CC5 5.2 also loads python310.dll, for its USD libraries; the plugin runs on 3.8.8), while `npm run test:py` runs the plugin tests under your Python 3 (`py -3`), so after a plugin change run it too: `tests/py/test_py38_compat.py` refuses a fixed list of Python 3.9+ features in `cc5-plugin/*.py`: syntax Python 3.8 cannot parse; outside annotations, subscripted builtin and library generics such as `list[str]` and type unions such as `str | None`; a short list of newer names (`str.removeprefix`, `functools.cache`, `math.lcm`, the `zoneinfo` and `graphlib` modules); `zip(strict=...)`; and `|` with a dict literal or `dict()`. It does not catch every one: two classes or two dict variables joined with `|`, or a newer module not on its list such as `tomllib`, pass the check and fail inside CC5, so keep the plugin to Python 3.8 by hand too.

### Hot-Reload the Python Plugin

The bridge supports hot-reloading `cc5_api.py`, the extension modules (`cc5_pipeline.py`, `cc5_skin.py`, `cc5_builder.py`, `cc5_scene.py`) and `cc5_changes.py` without restarting CC5. It is only available in dev mode: start CC5 with `CC5_DEV_MODE=1` in its environment.

CC5 runs the installed copy of the plugin in `C:\Program Files\Reallusion\Character Creator 5\Bin64\OpenPlugin\CC5_MCP_Bridge\`, not the files in this repo, and `/reload` re-imports that copy. `/reload` also re-imports `cc5_changes.py` through `cc5_api`: re-importing `cc5_api` drops it from Python's module cache, so the next load reads the installed file again. So after editing a module, first re-run `install-plugin.ps1` from an Administrator PowerShell (it copies every `cc5-plugin/*.py`, new modules included), or copy each changed or new `.py` (such as `cc5_changes.py`) into that folder, then reload:

```bash
curl -H "X-CC5-Token: $(cat $LOCALAPPDATA/CC5_MCP_Bridge/token)" http://127.0.0.1:5101/reload
```

After reloading, the server's dispatch table is automatically patched with the updated functions. A change to `server.py` or `main.py` is not reloaded: re-run the installer and restart CC5.

### Project Structure

```
cc5-mcp-server/
├── src/                    # MCP Server (TypeScript)
│   ├── index.ts            # Entry point: server instructions, tool, resource and prompt registration
│   ├── cc5-bridge.ts       # HTTP client for CC5 bridge
│   ├── types.ts            # Type definitions
│   ├── util.ts             # Shared utilities (bridgeCall wrapper)
│   ├── auth.ts             # Bridge token lookup (CC5_BRIDGE_TOKEN or the token file)
│   ├── jobs.ts             # Job polling helpers for long operations
│   ├── recipe.ts           # Character recipe engine
│   ├── build-session.ts    # Where a recipe or batch stopped on a CC5 question (continue_after) and the layer answer
│   ├── change-report.ts    # Turns a load's before/after facts into CHECK, Applied, NOTE and NOT CHECKED lines
│   ├── scene-lock.ts       # One recipe, batch or fit check at a time
│   ├── image-info.ts       # Image sizes from file headers (Quest budget check, check_fit captures)
│   ├── cc5-version.ts      # check_cc5_connection's "CC5 version" line
│   ├── fbx-info.ts         # Whether a binary FBX carries an animation (for CC5 5.2's import frame-rate question)
│   ├── fbx-question.ts     # import_fbx's answer to that question: Convert All only for an FBX without animation
│   ├── tools/              # MCP tool definitions (25 files, 98 tools total)
│   │   ├── morph.ts        # Morph search, adjust, reset (5 tools)
│   │   ├── scene.ts        # Scene/avatar management (7 tools)
│   │   ├── asset.ts        # Asset loading / FBX export (2 tools)
│   │   ├── character.ts    # Body presets, character description (2 tools)
│   │   ├── content.ts      # Clothes, hair, accessories, browse, Cloth Layer Settings, cloth conform (7 tools)
│   │   ├── color.ts        # Eye, hair, lip, skin color setters (4 tools)
│   │   ├── material.ts     # Material info, diffuse color, shader parameters (9 tools)
│   │   ├── camera.ts       # Camera info, focal length, framing (3 tools)
│   │   ├── fit.ts          # check_fit: multi-view fit captures (1 tool)
│   │   ├── light.ts        # Lights, ambient, IBL (9 tools)
│   │   ├── visibility.ts   # Show/hide items (2 tools)
│   │   ├── edit.ts         # Undo/redo (2 tools)
│   │   ├── expression.ts   # Expression info, set, reset (3 tools)
│   │   ├── scripting.ts    # Python/RLPy execution (1 tool)
│   │   ├── metahuman.ts    # MetaHuman head export, skin bake (2 tools)
│   │   ├── actor-mixer.ts  # ActorMIXER 1.1 mixer assets (1 tool)
│   │   ├── jobs.ts         # job_status (1 tool)
│   │   ├── unity.ts        # Unity export, Quest budget check (2 tools)
│   │   ├── pipeline.ts     # Poses, saving, Blender/ZBrush/Substance round-trips, OBJ mesh info/repair/UV unwrap (13 tools)
│   │   ├── skin.ts         # Skin overlays, skin condition, wrinkles, skin shader (5 tools)
│   │   ├── builder.ts      # Content search, Marketplace search, facial profile, recipes, Headshot (switched off) (5 tools)
│   │   ├── selection.ts    # Select, delete, move and scale scene items (6 tools)
│   │   ├── dialog.ts       # Read and answer CC5 dialogs (2 tools)
│   │   ├── batch.ts        # Batch character generation (1 tool)
│   │   └── ai-mesh.ts      # AI meshes and skin weights (3 tools)
│   ├── prompts/
│   │   ├── create-character.ts # create_character prompt (stage by stage, any character, any export target)
│   │   └── content-rules.ts    # Chad's protocol rules: MCP server instructions and tool description texts
│   └── resources/
│       └── morphs.ts       # Morph catalog & avatar state resources
├── cc5-plugin/             # CC5 Python plugin
│   ├── main.py             # Plugin entry (initialize_plugin / uninitialize_plugin)
│   ├── server.py           # HTTP bridge server (http.server)
│   ├── cc5_api.py          # RLPy API wrapper
│   ├── cc5_changes.py      # Before/after load comparison, F-34; imported by cc5_api, not an extension module
│   ├── cc5_pipeline.py     # Extension: Unity export, mesh stats, poses, DCC round-trips, OBJ mesh info/repair/UV unwrap (CC5 5.2)
│   ├── cc5_skin.py         # Extension: skin overlays, condition tints, wrinkles, damage in a Unity export
│   ├── cc5_builder.py      # Extension: facial profiles, Headshot (switched off), AI Mesh Generator and store search (CC5 5.2)
│   ├── cc5_scene.py        # Extension: scene selection, delete, move and scale; skin-weight transfer, Cloth Layer Settings, cloth conform (CC5 5.2)
│   └── config.json         # Plugin configuration
├── start_bridge.py         # Manual bridge startup script
├── install-plugin.ps1      # Plugin installer (requires admin)
└── claude-mcp-config.json  # Claude Code MCP config snippet
```

## API Reference

Every endpoint except `GET /health` needs the `X-CC5-Token` header (the contents of `$LOCALAPPDATA/CC5_MCP_Bridge/token`, or `CC5_BRIDGE_TOKEN`). Requests without it get `401`.

### GET Endpoints

| Endpoint | Description | Response |
|----------|-------------|----------|
| `GET /health` | Health check (no token needed). `version` is the bridge's API version; `cc5_version` is CC5's `[major, minor, build]` as numbers (CC5 5.2 reports minor 20, CC5 5.13 reports 13), or `null` when CC5 gave none | `{"result": {"status": "ok", "service": "cc5-mcp-bridge", "version": "...", "cc5_version": [5, 20, 2228]}}` |
| `GET /api` | API discovery (all endpoints and required params in dev mode; service, version, `cc5_version` and `cc5_edition` only otherwise) | `{"result": {"service": "...", "version": "...", "cc5_version": [5, 20, 2228], "cc5_edition": "...", "endpoints": {...}}}` |
| `GET /reload` | Hot-reload `cc5_api` and the extension modules. Dev mode only, token required | `{"result": {"success": true}}` |
| `GET /avatars` | List all scene avatars | `{"result": [{"name": "...", "id": "...", "type": "..."}]}` |
| `GET /avatar/info` | Current avatar details + active morphs | `{"result": {"name": "...", "active_morphs": {...}}}` |
| `GET /morphs/catalog` | Full morph catalog grouped by category | `{"result": {"Category": [{"id": "...", "display_name": "..."}]}}` |

### POST Endpoints

| Endpoint | Parameters | Description |
|----------|-----------|-------------|
| `POST /morph/get` | `morph_id` | Get current morph value |
| `POST /morph/set` | `morph_id`, `value` | Set a morph slider (-1.0 to 1.0) |
| `POST /morphs/set` | `morphs` (array of `{id, value}`) | Set multiple morphs at once (-1.0 to 1.0 each) |
| `POST /avatar/create` | *(none)* | Create a default CC3+ avatar |
| `POST /asset/load` | `file_path`, `target` (optional) | Load a CC5 asset file; character content is applied to `target`, the selected character or the first |
| `POST /scene/select` | `names`, `add` (optional) | Select scene items by name |
| `POST /scene/selection` | *(none)* | List the selection |
| `POST /scene/selection/clear` | *(none)* | Clear the selection |
| `POST /dialog` | *(none)* | The open CC5 dialog and the job waiting on it (served even while a command waits in a dialog) |
| `POST /dialog/answer` | `button` | Click a dialog button by its label |
| `POST /export/fbx` | `output_path`, `options` (optional) | Export avatar as FBX |
| `POST /viewport/capture` | `output_path` (optional) | Capture viewport screenshot |
| `POST /subdivision` | `level` (0-2) | Set HD subdivision level |

POST requests must send `Content-Type: application/json`. All responses follow the envelope format: `{"result": ...}` on success, `{"error": "..."}` on failure.

## Security

- **Localhost only** -- The bridge server binds exclusively to `127.0.0.1`. The MCP server validates that `CC5_BRIDGE_URL` points to localhost before connecting.
- **Token file** -- On first start the plugin writes a random access token to `$LOCALAPPDATA/CC5_MCP_Bridge/token` and reuses it afterwards. The MCP server reads the same file and sends the token on every request. `CC5_BRIDGE_TOKEN` overrides the file on both sides.
- **Token authentication** -- Every endpoint except `GET /health` needs the `X-CC5-Token` header; `/reload` also needs `CC5_DEV_MODE=1`.
- **Host and Content-Type checks** -- The bridge rejects requests whose `Host` header is not `127.0.0.1:<port>` or `localhost:<port>` (blocks DNS rebinding from a browser), and POST requests that are not `Content-Type: application/json` (blocks cross-site form posts).
- **Dev mode off by default** -- `CC5_DEV_MODE` defaults to `0`. Set `CC5_DEV_MODE=1` only for plugin development: it enables `exec_python` (arbitrary code inside CC5), `/reload` and full `/api` discovery. `CC5_ALLOW_EXEC=1` also enables `exec_python` without dev mode.
- **Path validation** -- Both the TypeScript MCP server and the Python plugin validate file paths to prevent path traversal (`..`) attacks. Only allowed file extensions are accepted for asset loading and export.
- **Request size limits** -- The bridge enforces a 1 MB maximum request body size.
- **Thread safety** -- All RLPy API calls are serialized through a command queue and executed on CC5's main thread via QTimer.

## License

MIT. See [LICENSE](LICENSE): the original project is copyright (c) 2026 Yuki Tsuruoka, and the additions are copyright (c) 2026 Chad Josewski.
