from __future__ import annotations

import ast
import glob
import importlib
import os
import shutil
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

import _support
from test_auth import BridgeTestCase
from test_menu_action import _Action, _fake_qt, submenu, window


class BuilderTest(unittest.TestCase):
    def setUp(self):
        self.rl = _support.install_fake_rlpy()
        self.b = _support.fresh_import("cc5_builder")
        self.dir = tempfile.mkdtemp()

    def _file(self, name):
        p = os.path.join(self.dir, name)
        open(p, "wb").close()
        return p

    # Chad's ruling (2026-10-03): live, CreateHeadFromPhoto crashed CC5 5.13 in both Headshot modes, so the tool
    # is switched off. It must fail at once with a plain "do it by hand in CC5" message and never touch CC5.
    def test_headshot_is_switched_off_and_never_touches_cc5(self):
        photo = self._file("face.jpg")
        self.rl.reset_mock()
        r = self.b.headshot_from_photo(photo)
        self.assertFalse(r["success"])
        self.assertEqual(r["error"], self.b.HEADSHOT_DISABLED)
        self.assertIn("Headshot plugin inside Character Creator 5", r["error"])
        self.assertEqual(self.rl.mock_calls, [])

    def test_headshot_action_fails_with_the_same_message_whatever_the_params(self):
        self.rl.reset_mock()
        for params in ({"photo_path": self._file("face.jpg")}, {"photo_path": "C:/no/such.gif"}, {}):
            r = self.b.ACTIONS["headshot_from_photo"](params)
            self.assertEqual(r, {"success": False, "error": self.b.HEADSHOT_DISABLED})
        self.assertNotIn("headshot_from_photo", self.b.REQUIRED_PARAMS)
        self.assertEqual(self.rl.mock_calls, [])

    def test_facial_profile_loads(self):
        avatar = mock.MagicMock()
        with mock.patch.object(self.b.cc5_api, "get_first_avatar", return_value=avatar):
            r = self.b.load_facial_profile(self._file("ext.ccFacialProfile"))
        self.assertTrue(r["success"])
        avatar.GetFacialProfileComponent.return_value.LoadProfile.assert_called_once()

    def test_facial_profile_error_status(self):
        avatar = mock.MagicMock()
        avatar.GetFacialProfileComponent.return_value.LoadProfile.return_value.IsError.return_value = True
        with mock.patch.object(self.b.cc5_api, "get_first_avatar", return_value=avatar):
            r = self.b.load_facial_profile(self._file("ext.ccFacialProfile"))
        self.assertFalse(r["success"])


# --- CC5 5.2: the AI Mesh Generator (open its window for the user, list what it saved) ---

AI_POINTS_NOTE = ("Generating spends your AI Points (100 points = 1 USD); output made on the Free plan is for evaluation "
                  "only and public. The MCP never starts a generation.")
WINDOW_NOTE = ("Nothing was filled in or started. The window is not a modal dialog, so get_cc5_dialog does not report it "
               "and answer_cc5_dialog cannot click in it: the user works in it.")
GENERATOR, QUEUE = "qtAiMeshMenuDlgAction", "qtAiMeshTaskListAction"
FALLBACK_ROOT = "C:/Users/Public/Documents/Reallusion/Reallusion Custom"
FALLBACK_NOTE = f"CC5 did not give its Custom data path, so the files were looked for under {FALLBACK_ROOT}."
# src/build-session.ts BLOCKED_PREFIXES (read from that file): a plugin refusal that starts with one is taken for a dialog
# stop by a recipe or a batch, so none of these tools' texts may.
BLOCKED_PREFIXES = _support.BLOCKED_PREFIXES


class AiMeshTestCase(unittest.TestCase):
    """CC5 5.2 (reported as 5.20.2228) on the fake RLPy; CC5's menu bar and Qt are faked when a test opens menus."""

    def setUp(self):
        self.rl = _support.install_fake_rlpy()
        self.rl.RApplication.GetProductVersion.return_value = [5, 20, 2228]
        self.rl.RUi.GetMainWindow.return_value = 4242       # the main window's address, as RLPy gives it
        self.b = _support.fresh_import("cc5_builder")
        self.api = self.b.cc5_api
        self.timer_calls: list = []
        self.wrapped: list = []

    def set_version(self, *version):
        self.api._cc5_version_info = None
        self.rl.RApplication.GetProductVersion.return_value = list(version)
        self.api.remember_cc5_version()

    def open_menus(self, *bar_entries):
        """CC5 with these entries in its menu bar, reached through fake RLPy, shiboken2 and PySide2. The fake QtWidgets
        holds only QMainWindow: code that looked up a button or any other widget class would fail on the import."""
        patcher = mock.patch.dict(sys.modules, _fake_qt(window(*bar_entries), self.timer_calls, self.wrapped))
        patcher.start()
        self.addCleanup(patcher.stop)


class OpenAiMeshGeneratorTest(AiMeshTestCase):
    GENERATOR_OPENED = {"success": True, "object_name": GENERATOR, "text": "AI Mesh Generator..."}
    QUEUE_OPENED = {"success": True, "object_name": QUEUE, "text": "AI Mesh Task Queue..."}

    def test_open_refuses_below_5_2(self):
        self.set_version(5, 13, 2031)
        with mock.patch.object(self.api, "trigger_menu_action") as trigger:
            for queue in (False, True):
                r = self.b.open_ai_mesh_generator(queue)
                self.assertEqual(r, self.api.needs_cc5_52())
                self.assertFalse(r["success"])
                self.assertIn("this CC5 reports 5.13.2031", r["error"])
        trigger.assert_not_called()

    def test_open_refuses_when_the_version_is_unknown(self):
        self.api._cc5_version_info = None
        self.rl.RApplication.GetProductVersion.side_effect = RuntimeError("SWIG")
        with mock.patch.object(self.api, "trigger_menu_action") as trigger:
            r = self.b.open_ai_mesh_generator()
        self.assertFalse(r["success"])
        self.assertIn("no readable version", r["error"])
        trigger.assert_not_called()

    def test_open_checks_the_version_before_the_arguments(self):
        self.set_version(5, 13, 2031)
        self.assertIn("this CC5 reports 5.13.2031", self.b.open_ai_mesh_generator("yes")["error"])

    def test_open_triggers_the_generator_command(self):
        with mock.patch.object(self.api, "trigger_menu_action", return_value=self.GENERATOR_OPENED) as trigger:
            r = self.b.open_ai_mesh_generator()
        trigger.assert_called_once_with(GENERATOR)
        self.assertEqual(r, {"success": True, "queue": False, "object_name": GENERATOR, "command": "AI Mesh Generator...",
                             "already_open": False, "notes": [AI_POINTS_NOTE, WINDOW_NOTE]})

    def test_open_queue(self):
        with mock.patch.object(self.api, "trigger_menu_action", return_value=self.QUEUE_OPENED) as trigger:
            r = self.b.open_ai_mesh_generator(True)
        trigger.assert_called_once_with(QUEUE)
        self.assertEqual(r, {"success": True, "queue": True, "object_name": QUEUE, "command": "AI Mesh Task Queue...",
                             "already_open": False, "notes": [AI_POINTS_NOTE, WINDOW_NOTE]})

    def test_a_window_that_is_already_open_is_left_open_and_the_reply_says_so(self):
        # trigger_menu_action leaves a checked command alone in case it is a toggle whose window is open (ruling R12; live
        # only Cloth Layer Settings' command was seen to toggle shut). Live (Task 18, A8) the generator's command does not
        # toggle, as a second call left its panel open; whether the Task Queue's does was not recorded. Either reply says
        # so if CC5 ever reports one checked.
        for queue, name, text in ((False, GENERATOR, "AI Mesh Generator..."), (True, QUEUE, "AI Mesh Task Queue...")):
            with self.subTest(queue=queue):
                command = _Action(text.replace("AI Mesh ", "AI Mesh &"), name, checkable=True, checked=True)
                self.open_menus(submenu("&Window", command))
                self.assertEqual(self.b.open_ai_mesh_generator(queue), {
                    "success": True, "queue": queue, "object_name": name, "command": text, "already_open": True,
                    "notes": [AI_POINTS_NOTE, WINDOW_NOTE]})
                self.assertEqual(command.triggered, 0)

    def test_the_notes_are_the_fixed_texts(self):
        self.assertEqual(self.b.AI_POINTS_NOTE, AI_POINTS_NOTE)
        self.assertEqual(self.b.AI_MESH_WINDOW_NOTE, WINDOW_NOTE)

    def test_only_the_menu_command_is_triggered(self):
        generator = _Action("AI Mesh &Generator...", GENERATOR)
        queue = _Action("AI Mesh &Task Queue...", QUEUE)
        generate = _Action("&Generate", "qtGenerateAction")         # nothing but the one command is ever triggered
        self.open_menus(submenu("&Window", generator, queue), submenu("&Modify", generate))
        r = self.b.open_ai_mesh_generator()
        self.assertEqual((r["success"], r["command"]), (True, "AI Mesh Generator..."))
        self.assertEqual([a.triggered for a in (generator, queue, generate)], [1, 0, 0])
        r = self.b.open_ai_mesh_generator(True)
        self.assertEqual((r["success"], r["command"]), (True, "AI Mesh Task Queue..."))
        self.assertEqual([a.triggered for a in (generator, queue, generate)], [1, 1, 0])
        self.assertEqual(self.timer_calls, [])                      # triggered at once, never through QTimer.singleShot

    def test_open_touches_neither_the_scene_nor_the_undo_history(self):
        self.open_menus(submenu("&Window", _Action("AI Mesh &Generator...", GENERATOR)))
        self.assertTrue(self.b.open_ai_mesh_generator()["success"])
        self.assertEqual(self.rl.RScene.mock_calls, [])
        self.rl.RGlobal.BeginAction.assert_not_called()
        self.rl.RGlobal.ObjectModified.assert_not_called()

    def test_a_disabled_command_opens_nothing_and_says_so(self):
        generator = _Action("AI Mesh &Generator...", GENERATOR, enabled=False)
        self.open_menus(submenu("&Window", generator))
        self.assertEqual(self.b.open_ai_mesh_generator(),
                         {"success": False, "error": "CC5's menu command \"AI Mesh Generator...\" is disabled right now, "
                                                     "so nothing was opened."})
        self.assertEqual(generator.triggered, 0)

    def test_a_cc5_without_the_command_says_so(self):
        self.open_menus(submenu("&Window", _Action("&Open", "qtOpenAction")))
        self.assertEqual(self.b.open_ai_mesh_generator(True),
                         {"success": False, "error": f"CC5 has no menu command {QUEUE} (update CC5 or the plug-in that adds it)."})

    def test_the_menu_commands_error_comes_back_as_it_is(self):
        error = {"success": False, "error": "Could not resolve CC5 main window (RUi.GetMainWindow / shiboken2)"}
        with mock.patch.object(self.api, "trigger_menu_action", return_value=error):
            self.assertEqual(self.b.open_ai_mesh_generator(), error)

    def test_a_queue_that_is_not_true_or_false_is_refused_before_cc5(self):
        with mock.patch.object(self.api, "trigger_menu_action") as trigger:
            for bad in ("yes", "true", 1, 0, None, [], {}):
                with self.subTest(queue=bad):
                    self.assertEqual(self.b.open_ai_mesh_generator(bad), {"success": False, "error": "queue must be true or false"})
        trigger.assert_not_called()


