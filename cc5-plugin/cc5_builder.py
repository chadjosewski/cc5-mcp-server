"""
Character-building helpers that go beyond morphs: facial profiles, and the switched-off
Headshot photo-to-head. CC5 5.2 adds the AI Mesh Generator: open_ai_mesh_generator opens its panel (or its Task Queue
window) for the user, and list_ai_meshes lists the results it saved, read from disk. Content search lives on the
TypeScript side (browse_content); CC5 5.2's own store search is search_store, a job-only action that searches
Reallusion's Marketplace catalog.
"""

from __future__ import annotations

import os
from typing import Any

import RLPy

import cc5_api
from cc5_pipeline import _raise_on_error, check_path

# Chad's ruling (2026-10-03): switched off. Live in CC5 5.13 (Task 18), RHeadshot.CreateHeadFromPhoto crashed CC5
# (CharacterCreator.exe+0xcc1e1b) in both Headshot modes. Keep the text in sync with HEADSHOT_DISABLED in
# src/recipe.ts. The RLPy implementation is in git history (commit 664b455) for when a later CC5 is re-tested.
HEADSHOT_DISABLED = (
    "headshot_from_photo is switched off because it crashed Character Creator 5. Make the head by hand instead: "
    "use the Headshot plugin inside Character Creator 5.")


def headshot_from_photo(photo_path: Any = None) -> dict[str, Any]:
    """Switched off: fails at once with HEADSHOT_DISABLED and never touches CC5."""
    return {"success": False, "error": HEADSHOT_DISABLED}


def load_facial_profile(file_path: str) -> dict[str, Any]:
    error = check_path(file_path)
    if error:
        return {"success": False, "error": error}
    ext = os.path.splitext(file_path)[1].lower()
    if not (ext.startswith(".cc") or ext.startswith(".i")):
        return {"success": False, "error": f"Not a CC content file: {ext}"}
    if not os.path.isfile(file_path):
        return {"success": False, "error": f"File not found: {file_path}"}
    avatar = cc5_api.get_first_avatar()
    if not avatar:
        return {"success": False, "error": "No avatar in scene"}
    RLPy.RGlobal.BeginAction("Load Facial Profile")
    try:
        _raise_on_error(avatar.GetFacialProfileComponent().LoadProfile(file_path), "LoadProfile")
        RLPy.RGlobal.ObjectModified(avatar, RLPy.EObjectModifiedType_Attribute)
    except Exception as e:
        return {"success": False, "error": str(e)}
    finally:
        RLPy.RGlobal.EndAction()
    return {"success": True}


# --- CC5 5.2: the AI Mesh Generator ---
#
# The generator is a CC5 window the user works in. Live (CC5 5.2) the menu command qtAiMeshMenuDlgAction shows a dock named
# "AI Mesh Generator" beside the viewport (it was already visible, so the trigger opened nothing new) and
# qtAiMeshTaskListAction opens a QML window named "Task Queue" that has no QPushButtons. Neither is modal, so the dialog
# lane never sees them. open_ai_mesh_generator only triggers the command: it fills in no field, clicks no button and
# starts no generation, because a generation spends the user's AI Points. list_ai_meshes only reads folders on disk.
AI_MESH_GENERATOR_ACTION = "qtAiMeshMenuDlgAction"
AI_MESH_QUEUE_ACTION = "qtAiMeshTaskListAction"
# Keep both notes on one double-quoted line: tests/tools/ai-mesh.test.ts reads them by regex.
AI_POINTS_NOTE = "Generating spends your AI Points (100 points = 1 USD); output made on the Free plan is for evaluation only and public. The MCP never starts a generation."
AI_MESH_WINDOW_NOTE = "Nothing was filled in or started. The window is not a modal dialog, so get_cc5_dialog does not report it and answer_cc5_dialog cannot click in it: the user works in it."

