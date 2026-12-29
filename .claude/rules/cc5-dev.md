# CC5 MCP Server — Development Rules

## Bridge Operations

- The bridge starts automatically when CC5 launches (port 5101; live starts took up to about 70 seconds, and `scripts/cc5-restart.ps1` waits up to 240 s, F-93)
- Check whether the bridge is alive: `curl -s http://127.0.0.1:5101/health`
- CC5 runs the installed copy of the plugin (`C:\Program Files\Reallusion\Character Creator 5\Bin64\OpenPlugin\CC5_MCP_Bridge\`), not the repo, and `/reload` re-imports that copy. After changing `cc5_api.py`, `cc5_changes.py` or an extension module (`cc5_pipeline.py`, `cc5_skin.py`, `cc5_builder.py`, `cc5_scene.py`), update the installed copy: re-run `install-plugin.ps1` (Administrator PowerShell; it copies every `cc5-plugin/*.py`, new modules included) or copy each changed or new `.py` into that folder, then `/reload` (needs `CC5_DEV_MODE=1` and the `X-CC5-Token` header: `curl -H "X-CC5-Token: $(cat $LOCALAPPDATA/CC5_MCP_Bridge/token)" http://127.0.0.1:5101/reload`). Without the copy, `/reload` reports success and nothing changes.
- After changing server.py or main.py: re-run `install-plugin.ps1`, then restart CC5

## Important Notes When Restarting CC5

When CC5 needs a restart, always use this order:
1. **Ask the user before quitting CC5.** The user saves their work and closes CC5. Never kill it with `taskkill //F` (or `Stop-Process`): unsaved work is lost.
2. Launch with `CharacterCreator.exe &`
3. Wait for the bridge to start (poll the health check, up to 240 s; with no answer by then, check the CC5 window: the 3D Creator / AI Studio chooser, a startup dialog)
4. **Never send keys or clicks to CC5.** The user answers CC5's startup dialogs themselves (until they do, the viewport does not render correctly):
   - "Unsaved project data found": OK restores the auto-saved changes, Cancel discards them. Exception (Chad, 2026-10-05, F-52): a CC5 launched with `CC5_RECOVERY_ANSWER=cancel` (`scripts/cc5-restart.ps1` does this by default; from bash: `CC5_RECOVERY_ANSWER=cancel "/c/Program Files/.../CharacterCreator.exe" &`) has the plugin answer Cancel itself; tell the user when `get_cc5_dialog` reports it
   - Welcome screen: tick "Don't show this again" (it then stays closed), or close it by hand

## Viewport Capture

`capture_viewport` uses a three-stage fallback: RenderImage → ForceViewportUpdate+retry → Windows screenshot.
After a .ccProject is loaded, RenderImage sometimes does not work, so the fallback is important.
The capture undoes its own render step (F-53), and a render made while CC5 still loads a file's images took the load back with it (F-104). So the queue holds `capture_viewport` and `replace_mesh_from_obj` (`server.SETTLE_ACTIONS`) until 0.3 s after the previous command and until CC5's image load is done (at most 20 s), and a capture whose own undo still changed the scene redoes once, with a WARNING note. That check sees only objects and worn items, not a material, texture, preset or morph change, so a capture that runs while `server._images_loading` is still set (after those 20 s) does not undo its own step at all, with a WARNING (batch F review #2). A failed capture has its notes in `error` too, one line each: the bridge answers it with HTTP 400, and the MCP server keeps only `error` (batch F review #5).

## Code Change Workflow

1. Add the Python function to the feature module (`cc5_pipeline.py` / `cc5_skin.py` / `cc5_builder.py` / `cc5_scene.py`, or a new module appended to `server.EXTENSION_MODULES`). A helper module without ACTIONS (`cc5_changes.py`) is imported where it is used and never added to `server.EXTENSION_MODULES` (`load_extensions` needs ACTIONS).
2. Register it in that module's module-level `ACTIONS`, `POST_ROUTES`, `REQUIRED_PARAMS` (`server.load_extensions` merges them); do not add new actions to `_auto_patch_server()` or to server.py's tables — `_auto_patch_server` is legacy for `cc5_api` only.
3. After changing `cc5_api.py`, `cc5_changes.py` or an extension module (`cc5_pipeline.py`, `cc5_skin.py`, `cc5_builder.py`, `cc5_scene.py`), update the installed copy CC5 runs: re-run `install-plugin.ps1` (Administrator PowerShell; it copies every `cc5-plugin/*.py`, new modules included) or copy each changed or new `.py` into `C:\Program Files\Reallusion\Character Creator 5\Bin64\OpenPlugin\CC5_MCP_Bridge\`. Then `/reload` (needs `CC5_DEV_MODE=1` and the `X-CC5-Token` header: `curl -H "X-CC5-Token: $(cat $LOCALAPPDATA/CC5_MCP_Bridge/token)" http://127.0.0.1:5101/reload`). A `server.py` or `main.py` change needs the reinstall and a CC5 restart instead.
4. Live test with `curl` — every request except `/health` needs the same `-H "X-CC5-Token: $(cat $LOCALAPPDATA/CC5_MCP_Bridge/token)"` header
5. Add the TypeScript side (types.ts → cc5-bridge.ts → tools/*.ts → index.ts), then the README.md and CLAUDE.md tool counts (tests/index-wiring.test.ts)
6. Check the build with `npm run build`
7. Check the tests with `npm test` and `npm run test:py` (the Python suite includes `tests/py/test_py38_compat.py`, the check against CC5's Python 3.8.8)

## RLPy API Reference

- Complete API reference: `docs/rlpy-api-reference.md` (5,786 lines), generated from CC5 5.2's `Bin64/RLPy.py` (5.20.2228) by `scripts/gen_rlpy_reference.py`
- 181 classes, 102 Enum groups, 323 global functions (the header's 227 classes also count the 43 vector types and three helper classes: `_SwigNonDynamicMeta`, `SwigPyIterator`, `_REnumNamespace`)
- Rows added since the CC5.1 reference end with *(new since CC5.1)* (262 rows), and rows that read differently there with *(changed since CC5.1)* (8: `OnRefreshDAPoints`, `SaveProject`, `RemoveAllAnimations`, `RemoveTriggeredByAnimation` and `CreateRDockWidget`, three of them also as global functions). A mark says only that the row is not in the CC5.1 reference, not in which release it came: that reference also lacks calls CC5.1 had (`ECameraLocationType`, `RICamera.SetCameraLocation`, which `frame_camera` ran live on CC5 5.10.1723 and 5.13), and the legend says neither mark dates a row
- The format leaves out SWIG properties (data members such as `RSearchResultSnapshot`'s and `RMeshInfo`'s fields), every return type and the overloads behind `(*args)` rows, which only RLPy.py's docstrings give (the generator copies def heads only), and the hand-written end of 5.2's RLPy.py: `RMeshTool.ComputeMeshInfo`, `InspectObjUv` and `PrecheckBakeTexture` are rebound there to return a plain tuple `(RStatus, result)` (the module-level `RMeshTool_ComputeMeshInfo`, `RMeshTool_InspectObjUv` and `RMeshTool_PrecheckBakeTexture` still return the SWIG pair), `RUi.SetViewportLabels` is rebound to a wrapper that also takes a Python list or tuple of labels (the reference shows `SetViewportLabels(*args)`), the namespace objects `EContentManagerSearchMainTab`, `EContentManagerSearchMode` and `EContentManagerSearchSubTab` (`.Marketplace`, `.Smart`, `.Item`, ...) show only as three Non-Enum rows `= _REnumNamespace()` (their `EContentManagerSearch*_<Name>` constants are listed as enums), and snake_case aliases of the search results' fields are not shown. Read `Bin64/RLPy.py` for those
- After a CC5 update, regenerate it: `py -3 -I scripts/gen_rlpy_reference.py "C:/Program Files/Reallusion/Character Creator 5/Bin64/RLPy.py" docs/rlpy-api-reference.md --since docs/rlpy-api-reference.md` (the old file is read before anything is written; the CC5 version is `--cc5-version` when it is given, else that of the `CharacterCreator.exe` beside RLPy.py). Rows only the old reference has are printed, not written
- When adding a new feature, first confirm in this file that the API exists

## RLPy Constraints

- RLPy is NOT thread-safe — it can only be called from the main thread via QTimer
- SWIG bindings — invalid arguments can cause a C++ segfault
- Always validate arguments before calling RLPy
- `BeginAction()` / `EndAction()` — always wrap modifying operations in these. Guarantee EndAction with try/finally
- `ObjectModified()` — always call it after a change (required for the viewport to update)

## How the Plugin Works

- Entry points: `initialize_plugin()` / `uninitialize_plugin()` (load/unload are not supported)
- Plugin info: `rl_plugin_info = {"ap": "iClone", "ap_version": "8.0"}`
- CC5 is built on the iClone 8 engine — `"Character Creator"` and `"4.0"` are not recognized
- PySide2 required (PySide6 not supported)
- CC5 5.13 and 5.2 run Python 3.8.8 (F-96, live 2026-10-07; CC5 5.2 live 2026-10-30, which also loads python310.dll for its USD libraries only), so the plugin may use no Python 3.9+ feature (e.g. `list[str]` or `X | None` outside annotations, `str.removeprefix`, `match`), and every module with annotations needs `from __future__ import annotations`. `tests/py/test_py38_compat.py` checks every `cc5-plugin/*.py`; outside annotations it refuses `[...]` on a builtin generic or on `collections.*`, `collections.abc.*`, `queue.Queue`, `re.Pattern` and `re.Match` (also through an import alias), a `|` with a builtin type, `None` or a typing name (`Any`, `Optional`, `Union`, `Callable`, ...) on either side, and any `|` in the classes `isinstance()` or `issubclass()` takes. RLPy enum flag ORs stay allowed. It checks a fixed list, not every 3.9+ feature (batch F review #32): two classes or two dict variables joined with `|`, and library names not on its list (`tomllib`, `itertools.pairwise`), pass, so keep to 3.8 by hand too
- Every tool added for CC5 5.2 calls `cc5_api.needs_cc5_52()` first and returns its refusal (`NEEDS_CC5_52`) below CC5 5.20, or when CC5's version could not be read, even where its RLPy calls exist on 5.13: only 5.2 was checked live. Compare versions as integer tuples (`at_least(5, 20)`; CC5 5.2 reports [5, 20, 2228], 5.13 reports minor 13), never as strings or decimals. The older tools keep working on 5.13, which only the fake-RLPy tests cover, except `create_actor_mixer`: rewritten for ActorMIXER 1.1, it refuses below 5.20 with `MIXER_NEEDS_11`
- Never call `RICloth.SetClotheType` or `RIAccessory.SetVisible`: on CC5 5.2 both return Success, but the first types a garment Upper unless the value is Upper, Shoes or Gloves, and the second changes nothing `IsVisible` reads (live 2026-10-30); a test scans every plugin module for each call (`SetVisible` on any class: RIProp and RIAvatar have one too). No tool fills in, clicks or starts anything in an AI Mesh window (a generation spends the user's AI Points): `server.answer_dialog` refuses the modal "Rigging Options" window CC5 shows after a generation, by its title (`_USER_ONLY_TITLES`, ruling R28; the window was seen live 2026-10-31, the refusal is covered by tests), and `answer_cc5_dialog` checks the same before it sends a click. None answers ActorMIXER 1.1's overwrite question (its No is no cancel: it saves the set again as `<name>_0`), and no tool fills in, clicks or cancels an ActorMIXER Create Mixer Assets window the user opened: `create_actor_mixer` refuses while one is already open (`MIXER_ALREADY_OPEN`), and `answer_dialog` refuses a modal one as ActorMIXER's own. Send `RICloth.SetClothConformValue` only the five names `GetClothConformValue` read a value for (`VERIFIED_CONFORM_NAMES`): CC5 read -1 for every other name tried, names with spaces too (live 2026-10-31); and only values in the range of CC5's own control for each (`CONFORM_BOUNDS`, ruling R31, read from CC5's spin boxes 2026-10-31: IncreaseSize 0-5, Margin 0-3, Iteration 0-3, SubdivisionLevel 0-3 and Smooth 0-5, the last three whole numbers)
- Run a CC5 menu command that opens a window or panel with `cc5_api.trigger_menu_action`; it does not suit a checkable option, which it would never switch off. It finds the command by its whole objectName in the menu bar (`_find_menu_action` skips an entry it cannot read), leaves a checked one alone, enabled or not, in case it is a toggle whose window or panel is open, answering `already_open: true`, and refuses a disabled one (ruling R12: live, only Window > Cloth Layer Settings' command was seen to toggle its panel shut, A10 in docs/testing/cc5-52-findings.md; the AI Mesh Generator's was seen not to toggle, A8; whether Transfer Skin Weights' and the Task Queue's commands toggle was not recorded). After a skin-weight transfer, look the item up by the ID it had before the call before trying its name: CC5 renamed a worn garment (Slim Jeans to Slim_Jeans, same ID; ruling R32, live 2026-10-31). A garment is clothing before the call too, and CC5 reports Success for any template name (ruling R9), so claim a transfer for one only when its name or cloth type changed

## Tests

- Unit tests: `npm test` (TypeScript) and `npm run test:py` (Python plugin, fake RLPy). `test:py` runs under the developer's Python, so `tests/py/test_py38_compat.py` checks the plugin's source against CC5's Python 3.8 (F-96)
- Coverage: `npm run test:coverage` (80%+ threshold)
- Live test: send requests directly to the bridge with `curl`; every request except `/health` needs the same `-H "X-CC5-Token: $(cat $LOCALAPPDATA/CC5_MCP_Bridge/token)"` header
- API discovery: `curl -H "X-CC5-Token: $(cat $LOCALAPPDATA/CC5_MCP_Bridge/token)" http://127.0.0.1:5101/api` (the full endpoint list needs `CC5_DEV_MODE=1`)