class ListAiMeshesTest(AiMeshTestCase):
    """The generator's output folders, read from disk: Props/AI Mesh/<Mesh Type>/<entry>/ (AI Mesh.json, .iProp, .fbx,
    .glb) and the concept images in Media/Texture/AI Mesh, both below CC5's Custom data path (Reallusion's manual)."""

    def setUp(self):
        super().setUp()
        self.custom = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.custom, True)
        self.root = self.custom.replace("\\", "/")               # how the plugin spells a path
        self.rl.RApplication.GetCustomDataPath.return_value = self.custom
        self.looked_in = [f"{self.root}/Props/AI Mesh", f"{self.root}/Media/Texture/AI Mesh"]

    def entry(self, mesh_type, name, *files):
        """The result folder Props/AI Mesh/<mesh_type>/<name> holding these empty files; its path."""
        folder = os.path.join(self.custom, "Props", "AI Mesh", mesh_type, name)
        os.makedirs(folder)
        for file in files:
            open(os.path.join(folder, file), "wb").close()
        return folder.replace("\\", "/")

    def image(self, *parts):
        """An empty file below Media/Texture/AI Mesh; its path."""
        path = os.path.join(self.custom, "Media", "Texture", "AI Mesh", *parts)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, "wb").close()
        return path.replace("\\", "/")

    def empty(self, **changes):
        return dict({"success": True, "meshes": [], "images": [], "looked_in": self.looked_in, "notes": []}, **changes)

    def test_list_reads_the_ai_mesh_folders(self):
        folder = self.entry("Prop", "1 Cowboy Hat", "AI Mesh.json", "Cowboy Hat.iProp", "Cowboy Hat.fbx", "Cowboy Hat.glb",
                            "preview.txt")
        concept = [self.image("concept_1.png"), self.image("concept_2.jpg")]
        self.image("notes.txt")                                  # not an image
        self.assertEqual(self.b.list_ai_meshes(), {
            "success": True,
            "meshes": [{"type": "Prop", "name": "1 Cowboy Hat", "folder": folder, "iprop": f"{folder}/Cowboy Hat.iProp",
                        "fbx": f"{folder}/Cowboy Hat.fbx", "glb": f"{folder}/Cowboy Hat.glb",
                        "json": f"{folder}/AI Mesh.json"}],
            "images": concept, "looked_in": self.looked_in, "notes": []})

    def test_list_missing_folder_is_empty_with_looked_in(self):
        # Nothing was generated yet: neither folder is there, and that is no error.
        self.assertEqual(self.b.list_ai_meshes(), self.empty())

    def test_a_custom_folder_that_is_not_there_is_empty_too(self):
        self.rl.RApplication.GetCustomDataPath.return_value = os.path.join(self.custom, "gone")
        gone = f"{self.root}/gone"
        self.assertEqual(self.b.list_ai_meshes(), self.empty(looked_in=[f"{gone}/Props/AI Mesh", f"{gone}/Media/Texture/AI Mesh"]))

    def test_only_one_of_the_two_folders_is_there(self):
        folder = self.entry("Prop", "1 Hat", "Hat.iProp")
        self.assertEqual(self.b.list_ai_meshes(),
                         self.empty(meshes=[{"type": "Prop", "name": "1 Hat", "folder": folder, "iprop": f"{folder}/Hat.iProp"}]))
        shutil.rmtree(os.path.join(self.custom, "Props"))
        concept = self.image("a.png")
        self.assertEqual(self.b.list_ai_meshes(), self.empty(images=[concept]))

    def test_the_mesh_folder_with_nothing_in_it_is_empty(self):
        os.makedirs(os.path.join(self.custom, "Props", "AI Mesh"))
        os.makedirs(os.path.join(self.custom, "Media", "Texture", "AI Mesh"))
        self.assertEqual(self.b.list_ai_meshes(), self.empty())

    def test_types_and_entries_are_listed_by_name_ignoring_case(self):
        self.entry("Prop", "2 beta")
        self.entry("Prop", "10 Alpha")
        self.entry("Character", "1 Zed")
        self.assertEqual([(m["type"], m["name"]) for m in self.b.list_ai_meshes()["meshes"]],
                         [("Character", "1 Zed"), ("Prop", "10 Alpha"), ("Prop", "2 beta")])

    def test_an_entry_without_files_is_listed_with_its_folder_only(self):
        folder = self.entry("Prop", "1 Pending")
        self.assertEqual(self.b.list_ai_meshes()["meshes"], [{"type": "Prop", "name": "1 Pending", "folder": folder}])

    def test_an_entry_with_only_the_json_so_far(self):
        folder = self.entry("Prop", "1 Pending", "AI Mesh.json")
        self.assertEqual(self.b.list_ai_meshes()["meshes"],
                         [{"type": "Prop", "name": "1 Pending", "folder": folder, "json": f"{folder}/AI Mesh.json"}])

    def test_the_extensions_are_matched_without_regard_to_case(self):
        folder = self.entry("Prop", "1 Hat", "AI MESH.JSON", "hat.IPROP", "hat.Fbx", "hat.GLB")
        self.assertEqual(self.b.list_ai_meshes()["meshes"], [{
            "type": "Prop", "name": "1 Hat", "folder": folder, "iprop": f"{folder}/hat.IPROP", "fbx": f"{folder}/hat.Fbx",
            "glb": f"{folder}/hat.GLB", "json": f"{folder}/AI MESH.JSON"}])

    def test_a_json_with_another_name_is_not_the_ai_mesh_json(self):
        folder = self.entry("Prop", "1 Hat", "metadata.json", "Hat.iProp")
        self.assertEqual(self.b.list_ai_meshes()["meshes"],
                         [{"type": "Prop", "name": "1 Hat", "folder": folder, "iprop": f"{folder}/Hat.iProp"}])

    def test_loose_files_beside_the_folders_are_not_entries(self):
        base = os.path.join(self.custom, "Props", "AI Mesh")
        self.entry("Prop", "1 Hat", "Hat.iProp")
        for loose in (os.path.join(base, "readme.txt"), os.path.join(base, "Prop", "Loose.iProp")):
            open(loose, "wb").close()
        self.assertEqual([(m["type"], m["name"]) for m in self.b.list_ai_meshes()["meshes"]], [("Prop", "1 Hat")])

    def test_a_second_file_of_a_kind_is_named_in_a_note_not_dropped_silently(self):
        folder = self.entry("Prop", "1 Hat", "a.iProp", "b.iProp", "Hat.fbx")
        r = self.b.list_ai_meshes()
        self.assertEqual(r["meshes"][0]["iprop"], f"{folder}/a.iProp")
        self.assertEqual(r["notes"], ["Prop/1 Hat holds 2 .iProp files (a.iProp, b.iProp); only the first, a.iProp, is listed."])

    def test_images_below_subfolders_are_listed_too(self):
        top = self.image("a.png")
        deep = self.image("run 1", "b.JPG")
        self.image("run 1", "c.json")
        self.assertEqual(self.b.list_ai_meshes()["images"], [top, deep])

    def test_every_image_kind_is_listed(self):
        names = [f"i{n}{ext}" for n, ext in enumerate((".png", ".jpg", ".jpeg", ".webp", ".tga", ".bmp", ".tif", ".tiff"))]
        paths = [self.image(name) for name in names]
        self.assertEqual(self.b.list_ai_meshes()["images"], paths)

    def test_without_the_custom_data_path_the_usual_folders_are_named_with_a_note(self):
        get_path = self.rl.RApplication.GetCustomDataPath
        expected = self.empty(looked_in=[f"{FALLBACK_ROOT}/Props/AI Mesh", f"{FALLBACK_ROOT}/Media/Texture/AI Mesh"],
                              notes=[FALLBACK_NOTE])
        for label in ("raises", "empty", "blank", "not text", "no such call"):
            with self.subTest(label):
                get_path.side_effect, get_path.return_value = None, self.custom
                if label == "raises":
                    get_path.side_effect = RuntimeError("SWIG")
                elif label == "empty":
                    get_path.return_value = ""
                elif label == "blank":
                    get_path.return_value = "  "
                elif label == "not text":
                    get_path.return_value = None
                else:
                    del self.rl.RApplication.GetCustomDataPath
                # The usual folders are real paths on a machine with CC5: they are not read here.
                with mock.patch.object(self.api, "_disk_listing", return_value=([], [])):
                    self.assertEqual(self.b.list_ai_meshes(), expected)

    def test_list_refuses_below_5_2_before_reading_anything(self):
        self.set_version(5, 13, 2031)
        self.rl.RApplication.GetCustomDataPath.reset_mock()
        with mock.patch.object(self.api, "_disk_listing") as listing:
            r = self.b.list_ai_meshes()
        self.assertEqual(r, self.api.needs_cc5_52())
        self.assertIn("this CC5 reports 5.13.2031", r["error"])
        listing.assert_not_called()
        self.rl.RApplication.GetCustomDataPath.assert_not_called()

    def test_list_only_reads_folders(self):
        self.entry("Prop", "1 Hat", "Hat.iProp")
        with mock.patch.object(self.api, "trigger_menu_action") as trigger:
            self.assertEqual(len(self.b.list_ai_meshes()["meshes"]), 1)
        trigger.assert_not_called()
        self.assertEqual(self.rl.RScene.mock_calls, [])
        self.rl.RGlobal.BeginAction.assert_not_called()