# Where the generator saves, below CC5's Custom data path, in Reallusion's manual's layout: Props/AI Mesh/<Mesh
# Type>/<entry>/ holds AI Mesh.json, a .iProp, a .fbx and a .glb, and the concept images lie in Media/Texture/AI Mesh.
# Live (CC5 5.2, Task 18) one generation was saved as Props/AI Mesh/Character/20261031083922_Chad/ with Chad.iprop, a
# .fbx, a .glb and AI Mesh.json (and Chad.json, a Chad.fbm folder and an InputData folder with the input images), and
# no Media/Texture/AI Mesh folder was made.
AI_MESH_FOLDER = "Props/AI Mesh"
AI_MESH_IMAGE_FOLDER = "Media/Texture/AI Mesh"
AI_MESH_IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp", ".tga", ".bmp", ".tif", ".tiff")
# How list_ai_meshes keys the files of an entry: AI Mesh.json by its name, the others by extension (both without regard to
# case). The labels name a kind of file in a note.
AI_MESH_JSON_NAME = "ai mesh.json"
AI_MESH_EXTENSION_KEYS = {".iprop": "iprop", ".fbx": "fbx", ".glb": "glb"}
AI_MESH_FILE_LABELS = {"iprop": ".iProp", "fbx": ".fbx", "glb": ".glb", "json": "AI Mesh.json"}


def open_ai_mesh_generator(queue: Any = False) -> dict[str, Any]:
    """Open CC5 5.2's AI Mesh Generator panel for the user, or with queue its Task Queue window (CC5 5.20 or later).

    It triggers the menu command and nothing else: no field is filled in, no button is clicked and no generation is
    started. A success is {success, queue, object_name, command, already_open, notes}: `command` is the menu text,
    `already_open` is true when CC5 showed the command as checked and trigger_menu_action left it alone in case it is a
    toggle (live, the generator's command did not toggle, A8; whether the Task Queue's does was not recorded), and
    `notes` carry AI_POINTS_NOTE and AI_MESH_WINDOW_NOTE. A failure is
    trigger_menu_action's own: CC5's main window could not be resolved, CC5 has no such command, or it is disabled.
    """
    refusal = cc5_api.needs_cc5_52()
    if refusal is not None:
        return refusal
    if not isinstance(queue, bool):
        return {"success": False, "error": "queue must be true or false"}
    opened = cc5_api.trigger_menu_action(AI_MESH_QUEUE_ACTION if queue else AI_MESH_GENERATOR_ACTION)
    if not opened.get("success"):
        return opened
    return {"success": True, "queue": queue, "object_name": opened["object_name"], "command": opened["text"],
            "already_open": opened.get("already_open") is True, "notes": [AI_POINTS_NOTE, AI_MESH_WINDOW_NOTE]}


def _ai_mesh_images(folder: str) -> list[str]:
    """The image files in `folder` and below it, folder by folder, each in name order; none when it is not there."""
    files, subfolders = cc5_api._disk_listing(folder)
    found = [path for path in files if path.lower().endswith(AI_MESH_IMAGE_EXTENSIONS)]
    for subfolder in subfolders:
        found.extend(_ai_mesh_images(subfolder))
    return found


def _ai_mesh_file_key(name: str) -> str | None:
    """Which part of a result a file is: "json" for AI Mesh.json, "iprop", "fbx" or "glb" by extension, else None."""
    lower = name.lower()
    if lower == AI_MESH_JSON_NAME:
        return "json"
    return AI_MESH_EXTENSION_KEYS.get(os.path.splitext(lower)[1])


def _ai_mesh_entry(mesh_type: str, folder: str, notes: list[str]) -> dict[str, Any]:
    """One result folder as {type, name, folder, iprop?, fbx?, glb?, json?}: the name is the folder's, and a key is there
    only for a file the folder holds. Of several files of one kind the first by name is listed, and a note names them all."""
    name = folder.rsplit("/", 1)[-1]
    entry: dict[str, Any] = {"type": mesh_type, "name": name, "folder": folder}
    found: dict[str, list[str]] = {}
    for path in cc5_api._disk_listing(folder)[0]:
        key = _ai_mesh_file_key(path.rsplit("/", 1)[-1])
        if key is not None:
            found.setdefault(key, []).append(path)
    for key in ("iprop", "fbx", "glb", "json"):
        paths = found.get(key)
        if not paths:
            continue
        entry[key] = paths[0]
        if len(paths) > 1:
            names = [path.rsplit("/", 1)[-1] for path in paths]
            notes.append(f"{mesh_type}/{name} holds {len(paths)} {AI_MESH_FILE_LABELS[key]} files ({', '.join(names)}); "
                         f"only the first, {names[0]}, is listed.")
    return entry


def list_ai_meshes() -> dict[str, Any]:
    """List what CC5 5.2's AI Mesh Generator saved, read from disk (CC5 5.20 or later); it sends nothing to the generator.

    The folders lie below CC5's Custom data path: Props/AI Mesh/<Mesh Type>/<entry>/ for each result and
    Media/Texture/AI Mesh for the concept images (Reallusion's manual's layout; live, a generation was saved under the
    first). A folder that is not there gives an empty list, never an error, and `looked_in` always names the two folders.
    A success is {success, meshes: [{type, name, folder, iprop?, fbx?, glb?, json?}], images, looked_in, notes}.
    """
    refusal = cc5_api.needs_cc5_52()
    if refusal is not None:
        return refusal
    root, notes = cc5_api._custom_data_root()
    mesh_folder = f"{root}/{AI_MESH_FOLDER}"
    image_folder = f"{root}/{AI_MESH_IMAGE_FOLDER}"
    meshes: list[dict[str, Any]] = []
    for type_folder in cc5_api._disk_listing(mesh_folder)[1]:
        mesh_type = type_folder.rsplit("/", 1)[-1]
        for entry_folder in cc5_api._disk_listing(type_folder)[1]:
            meshes.append(_ai_mesh_entry(mesh_type, entry_folder, notes))
    return {"success": True, "meshes": meshes, "images": _ai_mesh_images(image_folder),
            "looked_in": [mesh_folder, image_folder], "notes": notes}


# --- CC5 5.2: search_store, CC5's own store search (W9) ---
#
# RApplication's search calls (CC5 5.2) search Reallusion's catalog as CC5's Content Manager does. Live on CC5 5.2 (the
# controller's probes, ruling R6): a new search text finished in 1.2-1.4 s (WaitForSearchFinish returned True) with 25
# hits in the snapshot ('leather jacket': 2,303 hits in 93 pages); the text CC5 had searched last was not searched again:
# the wait returned False after the full 10 s, and the snapshot stayed as it was. SetSearchPage changed nPage, but no
# change of hits could be shown, so search_store lists the first page only and takes no page (ruling R11). The search
# shows CC5's Smart Search panel (the dock OnlineContentExploreV2). SetSearchContext's main tab defaults to AIStudio, so
# the Marketplace tab is always passed. Image search may need a login or AI Points, so it is refused before any search
# call and never run (ruling R7). The Smart mode, CC5's meaning-based search, is enabled for text (ruling R29, Chad's
# decision after Task 18's two live Smart text searches on CC5 5.2: no login or AI Points prompt and no dialog, and an
# REventCallback for OnRefreshAccountPoints and OnRefreshDAPoints, registered during the second, recorded no event; that
# it costs nothing was not proven): it runs as General does, with its own mode constant. The hits carry no price and no
# store link: the web gives those (STORE_RULE). Each text is one double-quoted line: tests/tools/builder.test.ts reads
# them by regex.
STORE_IMAGE_DISABLED = "Image search is not enabled (it may need a login or AI Points)."
STORE_TIMEOUT = "CC5's store search did not finish within 10 s. CC5 does not search again for the words it searched last (also words searched in its Smart Search panel), so calling search_store again with the same words gives the hits CC5 holds, marked as held, and other words start a new search."
STORE_HELD_NOTE = "CC5 does not repeat a search for the words it searched last, or the new search took longer than 10 s, so the hits it holds may be from an earlier search (or another page of it)."
NO_STORE_SEARCH = "This CC5's Python API has no store search (RApplication.ExecuteSearchByText), which search_store needs (CC5 5.2 has it), so nothing was searched."
# The RLPy constants SetSearchContext takes, by name. The tabs are the same, in this order, as STORE_SUB_TABS in
# src/tools/builder.ts, and the modes (General, and Smart since ruling R29) as STORE_MODES there; a test reads both
# lines. STORE_MODES is the only place the Smart constant is named, and only search_store's text search uses it.
STORE_SUB_TABS = {"Item": "EContentManagerSearchSubTab_Item", "Pack": "EContentManagerSearchSubTab_Pack", "PackItems": "EContentManagerSearchSubTab_PackItems"}
STORE_MODES = {"General": "EContentManagerSearchMode_General", "Smart": "EContentManagerSearchMode_Smart"}
STORE_MAIN_TAB = "EContentManagerSearchMainTab_Marketplace"
# The longest query, as the zod schema in src/tools/builder.ts allows (a test reads this line).
STORE_QUERY_MAX = 200
STORE_WAIT_MS = 10000
# How many content IDs, with nTotal, tell one snapshot from another (ruling R25).
STORE_IDENTITY_IDS = 5