class CustomDataRootTest(AiMeshTestCase):
    """cc5_api._custom_data_root: where CC5 keeps the user's own content, shared by the ActorMIXER and AI Mesh tools."""

    def test_the_path_cc5_gives_has_forward_slashes_and_no_trailing_slash(self):
        self.rl.RApplication.GetCustomDataPath.return_value = " D:\\Custom Data\\ "
        self.assertEqual(self.api._custom_data_root(), ("D:/Custom Data", []))

    def test_without_a_usable_path_it_is_the_usual_folder_with_a_note(self):
        for bad in ("", "  ", None, 5):
            with self.subTest(bad=bad):
                self.rl.RApplication.GetCustomDataPath.return_value = bad
                self.assertEqual(self.api._custom_data_root(), (FALLBACK_ROOT, [FALLBACK_NOTE]))
        self.rl.RApplication.GetCustomDataPath.side_effect = RuntimeError("SWIG")
        self.assertEqual(self.api._custom_data_root(), (FALLBACK_ROOT, [FALLBACK_NOTE]))


class AiMeshTablesTest(AiMeshTestCase):
    def test_the_routes_and_actions_are_registered(self):
        self.assertEqual(self.b.POST_ROUTES["/builder/ai_mesh/open"], "open_ai_mesh_generator")
        self.assertEqual(self.b.POST_ROUTES["/builder/ai_mesh/list"], "list_ai_meshes")
        self.assertEqual(self.b.POST_ROUTES["/builder/facial_profile"], "load_facial_profile")
        self.assertIn("open_ai_mesh_generator", self.b.ACTIONS)
        self.assertIn("list_ai_meshes", self.b.ACTIONS)
        # Neither takes a required field: queue is optional and list_ai_meshes takes none.
        self.assertNotIn("open_ai_mesh_generator", self.b.REQUIRED_PARAMS)
        self.assertNotIn("list_ai_meshes", self.b.REQUIRED_PARAMS)

    def test_the_open_action_passes_queue_on_and_defaults_it_to_false(self):
        with mock.patch.object(self.api, "trigger_menu_action", return_value={
                "success": True, "object_name": GENERATOR, "text": "AI Mesh Generator..."}) as trigger:
            self.assertFalse(self.b.ACTIONS["open_ai_mesh_generator"]({})["queue"])
            trigger.assert_called_with(GENERATOR)
            self.assertTrue(self.b.ACTIONS["open_ai_mesh_generator"]({"queue": True})["queue"])
            trigger.assert_called_with(QUEUE)

    def test_the_list_action_reads_the_folders(self):
        custom = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, custom, True)
        self.rl.RApplication.GetCustomDataPath.return_value = custom
        r = self.b.ACTIONS["list_ai_meshes"]({})
        self.assertEqual((r["success"], r["meshes"], r["images"]), (True, [], []))


class AiMeshRefusalsTest(AiMeshTestCase):
    def test_no_refusal_reads_as_a_dialog_stop(self):
        # A recipe or batch takes a plugin text that starts with one of build-session.ts's BLOCKED_PREFIXES for a CC5
        # window that is open, and stops.
        texts = [self.b.open_ai_mesh_generator("yes")["error"]]
        self.open_menus(submenu("&Window", _Action("AI Mesh &Generator...", GENERATOR, enabled=False)))
        texts.append(self.b.open_ai_mesh_generator()["error"])          # the command is disabled
        texts.append(self.b.open_ai_mesh_generator(True)["error"])      # CC5 has no such command
        self.rl.RUi.GetMainWindow.return_value = 0
        texts.append(self.b.open_ai_mesh_generator()["error"])          # no main window
        self.set_version(5, 13, 2031)
        texts.append(self.b.open_ai_mesh_generator()["error"])
        texts.append(self.b.list_ai_meshes()["error"])
        self.assertEqual(len(texts), 6)
        for text in texts:
            for prefix in BLOCKED_PREFIXES:
                self.assertFalse(text.startswith(prefix), text)


class AiMeshRouteTest(BridgeTestCase):
    """POST /builder/ai_mesh/open and /builder/ai_mesh/list as the MCP server calls them: through the real HTTP bridge and
    its command queue, with a thread standing in for CC5's main thread. server.start_server merges cc5_builder's tables."""

    def setUp(self):
        self.rl = _support.install_fake_rlpy()          # before the bridge imports the plugin: it binds this RLPy
        self.rl.RApplication.GetProductVersion.return_value = [5, 20, 2228]
        self.custom = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.custom, True)
        self.rl.RApplication.GetCustomDataPath.return_value = self.custom
        super().setUp()

    def test_the_list_route_answers_with_the_result(self):
        root = self.custom.replace("\\", "/")
        os.makedirs(os.path.join(self.custom, "Props", "AI Mesh", "Prop", "1 Hat"))
        open(os.path.join(self.custom, "Props", "AI Mesh", "Prop", "1 Hat", "Hat.iProp"), "wb").close()
        status, body = self.post("/builder/ai_mesh/list", {})
        folder = f"{root}/Props/AI Mesh/Prop/1 Hat"
        self.assertEqual(status, 200, body)
        self.assertEqual(body, {"result": {
            "success": True, "meshes": [{"type": "Prop", "name": "1 Hat", "folder": folder, "iprop": f"{folder}/Hat.iProp"}],
            "images": [], "looked_in": [f"{root}/Props/AI Mesh", f"{root}/Media/Texture/AI Mesh"], "notes": []}})

    def test_the_list_route_with_nothing_generated_is_a_success(self):
        status, body = self.post("/builder/ai_mesh/list", {})
        self.assertEqual(status, 200, body)
        self.assertEqual((body["result"]["meshes"], body["result"]["images"]), ([], []))
        self.assertEqual(len(body["result"]["looked_in"]), 2)

    def test_the_open_route_triggers_the_generator_command_by_default(self):
        opened = {"success": True, "object_name": GENERATOR, "text": "AI Mesh Generator..."}
        with mock.patch.object(sys.modules["cc5_api"], "trigger_menu_action", return_value=opened) as trigger:
            status, body = self.post("/builder/ai_mesh/open", {})
        self.assertEqual(status, 200, body)
        trigger.assert_called_once_with(GENERATOR)
        self.assertEqual(body, {"result": {"success": True, "queue": False, "object_name": GENERATOR,
                                           "command": "AI Mesh Generator...", "already_open": False,
                                           "notes": [AI_POINTS_NOTE, WINDOW_NOTE]}})

    def test_the_open_route_with_queue_triggers_the_task_queue_command(self):
        opened = {"success": True, "object_name": QUEUE, "text": "AI Mesh Task Queue..."}
        with mock.patch.object(sys.modules["cc5_api"], "trigger_menu_action", return_value=opened) as trigger:
            status, body = self.post("/builder/ai_mesh/open", {"queue": True})
        self.assertEqual(status, 200, body)
        trigger.assert_called_once_with(QUEUE)
        self.assertTrue(body["result"]["queue"])

    def test_a_refusal_is_http_400_with_the_plugins_own_text(self):
        # The MCP client throws this body's error as the BridgeHttpError text, and the tool shows it as it is.
        with mock.patch.object(sys.modules["cc5_api"], "trigger_menu_action") as trigger:
            status, body = self.post("/builder/ai_mesh/open", {"queue": "yes"})
        self.assertEqual((status, body), (400, {"success": False, "error": "queue must be true or false"}))
        trigger.assert_not_called()

    def test_a_cc5_below_5_2_is_refused_through_both_routes(self):
        sys.modules["cc5_api"]._cc5_version_info = None      # the cc5_api the bridge loaded: read the version again
        self.rl.RApplication.GetProductVersion.return_value = [5, 13, 2031]
        with mock.patch.object(sys.modules["cc5_api"], "trigger_menu_action") as trigger:
            for path in ("/builder/ai_mesh/open", "/builder/ai_mesh/list"):
                status, body = self.post(path, {})
                self.assertEqual(status, 400, path)
                self.assertFalse(body["success"])
                self.assertIn("this CC5 reports 5.13.2031", body["error"])
        trigger.assert_not_called()


# --- CC5 5.2: search_store, CC5's own store search (W9) ---
#
# The controller's live probes on CC5 5.2 (ruling R6): a new search text finished in 1.2-1.4 s (WaitForSearchFinish
# returned True) with 25 hits in the snapshot; the text CC5 had searched last was not searched again: the wait returned
# False after the full 10 s, and the snapshot stayed as it was. _FakeStore behaves that way. RLPy's enum constants get
# distinct numbers here, so a wrong mapping (or SetSearchContext's AIStudio default) is caught.
MODE_GENERAL, MODE_SMART = 40, 41
TAB_MARKETPLACE, TAB_AISTUDIO = 50, 51
SUB_ITEM, SUB_PACK, SUB_PACK_ITEMS = 60, 61, 62
# Rulings R7, R29 and R26: the refusal of image search (Smart text search is enabled, R29), and a new search that does
# not finish within 10 s.
IMAGE_REFUSED = "Image search is not enabled (it may need a login or AI Points)."
MODE_REFUSED = "mode must be General or Smart"
STORE_TIMEOUT = ("CC5's store search did not finish within 10 s. CC5 does not search again for the words it searched "
                 "last (also words searched in its Smart Search panel), so calling search_store again with the same "
                 "words gives the hits CC5 holds, marked as held, and other words start a new search.")
# RApplication's store search calls; the refusals make none of them.
SEARCH_CALLS = ("SetSearchContext", "ExecuteSearchByText", "ExecuteSearchByImage", "WaitForSearchFinish",
                "SetSearchPage", "GetSearchPaginationInfo", "GetSearchResultCount", "GetSearchResultSnapshot",
                "GetFilePathByContentID")
HAT_PATH = "C:\\Users\\Public\\Documents\\Reallusion\\Custom\\Accessory\\Cowboy Hat.ccAcc"


def _entry(content_id, name, installed=False, purchased=False, pack=False, triable=False, pack_triable=False):
    """One RSearchResultSnapshot as RLPy gives it."""
    return types.SimpleNamespace(
        strContentID=content_id, strDisplayName=name, strThumbnailUrl=f"https://example.com/thumb/{content_id}.png",
        bIsPack=pack, bIsInstalled=installed, bIsPurchased=purchased, bIsContentTriable=triable, bIsExpired=False,
        bIsItemOfPackTriable=pack_triable, bMetaDataPrepared=True, nIndex=0)


def _page(total, entries, page=0, page_size=25):
    """What CC5 holds after a search: (its RSearchPaginationInfo, the entries of its snapshot)."""
    count = (total + page_size - 1) // page_size
    return types.SimpleNamespace(nPage=page, nPageSize=page_size, nTotal=total, nPageCount=count), list(entries)


HATS = [_entry("CID-HAT-1", "Cowboy Hat", installed=True, purchased=True),
        _entry("CID-HAT-2", "Western Hat Pack", pack=True, triable=True),
        _entry("CID-HAT-3", "Straw Cowboy Hat", pack_triable=True),
        _entry("CID-HAT-4", "Ranger Hat", purchased=True),
        _entry("CID-HAT-5", "Felt Hat"),
        _entry("CID-HAT-6", "Bolero Hat")]
HAT_PAGE = _page(2577, HATS)
HAT_PACKS = _page(41, [_entry("CID-PACK-1", "Western Hats Bundle", pack=True)])
BOOT_PAGE = _page(2503, [_entry("CID-BOOT-1", "Leather Boots"), _entry("CID-BOOT-2", "Riding Boots")])
# Ruling R29: one of the two live Smart text searches (6,874 hits in 1.84 s).
FEATHER = "red cowboy hat with a feather"
FEATHER_PAGE = _page(6874, [_entry("CID-SMART-1", "Feathered Cowboy Hat"), _entry("CID-SMART-2", "Red Western Hat")])


class _NameUnreadable(types.SimpleNamespace):
    """A snapshot entry whose name CC5 cannot give (a SWIG error); its other fields read."""

    @property
    def strDisplayName(self):
        raise RuntimeError("SWIG")


class _FakeStore:
    """CC5 5.2's store search on the fake RLPy.RApplication. ExecuteSearchByText starts a search when its text is not
    the text of CC5's last search (the probes saw this live), or when the context SetSearchContext set is not that
    search's (assumed: no probe changed only the tab, so whether CC5 searches the same words again on another tab is
    pending Task 18); WaitForSearchFinish then shows that search's page and returns True. The same search again starts
    nothing, and the wait returns False (live: after the full 10 s); so does a `slow` search, which `finish` shows
    later. user_searches and user_shows stand for what the user does on the Marketplace tab of CC5's Smart Search
    panel: their own search, or another page."""

    def __init__(self, app):
        self.pages = {("cowboy hat", SUB_ITEM): HAT_PAGE, ("cowboy hat", SUB_PACK): HAT_PACKS,
                      ("leather boots", SUB_ITEM): BOOT_PAGE, (FEATHER, SUB_ITEM): FEATHER_PAGE}
        self.paths = {"CID-HAT-1": HAT_PATH}
        self.context = (MODE_GENERAL, TAB_AISTUDIO, SUB_ITEM)   # SetSearchContext's defaults
        self.last = None        # (text, context) of CC5's last search
        self.running = None     # a search started and not yet shown
        self.slow = False
        self.info, self.entries = _page(0, [])
        app.SetSearchContext.side_effect = self.set_context
        app.ExecuteSearchByText.side_effect = self.execute
        app.WaitForSearchFinish.side_effect = self.wait
        app.GetSearchPaginationInfo.side_effect = lambda: self.info
        app.GetSearchResultSnapshot.side_effect = lambda: list(self.entries)
        app.GetFilePathByContentID.side_effect = lambda content_id: self.paths.get(content_id, "")

    def set_context(self, mode, main_tab=TAB_AISTUDIO, sub_tab=SUB_ITEM):
        self.context = (mode, main_tab, sub_tab)

    def execute(self, text):
        search = (text, self.context)
        if search != self.last:
            self.last = self.running = search

    def wait(self, timeout_ms=10000):
        if self.running is None or self.slow:
            return False
        self.finish()
        return True

    def finish(self):
        """The search started last shows its page: at the wait, or later for a `slow` one (CC5 finished it after the
        wait had returned False)."""
        text, (_mode, _main_tab, sub_tab) = self.running
        self.running = None
        self.user_shows(self.pages.get((text, sub_tab), _page(0, [])))

    def user_shows(self, page):
        """What CC5 holds from now on, its text unchanged: e.g. the user paged in the panel."""
        self.info, self.entries = page

    def user_searches(self, text, sub_tab=SUB_ITEM):
        """The user's own search on the panel's Marketplace tab: CC5's last search and what it holds change."""
        self.context = (MODE_GENERAL, TAB_MARKETPLACE, sub_tab)
        self.last = (text, self.context)
        self.user_shows(self.pages[(text, sub_tab)])


def _set_store_constants(rl):
    rl.EContentManagerSearchMode_General, rl.EContentManagerSearchMode_Smart = MODE_GENERAL, MODE_SMART
    rl.EContentManagerSearchMainTab_Marketplace, rl.EContentManagerSearchMainTab_AIStudio = TAB_MARKETPLACE, TAB_AISTUDIO
    rl.EContentManagerSearchSubTab_Item = SUB_ITEM
    rl.EContentManagerSearchSubTab_Pack = SUB_PACK
    rl.EContentManagerSearchSubTab_PackItems = SUB_PACK_ITEMS


class StoreSearchTestCase(unittest.TestCase):
    """CC5 5.2 (reported as 5.20.2228) with _FakeStore."""

    def setUp(self):
        self.rl = _support.install_fake_rlpy()
        self.rl.RApplication.GetProductVersion.return_value = [5, 20, 2228]
        _set_store_constants(self.rl)
        self.app = self.rl.RApplication
        self.store = _FakeStore(self.app)
        self.b = _support.fresh_import("cc5_builder")
        self.api = self.b.cc5_api

    def set_version(self, *version):
        self.api._cc5_version_info = None
        self.app.GetProductVersion.return_value = list(version)
        self.api.remember_cc5_version()

    def search_calls(self):
        """The names of the store search calls made so far, in their order."""
        return [name for name, _args, _kwargs in self.app.mock_calls if name in SEARCH_CALLS]

    def calls_during(self, run):
        """(what `run` returned, the names of the store search calls it made)."""
        before = len(self.search_calls())
        result = run()
        return result, self.search_calls()[before:]

    def searched(self, calls):
        """The calls among `calls` that run a search."""
        return [name for name in calls if name in ("SetSearchContext", "ExecuteSearchByText", "WaitForSearchFinish")]