# Rulings R25 and R26: search_store's last search, {key, identity, held}. key is (text, mode, sub_tab); identity is that
# of the snapshot read then, (nTotal, its first STORE_IDENTITY_IDS content IDs), or None when that search did not finish
# within the wait or its results could not be read; held is whether its hits were the ones CC5 held (no new search
# finished). None = no search yet. Main thread only (actions run there). Kept across /reload like cc5_api's
# _cc5_version_info (importlib.reload re-runs this module in the same namespace); lost on a CC5 restart.
_last_store_search: dict[str, Any] | None = globals().get("_last_store_search", None)


def _store_text(value: Any) -> str:
    """A text field of CC5's results, stripped; "" for anything that is not text."""
    return value.strip() if isinstance(value, str) else ""


def _store_argument_error(query: Any, sub_tab: Any, mode: Any) -> str | None:
    """Why an argument of search_store is refused, or None. A mode or tab that is not text (JSON can send a list) is
    refused before a dict lookup could raise on it."""
    if not isinstance(mode, str) or mode not in STORE_MODES:
        return "mode must be General or Smart"
    if not isinstance(sub_tab, str) or sub_tab not in STORE_SUB_TABS:
        return "sub_tab must be Item, Pack or PackItems"
    if not isinstance(query, str) or not query.strip():
        return "query must be the words to search for"
    if len(query.strip()) > STORE_QUERY_MAX:
        return f"query must be at most {STORE_QUERY_MAX} characters"
    return None


def _store_page() -> tuple[dict[str, int], list[Any]]:
    """What CC5 holds now: its page figures (nPage as CC5 reads it; whether pages count from 0 or 1 was not shown live)
    and the entries of its result snapshot. Raises when CC5 cannot give them."""
    info = RLPy.RApplication.GetSearchPaginationInfo()
    page = {"total": int(info.nTotal), "page": int(info.nPage), "page_count": int(info.nPageCount),
            "page_size": int(info.nPageSize)}
    return page, list(RLPy.RApplication.GetSearchResultSnapshot())


def _store_identity(page: dict[str, int], entries: list[Any]) -> tuple[Any, ...]:
    """Ruling R25: what tells one snapshot from another, (nTotal, its first STORE_IDENTITY_IDS content IDs)."""
    return page["total"], tuple(_store_text(entry.strContentID) for entry in entries[:STORE_IDENTITY_IDS])