def _thumb(content_id):
    return f"https://example.com/thumb/{content_id}.png"


class SearchStoreTest(StoreSearchTestCase):
    def test_search_uses_marketplace_general_items(self):
        r = self.b.search_store("cowboy hat")
        self.assertTrue(r["success"], r)
        self.app.SetSearchContext.assert_called_once_with(MODE_GENERAL, TAB_MARKETPLACE, SUB_ITEM)
        self.app.ExecuteSearchByText.assert_called_once_with("cowboy hat")
        self.app.WaitForSearchFinish.assert_called_once_with(10000)
        self.assertEqual(self.searched(self.search_calls()),
                         ["SetSearchContext", "ExecuteSearchByText", "WaitForSearchFinish"])

    def test_marketplace_is_passed_explicitly(self):
        # SetSearchContext's main tab defaults to AIStudio (RLPy.py: eMainTab=AIStudio), so it is always given.
        for mode in ("General", "Smart"):
            with self.subTest(mode=mode):
                self.app.SetSearchContext.reset_mock()  # keeps the fake store's side effect
                self.assertTrue(self.b.search_store("cowboy hat", "Item", mode)["success"])
                self.app.SetSearchContext.assert_called_once()
                args, kwargs = self.app.SetSearchContext.call_args
                self.assertEqual((len(args), kwargs), (3, {}))
                self.assertEqual(args[1], TAB_MARKETPLACE)
                self.assertNotEqual(args[1], TAB_AISTUDIO)

    def test_smart_mode_searches_the_text_with_cc5s_smart_mode(self):
        # Ruling R29 (Chad, after two live Smart text searches on CC5 5.2 showed no login or AI Points prompt, and an
        # account-points callback registered during the second recorded no event): mode Smart passes
        # EContentManagerSearchMode_Smart; the rest is as for General.
        r = self.b.search_store(FEATHER, "Item", "Smart")
        self.assertTrue(r["success"], r)
        self.app.SetSearchContext.assert_called_once_with(MODE_SMART, TAB_MARKETPLACE, SUB_ITEM)
        self.app.ExecuteSearchByText.assert_called_once_with(FEATHER)
        self.app.WaitForSearchFinish.assert_called_once_with(10000)
        self.app.ExecuteSearchByImage.assert_not_called()
        self.assertEqual(self.searched(self.search_calls()),
                         ["SetSearchContext", "ExecuteSearchByText", "WaitForSearchFinish"])
        self.assertEqual((r["query"], r["total"], [hit["content_id"] for hit in r["hits"]]),
                         (FEATHER, 6874, ["CID-SMART-1", "CID-SMART-2"]))
        self.assertEqual(self.b._last_store_search["key"], (FEATHER, "Smart", "Item"))
        for sub_tab, constant in (("Pack", SUB_PACK), ("PackItems", SUB_PACK_ITEMS)):
            with self.subTest(sub_tab=sub_tab):
                self.b.search_store(FEATHER, sub_tab, "Smart")
                self.assertEqual(self.app.SetSearchContext.call_args, mock.call(MODE_SMART, TAB_MARKETPLACE, constant))

    def test_each_sub_tab_maps_to_its_own_constant(self):
        for sub_tab, constant in (("Item", SUB_ITEM), ("Pack", SUB_PACK), ("PackItems", SUB_PACK_ITEMS)):
            with self.subTest(sub_tab=sub_tab):
                r = self.b.search_store("cowboy hat", sub_tab)
                self.assertEqual(r["sub_tab"], sub_tab)
                self.assertEqual(self.app.SetSearchContext.call_args, mock.call(MODE_GENERAL, TAB_MARKETPLACE, constant))

    def test_hits_carry_installed_paths(self):
        def hit(content_id, name, **flags):
            values = dict({"name": name, "content_id": content_id, "installed": False, "purchased": False,
                           "pack": False, "trial": False, "thumbnail_url": _thumb(content_id)}, **flags)
            return values
        self.assertEqual(self.b.search_store("cowboy hat"), {
            "success": True, "query": "cowboy hat", "sub_tab": "Item", "total": 2577, "page": 0, "page_count": 104,
            "page_size": 25,
            "hits": [hit("CID-HAT-1", "Cowboy Hat", installed=True, purchased=True, path=HAT_PATH),
                     hit("CID-HAT-2", "Western Hat Pack", pack=True, trial=True),
                     hit("CID-HAT-3", "Straw Cowboy Hat", trial=True),
                     hit("CID-HAT-4", "Ranger Hat", purchased=True),
                     hit("CID-HAT-5", "Felt Hat"),
                     hit("CID-HAT-6", "Bolero Hat")],
            "notes": []})

    def test_path_only_for_installed_hits(self):
        self.store.paths["CID-HAT-4"] = "C:\\Content\\Ranger Hat.ccAcc"   # purchased, but not installed
        r = self.b.search_store("cowboy hat")
        self.app.GetFilePathByContentID.assert_called_once_with("CID-HAT-1")
        self.assertEqual(["path" in hit for hit in r["hits"]], [True, False, False, False, False, False])

    def test_an_installed_hit_cc5_gives_no_path_for_has_none(self):
        get_path = self.app.GetFilePathByContentID
        for label, answer in (("empty", ""), ("blank", "  "), ("not text", None), ("raises", RuntimeError("SWIG"))):
            with self.subTest(label):
                get_path.side_effect = answer if isinstance(answer, Exception) else (lambda content_id, a=answer: a)
                hit = self.b.search_store("cowboy hat")["hits"][0]
                self.assertTrue(hit["installed"])
                self.assertNotIn("path", hit)
        get_path.side_effect = lambda content_id: f"  {HAT_PATH} "
        self.assertEqual(self.b.search_store("cowboy hat")["hits"][0]["path"], HAT_PATH)

    def test_trial_counts_an_item_that_can_be_tried_with_its_pack(self):
        r = self.b.search_store("cowboy hat")
        self.assertEqual([hit["trial"] for hit in r["hits"]], [False, True, True, False, False, False])

    def test_a_purchased_hit_is_never_marked_trial(self):
        # Task 18 (live CC5 5.2): an installed, purchased hit also had bIsContentTriable True, and read
        # "purchased, trial".
        self.store.pages[("leather jacket", SUB_ITEM)] = _page(3, [
            _entry("CID-JACKET-1", "Punk Leather Jacket", installed=True, purchased=True, triable=True),
            _entry("CID-JACKET-2", "Biker Jacket", purchased=True, pack_triable=True),
            _entry("CID-JACKET-3", "Suede Jacket", triable=True)])
        hits = self.b.search_store("leather jacket")["hits"]
        self.assertEqual([(hit["purchased"], hit["trial"]) for hit in hits],
                         [(True, False), (True, False), (False, True)])

    def test_a_flag_that_is_not_true_counts_as_false(self):
        self.store.pages[("cowboy hat", SUB_ITEM)] = _page(1, [types.SimpleNamespace(
            strContentID=None, strDisplayName=7, strThumbnailUrl=None, bIsPack=1, bIsInstalled="yes",
            bIsPurchased=None, bIsContentTriable=mock.MagicMock(), bIsItemOfPackTriable=0)])
        hit = self.b.search_store("cowboy hat")["hits"][0]
        self.assertEqual(hit, {"name": "", "content_id": "", "installed": False, "purchased": False, "pack": False,
                               "trial": False, "thumbnail_url": ""})

    def test_the_query_is_stripped(self):
        r = self.b.search_store("  cowboy hat \t")
        self.app.ExecuteSearchByText.assert_called_once_with("cowboy hat")
        self.assertEqual(r["query"], "cowboy hat")
        _, calls = self.calls_during(lambda: self.b.search_store("cowboy hat"))
        self.assertEqual(self.searched(calls), [])               # the same search: reused

    def test_a_query_of_200_characters_is_searched(self):
        self.b.search_store(" " + "x" * 200 + " ")
        self.app.ExecuteSearchByText.assert_called_once_with("x" * 200)

    def test_the_search_touches_neither_the_scene_nor_the_undo_history(self):
        self.assertTrue(self.b.search_store("cowboy hat")["success"])
        self.assertEqual(self.rl.RScene.mock_calls, [])
        self.rl.RGlobal.BeginAction.assert_not_called()
        self.rl.RGlobal.ObjectModified.assert_not_called()
        self.app.SetSearchPage.assert_not_called()               # ruling R11: paging is unverified


class StoreSearchRepeatTest(StoreSearchTestCase):
    """Rulings R25 and R26: search_store keeps {key, identity, held} for its last search: the key (text, mode, sub_tab);
    the identity of the snapshot it read then, (nTotal, the first 5 content IDs), or None when that search did not
    finish; and whether its hits were the ones CC5 held. CC5 does not search again for the words it searched last."""

    def test_the_same_search_reuses_cc5s_hits_without_searching_or_waiting(self):
        first = self.b.search_store("cowboy hat")
        second, calls = self.calls_during(lambda: self.b.search_store("cowboy hat"))
        self.assertEqual(second, first)
        self.assertEqual(self.searched(calls), [])
        self.app.ExecuteSearchByText.assert_called_once()
        self.app.WaitForSearchFinish.assert_called_once()

    def test_searches_again_when_cc5_holds_other_hits_since(self):
        self.b.search_store("cowboy hat")
        self.store.user_searches("leather boots")                # in CC5's Smart Search panel
        self.store.pages[("cowboy hat", SUB_ITEM)] = _page(2578, HATS)  # only a new search can give this total
        second, calls = self.calls_during(lambda: self.b.search_store("cowboy hat"))
        self.assertEqual(self.searched(calls), ["SetSearchContext", "ExecuteSearchByText", "WaitForSearchFinish"])
        self.assertEqual(second["total"], 2578)
        # The new snapshot's identity is kept: the next call reuses it.
        _, calls = self.calls_during(lambda: self.b.search_store("cowboy hat"))
        self.assertEqual(self.searched(calls), [])

    def test_the_same_search_cc5_does_not_repeat_gives_the_hits_it_holds_with_a_note(self):
        self.b.search_store("cowboy hat")
        page_two = _page(2577, [_entry("CID-HAT-26", "Top Hat"), _entry("CID-HAT-27", "Bowler Hat")], page=1)
        self.store.user_shows(page_two)                          # the user paged: CC5's text is still "cowboy hat"
        r, calls = self.calls_during(lambda: self.b.search_store("cowboy hat"))
        self.assertEqual(self.searched(calls), ["SetSearchContext", "ExecuteSearchByText", "WaitForSearchFinish"])
        self.assertEqual(self.app.WaitForSearchFinish.call_args, mock.call(10000))
        self.assertTrue(r["success"], r)
        self.assertIs(r["held"], True)
        self.assertEqual(r["notes"], [self.b.STORE_HELD_NOTE])
        self.assertEqual([hit["content_id"] for hit in r["hits"]], ["CID-HAT-26", "CID-HAT-27"])
        self.assertEqual((r["total"], r["page"]), (2577, 1))
        # R26: the held answer is kept with its identity, as held: the next call, while CC5 still holds that page,
        # gives it at once, still held.
        again, calls = self.calls_during(lambda: self.b.search_store("cowboy hat"))
        self.assertEqual(self.searched(calls), [])
        self.assertIs(again["held"], True)
        self.assertEqual(again["notes"], [self.b.STORE_HELD_NOTE])
        self.assertEqual([hit["content_id"] for hit in again["hits"]], ["CID-HAT-26", "CID-HAT-27"])

    def test_the_held_note_gives_both_causes(self):
        note = self.b.STORE_HELD_NOTE
        self.assertIn("CC5 does not repeat a search for the words it searched last", note)
        self.assertIn("or the new search took longer than 10 s", note)
        self.assertIn("may be from an earlier search", note)

    def test_search_timeout(self):
        self.store.slow = True
        r = self.b.search_store("cowboy hat")
        self.assertEqual(r, {"success": False, "error": STORE_TIMEOUT})
        self.app.WaitForSearchFinish.assert_called_once_with(10000)
        self.assertEqual(self.b.STORE_TIMEOUT, STORE_TIMEOUT)
        # R26 (3c): the brief's sentence first, then why calling again with the same words gives the hits CC5 holds.
        self.assertTrue(self.b.STORE_TIMEOUT.startswith("CC5's store search did not finish within 10 s. "))
        self.assertIn("also words searched in its Smart Search panel", self.b.STORE_TIMEOUT)
        # The words are kept without an identity: that search did not finish.
        self.assertEqual(self.b._last_store_search,
                         {"key": ("cowboy hat", "General", "Item"), "identity": None, "held": True})

    def test_a_new_search_that_does_not_finish_is_kept_without_hits(self):
        # R26 (3c): the words that timed out replace the search kept before (leather boots), a new search again.
        self.b.search_store("leather boots")
        self.store.slow = True
        self.assertEqual(self.b.search_store("cowboy hat"), {"success": False, "error": STORE_TIMEOUT})
        self.assertEqual(self.b._last_store_search,
                         {"key": ("cowboy hat", "General", "Item"), "identity": None, "held": True})
        self.store.slow = False
        again, calls = self.calls_during(lambda: self.b.search_store("leather boots"))
        self.assertEqual(self.searched(calls), ["SetSearchContext", "ExecuteSearchByText", "WaitForSearchFinish"])
        self.assertNotIn("held", again)
        self.assertEqual(again["total"], 2503)

    def test_words_the_user_searched_in_cc5_first_time_out_then_give_the_hits_cc5_holds(self):
        # R26: the user searched the same words in CC5's Smart Search panel, which search_store never kept, and CC5
        # does not search them again (under R25 every call then timed out, at 10 s each). The first call times out
        # (3c); the next reads what CC5 holds (2).
        self.store.user_searches("cowboy hat")
        r, calls = self.calls_during(lambda: self.b.search_store("cowboy hat"))
        self.assertEqual(r, {"success": False, "error": STORE_TIMEOUT})
        self.assertEqual(self.searched(calls), ["SetSearchContext", "ExecuteSearchByText", "WaitForSearchFinish"])
        held, calls = self.calls_during(lambda: self.b.search_store("cowboy hat"))
        self.assertEqual(self.searched(calls), [])               # no search and no wait
        self.assertTrue(held["success"], held)
        self.assertIs(held["held"], True)
        self.assertEqual(held["notes"], [self.b.STORE_HELD_NOTE])
        self.assertEqual([hit["content_id"] for hit in held["hits"]], [entry.strContentID for entry in HATS])
        self.assertEqual(held["total"], 2577)

    def test_a_search_that_finishes_after_the_wait_gives_its_hits_on_the_next_call(self):
        # R26: the search missed the 10 s wait (3c) and CC5 finished it afterwards; it would not search those words
        # again, so the next call reads what CC5 holds (2).
        self.store.slow = True
        self.assertEqual(self.b.search_store("cowboy hat"), {"success": False, "error": STORE_TIMEOUT})
        self.store.finish()
        r, calls = self.calls_during(lambda: self.b.search_store("cowboy hat"))
        self.assertEqual(self.searched(calls), [])
        self.assertIs(r["held"], True)
        self.assertEqual(r["notes"], [self.b.STORE_HELD_NOTE])
        self.assertEqual((r["total"], r["hits"][0]["content_id"]), (2577, "CID-HAT-1"))

    def test_a_held_answer_asked_again_returns_at_once_still_held(self):
        # R26 (1): the same words while CC5 still holds the same snapshot: no search and no wait, and still held.
        self.store.user_searches("cowboy hat")
        self.b.search_store("cowboy hat")                         # STORE_TIMEOUT
        held = self.b.search_store("cowboy hat")
        again, calls = self.calls_during(lambda: self.b.search_store("cowboy hat"))
        self.assertEqual(self.searched(calls), [])
        self.assertIs(again["held"], True)
        self.assertEqual(again["notes"], [self.b.STORE_HELD_NOTE])
        self.assertEqual(again, held)

    def test_a_held_answer_searches_again_once_cc5_holds_other_hits(self):
        # R26 (3a): the user searched other words in CC5's panel since, so the snapshot's identity changed.
        self.store.user_searches("cowboy hat")
        self.b.search_store("cowboy hat")                         # STORE_TIMEOUT
        self.assertIs(self.b.search_store("cowboy hat")["held"], True)
        self.store.user_searches("leather boots")
        r, calls = self.calls_during(lambda: self.b.search_store("cowboy hat"))
        self.assertEqual(self.searched(calls), ["SetSearchContext", "ExecuteSearchByText", "WaitForSearchFinish"])
        self.assertNotIn("held", r)
        self.assertEqual(r["notes"], [])
        self.assertEqual((r["total"], r["hits"][0]["content_id"]), (2577, "CID-HAT-1"))
        # A search that finished is kept as not held: the next call reuses it, without the note.
        again, calls = self.calls_during(lambda: self.b.search_store("cowboy hat"))
        self.assertEqual(self.searched(calls), [])
        self.assertEqual(again, r)

    def test_a_wait_that_returns_a_true_value_that_is_not_true_counts_as_not_finished(self):
        # R26 (3): only a real True is a finished search (`is True`); RLPy giving 1 is not.
        wait = self.store.wait
        self.app.WaitForSearchFinish.side_effect = lambda timeout_ms: 1 if wait(timeout_ms) else 0
        self.assertEqual(self.b.search_store("cowboy hat"), {"success": False, "error": STORE_TIMEOUT})
        self.assertEqual(self.b._last_store_search,
                         {"key": ("cowboy hat", "General", "Item"), "identity": None, "held": True})
        r, calls = self.calls_during(lambda: self.b.search_store("cowboy hat"))
        self.assertEqual(self.searched(calls), [])
        self.assertIs(r["held"], True)

    def test_a_reuse_that_cannot_read_a_hit_says_so(self):
        # The reuse reads every hit again, and an entry CC5 cannot give is worded, not raised.
        self.b.search_store("cowboy hat")
        kept = dict(self.b._last_store_search)
        fields = {name: value for name, value in vars(HATS[5]).items() if name != "strDisplayName"}
        unreadable = _NameUnreadable(**fields)
        self.store.user_shows(_page(2577, HATS[:5] + [unreadable]))     # the identity is the same: the hits are reused
        r, calls = self.calls_during(lambda: self.b.search_store("cowboy hat"))
        self.assertEqual(r, {"success": False, "error": "CC5's store search results could not be read: SWIG"})
        self.assertEqual(self.searched(calls), [])
        self.assertEqual(self.b._last_store_search, kept)

    def test_the_mode_is_part_of_the_search_kept(self):
        # Ruling R29: the key holds the mode, so the same words in the other mode are a new search, kept on its own.
        self.b.search_store("cowboy hat")
        r, calls = self.calls_during(lambda: self.b.search_store("cowboy hat", "Item", "Smart"))
        self.assertEqual(self.searched(calls), ["SetSearchContext", "ExecuteSearchByText", "WaitForSearchFinish"])
        self.assertEqual(self.app.SetSearchContext.call_args, mock.call(MODE_SMART, TAB_MARKETPLACE, SUB_ITEM))
        self.assertNotIn("held", r)
        self.assertEqual(self.b._last_store_search["key"], ("cowboy hat", "Smart", "Item"))
        again, calls = self.calls_during(lambda: self.b.search_store("cowboy hat", "Item", "Smart"))
        self.assertEqual(self.searched(calls), [])               # the same Smart search: reused
        self.assertEqual(again, r)
        _, calls = self.calls_during(lambda: self.b.search_store("cowboy hat"))
        self.assertEqual(self.searched(calls), ["SetSearchContext", "ExecuteSearchByText", "WaitForSearchFinish"])
        self.assertEqual(self.app.SetSearchContext.call_args, mock.call(MODE_GENERAL, TAB_MARKETPLACE, SUB_ITEM))

    def test_a_smart_search_that_does_not_finish_gives_the_hits_cc5_holds_next_time(self):
        # R26 holds for Smart as for General: the first call times out (3c), the next reads what CC5 holds (2).
        self.store.slow = True
        self.assertEqual(self.b.search_store(FEATHER, "Item", "Smart"), {"success": False, "error": STORE_TIMEOUT})
        self.assertEqual(self.b._last_store_search, {"key": (FEATHER, "Smart", "Item"), "identity": None, "held": True})
        self.store.finish()
        r, calls = self.calls_during(lambda: self.b.search_store(FEATHER, "Item", "Smart"))
        self.assertEqual(self.searched(calls), [])
        self.assertIs(r["held"], True)
        self.assertEqual(r["notes"], [self.b.STORE_HELD_NOTE])
        self.assertEqual(r["total"], 6874)

    def test_another_sub_tab_or_text_is_a_new_search(self):
        # That CC5 searches the same words again on another tab, as _FakeStore does, is assumed: no probe changed only
        # the tab (pending Task 18).
        self.b.search_store("cowboy hat")
        r, calls = self.calls_during(lambda: self.b.search_store("cowboy hat", "Pack"))
        self.assertEqual(calls[0], "SetSearchContext")           # a new key is not checked against CC5's snapshot
        self.assertEqual(self.app.SetSearchContext.call_args, mock.call(MODE_GENERAL, TAB_MARKETPLACE, SUB_PACK))
        self.assertEqual([hit["content_id"] for hit in r["hits"]], ["CID-PACK-1"])
        r, calls = self.calls_during(lambda: self.b.search_store("leather boots"))
        self.assertEqual(calls[0], "SetSearchContext")
        self.app.ExecuteSearchByText.assert_called_with("leather boots")
        self.assertEqual(r["total"], 2503)

    def test_the_identity_is_the_total_and_the_first_five_content_ids(self):
        self.b.search_store("cowboy hat")
        self.store.user_shows(_page(2577, HATS[:5] + [_entry("CID-HAT-60", "Boater Hat")]))
        r, calls = self.calls_during(lambda: self.b.search_store("cowboy hat"))
        self.assertEqual(self.searched(calls), [])               # the total and the first five are the same: reused
        self.assertEqual(r["hits"][5]["content_id"], "CID-HAT-60")      # the snapshot CC5 holds now
        fifth = HATS[:4] + [_entry("CID-HAT-50", "Trilby")] + HATS[5:]
        for label, page in (("total", _page(2578, HATS)), ("fifth id", _page(2577, fifth))):
            with self.subTest(label):
                # Each case starts from a search of its own, which kept HAT_PAGE's identity, so that what CC5 holds then
                # differs from it by this one thing only (a case that went on from the one before would also differ by
                # the total, and search again whatever its IDs).
                self.b._last_store_search = None
                self.store.last = None
                self.b.search_store("cowboy hat")
                self.assertEqual(self.b._last_store_search["key"], ("cowboy hat", "General", "Item"))
                self.assertIs(self.b._last_store_search["held"], False)
                self.store.user_shows(page)
                _, calls = self.calls_during(lambda: self.b.search_store("cowboy hat"))
                self.assertIn("ExecuteSearchByText", calls)

    def test_a_reuse_check_that_cannot_read_cc5s_hits_searches_again(self):
        self.b.search_store("cowboy hat")
        read = self.app.GetSearchPaginationInfo.side_effect
        failures = [RuntimeError("SWIG")]

        def flaky():
            if failures:
                raise failures.pop()
            return read()
        self.app.GetSearchPaginationInfo.side_effect = flaky
        r, calls = self.calls_during(lambda: self.b.search_store("cowboy hat"))
        self.assertIn("ExecuteSearchByText", calls)
        self.assertTrue(r["success"], r)

    def test_the_last_search_survives_a_reload(self):
        # /reload re-imports cc5_builder in its own namespace (importlib.reload), as it does cc5_api.
        self.b.search_store("cowboy hat")
        reloaded = importlib.reload(self.b)
        _, calls = self.calls_during(lambda: reloaded.search_store("cowboy hat"))
        self.assertEqual(self.searched(calls), [])