def _store_path(content_id: str) -> str | None:
    """The file path CC5 gives for an installed hit, or None when it gives none (an empty answer, not text, or an
    error)."""
    try:
        path = RLPy.RApplication.GetFilePathByContentID(content_id)
    except Exception:
        return None
    return _store_text(path) or None


def _store_hit(entry: Any) -> dict[str, Any]:
    """One entry of CC5's snapshot as {name, content_id, installed, purchased, pack, trial, thumbnail_url, path?}.

    A flag counts only when CC5 gives True. trial is bIsContentTriable, or bIsItemOfPackTriable: the item can be tried
    with its pack; never for a purchased hit (Task 18, live CC5 5.2: a purchased hit also had bIsContentTriable True,
    and read "purchased, trial"). path is GetFilePathByContentID's, read for an installed hit only, and left out when CC5
    gives none.
    """
    content_id = _store_text(entry.strContentID)
    installed = entry.bIsInstalled is True
    purchased = entry.bIsPurchased is True
    hit: dict[str, Any] = {
        "name": _store_text(entry.strDisplayName), "content_id": content_id, "installed": installed,
        "purchased": purchased, "pack": entry.bIsPack is True,
        "trial": not purchased and (entry.bIsContentTriable is True or entry.bIsItemOfPackTriable is True),
        "thumbnail_url": _store_text(entry.strThumbnailUrl)}
    if installed and content_id:
        path = _store_path(content_id)
        if path:
            hit["path"] = path
    return hit


def _store_result(text: str, sub_tab: str, page: dict[str, int], entries: list[Any],
                  held: bool = False) -> dict[str, Any]:
    """The answer for what CC5 holds: the query, the tab, the page figures and every hit of the snapshot, in CC5's
    order. `held` (rulings R25, R26): no new search for these words finished, so the hits are what CC5 holds, with
    STORE_HELD_NOTE."""
    result: dict[str, Any] = {"success": True, "query": text, "sub_tab": sub_tab}
    result.update(page)
    result["hits"] = [_store_hit(entry) for entry in entries]
    if held:
        result["held"] = True
    result["notes"] = [STORE_HELD_NOTE] if held else []
    return result