class StoreSearchRefusalTest(StoreSearchTestCase):
    def test_image_search_is_refused(self):
        self.assertEqual(self.b.STORE_IMAGE_DISABLED, IMAGE_REFUSED)
        for image_path in ("C:\\photos\\hat.png", "", "hat.png"):
            for mode in ("General", "Smart"):
                with self.subTest(image_path=image_path, mode=mode):
                    self.assertEqual(self.b.search_store("cowboy hat", "Item", mode, image_path),
                                     {"success": False, "error": IMAGE_REFUSED})
        self.assertEqual(self.b.search_store("", "Items", "Smart", "C:\\photos\\hat.png"),
                         {"success": False, "error": IMAGE_REFUSED})
        self.assertEqual(self.search_calls(), [])
        self.app.ExecuteSearchByImage.assert_not_called()

    def test_no_module_runs_an_image_search_and_only_search_stores_text_search_takes_the_smart_mode(self):
        # Ruling R7: image search ships disabled; ruling R29 enables the Smart mode for search_store's text search only.
        sources = sorted(glob.glob(os.path.join(_support.PLUGIN_DIR, "*.py")))
        self.assertIn("cc5_builder.py", [os.path.basename(path) for path in sources])
        for path in sources:
            with open(path, encoding="utf-8") as f:
                source = f.read()
            with self.subTest(module=os.path.basename(path)):
                self.assertNotRegex(source, r"ExecuteSearchByImage\s*\(")
                if os.path.basename(path) != "cc5_builder.py":
                    self.assertNotIn("EContentManagerSearchMode_Smart", source)
        with open(os.path.join(_support.PLUGIN_DIR, "cc5_builder.py"), encoding="utf-8") as f:
            source = f.read()
        # The constant is named once, in STORE_MODES ...
        self.assertEqual([line for line in source.splitlines() if "EContentManagerSearchMode_Smart" in line],
                         ['STORE_MODES = {"General": "EContentManagerSearchMode_General", '
                          '"Smart": "EContentManagerSearchMode_Smart"}'])
        # ... which only the argument check and search_store read; search_store's one search call is the text one.
        functions = [node for node in ast.walk(ast.parse(source)) if isinstance(node, ast.FunctionDef)]
        readers = sorted(f.name for f in functions
                         if any(isinstance(n, ast.Name) and n.id == "STORE_MODES" for n in ast.walk(f)))
        self.assertEqual(readers, ["_store_argument_error", "search_store"])
        search = next(f for f in functions if f.name == "search_store")
        called = {n.func.attr for n in ast.walk(search) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
        self.assertIn("ExecuteSearchByText", called)
        self.assertFalse({name for name in called if name.startswith("ExecuteSearch")} - {"ExecuteSearchByText"})

    def test_refuses_below_5_2(self):
        self.set_version(5, 13, 2031)
        self.assertEqual(self.b.search_store("cowboy hat"),
                         {"success": False, "error": self.api.NEEDS_CC5_52.format(version="5.13.2031")})
        self.assertEqual(self.search_calls(), [])

    def test_refuses_when_the_version_cannot_be_read(self):
        self.api._cc5_version_info = None
        self.app.GetProductVersion.side_effect = RuntimeError("SWIG")
        r = self.b.search_store("cowboy hat")
        self.assertFalse(r["success"])
        self.assertIn("no readable version", r["error"])
        self.assertEqual(self.search_calls(), [])

    def test_refuses_below_5_2_before_it_looks_at_the_arguments(self):
        self.set_version(5, 13, 2031)
        refused = self.api.NEEDS_CC5_52.format(version="5.13.2031")
        for args in (("cowboy hat", "Item", "Smart"), ("", "Items"), ("cowboy hat", "Item", "General", "C:\\a.png"),
                     ("cowboy hat", "Item", "Fast")):
            with self.subTest(args=args):
                self.assertEqual(self.b.search_store(*args)["error"], refused)

    def test_refuses_without_the_store_search_api(self):
        del self.app.ExecuteSearchByText
        r = self.b.search_store("cowboy hat")
        self.assertEqual(r, {"success": False, "error": self.b.NO_STORE_SEARCH})
        self.assertIn("ExecuteSearchByText", r["error"])
        self.assertIn("search_store", r["error"])
        self.assertEqual(self.search_calls(), [])

    def test_refuses_bad_arguments_before_cc5(self):
        query = "query must be the words to search for"
        cases = [(("",), query), (("   ",), query), ((5,), query), ((None,), query), ((["hat"],), query),
                 (("x" * 201,), "query must be at most 200 characters"),
                 (("hat", "Items"), "sub_tab must be Item, Pack or PackItems"),
                 (("hat", None), "sub_tab must be Item, Pack or PackItems"),
                 (("hat", ["Item"]), "sub_tab must be Item, Pack or PackItems"),
                 (("hat", "Item", "Fast"), MODE_REFUSED), (("hat", "Item", "smart"), MODE_REFUSED),
                 (("hat", "Item", None), MODE_REFUSED), (("hat", "Item", {"General": 1}), MODE_REFUSED),
                 (("", "Item", "Smart"), query)]
        for args, error in cases:
            with self.subTest(args=args):
                self.assertEqual(self.b.search_store(*args), {"success": False, "error": error})
        self.assertEqual(self.search_calls(), [])

    def test_words_a_search_cc5_cannot_run(self):
        own = {"SetSearchContext": self.store.set_context, "ExecuteSearchByText": self.store.execute,
               "WaitForSearchFinish": self.store.wait}
        for call, restore in own.items():
            with self.subTest(call=call):
                getattr(self.app, call).side_effect = RuntimeError("SWIG")
                self.assertEqual(self.b.search_store("cowboy hat"),
                                 {"success": False, "error": "CC5's store search failed: SWIG"})
                getattr(self.app, call).side_effect = restore
                self.assertIsNone(self.b._last_store_search)

    def test_words_hits_cc5_cannot_give_and_reads_them_next_time_without_a_search(self):
        snapshot = self.app.GetSearchResultSnapshot.side_effect
        self.app.GetSearchResultSnapshot.side_effect = RuntimeError("SWIG")
        unreadable = {"success": False, "error": "CC5's store search results could not be read: SWIG"}
        kept = {"key": ("cowboy hat", "General", "Item"), "identity": None, "held": True}
        self.assertEqual(self.b.search_store("cowboy hat"), unreadable)
        # CC5 searched these words, and it does not search the words it searched last again: R26 keeps them without an
        # identity, so the next call reads what CC5 holds with no search (and words a read that fails again).
        self.assertEqual(self.b._last_store_search, kept)
        r, calls = self.calls_during(lambda: self.b.search_store("cowboy hat"))
        self.assertEqual((r, self.searched(calls)), (unreadable, []))
        self.assertEqual(self.b._last_store_search, kept)
        self.app.GetSearchResultSnapshot.side_effect = snapshot
        r, calls = self.calls_during(lambda: self.b.search_store("cowboy hat"))
        self.assertEqual(self.searched(calls), [])
        self.assertIs(r["held"], True)
        self.assertEqual(r["hits"][0]["content_id"], "CID-HAT-1")

    def test_no_refusal_reads_as_a_dialog_stop(self):
        # A recipe or batch takes a plugin text that starts with one of build-session.ts's BLOCKED_PREFIXES for a CC5
        # window that is open, and stops.
        texts = [self.b.search_store("hat", "Item", "Smart", "hat.png")["error"],
                 self.b.search_store("hat", image_path="hat.png")["error"],
                 self.b.search_store("")["error"], self.b.search_store("x" * 201)["error"],
                 self.b.search_store("hat", "Items")["error"], self.b.search_store("hat", "Item", "Fast")["error"]]
        self.store.slow = True
        texts.append(self.b.search_store("cowboy hat")["error"])
        self.store.slow = False
        self.app.SetSearchContext.side_effect = RuntimeError("SWIG")
        texts.append(self.b.search_store("leather boots")["error"])
        self.app.SetSearchContext.side_effect = self.store.set_context
        self.app.GetSearchPaginationInfo.side_effect = RuntimeError("SWIG")
        texts.append(self.b.search_store("leather boots")["error"])
        del self.app.ExecuteSearchByText
        texts.append(self.b.search_store("hat")["error"])
        self.set_version(5, 13, 2031)
        texts.append(self.b.search_store("hat")["error"])
        self.assertEqual(len(texts), 11)
        for text in texts:
            for prefix in BLOCKED_PREFIXES:
                self.assertFalse(text.startswith(prefix), text)


class StoreSearchTablesTest(StoreSearchTestCase):
    def test_registered_as_a_job_only_action(self):
        self.assertIn("search_store", self.b.ACTIONS)
        self.assertEqual(self.b.REQUIRED_PARAMS["search_store"], ["query"])
        self.assertNotIn("search_store", self.b.POST_ROUTES.values())

    def test_the_action_passes_its_parameters_with_their_defaults(self):
        with mock.patch.object(self.b, "search_store", return_value={"success": True}) as search:
            self.b.ACTIONS["search_store"]({"query": "cowboy hat"})
            self.b.ACTIONS["search_store"]({"query": "hat", "sub_tab": "Pack", "mode": "Smart", "image_path": "C:\\a.png"})
        self.assertEqual(search.call_args_list, [mock.call("cowboy hat", "Item", "General", None),
                                                 mock.call("hat", "Pack", "Smart", "C:\\a.png")])


class StoreSearchBridgeTablesTest(unittest.TestCase):
    """The bridge runs search_store as a job (/jobs/start) only: WaitForSearchFinish holds CC5's main thread."""

    def setUp(self):
        _support.install_fake_rlpy()
        self.srv = _support.fresh_import("server")
        self.srv.load_extensions()  # as start_server does

    def test_registered_job_only(self):
        srv = self.srv
        self.assertIn("search_store", srv.ACTION_MAP)
        self.assertEqual(srv.REQUIRED_PARAMS["search_store"], ["query"])
        self.assertNotIn("search_store", srv.POST_ROUTES.values())
        self.assertNotIn("search_store", srv.GET_ROUTES.values())
        self.assertNotIn("search_store", srv.JOB_FORBIDDEN)
        status, body = srv._start_job("search_store", {})
        self.assertEqual(status, 400)
        self.assertIn("query", body["error"])
        self.assertEqual(srv._start_job("search_store", {"query": "cowboy hat"})[0], 200)


class StoreSearchJobTest(BridgeTestCase):
    """search_store as the MCP server runs it: /jobs/start, then /jobs/status, through the real bridge and its command
    queue, with a thread standing in for CC5's main thread. server.start_server merges cc5_builder's tables."""

    def setUp(self):
        self.rl = _support.install_fake_rlpy()          # before the bridge imports the plugin: it binds this RLPy
        self.rl.RApplication.GetProductVersion.return_value = [5, 20, 2228]
        _set_store_constants(self.rl)
        self.store = _FakeStore(self.rl.RApplication)
        super().setUp()

    def run_job(self, params):
        status, body = self.post("/jobs/start", {"action": "search_store", "params": params})
        self.assertEqual(status, 200, body)
        job_id = body["result"]["job_id"]
        for _ in range(200):
            _, job = self.post("/jobs/status", {"job_id": job_id})
            if job["result"]["status"] in ("done", "failed"):
                return job["result"]
            time.sleep(0.02)
        self.fail(f"job {job_id} did not finish")

    def test_the_job_returns_the_first_page_of_hits(self):
        job = self.run_job({"query": "cowboy hat"})
        self.assertEqual(job["status"], "done", job)
        result = job["result"]
        self.assertEqual((result["total"], result["page_count"], result["page_size"]), (2577, 104, 25))
        self.assertEqual(result["hits"][0]["path"], HAT_PATH)
        self.assertEqual(len(result["hits"]), 6)
        self.rl.RApplication.SetSearchContext.assert_called_once_with(MODE_GENERAL, TAB_MARKETPLACE, SUB_ITEM)

    def test_the_job_refuses_image_search_with_the_rulings_text(self):
        for params in ({"query": "cowboy hat", "mode": "Smart", "image_path": "C:\\a.png"},
                       {"query": "cowboy hat", "image_path": "C:\\a.png"}):
            with self.subTest(params=params):
                job = self.run_job(params)
                self.assertEqual(job["status"], "failed")
                self.assertEqual(job["result"], {"success": False, "error": IMAGE_REFUSED})
        self.rl.RApplication.SetSearchContext.assert_not_called()
        self.rl.RApplication.ExecuteSearchByText.assert_not_called()

    def test_the_job_runs_a_smart_text_search(self):
        # Ruling R29: as the MCP server sends it, {query, sub_tab, mode}.
        job = self.run_job({"query": FEATHER, "sub_tab": "Item", "mode": "Smart"})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(job["result"]["total"], 6874)
        self.rl.RApplication.SetSearchContext.assert_called_once_with(MODE_SMART, TAB_MARKETPLACE, SUB_ITEM)

    def test_a_job_without_a_query_is_refused_at_the_start(self):
        status, body = self.post("/jobs/start", {"action": "search_store", "params": {"sub_tab": "Pack"}})
        self.assertEqual(status, 400)
        self.assertIn("query", body["error"])