def search_store(query: Any, sub_tab: Any = "Item", mode: Any = "General", image_path: Any = None) -> dict[str, Any]:
    """Search Reallusion's Marketplace catalog with CC5 5.2's own store search (CC5 5.20 or later); a job-only action,
    as WaitForSearchFinish holds CC5's main thread for up to 10 s. Nothing in the scene is touched.

    It refuses below CC5 5.2 first, then a CC5 without RApplication.ExecuteSearchByText, then an image
    (STORE_IMAGE_DISABLED, before any search call: ruling R7), then a bad argument. The mode is General (keywords) or
    Smart (CC5's meaning-based search, ruling R29); both search the text, with the Marketplace tab, and keep their own
    key. The query is stripped. A success is {success, query, sub_tab, total, page, page_count, page_size, hits, notes}
    (and held, below): the first page of hits (ruling R11), each as _store_hit gives it.

    Rulings R25 and R26: _last_store_search keeps {key, identity, held} for the last search, where key is (text, mode,
    sub_tab). CC5 does not search again for the words it searched last (live: the wait then returns False after the full
    10 s), also words searched in its Smart Search panel.
    (1) The kept key, while CC5 still holds the snapshot read then (its identity, _store_identity, is unchanged), gives
        that snapshot: no search and no wait, held as kept.
    (2) The kept key with no identity (that search did not finish, or its results could not be read) reads the snapshot
        CC5 holds, with no search and no wait, keeps its identity, and gives it held.
    (3) Otherwise SetSearchContext (with the Marketplace tab), ExecuteSearchByText and WaitForSearchFinish(10000) run.
        A wait that returns True gives the results read, kept as not held. One that does not gives, for the kept key,
        the snapshot CC5 holds, kept and marked held; for a new key, STORE_TIMEOUT, with the key kept without an
        identity, so that the same words next time are case (2).
    A held answer carries STORE_HELD_NOTE. Results that cannot be read after the wait keep the key without an identity
    too. An RLPy error in the search calls keeps what was kept before.
    """
    global _last_store_search
    refusal = cc5_api.needs_cc5_52()
    if refusal is not None:
        return refusal
    if not hasattr(RLPy.RApplication, "ExecuteSearchByText"):
        return {"success": False, "error": NO_STORE_SEARCH}
    if image_path is not None:
        return {"success": False, "error": STORE_IMAGE_DISABLED}
    error = _store_argument_error(query, sub_tab, mode)
    if error:
        return {"success": False, "error": error}
    text = query.strip()
    key = (text, mode, sub_tab)
    kept = _last_store_search
    same_key = kept is not None and kept.get("key") == key
    if same_key and kept.get("identity") is None:
        # (2) That search did not finish, and CC5 would not run it again: what it holds is the answer.
        try:
            page, entries = _store_page()
            result = _store_result(text, sub_tab, page, entries, held=True)
            identity = _store_identity(page, entries)
        except Exception as e:
            return {"success": False, "error": f"CC5's store search results could not be read: {e}"}
        _last_store_search = {"key": key, "identity": identity, "held": True}
        return result
    if same_key:
        # (1)
        try:
            page, entries = _store_page()
            unchanged = _store_identity(page, entries) == kept.get("identity")
        except Exception:
            unchanged = False  # what CC5 holds could not be read: search again
        if unchanged:
            try:
                return _store_result(text, sub_tab, page, entries, held=kept.get("held") is True)
            except Exception as e:
                return {"success": False, "error": f"CC5's store search results could not be read: {e}"}
    # (3)
    try:
        RLPy.RApplication.SetSearchContext(getattr(RLPy, STORE_MODES[mode]), getattr(RLPy, STORE_MAIN_TAB),
                                           getattr(RLPy, STORE_SUB_TABS[sub_tab]))
        RLPy.RApplication.ExecuteSearchByText(text)
        finished = RLPy.RApplication.WaitForSearchFinish(STORE_WAIT_MS) is True
    except Exception as e:
        return {"success": False, "error": f"CC5's store search failed: {e}"}
    if not finished and not same_key:
        _last_store_search = {"key": key, "identity": None, "held": True}
        return {"success": False, "error": STORE_TIMEOUT}
    try:
        page, entries = _store_page()
        result = _store_result(text, sub_tab, page, entries, held=not finished)
        identity = _store_identity(page, entries)
    except Exception as e:
        # These are now the words CC5 searched last, which it would not search again: the next call reads what it holds
        # (case 2).
        _last_store_search = {"key": key, "identity": None, "held": True}
        return {"success": False, "error": f"CC5's store search results could not be read: {e}"}
    _last_store_search = {"key": key, "identity": identity, "held": not finished}
    return result


ACTIONS: dict[str, Any] = {
    "headshot_from_photo": lambda p: headshot_from_photo(),
    "load_facial_profile": lambda p: load_facial_profile(p["file_path"]),
    "open_ai_mesh_generator": lambda p: open_ai_mesh_generator(p.get("queue", False)),
    "list_ai_meshes": lambda p: list_ai_meshes(),
    "search_store": lambda p: search_store(p["query"], p.get("sub_tab", "Item"), p.get("mode", "General"),
                                           p.get("image_path")),
}
POST_ROUTES: dict[str, str] = {
    "/builder/facial_profile": "load_facial_profile",
    "/builder/ai_mesh/open": "open_ai_mesh_generator",
    "/builder/ai_mesh/list": "list_ai_meshes",
}
REQUIRED_PARAMS: dict[str, list[str]] = {
    "load_facial_profile": ["file_path"],
    "search_store": ["query"],  # job-only: no POST route
}
