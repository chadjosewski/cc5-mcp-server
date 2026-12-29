from __future__ import annotations

import importlib
import itertools
import json
import os
import struct
import sys
import tempfile
import unittest
from unittest import mock

import _support
from test_auth import BridgeTestCase
from test_menu_action import _Action, _fake_qt, submenu, window


def _obj(name, oid, otype="Prop"):
    o = mock.MagicMock(name=name)
    o.GetName.return_value = name
    o.GetID.return_value = oid
    o.GetType.return_value = otype
    return o


class FakeScene:
    """Just enough of RLPy.RScene for selection: objects by type, avatars, and a real selection list."""

    def __init__(self, rl, avatars=(), props=(), lights=(), cameras=()):
        self.avatars = list(avatars)
        self.by_type = {"prop": list(props), "spot": list(lights), "camera": list(cameras)}
        self.selection = []
        rl.EObjectType_Prop = "prop"
        rl.EObjectType_SpotLight = "spot"
        rl.EObjectType_PointLight = "point"
        rl.EObjectType_DirectionalLight = "dir"
        rl.EObjectType_Camera = "camera"
        rl.EObjectType_Avatar = "avatar"
        scene = rl.RScene
        scene.GetAvatars.side_effect = lambda: list(self.avatars)
        scene.FindObjects.side_effect = lambda t: list(self.by_type.get(t, []))
        scene.GetSelectedObjects.side_effect = lambda: list(self.selection)
        scene.ClearSelectObjects.side_effect = lambda: self.selection.clear()
        scene.SelectObject.side_effect = lambda o: self.selection.__setitem__(slice(None), [o])  # replaces, as in CC5
        scene.SelectObjects.side_effect = lambda objs: self.selection.extend(objs)


def _selection_reads_fail(rl, scene, *failing):
    """GetSelectedObjects raises RuntimeError("SWIG") on the reads numbered in `failing` (0: the read before the clear,
    1: the read after it) and lists the fake scene's selection on the others."""
    reads = itertools.count()

    def read():
        if next(reads) in failing:
            raise RuntimeError("SWIG")
        return list(scene.selection)
    rl.RScene.GetSelectedObjects.side_effect = read


def _error_status():
    """An RStatus whose IsError() is True: how RLPy reports a call that failed without raising."""
    status = mock.MagicMock(name="RStatus")
    status.IsError.return_value = True
    return status


def _avatar(name, oid, clothes=(), hairs=(), accessories=()):
    a = _obj(name, oid, "avatar")
    a.GetClothes.return_value = list(clothes)
    a.GetHairs.return_value = list(hairs)
    a.GetAccessories.return_value = list(accessories)
    return a


class SelectionTest(unittest.TestCase):
    def setUp(self):
        self.rl = _support.install_fake_rlpy()
        self.s = _support.fresh_import("cc5_scene")
        self.boxers = _obj("Boxers", 11, "cloth")
        self.kevin = _avatar("Kevin", 1, clothes=[self.boxers])
        self.key = _obj("Key", 21, "spot")
        self.catcher = _obj("Shadow Catcher", 31, "prop")
        self.scene = FakeScene(self.rl, avatars=[self.kevin], props=[self.catcher], lights=[self.key])

    def names(self, r):
        return [o["name"] for o in r["selected"]]

    def test_selects_a_character_by_name(self):
        r = self.s.select_objects(["Kevin"])
        self.assertTrue(r["success"], r)
        self.assertEqual(self.names(r), ["Kevin"])
        self.assertEqual(r["selected"][0]["type"], "Avatar")

    def test_selects_worn_items_lights_and_props(self):
        r = self.s.select_objects(["Boxers", "Key", "Shadow Catcher"])
        self.assertTrue(r["success"], r)
        self.assertEqual(self.names(r), ["Boxers", "Key", "Shadow Catcher"])

    def test_replaces_the_selection_by_default(self):
        self.scene.selection = [self.key]
        r = self.s.select_objects(["Kevin"])
        self.assertEqual(self.names(r), ["Kevin"])

    def test_add_keeps_the_current_selection_without_duplicates(self):
        self.scene.selection = [self.key]
        r = self.s.select_objects(["Kevin", "Key"], add=True)
        self.assertTrue(r["success"], r)
        self.assertEqual(self.names(r), ["Key", "Kevin"])

    def test_unknown_name_fails_and_leaves_the_selection_alone(self):
        self.scene.selection = [self.key]
        r = self.s.select_objects(["Kevin", "NoSuchItem"])
        self.assertFalse(r["success"])
        self.assertEqual(r["error"], "Object not found: NoSuchItem")
        self.assertEqual(self.scene.selection, [self.key])
        self.rl.RScene.ClearSelectObjects.assert_not_called()

    def test_ambiguous_name_fails(self):
        self.scene.by_type["prop"].append(_obj("Key", 99, "prop"))
        r = self.s.select_objects(["Key"])
        self.assertFalse(r["success"])
        self.assertIn("more than one item", r["error"])

    def test_reports_failure_when_cc5_does_not_select(self):
        self.rl.RScene.SelectObject.side_effect = lambda o: None  # CC5 ignores the call
        r = self.s.select_objects(["Kevin"])
        self.assertFalse(r["success"])
        self.assertEqual(r["error"], "CC5 did not select: Kevin")

    def test_restores_the_previous_selection_when_selecting_raises(self):
        self.scene.selection = [self.key]
        self.rl.RScene.SelectObjects.side_effect = TypeError("bad list")
        r = self.s.select_objects(["Kevin", "Boxers"])
        self.assertFalse(r["success"])
        self.assertEqual(r["error"], "bad list")
        self.assertEqual(self.scene.selection, [self.key])

    def test_add_with_items_already_selected(self):
        self.scene.selection = [self.kevin]
        r = self.s.select_objects(["Kevin"], add=True)
        self.assertTrue(r["success"], r)
        self.assertEqual(self.names(r), ["Kevin"])

    def test_rejects_bad_input(self):
        for bad in ([], "Kevin", [""], [5], ["x" * 300]):
            self.assertFalse(self.s.select_objects(bad)["success"], bad)
        self.assertFalse(self.s.select_objects(["Kevin"], add="yes")["success"])
        self.assertFalse(self.s.select_objects(["a"] * 101)["success"])

    def test_get_selection(self):
        self.scene.selection = [self.kevin, self.key]
        r = self.s.get_selection()
        self.assertTrue(r["success"])
        self.assertEqual(self.names(r), ["Kevin", "Key"])

    def test_clear_selection(self):
        self.scene.selection = [self.kevin]
        r = self.s.clear_selection()
        self.assertEqual(r, {"success": True, "selected": []})

    def test_clear_reports_items_cc5_kept(self):
        self.scene.selection = [self.kevin]
        self.rl.RScene.ClearSelectObjects.side_effect = lambda: None
        r = self.s.clear_selection()
        self.assertFalse(r["success"])

    def test_selection_is_not_an_undo_step(self):
        self.s.select_objects(["Kevin"])
        self.s.clear_selection()
        self.rl.RGlobal.BeginAction.assert_not_called()

    def test_dispatch_tables(self):
        self.assertEqual(self.s.POST_ROUTES["/scene/select"], "select_objects")
        self.assertEqual(self.s.REQUIRED_PARAMS["select_objects"], ["names"])
        r = self.s.ACTIONS["select_objects"]({"names": ["Kevin"], "add": False})
        self.assertTrue(r["success"])


class LoadAssetTargetTest(unittest.TestCase):
    def setUp(self):
        self.rl = _support.install_fake_rlpy()
        self.api = _support.fresh_import("cc5_api")
        self.kevin = _avatar("Kevin", 1)
        self.amy = _avatar("Amy", 2)
        self.scene = FakeScene(self.rl, avatars=[self.kevin, self.amy])
        self.rl.RFileIO.LoadFile.return_value.IsError.return_value = False
        self.dir = tempfile.mkdtemp()
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("CC5_CHANGE_CHECK", None)  # the F-34 comparison is on, whatever the developer's shell says

    def _file(self, name):
        p = os.path.join(self.dir, name)
        open(p, "wb").close()
        return p

    def test_character_content_is_aimed_at_the_first_avatar_and_selects_it(self):
        path = self._file("_Green CH1 Eyes.ccEye")
        r = self.api.load_asset(path)
        self.assertEqual((r["success"], r["path"], r["target"]), (True, path, "Kevin"))
        # F-34: every character-content load is compared before and after (tests/py/test_changes.py).
        self.assertIn("changes", r)
        self.assertIs(r["changes"]["complete"], True, r)
        self.rl.RFileIO.LoadFile.assert_called_once_with(path, True, self.kevin)
        self.assertEqual(self.scene.selection, [self.kevin])

    def test_prefers_the_selected_avatar(self):
        self.scene.selection = [self.amy]
        r = self.api.load_asset(self._file("eyes.ccEye"))
        self.assertEqual(r["target"], "Amy")

    def test_named_target(self):
        r = self.api.load_asset(self._file("shirt.ccCloth"), "Amy")
        self.assertEqual(r["target"], "Amy")

    def test_unknown_target(self):
        r = self.api.load_asset(self._file("eyes.ccEye"), "Nobody")
        self.assertEqual(r, {"success": False, "error": "Avatar not found: Nobody"})
        self.rl.RFileIO.LoadFile.assert_not_called()

    def test_character_content_without_an_avatar(self):
        self.scene.avatars.clear()
        r = self.api.load_asset(self._file("eyes.ccEye"))
        self.assertFalse(r["success"])
        self.assertIn("No avatar in scene", r["error"])

    def test_scene_content_is_loaded_without_a_target(self):
        path = self._file("Close Face_Front.ccCam")
        r = self.api.load_asset(path)
        self.assertEqual(r, {"success": True, "path": path})
        self.rl.RFileIO.LoadFile.assert_called_once_with(path)
        self.rl.RScene.SelectObject.assert_not_called()

    def test_target_is_refused_for_scene_content(self):
        r = self.api.load_asset(self._file("Close Face_Front.ccCam"), "Kevin")
        self.assertFalse(r["success"])
        self.assertIn("only to character content", r["error"])

    def test_several_selected_characters_are_refused(self):
        self.scene.selection = [self.kevin, self.amy]
        r = self.api.load_asset(self._file("eyes.ccEye"))
        self.assertFalse(r["success"])
        self.assertIn("pass target", r["error"])
        self.rl.RFileIO.LoadFile.assert_not_called()

    def test_selected_non_avatar_falls_back_to_the_first_avatar(self):
        self.scene.selection = [_obj("Key", 21, "spot")]
        self.assertEqual(self.api.load_asset(self._file("eyes.ccEye"))["target"], "Kevin")

    def test_duplicate_target_names_are_refused(self):
        self.scene.avatars.append(_avatar("Amy", 3))
        r = self.api.load_asset(self._file("eyes.ccEye"), "Amy")
        self.assertEqual(r, {"success": False, "error": "More than one avatar is named Amy"})

    def test_hair_gloves_and_makeup_are_character_content(self):
        for name in ("Bob.ccHair", "work.ccGloves", "smoky.ccSkinGenPreset"):
            self.assertEqual(self.api.load_asset(self._file(name))["target"], "Kevin", name)

    def test_rlhair_hairstyles_are_character_content(self):
        # Live: every hairstyle CC5 5.13 ships is .rlHair, and load_asset refused it outright.
        path = self._file("Buzz Cut.rlHair")
        r = self.api.load_asset(path)
        self.assertEqual((r["success"], r["path"], r["target"]), (True, path, "Kevin"))
        self.assertIn("changes", r)
        self.assertIs(r["changes"]["complete"], True, r)
        self.rl.RFileIO.LoadFile.assert_called_once_with(path, True, self.kevin)

    def test_other_rl_files_stay_refused(self):
        r = self.api.load_asset(self._file("Buzz Cut.rlHairElement"))
        self.assertEqual(r, {"success": False, "error": "Disallowed file extension: .rlhairelement"})

    def test_character_load_is_one_undo_step_even_when_it_fails(self):
        self.rl.RFileIO.LoadFile.side_effect = RuntimeError("boom")
        r = self.api.load_asset(self._file("eyes.ccEye"))
        self.assertEqual(r, {"success": False, "error": "boom"})
        self.rl.RGlobal.BeginAction.assert_called_once_with("Load Asset")
        self.rl.RGlobal.EndAction.assert_called_once()

    def test_error_status_from_cc5_is_a_failure(self):
        self.rl.RFileIO.LoadFile.return_value.IsError.return_value = True
        for name in ("eyes.ccEye", "cam.ccCam"):
            r = self.api.load_asset(self._file(name))
            self.assertFalse(r["success"], name)
            self.assertIn("LoadFile reported an error status", r["error"])

    # F-92 precaution: a .ccProject replaces the scene, so its load removes the characters in it. The crash was seen only
    # with delete_avatar, so this is a precaution: the selection is cleared first, and the load runs in any case.
    PROJECT_CLEARED = ("CC5's selection ({}) was cleared before the project load: a project replaces the scene, and "
                       "deleting a character while one of its worn items is selected can crash CC5 (F-92).")

    def _order(self):
        order: list = []
        clear = self.rl.RScene.ClearSelectObjects.side_effect
        status = self.rl.RFileIO.LoadFile.return_value
        self.rl.RScene.ClearSelectObjects.side_effect = lambda: order.append("ClearSelectObjects") or clear()
        self.rl.RFileIO.LoadFile.side_effect = lambda *a: order.append("LoadFile") or status
        return order

    def test_a_project_load_clears_the_selection_first_and_names_it(self):
        order = self._order()
        pants = _obj("Pants", 11, "cloth")
        self.scene.selection = [pants, self.amy]
        path = self._file("Scene.ccProject")
        r = self.api.load_asset(path)
        self.assertEqual(r, {"success": True, "path": path, "notes": [self.PROJECT_CLEARED.format("Pants, Amy")]})
        self.assertEqual(order, ["ClearSelectObjects", "LoadFile"])
        self.assertEqual(self.scene.selection, [])
        self.rl.RGlobal.BeginAction.assert_not_called()  # a selection change is no undo step

    def test_a_project_load_with_nothing_selected_adds_no_note(self):
        order = self._order()
        path = self._file("Scene.ccProject")
        self.assertEqual(self.api.load_asset(path), {"success": True, "path": path})
        self.assertEqual(order, ["ClearSelectObjects", "LoadFile"])

    def test_a_project_load_runs_when_the_selection_cannot_be_cleared(self):
        self.scene.selection = [self.amy]
        self.rl.RScene.ClearSelectObjects.side_effect = RuntimeError("SWIG")
        path = self._file("Scene.ccProject")
        r = self.api.load_asset(path)
        self.assertEqual(r, {"success": True, "path": path, "notes": [
            "WARNING: CC5's selection could not be cleared before the project load (SWIG): a project replaces the "
            "scene, and deleting a character while one of its worn items is selected can crash CC5 (F-92)."]})
        self.rl.RFileIO.LoadFile.assert_called_once_with(path)

    def test_a_project_load_says_a_selection_it_could_not_read_was_cleared(self):
        # The selection read again after the clear is empty (batch F review #1), so the note can say it was cleared.
        self.scene.selection = [self.amy]
        _selection_reads_fail(self.rl, self.scene, 0)
        path = self._file("Scene.ccProject")
        r = self.api.load_asset(path)
        self.assertEqual(r["notes"], [self.PROJECT_CLEARED.format("it could not be read: SWIG")])
        self.rl.RFileIO.LoadFile.assert_called_once_with(path)

    # Batch F review #1: a clear that returned is checked by reading the selection again, so the note says "was cleared"
    # only when that read is empty. A selection still set, or unreadable after the clear, is a WARNING note, and the
    # project loads all the same, as after a clear that failed.
    def test_a_project_load_warns_when_the_selection_is_still_set_after_the_clear(self):
        self.scene.selection = [_obj("Pants", 11, "cloth")]
        self.rl.RScene.ClearSelectObjects.side_effect = lambda: None  # returns, and clears nothing
        path = self._file("Scene.ccProject")
        r = self.api.load_asset(path)
        self.assertEqual(r, {"success": True, "path": path, "notes": [
            "WARNING: CC5's selection could not be cleared before the project load (Pants stayed selected): a project "
            "replaces the scene, and deleting a character while one of its worn items is selected can crash CC5 "
            "(F-92)."]})
        self.rl.RFileIO.LoadFile.assert_called_once_with(path)

    NOT_READ_AFTER_CLEAR = ("WARNING: CC5's selection could not be read after it was cleared before the project load "
                            "(SWIG), so it may still be set: a project replaces the scene, and deleting a character "
                            "while one of its worn items is selected can crash CC5 (F-92).")

    def test_a_project_load_warns_when_the_selection_cannot_be_read_after_the_clear(self):
        self.scene.selection = [self.amy]
        _selection_reads_fail(self.rl, self.scene, 1)
        path = self._file("Scene.ccProject")
        r = self.api.load_asset(path)
        self.assertEqual(r, {"success": True, "path": path, "notes": [self.NOT_READ_AFTER_CLEAR]})
        self.rl.RFileIO.LoadFile.assert_called_once_with(path)

    def test_a_project_load_warns_when_the_selection_can_be_read_neither_before_nor_after_the_clear(self):
        # Before batch F review #1 this note said the selection was cleared.
        _selection_reads_fail(self.rl, self.scene, 0, 1)
        path = self._file("Scene.ccProject")
        r = self.api.load_asset(path)
        self.assertEqual(r, {"success": True, "path": path, "notes": [self.NOT_READ_AFTER_CLEAR]})
        self.rl.RFileIO.LoadFile.assert_called_once_with(path)

    def test_a_project_load_counts_an_error_status_from_the_clear_as_a_failed_clear(self):
        # RLPy's ClearSelectObjects returns an RStatus (batch F review #1): an error status is a clear that failed.
        self.scene.selection = [self.amy]
        self.rl.RScene.ClearSelectObjects.side_effect = lambda: _error_status()
        path = self._file("Scene.ccProject")
        r = self.api.load_asset(path)
        self.assertEqual(r, {"success": True, "path": path, "notes": [
            "WARNING: CC5's selection could not be cleared before the project load (ClearSelectObjects reported an "
            "error status): a project replaces the scene, and deleting a character while one of its worn items is "
            "selected can crash CC5 (F-92)."]})
        self.rl.RFileIO.LoadFile.assert_called_once_with(path)

    def test_a_failed_project_load_keeps_the_note(self):
        self.scene.selection = [self.amy]
        self.rl.RFileIO.LoadFile.side_effect = RuntimeError("boom")
        r = self.api.load_asset(self._file("Scene.ccProject"))
        self.assertEqual(r, {"success": False, "error": "boom", "notes": [self.PROJECT_CLEARED.format("Amy")]})

    def test_other_scene_content_leaves_the_selection_alone(self):
        self.scene.selection = [self.amy]
        path = self._file("Close Face_Front.ccCam")
        self.assertEqual(self.api.load_asset(path), {"success": True, "path": path})
        self.rl.RScene.ClearSelectObjects.assert_not_called()
        self.assertEqual(self.scene.selection, [self.amy])


class DeleteAvatarSelectionTest(unittest.TestCase):
    """F-92 (live): CC5 crashed deleting a character while its uniform pants were selected (load_asset leaves the
    loaded item selected). Clearing the selection in the same action, before RemoveObject, deleted it cleanly."""

    CLEARED = ("CC5's selection ({}) was cleared before the delete: deleting a character while one of its worn items "
               "is selected can crash CC5 (F-92).")

    def setUp(self):
        self.rl = _support.install_fake_rlpy()
        self.api = _support.fresh_import("cc5_api")
        self.pants = _obj("Pants", 11, "cloth")
        self.kevin = _avatar("Kevin", 1, clothes=[self.pants])
        self.amy = _avatar("Amy", 2)
        self.scene = FakeScene(self.rl, avatars=[self.kevin, self.amy])
        self.order = []
        clear = self.rl.RScene.ClearSelectObjects.side_effect
        self.rl.RScene.ClearSelectObjects.side_effect = lambda: self.order.append("ClearSelectObjects") or clear()
        self.rl.RGlobal.BeginAction.side_effect = lambda name: self.order.append("BeginAction")
        self.rl.RGlobal.EndAction.side_effect = lambda: self.order.append("EndAction")

        def remove(obj):
            self.order.append(f"RemoveObject {obj.GetName()}")
            self.scene.avatars.remove(obj)
            # A removed character and what it wore are gone: their handles must not be touched afterwards.
            for gone in (obj, *obj.GetClothes()):
                gone.GetName.side_effect = RuntimeError("deleted object")

        self.rl.RScene.RemoveObject.side_effect = remove

    def test_the_selection_is_cleared_in_the_action_before_the_character_is_removed(self):
        self.scene.selection = [self.pants]  # live, after load_asset: get_selection said "Pants (Cloth)"
        r = self.api.delete_avatar("Kevin")
        self.assertEqual(self.order, ["BeginAction", "ClearSelectObjects", "RemoveObject Kevin", "EndAction"])
        self.assertEqual(self.scene.selection, [])
        # The names were read before the delete: the Pants' handle is gone after it.
        self.assertEqual(r, {"success": True, "removed": ["Kevin"], "notes": [self.CLEARED.format("Pants")]})

    def test_deleting_every_character_clears_once_before_the_first_remove(self):
        self.scene.selection = [self.pants, self.amy]
        r = self.api.delete_avatar("")
        self.assertEqual(self.order, ["BeginAction", "ClearSelectObjects", "RemoveObject Kevin", "RemoveObject Amy",
                                      "EndAction"])
        self.assertEqual(r["removed"], ["Kevin", "Amy"])
        self.assertEqual(r["notes"], [self.CLEARED.format("Pants, Amy")])

    def test_no_note_when_nothing_was_selected(self):
        r = self.api.delete_avatar("Kevin")
        self.assertEqual(r, {"success": True, "removed": ["Kevin"]})
        self.assertEqual(self.order, ["BeginAction", "ClearSelectObjects", "RemoveObject Kevin", "EndAction"])

    # Review #2 (fail closed): nothing is deleted when the clear failed while the selection held something or could not
    # be read. Batch F review #1: after a clear that returned, the selection is read again, and the delete goes on only
    # when that read is empty, whatever the read before the clear gave. Batch F review #31: both refusals also say to
    # deselect in CC5, since clear_selection calls the same ClearSelectObjects.
    NOT_CLEARED = ("CC5's selection ({}) could not be cleared, so nothing was deleted: deleting a character while one of "
                   "its worn items is selected can crash CC5 (F-92). Run clear_selection (or deselect everything in "
                   "Character Creator 5), then delete again.")
    NOT_READ = ("CC5's selection could not be read or cleared, so nothing was deleted: deleting a character while one of "
                "its worn items is selected can crash CC5 (F-92). Run clear_selection (or deselect everything in "
                "Character Creator 5), then delete again.")

    def test_the_refusals_are_the_plugins(self):
        self.assertEqual(self.api.DELETE_SELECTION_NOT_CLEARED, self.NOT_CLEARED)
        self.assertEqual(self.api.DELETE_SELECTION_NOT_READ, self.NOT_READ)

    def assertNothingDeleted(self):
        self.assertEqual(self.scene.avatars, [self.kevin, self.amy])
        self.rl.RScene.RemoveObject.assert_not_called()

    def test_a_selection_that_cannot_be_cleared_deletes_nothing(self):
        # Before, the delete went on with a WARNING note: the F-92 crash itself, with the note never seen.
        self.scene.selection = [self.pants, self.amy]
        self.rl.RScene.ClearSelectObjects.side_effect = RuntimeError("SWIG")
        for name in ("Kevin", ""):
            with self.subTest(name=name):
                self.order.clear()
                r = self.api.delete_avatar(name)
                self.assertEqual(r, {"success": False, "error": self.NOT_CLEARED.format("Pants, Amy")})
                self.assertEqual(self.order, ["BeginAction", "EndAction"])  # the undo step is still closed
                self.assertNothingDeleted()

    def test_a_selection_that_cannot_be_read_is_cleared_and_the_delete_goes_on(self):
        # ClearSelectObjects ran and the selection read again after it is empty, so nothing is selected any more,
        # whatever it held: the note says the selection could not be read (batch F's first round refused this delete,
        # though the clear had run).
        self.scene.selection = [self.pants]
        _selection_reads_fail(self.rl, self.scene, 0)
        r = self.api.delete_avatar("Kevin")
        self.assertEqual(r, {"success": True, "removed": ["Kevin"],
                             "notes": [self.CLEARED.format("it could not be read: SWIG")]})
        self.assertEqual(self.order, ["BeginAction", "ClearSelectObjects", "RemoveObject Kevin", "EndAction"])
        self.assertEqual(self.scene.selection, [])

    # Batch F review #1: RLPy's ClearSelectObjects returns an RStatus, so a clear that returned may have left the
    # selection in place. The delete reads it again, as cc5_scene.clear_selection does.
    def test_a_clear_that_returns_but_leaves_the_pants_selected_deletes_nothing(self):
        # Before, the delete went on and noted "CC5's selection (Pants) was cleared": the F-92 crash.
        self.scene.selection = [self.pants]
        # It returns, and clears nothing.
        self.rl.RScene.ClearSelectObjects.side_effect = lambda: self.order.append("ClearSelectObjects")
        for name in ("Kevin", ""):
            with self.subTest(name=name):
                self.order.clear()
                r = self.api.delete_avatar(name)
                self.assertEqual(r, {"success": False, "error": self.NOT_CLEARED.format("Pants")})
                self.assertEqual(self.order, ["BeginAction", "ClearSelectObjects", "EndAction"])
                self.assertNothingDeleted()

    def test_the_refusal_names_what_is_left_after_the_clear(self):
        # The selection could not be read before the clear; read after it, the pants are still selected.
        self.scene.selection = [self.pants, self.amy]
        _selection_reads_fail(self.rl, self.scene, 0)
        self.rl.RScene.ClearSelectObjects.side_effect = lambda: self.scene.selection.remove(self.amy)
        self.assertEqual(self.api.delete_avatar("Kevin"), {"success": False, "error": self.NOT_CLEARED.format("Pants")})
        self.assertNothingDeleted()

    def test_a_selection_that_cannot_be_read_after_the_clear_deletes_nothing(self):
        # Before the clear: the pants, or a read that failed too. Nothing proves the selection empty at the delete.
        for failing in ((1,), (0, 1)):
            with self.subTest(failing=failing):
                self.order.clear()
                self.scene.selection = [self.pants]
                _selection_reads_fail(self.rl, self.scene, *failing)
                self.assertEqual(self.api.delete_avatar("Kevin"), {"success": False, "error": self.NOT_READ})
                self.assertEqual(self.order, ["BeginAction", "ClearSelectObjects", "EndAction"])
                self.assertNothingDeleted()

    def test_a_clear_that_returns_an_error_status_is_a_clear_that_failed(self):
        # CC5 said the clear failed: the read before it decides, and the selection is not read again.
        self.scene.selection = [self.pants]
        failed = _error_status()
        self.rl.RScene.ClearSelectObjects.side_effect = lambda: self.order.append("ClearSelectObjects") or failed
        r = self.api.delete_avatar("Kevin")
        self.assertEqual(r, {"success": False, "error": self.NOT_CLEARED.format("Pants")})
        self.assertEqual(self.rl.RScene.GetSelectedObjects.call_count, 1)
        self.assertNothingDeleted()
        # With nothing selected, an error status stops nothing: a clear selects nothing.
        self.scene.selection.clear()
        self.assertEqual(self.api.delete_avatar("Kevin"), {"success": True, "removed": ["Kevin"]})

    def test_a_selection_that_can_neither_be_read_nor_cleared_deletes_nothing(self):
        self.rl.RScene.GetSelectedObjects.side_effect = RuntimeError("SWIG")
        self.rl.RScene.ClearSelectObjects.side_effect = RuntimeError("SWIG")
        for name in ("Kevin", ""):
            with self.subTest(name=name):
                self.order.clear()
                self.assertEqual(self.api.delete_avatar(name), {"success": False, "error": self.NOT_READ})
                self.assertEqual(self.order, ["BeginAction", "EndAction"])  # the undo step is still closed
                self.assertNothingDeleted()

    def test_a_clear_that_fails_with_nothing_selected_still_deletes(self):
        # Read and empty: nothing is selected that a delete could crash on.
        self.rl.RScene.ClearSelectObjects.side_effect = RuntimeError("SWIG")
        r = self.api.delete_avatar("Kevin")
        self.assertEqual(r, {"success": True, "removed": ["Kevin"]})
        self.assertEqual(self.order, ["BeginAction", "RemoveObject Kevin", "EndAction"])

    # What the refusal says to do: clear_selection (cc5_scene), or deselect everything in Character Creator 5, then
    # delete again. Batch F review #31: this test emptied the fake selection by hand and never called clear_selection.
    def test_after_a_refusal_clear_selection_then_delete_works(self):
        cc5_scene = importlib.import_module("cc5_scene")  # imported after this test's cc5_api, so it uses that one
        self.scene.selection = [self.pants]
        clear = self.rl.RScene.ClearSelectObjects.side_effect
        self.rl.RScene.ClearSelectObjects.side_effect = RuntimeError("SWIG")  # once
        self.assertEqual(self.api.delete_avatar("Kevin"), {"success": False, "error": self.NOT_CLEARED.format("Pants")})
        self.rl.RScene.ClearSelectObjects.side_effect = clear
        self.assertEqual(cc5_scene.clear_selection(), {"success": True, "selected": []})
        self.assertEqual(self.api.delete_avatar("Kevin"), {"success": True, "removed": ["Kevin"]})

    def test_where_clear_selection_fails_too_deselecting_in_cc5_lets_the_delete_go_on(self):
        # The refusal's trigger is a failing ClearSelectObjects, and clear_selection calls the same one, so it fails
        # too; the other way the refusal gives is the user deselecting everything in CC5.
        cc5_scene = importlib.import_module("cc5_scene")
        self.scene.selection = [self.pants]
        self.rl.RScene.ClearSelectObjects.side_effect = RuntimeError("SWIG")  # every time
        refused = self.api.delete_avatar("Kevin")
        self.assertEqual(refused, {"success": False, "error": self.NOT_CLEARED.format("Pants")})
        self.assertIn("(or deselect everything in Character Creator 5)", refused["error"])
        self.assertEqual(cc5_scene.clear_selection(), {"success": False, "error": "SWIG"})
        self.assertEqual(self.scene.selection, [self.pants])
        self.scene.selection.clear()  # the user deselected everything in CC5
        self.assertEqual(self.api.delete_avatar("Kevin"), {"success": True, "removed": ["Kevin"]})
        self.assertEqual(self.order, ["BeginAction", "EndAction", "BeginAction", "RemoveObject Kevin", "EndAction"])

    def test_a_delete_that_finds_nobody_leaves_the_selection_alone(self):
        self.scene.selection = [self.pants]
        r = self.api.delete_avatar("Nobody")
        self.assertFalse(r["success"])
        self.assertEqual(self.scene.selection, [self.pants])
        self.assertEqual(self.order, [])


class FakeVec:
    def __init__(self, x, y, z):
        self.x, self.y, self.z = x, y, z


class FakeTransform:
    """RLPy.RTransform(scale, rotation, position), read back with T() / S() / R()."""

    def __init__(self, scale=None, rot="rot", pos=None):
        self._s = scale or FakeVec(1.0, 1.0, 1.0)
        self._r = rot
        self._t = pos or FakeVec(0.0, 0.0, 0.0)

    def T(self):
        return self._t

    def S(self):
        return self._s

    def R(self):
        return self._r


class FakeTransformControl:
    def __init__(self, applies=True):
        self.value = FakeTransform()
        self.applies = applies
        self.set_calls = []

    def GetValue(self, time, out):
        out._t, out._s, out._r = self.value._t, self.value._s, self.value._r

    def SetValue(self, time, tr):
        self.set_calls.append(tr)
        if self.applies:
            self.value = tr


class DeleteAndPlaceTest(unittest.TestCase):
    """delete_object and set_object_transform (flight 01, F-48 / F-49)."""

    def setUp(self):
        self.rl = _support.install_fake_rlpy()
        self.s = _support.fresh_import("cc5_scene")
        self.rl.EObjectType_Cloth = "cloth"
        self.rl.RTransform.side_effect = lambda *a: FakeTransform(*a)
        self.rl.RVector3.side_effect = lambda x, y, z: FakeVec(x, y, z)
        self.boxers = _obj("Boxers", 11, "cloth")
        self.kevin = _avatar("Kevin", 1, clothes=[self.boxers])
        self.key = _obj("Key", 21, "spot")
        self.box = _obj("Box_001", 31, "prop")
        self.camera = _obj("Preview Camera", 41, "camera")
        self.scene = FakeScene(self.rl, avatars=[self.kevin], props=[self.box], lights=[self.key],
                               cameras=[self.camera])
        self.control = FakeTransformControl()
        self.box.GetControl.return_value = self.control

        def remove(obj):
            for objs in self.scene.by_type.values():
                if obj in objs:
                    objs.remove(obj)
            for avatar in self.scene.avatars:
                clothes = avatar.GetClothes.return_value
                if obj in clothes:
                    clothes.remove(obj)

        self.rl.RScene.RemoveObject.side_effect = remove

    def test_deletes_a_prop_as_one_undo_step(self):
        r = self.s.delete_object(["Box_001"])
        self.assertTrue(r["success"], r)
        self.assertEqual([d["name"] for d in r["deleted"]], ["Box_001"])
        self.rl.RScene.RemoveObject.assert_called_once_with(self.box)
        self.rl.RGlobal.BeginAction.assert_called_once_with("Delete Object")
        self.rl.RGlobal.EndAction.assert_called_once()

    def test_deletes_lights_and_worn_items_together(self):
        r = self.s.delete_object(["Key", "Boxers"])
        self.assertTrue(r["success"], r)
        self.assertEqual(self.rl.RScene.RemoveObject.call_count, 2)

    def test_unknown_or_ambiguous_names_delete_nothing(self):
        r = self.s.delete_object(["Box_001", "nope"])
        self.assertFalse(r["success"])
        self.assertIn("Object not found: nope", r["error"])
        self.scene.by_type["prop"].append(_obj("Key", 22, "prop"))
        r = self.s.delete_object(["Key"])
        self.assertIn("more than one", r["error"])
        self.rl.RScene.RemoveObject.assert_not_called()

    def test_characters_and_the_camera_are_refused(self):
        r = self.s.delete_object(["Kevin"])
        self.assertIn("delete_avatar", r["error"])
        r = self.s.delete_object(["Preview Camera"])
        self.assertIn("camera", r["error"])
        self.rl.RScene.RemoveObject.assert_not_called()

    def test_a_character_is_refused_even_when_its_type_cannot_be_read(self):
        # Review: refusing by GetType() failed open (an unreadable type is "Unknown", not "Avatar").
        self.kevin.GetType.side_effect = RuntimeError("SWIG")
        r = self.s.delete_object(["Kevin"])
        self.assertIn("delete_avatar", r["error"])
        r = self.s.set_object_transform("Boxers", position=[0, 0, 0])
        self.assertIn("worn by a character", r["error"])
        self.rl.RScene.RemoveObject.assert_not_called()

    def test_a_child_already_removed_with_its_parent_is_not_removed_again(self):
        # A parent's removal can take its children with it; RemoveObject must never get a handle that is gone.
        child = _obj("Lid", 32, "prop")
        self.scene.by_type["prop"].append(child)

        def remove(obj):
            for o in (obj, child) if obj is self.box else (obj,):
                if o in self.scene.by_type["prop"]:
                    self.scene.by_type["prop"].remove(o)

        self.rl.RScene.RemoveObject.side_effect = remove
        r = self.s.delete_object(["Box_001", "Lid"])
        self.assertTrue(r["success"], r)
        self.rl.RScene.RemoveObject.assert_called_once_with(self.box)

    def test_an_item_cc5_kept_is_reported(self):
        self.rl.RScene.RemoveObject.side_effect = None
        r = self.s.delete_object(["Box_001"])
        self.assertFalse(r["success"])
        self.assertIn("CC5 did not delete: Box_001", r["error"])

    def test_bad_names_argument_is_refused(self):
        for names in ([], "Box_001", None, [""]):
            with self.subTest(names=names):
                self.assertFalse(self.s.delete_object(names)["success"])

    def test_moves_and_scales_a_prop_keeping_its_rotation(self):
        # Live: Box_001 moved from 0 to x 150 cm and scaled 1.5; one undo put it back.
        r = self.s.set_object_transform("Box_001", position=[150, 0, 0], scale=1.5)
        self.assertTrue(r["success"], r)
        self.assertEqual(r["before"], {"position": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]})
        self.assertEqual(r["after"], {"position": [150.0, 0.0, 0.0], "scale": [1.5, 1.5, 1.5]})
        self.assertEqual(self.control.set_calls[0].R(), "rot")
        self.rl.RGlobal.BeginAction.assert_called_once_with("Set Object Transform")

    def test_position_only_keeps_the_scale(self):
        self.control.value = FakeTransform(FakeVec(2.0, 2.0, 2.0))
        r = self.s.set_object_transform("Box_001", position=[10, 20, 30])
        self.assertTrue(r["success"], r)
        self.assertEqual(r["after"]["scale"], [2.0, 2.0, 2.0])

    def test_a_transform_cc5_ignored_is_reported(self):
        self.control.applies = False
        r = self.s.set_object_transform("Box_001", position=[150, 0, 0])
        self.assertFalse(r["success"])
        self.assertIn("did not apply the position", r["error"])

    def test_bad_values_are_refused_before_cc5(self):
        cases = ({}, {"position": [1, 2]}, {"position": ["a", 0, 0]}, {"position": [1e9, 0, 0]},
                 {"scale": 0}, {"scale": [1, 1, True]}, {"position": [float("nan"), 0, 0]})
        for kwargs in cases:
            with self.subTest(kwargs=kwargs):
                self.assertFalse(self.s.set_object_transform("Box_001", **kwargs)["success"])
        self.assertEqual(self.control.set_calls, [])

    def test_worn_items_and_the_camera_cannot_be_placed(self):
        r = self.s.set_object_transform("Boxers", position=[0, 0, 0])
        self.assertIn("moves with it", r["error"])
        r = self.s.set_object_transform("Preview Camera", position=[0, 0, 0])
        self.assertIn("frame_camera", r["error"])

    def test_reads_a_transform(self):
        self.control.value = FakeTransform(FakeVec(1.0, 1.0, 1.0), "rot", FakeVec(12.345, 0.0, -3.0))
        r = self.s.get_object_transform("Box_001")
        self.assertEqual(r, {"success": True, "name": "Box_001", "position": [12.35, 0.0, -3.0],
                             "scale": [1.0, 1.0, 1.0]})


# --- transfer_skin_weights (CC5 5.2, W7a) ---

# CC5 5.2's cloth types (live: Upper 0, Shoes 2, Gloves 3). cloth_type_name reads these RLPy constants, which a fake
# RLPy made of MagicMocks would otherwise answer with 1 for every one of them.
CLOTH_TYPES = {
    "EClotheType_Upper": 0, "EClotheType_Lower": 1, "EClotheType_Shoes": 2, "EClotheType_Gloves": 3,
    "EClotheType_Accessory": 4, "EClotheType_Coat": 5, "EClotheType_UpperUnderwear": 6, "EClotheType_LowerUnderwear": 7,
}
TYPE_BY_TEMPLATE = {"Gloves": 3, "Shoes": 2}      # live: every other template name typed the hat Upper (0)
UPPER_NOTE = ("CC5 typed it Upper; if that is wrong, fix it in Window > Cloth Layer Settings "
              "(open_cloth_layer_settings).")
# src/build-session.ts BLOCKED_PREFIXES (read from that file): a plugin refusal that starts with one is taken for a dialog
# stop by a recipe or a batch, so none of this tool's texts may.
BLOCKED_PREFIXES = _support.BLOCKED_PREFIXES


def _ok_status():
    """An RStatus whose IsError() is False: how RLPy reports a call that worked."""
    status = mock.MagicMock(name="RStatus")
    status.IsError.return_value = False
    return status


def _worn_avatar(name, oid, accessories, clothes, hairs):
    """A character whose getters read these lists, so moving an item between them changes what CC5 reports."""
    a = _obj(name, oid, "avatar")
    a.GetAccessories.side_effect = lambda *args: list(accessories)
    a.GetClothes.side_effect = lambda *args: list(clothes)
    a.GetHairs.side_effect = lambda *args: list(hairs)
    return a


def _skinnable_accessory(name, oid, accessories, clothes, clothe_type=None, status=None):
    """A worn accessory. Its TransferSkinWeight takes it out of `accessories` and puts a NEW garment (another object,
    another ID, the same name) into `clothes`: live (CC5 5.2) the hat did exactly that. CC5 typed the garment by the
    template (Gloves 3, Shoes 2, any other name, Default included, Upper 0), so a template that is not passed on shows in
    the type. `clothe_type` sets the type whatever the template."""
    item = _obj(name, oid, "accessory")

    def transfer(template):
        accessories.remove(item)
        garment = _obj(name, oid + 1000, "cloth")
        garment.GetClotheType.return_value = clothe_type if clothe_type is not None else TYPE_BY_TEMPLATE.get(template, 0)
        clothes.append(garment)
        return status if status is not None else _ok_status()

    item.TransferSkinWeight.side_effect = transfer
    return item


class TransferSkinWeightsTest(unittest.TestCase):
    """RIAccessory.TransferSkinWeight turns a worn accessory into skinned clothing. Live (CC5 5.2, Hat_Brown): Success for
    every template name tried, the hat left GetAccessories for GetClothes, and ONE undo put it back. CC5 does not check the
    name: Default and every unknown name typed the hat Upper, only Gloves (3) and Shoes (2) differ."""

    def setUp(self):
        self.rl = _support.install_fake_rlpy()
        self.rl.RApplication.GetProductVersion.return_value = [5, 20, 2228]
        for constant, value in CLOTH_TYPES.items():
            setattr(self.rl, constant, value)
        self.s = _support.fresh_import("cc5_scene")
        self.api = self.s.cc5_api
        self.accessories, self.clothes, self.hairs = [], [], []
        self.kevin = _worn_avatar("Kevin", 1, self.accessories, self.clothes, self.hairs)
        self.scene = FakeScene(self.rl, avatars=[self.kevin])
        invalidate = mock.patch.object(self.api, "_invalidate_caches")
        self.invalidate = invalidate.start()
        self.addCleanup(invalidate.stop)
        self.hat = self.wear_accessory("Hat_Brown", 31)

    def wear_accessory(self, name, oid, clothe_type=None, status=None):
        item = _skinnable_accessory(name, oid, self.accessories, self.clothes, clothe_type, status)
        self.accessories.append(item)
        return item

    def wear_cloth(self, name, oid, clothe_type=1):
        item = _obj(name, oid, "cloth")
        item.GetClotheType.return_value = clothe_type
        item.TransferSkinWeight.return_value = _ok_status()
        self.clothes.append(item)
        return item

    def wear_hair(self, name, oid):
        item = _obj(name, oid, "hair")
        self.hairs.append(item)
        return item

    def set_version(self, *version):
        self.api._cc5_version_info = None
        self.rl.RApplication.GetProductVersion.return_value = list(version)
        self.api.remember_cc5_version()

    def assertNothingTransferred(self):
        self.hat.TransferSkinWeight.assert_not_called()
        self.invalidate.assert_not_called()
        self.rl.RGlobal.BeginAction.assert_not_called()

    # --- the transfer ---

    def test_transfers_an_accessory_into_clothing(self):
        r = self.s.transfer_skin_weights("Hat_Brown")
        self.assertEqual(r, {"success": True, "item": "Hat_Brown", "template": "Default", "group": "clothing",
                             "cloth_type_name": "Upper", "notes": [UPPER_NOTE]})
        self.hat.TransferSkinWeight.assert_called_once_with("Default")
        self.assertEqual(self.accessories, [])
        self.assertEqual([c.GetName() for c in self.clothes], ["Hat_Brown"])
        self.invalidate.assert_called_once_with()

    def test_the_transfer_is_not_wrapped_in_an_undo_step_of_ours(self):
        # CC5 records its own undo step for the transfer (live: one undo restored the hat). A BeginAction/EndAction of
        # ours would nest a second one.
        self.s.transfer_skin_weights("Hat_Brown")
        self.rl.RGlobal.BeginAction.assert_not_called()
        self.rl.RGlobal.EndAction.assert_not_called()
        self.rl.RGlobal.ObjectModified.assert_not_called()

    def test_the_selection_is_left_alone(self):
        self.scene.selection = [self.kevin]
        self.s.transfer_skin_weights("Hat_Brown")
        self.assertEqual(self.scene.selection, [self.kevin])
        self.rl.RScene.ClearSelectObjects.assert_not_called()
        self.rl.RScene.SelectObject.assert_not_called()

    def test_the_group_and_type_come_from_the_garment_found_again_by_name_not_the_old_accessory(self):
        glove = self.wear_accessory("Work_Glove", 41)
        glove.GetClotheType.return_value = 1         # the old accessory object would say Lower
        r = self.s.transfer_skin_weights("Work_Glove", "Gloves")
        self.assertEqual((r["group"], r["cloth_type_name"]), ("clothing", "Gloves"))
        glove.GetClotheType.assert_not_called()

    def test_gloves_and_shoes_are_typed_by_cc5_and_get_no_upper_note(self):
        glove = self.wear_accessory("Work_Glove", 41)
        boot = self.wear_accessory("Boot", 42)
        gloves = self.s.transfer_skin_weights("Work_Glove", "Gloves")
        shoes = self.s.transfer_skin_weights("Boot", "Shoes")
        self.assertEqual(gloves, {"success": True, "item": "Work_Glove", "template": "Gloves", "group": "clothing",
                                  "cloth_type_name": "Gloves", "notes": []})
        self.assertEqual(shoes, {"success": True, "item": "Boot", "template": "Shoes", "group": "clothing",
                                 "cloth_type_name": "Shoes", "notes": []})
        # The template the caller asked for is the one CC5 got.
        glove.TransferSkinWeight.assert_called_once_with("Gloves")
        boot.TransferSkinWeight.assert_called_once_with("Shoes")

    def test_upper_type_gets_the_cloth_layer_note(self):
        upper = self.s.transfer_skin_weights("Hat_Brown")
        self.assertEqual(upper["notes"], [UPPER_NOTE])
        self.wear_accessory("Cape", 43, clothe_type=5)       # Coat: CC5 typed it something else, so no Upper note
        coat = self.s.transfer_skin_weights("Cape")
        self.assertEqual((coat["cloth_type_name"], coat["notes"]), ("Coat", []))

    def test_a_type_with_no_name_leaves_the_name_out(self):
        self.wear_accessory("Odd", 44, clothe_type=99)
        r = self.s.transfer_skin_weights("Odd")
        self.assertTrue(r["success"], r)
        self.assertEqual(r["group"], "clothing")
        self.assertNotIn("cloth_type_name", r)
        self.assertEqual(r["notes"], [])

    def test_a_worn_garment_is_transferred_too(self):
        # A garment was clothing before the call too, so "clothing" shows no transfer: `before` gives its name and type as
        # read before the call, for the MCP server to compare with what CC5 lists afterwards.
        jeans = self.wear_cloth("Slim Jeans", 61, clothe_type=1)
        r = self.s.transfer_skin_weights("Slim Jeans")
        self.assertEqual(r, {"success": True, "item": "Slim Jeans", "template": "Default", "group": "clothing",
                             "cloth_type_name": "Lower", "before": {"name": "Slim Jeans", "cloth_type_name": "Lower"},
                             "notes": []})
        jeans.TransferSkinWeight.assert_called_once_with("Default")

    def test_a_garment_whose_type_cannot_be_read_before_the_call_gives_only_its_name_before(self):
        # Only what was read is sent: the type before is left out, and the transfer still runs.
        for label, first_read in (("raises", RuntimeError("SWIG")), ("has no name", 99)):
            with self.subTest(label):
                self.clothes.clear()
                jeans = self.wear_cloth("Slim Jeans", 61, clothe_type=1)
                reads = itertools.count()

                def clothe_type(first_read=first_read, reads=reads):
                    if next(reads) == 0:                   # the read before the call
                        if isinstance(first_read, Exception):
                            raise first_read
                        return first_read
                    return 1

                jeans.GetClotheType.side_effect = clothe_type
                r = self.s.transfer_skin_weights("Slim Jeans")
                self.assertEqual((r["success"], r["group"], r["cloth_type_name"]), (True, "clothing", "Lower"))
                self.assertEqual(r["before"], {"name": "Slim Jeans"})
                jeans.TransferSkinWeight.assert_called_once_with("Default")

    def test_an_accessory_has_no_before_its_change_of_group_is_what_was_read(self):
        r = self.s.transfer_skin_weights("Hat_Brown")
        self.assertEqual(r["group"], "clothing")
        self.assertNotIn("before", r)
        self.hat.GetClotheType.assert_not_called()          # an accessory has no cloth type to read before the call

    def test_a_garment_cc5_renames_is_found_by_its_id_and_its_new_name_is_given(self):
        # Ruling R32, live A7 (CC5 5.2, 2026-10-31): Gloves on the worn Slim Jeans renamed it Slim_Jeans (the same ID) and
        # typed it Gloves; one undo put back both. A read-back by name found no Slim Jeans and could not confirm it.
        jeans = self.wear_cloth("Slim Jeans", 61, clothe_type=1)

        def transfer(template):
            jeans.GetName.return_value = "Slim_Jeans"
            jeans.GetClotheType.return_value = TYPE_BY_TEMPLATE.get(template, 0)
            return _ok_status()

        jeans.TransferSkinWeight.side_effect = transfer
        r = self.s.transfer_skin_weights("Slim Jeans", "Gloves")
        # `before` is read before the call: the type CC5 gave it afterwards is not taken for the one it had.
        self.assertEqual(r, {"success": True, "item": "Slim Jeans", "template": "Gloves", "group": "clothing",
                             "renamed_to": "Slim_Jeans", "cloth_type_name": "Gloves",
                             "before": {"name": "Slim Jeans", "cloth_type_name": "Lower"}, "notes": []})

    def test_an_accessory_that_keeps_its_id_is_found_by_it_under_its_new_name(self):
        # Whether the garment keeps the accessory's ID was not recorded live (the hat kept its name, Hat_1): when it does,
        # the ID finds it, whatever CC5 named it.
        cap = _obj("Cap Red", 34, "accessory")
        self.accessories.append(cap)

        def transfer(template):
            self.accessories.remove(cap)
            garment = _obj("Cap_Red", 34, "cloth")
            garment.GetClotheType.return_value = 0
            self.clothes.append(garment)
            return _ok_status()

        cap.TransferSkinWeight.side_effect = transfer
        r = self.s.transfer_skin_weights("Cap Red")
        self.assertEqual(r, {"success": True, "item": "Cap Red", "template": "Default", "group": "clothing",
                             "renamed_to": "Cap_Red", "cloth_type_name": "Upper", "notes": [UPPER_NOTE]})

    def test_an_item_found_neither_by_its_id_nor_by_its_name_is_listed_nowhere_in_the_reply(self):
        # Ruling R32: an unconfirmed read-back claims no group. Here CC5 lists a garment with another ID and another name.
        jeans = self.wear_cloth("Slim Jeans", 61)

        def transfer(template):
            self.clothes.remove(jeans)
            self.clothes.append(_obj("Slim_Jeans", 99, "cloth"))
            return _ok_status()

        jeans.TransferSkinWeight.side_effect = transfer
        r = self.s.transfer_skin_weights("Slim Jeans")
        self.assertTrue(r["success"], r)
        for key in ("group", "renamed_to", "cloth_type_name"):
            self.assertNotIn(key, r)
        self.assertEqual(r["notes"], [
            "WARNING: CC5 reported success, but afterwards Kevin wears no garment or accessory with the ID Slim Jeans had, "
            "and no garment named Slim Jeans, so where CC5 lists it now was not confirmed: check list_clothes and "
            "list_accessories."])

    def test_an_item_whose_id_cannot_be_read_is_found_again_by_its_name(self):
        self.hat.GetID.side_effect = RuntimeError("SWIG")
        r = self.s.transfer_skin_weights("Hat_Brown")
        self.assertEqual((r["success"], r["group"], r["cloth_type_name"]), (True, "clothing", "Upper"))
        self.assertNotIn("renamed_to", r)
        # Without its ID, a garment CC5 renamed is not found, and the reply says why.
        jeans = self.wear_cloth("Slim Jeans", 61)
        jeans.GetID.side_effect = RuntimeError("SWIG")

        def renamed(template):
            jeans.GetName.return_value = "Slim_Jeans"
            return _ok_status()

        jeans.TransferSkinWeight.side_effect = renamed
        r = self.s.transfer_skin_weights("Slim Jeans")
        self.assertNotIn("group", r)
        self.assertEqual(r["notes"], [
            "WARNING: CC5 reported success, but afterwards Kevin wears no garment named Slim Jeans (its ID could not be "
            "read before the call), so where CC5 lists it now was not confirmed: check list_clothes and "
            "list_accessories."])

    def test_the_id_is_read_before_the_transfer_while_the_accessory_object_still_answers(self):
        # Ruling R32: the accessory object is stale after the call, so the ID that finds the item again is read before it.
        # Here the old accessory's GetID and GetName raise once it is transferred, and the garment keeps its ID, 34, under
        # a new name: only an ID read before the call finds it.
        cap = _obj("Cap Red", 34, "accessory")
        self.accessories.append(cap)

        def transfer(template):
            self.accessories.remove(cap)
            cap.GetID.side_effect = RuntimeError("wrapped C/C++ object has been deleted")
            cap.GetName.side_effect = RuntimeError("wrapped C/C++ object has been deleted")
            garment = _obj("Cap_Red", 34, "cloth")
            garment.GetClotheType.return_value = 0
            self.clothes.append(garment)
            return _ok_status()

        cap.TransferSkinWeight.side_effect = transfer
        r = self.s.transfer_skin_weights("Cap Red")
        self.assertEqual(r, {"success": True, "item": "Cap Red", "template": "Default", "group": "clothing",
                             "renamed_to": "Cap_Red", "cloth_type_name": "Upper", "notes": [UPPER_NOTE]})

    # Every read after the transfer is guarded (ruling R32): CC5 has already transferred the weights then, so a read that
    # raises must not turn the call into an error for a transfer that happened.

    def test_a_stale_object_in_the_clothes_after_the_transfer_is_skipped(self):
        # The hat's garment is a new object with a new ID, so the ID finds nothing and the name finds it, past the
        # stale object both looks meet first.
        stale = _obj("stale", 99, "cloth")
        stale.GetID.side_effect = RuntimeError("wrapped C/C++ object has been deleted")
        stale.GetName.side_effect = RuntimeError("wrapped C/C++ object has been deleted")
        transfer = self.hat.TransferSkinWeight.side_effect

        def transfer_and_leave_a_stale_object(template):
            status = transfer(template)
            self.clothes.insert(0, stale)
            return status

        self.hat.TransferSkinWeight.side_effect = transfer_and_leave_a_stale_object
        r = self.s.transfer_skin_weights("Hat_Brown")
        self.assertEqual(r, {"success": True, "item": "Hat_Brown", "template": "Default", "group": "clothing",
                             "cloth_type_name": "Upper", "notes": [UPPER_NOTE]})

    def test_accessories_that_cannot_be_read_after_the_transfer_leave_the_look_by_name(self):
        transferred = []
        transfer = self.hat.TransferSkinWeight.side_effect

        def transfer_and_note(template):
            transferred.append(template)
            return transfer(template)

        def accessories(*args):
            if transferred:                                # the read before the call lists the hat
                raise RuntimeError("SWIG")
            return list(self.accessories)

        self.hat.TransferSkinWeight.side_effect = transfer_and_note
        self.kevin.GetAccessories.side_effect = accessories
        r = self.s.transfer_skin_weights("Hat_Brown")
        self.assertEqual(r, {"success": True, "item": "Hat_Brown", "template": "Default", "group": "clothing",
                             "cloth_type_name": "Upper", "notes": [UPPER_NOTE]})

    def test_a_garment_whose_name_cannot_be_read_afterwards_is_clothing_with_no_new_name(self):
        # Found by its ID; a name that raises, is empty or is not text is no new name.
        for label, name_after in (("raises", RuntimeError("SWIG")), ("is empty", ""), ("is not text", 42)):
            with self.subTest(label):
                self.clothes.clear()
                jeans = self.wear_cloth("Slim Jeans", 61, clothe_type=1)

                def transfer(template, jeans=jeans, name_after=name_after):
                    if isinstance(name_after, Exception):
                        jeans.GetName.side_effect = name_after
                    else:
                        jeans.GetName.return_value = name_after
                    return _ok_status()

                jeans.TransferSkinWeight.side_effect = transfer
                r = self.s.transfer_skin_weights("Slim Jeans")
                self.assertEqual(r, {"success": True, "item": "Slim Jeans", "template": "Default", "group": "clothing",
                                     "cloth_type_name": "Lower",
                                     "before": {"name": "Slim Jeans", "cloth_type_name": "Lower"}, "notes": []})

    def test_two_garments_with_the_items_old_name_afterwards_confirm_no_group_and_the_warning_counts_them(self):
        # The ID finds nothing (it could not be read, or no item has it), and two garments have the item's old name:
        # neither is taken, and the WARNING says how many there are, never that there is none.
        for label, id_readable, looked in (
                ("the ID could not be read", False,
                 "2 garments named Hat_Brown (its ID could not be read before the call)"),
                ("no item has the ID", True,
                 "no garment or accessory with the ID Hat_Brown had, and 2 garments named Hat_Brown")):
            with self.subTest(label):
                self.accessories.clear()
                self.clothes.clear()
                hat = self.wear_accessory("Hat_Brown", 31)
                if not id_readable:
                    hat.GetID.side_effect = RuntimeError("SWIG")
                transfer = hat.TransferSkinWeight.side_effect

                def transfer_into_two(template, transfer=transfer):
                    status = transfer(template)          # the hat's garment: a new object, a new ID, the same name
                    self.clothes.append(_obj("Hat_Brown", 77, "cloth"))
                    return status

                hat.TransferSkinWeight.side_effect = transfer_into_two
                r = self.s.transfer_skin_weights("Hat_Brown")
                self.assertTrue(r["success"], r)
                for key in ("group", "renamed_to", "cloth_type_name"):
                    self.assertNotIn(key, r)
                self.assertEqual(r["notes"], [
                    f"WARNING: CC5 reported success, but afterwards Kevin wears {looked}, so where CC5 lists it now was "
                    "not confirmed: check list_clothes and list_accessories."])

    def test_an_item_that_is_still_an_accessory_afterwards_is_reported_not_claimed(self):
        stays = _obj("Halo", 71, "accessory")
        stays.TransferSkinWeight.return_value = _ok_status()      # Success, and nothing moves
        self.accessories.append(stays)
        r = self.s.transfer_skin_weights("Halo")
        self.assertTrue(r["success"], r)
        # Read: CC5 still lists the item, by its ID, among the accessories.
        self.assertEqual((r["item"], r["template"], r["group"]), ("Halo", "Default", "accessory"))
        self.assertNotIn("cloth_type_name", r)
        self.assertEqual(r["notes"], ["WARNING: CC5 reported success, but Kevin still wears Halo as an accessory "
                                      "afterwards: check list_clothes and list_accessories."])

    def test_clothes_that_cannot_be_read_afterwards_are_a_warning_not_a_claim(self):
        reads = itertools.count()

        def clothes(*args):
            if next(reads) >= 1:       # the first read lists the worn items before the call
                raise RuntimeError("SWIG")
            return list(self.clothes)

        self.kevin.GetClothes.side_effect = clothes
        r = self.s.transfer_skin_weights("Hat_Brown")
        self.assertTrue(r["success"], r)
        # Ruling R32: nothing was read, so no group is claimed, not even the accessory it was before the call.
        self.assertNotIn("group", r)
        self.assertNotIn("cloth_type_name", r)
        self.assertEqual(r["notes"], [
            "WARNING: CC5 reported success, but Kevin's clothes could not be read afterwards (SWIG), so where CC5 lists "
            "Hat_Brown now was not confirmed: check list_clothes and list_accessories."])
        self.invalidate.assert_called_once_with()          # the call itself did run

    def test_an_error_status_from_cc5_is_a_failure(self):
        failed = mock.MagicMock(name="RStatus")
        failed.IsError.return_value = True
        self.hat.TransferSkinWeight.side_effect = lambda template: failed
        r = self.s.transfer_skin_weights("Hat_Brown")
        self.assertEqual(r, {"success": False, "error": "CC5 could not transfer skin weights to Hat_Brown: "
                                                        "TransferSkinWeight reported an error status"})
        self.invalidate.assert_not_called()

    def test_an_exception_from_cc5_is_a_failure(self):
        self.hat.TransferSkinWeight.side_effect = RuntimeError("SWIG")
        r = self.s.transfer_skin_weights("Hat_Brown")
        self.assertEqual(r, {"success": False, "error": "CC5 could not transfer skin weights to Hat_Brown: SWIG"})
        self.invalidate.assert_not_called()

    # --- the refusals ---

    def test_refuses_hair(self):
        bob = self.wear_hair("Bob", 51)
        r = self.s.transfer_skin_weights("Bob")
        self.assertEqual(r, {"success": False, "error": "Hair has no skin-weight transfer in CC5."})
        bob.TransferSkinWeight.assert_not_called()
        self.assertNothingTransferred()

    def test_refuses_an_unverified_template(self):
        # CC5 returns Success for any name, including one that does not exist, and types the item Upper: a template
        # whose effect nobody checked is refused rather than sent.
        for template in ("Dress", "Cloak", "Other", "Cloth", "Hat", "NoSuchTemplate", "default", "", None, 3, ["Default"]):
            with self.subTest(template=template):
                r = self.s.transfer_skin_weights("Hat_Brown", template)
                self.assertFalse(r["success"])
                self.assertTrue(r["error"].startswith("Only these templates are accepted: Default, Gloves, Shoes"), r)
                self.assertNotIn("verified", r["error"])     # Default types the item Upper, as a made-up name does
        self.assertNothingTransferred()
        self.rl.RScene.GetAvatars.assert_not_called()      # refused before any item is looked up

    def test_the_verified_templates_are_the_ones_checked_live(self):
        self.assertEqual(self.s.VERIFIED_TEMPLATES, ("Default", "Gloves", "Shoes"))

    def test_ambiguous_name_lists_the_matches(self):
        amy_accessories, amy_clothes, amy_hairs = [], [], []
        amy = _worn_avatar("Amy", 2, amy_accessories, amy_clothes, amy_hairs)
        self.scene.avatars.append(amy)
        amy_hat = _skinnable_accessory("Hat_Brown", 32, amy_accessories, amy_clothes)
        amy_accessories.append(amy_hat)
        r = self.s.transfer_skin_weights("Hat_Brown")
        self.assertFalse(r["success"])
        self.assertTrue(r["error"].startswith("2 worn items are named Hat_Brown: "), r)
        self.assertIn("Hat_Brown (accessory, worn by Kevin)", r["error"])
        self.assertIn("Hat_Brown (accessory, worn by Amy)", r["error"])
        self.assertIn("Nothing was changed", r["error"])
        # It never picks the first match.
        self.hat.TransferSkinWeight.assert_not_called()
        amy_hat.TransferSkinWeight.assert_not_called()
        self.assertNothingTransferred()

    def test_a_name_shared_by_an_accessory_a_garment_and_hair_is_ambiguous_not_hair(self):
        self.wear_cloth("Hat_Brown", 62)
        self.wear_hair("Hat_Brown", 52)
        r = self.s.transfer_skin_weights("Hat_Brown")
        self.assertTrue(r["error"].startswith("3 worn items are named Hat_Brown: "), r)
        for kind in ("accessory", "clothing", "hair"):
            self.assertIn(f"Hat_Brown ({kind}, worn by Kevin)", r["error"])
        self.assertNothingTransferred()

    def test_a_prop_or_light_with_the_name_is_not_a_worn_item(self):
        self.scene.by_type["prop"].append(_obj("Hat_Brown", 81, "prop"))
        r = self.s.transfer_skin_weights("Hat_Brown")
        self.assertTrue(r["success"], r)
        self.hat.TransferSkinWeight.assert_called_once_with("Default")

    def test_an_unknown_name_says_what_is_worn_now(self):
        self.wear_cloth("Boxers", 63)
        self.wear_hair("Bob", 53)
        r = self.s.transfer_skin_weights("Hat_Browm")
        self.assertEqual(r, {"success": False, "error": "Item not found: Hat_Browm. Worn now: Hat_Brown, Boxers, Bob."})
        self.assertNothingTransferred()

    def test_worn_now_names_an_item_worn_by_two_characters_once(self):
        amy_accessories = []
        self.scene.avatars.append(_worn_avatar("Amy", 2, amy_accessories, [], []))
        amy_accessories.append(_obj("Hat_Brown", 32, "accessory"))
        r = self.s.transfer_skin_weights("Fedora")
        self.assertEqual(r["error"], "Item not found: Fedora. Worn now: Hat_Brown.")

    def test_a_character_that_wears_nothing(self):
        self.accessories.clear()
        r = self.s.transfer_skin_weights("Hat_Brown")
        self.assertEqual(r, {"success": False, "error": "Item not found: Hat_Brown. Nothing is worn."})

    def test_no_character_in_the_scene(self):
        self.scene.avatars.clear()
        self.assertEqual(self.s.transfer_skin_weights("Hat_Brown"), {"success": False, "error": "No avatar in scene"})

    def test_a_worn_item_list_cc5_cannot_give_stops_the_transfer(self):
        self.kevin.GetHairs.side_effect = RuntimeError("SWIG")
        r = self.s.transfer_skin_weights("Hat_Brown")
        self.assertEqual(r, {"success": False, "error": "CC5 could not list the worn items: SWIG"})
        self.assertNothingTransferred()

    def test_refuses_below_5_2(self):
        self.set_version(5, 13, 2031)
        r = self.s.transfer_skin_weights("Hat_Brown")
        self.assertEqual(r, self.api.needs_cc5_52())
        self.assertIn("this CC5 reports 5.13.2031", r["error"])
        self.assertFalse(r["success"])
        self.assertNothingTransferred()
        self.rl.RScene.GetAvatars.assert_not_called()

    def test_refuses_when_the_version_is_unknown(self):
        self.api._cc5_version_info = None
        self.rl.RApplication.GetProductVersion.side_effect = RuntimeError("SWIG")
        r = self.s.transfer_skin_weights("Hat_Brown")
        self.assertFalse(r["success"])
        self.assertIn("no readable version", r["error"])
        self.assertNothingTransferred()

    def test_the_version_is_checked_before_the_arguments(self):
        self.set_version(5, 13, 2031)
        for r in (self.s.transfer_skin_weights("", "Dress"), self.s.transfer_skin_weights("Hat_Brown", "Dress", True)):
            self.assertIn("this CC5 reports 5.13.2031", r["error"])

    def test_bad_arguments_are_refused_before_cc5(self):
        for bad in ("", None, 5, ["Hat_Brown"], "x" * 300):
            with self.subTest(item_name=bad):
                r = self.s.transfer_skin_weights(bad)
                self.assertFalse(r["success"])
                self.assertTrue(r["error"].startswith("Invalid item name: "), r)
        for bad in ("yes", 1, None):
            with self.subTest(open_window=bad):
                r = self.s.transfer_skin_weights("Hat_Brown", "Default", bad)
                self.assertEqual(r, {"success": False, "error": "open_window must be true or false"})
        self.assertNothingTransferred()
        self.rl.RScene.GetAvatars.assert_not_called()
        self.rl.RScene.SelectObject.assert_not_called()

    def test_no_refusal_reads_as_a_dialog_stop(self):
        # A recipe or batch takes a plugin text that starts with one of build-session.ts's BLOCKED_PREFIXES for a CC5
        # window that is open, and stops.
        self.wear_hair("Bob", 51)
        texts = [self.s.transfer_skin_weights("Bob")["error"],
                 self.s.transfer_skin_weights("Hat_Brown", "Dress")["error"],
                 self.s.transfer_skin_weights("Nobody")["error"],
                 self.s.transfer_skin_weights("")["error"],
                 self.s.transfer_skin_weights("Hat_Brown", "Default", "yes")["error"]]
        self.kevin.GetHairs.side_effect = RuntimeError("SWIG")
        texts.append(self.s.transfer_skin_weights("Hat_Brown")["error"])
        self.kevin.GetHairs.side_effect = lambda *args: list(self.hairs)
        self.hat.TransferSkinWeight.side_effect = RuntimeError("SWIG")
        texts.append(self.s.transfer_skin_weights("Hat_Brown")["error"])
        self.set_version(5, 13, 2031)
        texts.append(self.s.transfer_skin_weights("Hat_Brown")["error"])
        self.assertEqual(len(texts), 8)
        for text in texts:
            for prefix in BLOCKED_PREFIXES:
                self.assertFalse(text.startswith(prefix), text)

    # --- open_window: the user's own panel ---

    def test_open_window_selects_and_opens_the_panel(self):
        seen = []
        opened = {"success": True, "object_name": "qtSkinWeightTemplateAction", "text": "Transfer Skin Weights..."}
        with mock.patch.object(self.api, "trigger_menu_action",
                               side_effect=lambda name: seen.append(list(self.scene.selection)) or opened) as trigger:
            r = self.s.transfer_skin_weights("Hat_Brown", open_window=True)
        trigger.assert_called_once_with("qtSkinWeightTemplateAction")
        self.assertEqual(seen, [[self.hat]])               # the item was already selected when the command ran
        self.assertEqual(self.scene.selection, [self.hat])
        self.assertEqual(r["success"], True)
        self.assertEqual((r["item"], r["command"], r["object_name"], r["already_open"]),
                         ("Hat_Brown", "Transfer Skin Weights...", "qtSkinWeightTemplateAction", False))
        for key in ("group", "template", "cloth_type_name"):
            self.assertNotIn(key, r)                       # nothing was transferred
        self.assertEqual(r["notes"],
                         ["Nothing was transferred: the user works in the window or panel CC5's command opens."])
        self.hat.TransferSkinWeight.assert_not_called()
        self.invalidate.assert_not_called()
        self.rl.RGlobal.BeginAction.assert_not_called()

    def test_open_window_leaves_a_window_that_is_already_open_alone_and_says_so(self):
        # trigger_menu_action does not trigger a checked command (ruling R12), in case it is a toggle whose window or panel
        # is open: live only Cloth Layer Settings' command was seen to toggle shut. Whether Transfer Skin Weights is a toggle
        # was not recorded live.
        command = _Action("Transfer Skin &Weights...", "qtSkinWeightTemplateAction", checkable=True, checked=True)
        self.rl.RUi.GetMainWindow.return_value = 4242
        patcher = mock.patch.dict(sys.modules, _fake_qt(window(submenu("&Modify", command)), [], []))
        patcher.start()
        self.addCleanup(patcher.stop)
        r = self.s.transfer_skin_weights("Hat_Brown", open_window=True)
        self.assertEqual(r, {"success": True, "item": "Hat_Brown", "command": "Transfer Skin Weights...",
                             "object_name": "qtSkinWeightTemplateAction", "already_open": True,
                             "notes": ["Nothing was transferred: the user works in the window or panel CC5's command "
                                       "opens."]})
        self.assertEqual(command.triggered, 0)
        self.assertEqual(self.scene.selection, [self.hat])     # the item is selected, as for a window that opens now
        self.hat.TransferSkinWeight.assert_not_called()

    def test_open_window_does_not_use_the_template(self):
        with mock.patch.object(self.api, "trigger_menu_action",
                               return_value={"success": True, "object_name": "qtSkinWeightTemplateAction",
                                             "text": "Transfer Skin Weights..."}):
            r = self.s.transfer_skin_weights("Hat_Brown", "NoSuchTemplate", True)
        self.assertTrue(r["success"], r)
        self.hat.TransferSkinWeight.assert_not_called()

    def test_open_window_stops_when_the_item_cannot_be_selected(self):
        with mock.patch.object(self.api, "trigger_menu_action") as trigger:
            r = self.s.transfer_skin_weights("Nobody", open_window=True)
        self.assertEqual(r, {"success": False, "error": "Object not found: Nobody"})
        trigger.assert_not_called()
        self.hat.TransferSkinWeight.assert_not_called()

    def test_open_window_returns_the_menu_commands_error_as_it_comes(self):
        error = {"success": False,
                 "error": "CC5's menu command \"Transfer Skin Weights...\" is disabled right now, so nothing was opened."}
        with mock.patch.object(self.api, "trigger_menu_action", return_value=error):
            r = self.s.transfer_skin_weights("Hat_Brown", open_window=True)
        self.assertEqual(r, error)
        self.hat.TransferSkinWeight.assert_not_called()

    def test_open_window_refuses_below_5_2_before_selecting(self):
        self.set_version(5, 13, 2031)
        with mock.patch.object(self.api, "trigger_menu_action") as trigger:
            r = self.s.transfer_skin_weights("Hat_Brown", open_window=True)
        self.assertEqual(r, self.api.needs_cc5_52())
        trigger.assert_not_called()
        self.rl.RScene.SelectObject.assert_not_called()

    # --- the dispatch tables ---

    def test_dispatch_tables(self):
        self.assertEqual(self.s.POST_ROUTES["/scene/transfer_skin_weights"], "transfer_skin_weights")
        self.assertEqual(self.s.REQUIRED_PARAMS["transfer_skin_weights"], ["item_name"])
        r = self.s.ACTIONS["transfer_skin_weights"]({"item_name": "Hat_Brown"})        # the template defaults to Default
        self.assertEqual((r["success"], r["template"]), (True, "Default"))
        glove = self.wear_accessory("Work_Glove", 41)
        r = self.s.ACTIONS["transfer_skin_weights"]({"item_name": "Work_Glove", "template": "Gloves"})
        self.assertEqual((r["success"], r["template"], r["cloth_type_name"]), (True, "Gloves", "Gloves"))
        glove.TransferSkinWeight.assert_called_once_with("Gloves")
        with mock.patch.object(self.api, "trigger_menu_action",
                               return_value={"success": True, "object_name": "qtSkinWeightTemplateAction", "text": "T"}):
            r = self.s.ACTIONS["transfer_skin_weights"]({"item_name": "Boxers_Not_There", "open_window": True})
        self.assertEqual(r, {"success": False, "error": "Object not found: Boxers_Not_There"})


class TransferSkinWeightsRouteTest(BridgeTestCase):
    """POST /scene/transfer_skin_weights as the MCP server calls it: through the real HTTP bridge and its command queue,
    with a thread standing in for CC5's main thread. server.start_server merges cc5_scene's tables (load_extensions)."""

    def setUp(self):
        self.rl = _support.install_fake_rlpy()          # before the bridge imports the plugin: it binds this RLPy
        self.rl.RApplication.GetProductVersion.return_value = [5, 20, 2228]
        for constant, value in CLOTH_TYPES.items():
            setattr(self.rl, constant, value)
        self.accessories, self.clothes, self.hairs = [], [], []
        self.kevin = _worn_avatar("Kevin", 1, self.accessories, self.clothes, self.hairs)
        FakeScene(self.rl, avatars=[self.kevin])
        super().setUp()
        self.accessories.append(_skinnable_accessory("Hat_Brown", 31, self.accessories, self.clothes))
        bob = _obj("Bob", 51, "hair")
        self.hairs.append(bob)

    def test_the_route_is_registered_and_answers_with_the_result(self):
        status, body = self.post("/scene/transfer_skin_weights", {"item_name": "Hat_Brown"})
        self.assertEqual(status, 200, body)
        self.assertEqual(body, {"result": {"success": True, "item": "Hat_Brown", "template": "Default",
                                           "group": "clothing", "cloth_type_name": "Upper", "notes": [UPPER_NOTE]}})
        self.assertEqual([c.GetName() for c in self.clothes], ["Hat_Brown"])

    def test_a_refusal_is_http_400_with_the_plugins_own_text(self):
        # The MCP client throws this body's error as the BridgeHttpError text, and the tool shows it as it is.
        status, body = self.post("/scene/transfer_skin_weights", {"item_name": "Bob"})
        self.assertEqual((status, body), (400, {"success": False, "error": "Hair has no skin-weight transfer in CC5."}))

    def test_item_name_is_required(self):
        status, body = self.post("/scene/transfer_skin_weights", {})
        self.assertEqual((status, body), (400, {"error": "Missing required field(s): item_name"}))

    def test_a_cc5_below_5_2_is_refused_through_the_route_too(self):
        sys.modules["cc5_api"]._cc5_version_info = None      # the cc5_api the bridge loaded: read the version again
        self.rl.RApplication.GetProductVersion.return_value = [5, 13, 2031]
        status, body = self.post("/scene/transfer_skin_weights", {"item_name": "Hat_Brown"})
        self.assertEqual(status, 400)
        self.assertFalse(body["success"])
        self.assertIn("this CC5 reports 5.13.2031", body["error"])
        self.assertEqual([c.GetName() for c in self.clothes], [])      # nothing was transferred


# --- open_cloth_layer_settings (CC5 5.2, W5c) ---

CLOTH_LAYER = "qtAllClothLevelAction"
CLOTH_LAYER_TEXT = "Cloth Layer Settings"                 # the menu text, without its & mnemonic
NO_MAIN_WINDOW = "Could not resolve CC5 main window (RUi.GetMainWindow / shiboken2)"
DISABLED = f"CC5's menu command \"{CLOTH_LAYER_TEXT}\" is disabled right now, so nothing was opened."


def _panel_command(checked=False, enabled=True, checkable=True):
    """CC5 5.2's Window > Cloth Layer Settings. Live it is a CHECKABLE command that toggles a dock named "Cloth Layer
    Settings": checked means the panel is open, and a trigger on a checked command closes it."""
    return _Action("Cloth &Layer Settings", CLOTH_LAYER, enabled=enabled, checkable=checkable, checked=checked)


class OpenClothLayerSettingsTest(unittest.TestCase):
    """The tool opens the panel where the user sets each garment's Cloth Type; CC5's API cannot (RICloth.SetClotheType
    returns Success and types the garment Upper for any value other than Shoes or Gloves). The command is a toggle, so it is
    triggered only while it is not checked: a checked command means the panel is open, and triggering it would close it."""

    def setUp(self):
        self.rl = _support.install_fake_rlpy()
        self.rl.RApplication.GetProductVersion.return_value = [5, 20, 2228]
        self.rl.RUi.GetMainWindow.return_value = 4242       # the main window's address, as RLPy gives it
        self.s = _support.fresh_import("cc5_scene")
        self.api = self.s.cc5_api
        self.timer_calls: list = []
        self.wrapped: list = []

    def set_version(self, *version):
        self.api._cc5_version_info = None
        self.rl.RApplication.GetProductVersion.return_value = list(version)
        self.api.remember_cc5_version()

    def open_menus(self, *bar_entries):
        """CC5 with these entries in its menu bar, reached through fake RLPy, shiboken2 and PySide2."""
        patcher = mock.patch.dict(sys.modules, _fake_qt(window(*bar_entries), self.timer_calls, self.wrapped))
        patcher.start()
        self.addCleanup(patcher.stop)

    def panel(self, **kwargs):
        """CC5 with the Cloth Layer Settings command in its Window menu (see _panel_command); returns the command."""
        command = _panel_command(**kwargs)
        self.open_menus(submenu("&File", _Action("&Open", "qtOpenAction")), submenu("&Window", command))
        return command

    # --- the gate ---

    def test_refuses_below_5_2_before_looking_at_the_menu(self):
        command = self.panel()
        self.set_version(5, 13, 2031)
        with mock.patch.object(self.api, "trigger_menu_action") as trigger, \
                mock.patch.object(self.api, "_find_menu_action") as find:
            r = self.s.open_cloth_layer_settings()
        self.assertEqual(r, self.api.needs_cc5_52())
        self.assertFalse(r["success"])
        self.assertIn("this CC5 reports 5.13.2031", r["error"])
        trigger.assert_not_called()
        find.assert_not_called()
        self.assertEqual(command.triggered, 0)

    def test_refuses_when_the_version_is_unknown(self):
        command = self.panel()
        self.api._cc5_version_info = None
        self.rl.RApplication.GetProductVersion.side_effect = RuntimeError("SWIG")
        r = self.s.open_cloth_layer_settings()
        self.assertFalse(r["success"])
        self.assertIn("no readable version", r["error"])
        self.assertEqual(command.triggered, 0)

    # --- the panel is closed: trigger the command once ---

    def test_a_closed_panel_is_opened_with_one_trigger(self):
        command = self.panel(checked=False)
        r = self.s.open_cloth_layer_settings()
        self.assertEqual(r, {"success": True, "already_open": False, "object_name": CLOTH_LAYER,
                             "command": CLOTH_LAYER_TEXT})
        self.assertEqual(command.triggered, 1)
        self.assertTrue(command.isChecked())                # CC5 toggled the command on: the panel is open
        self.assertEqual(self.timer_calls, [])              # triggered at once, never through QTimer.singleShot (F-84)

    def test_only_the_cloth_layer_command_is_triggered(self):
        others = [_Action("&Open", "qtOpenAction"), _Action("Skin &Weight Template...", "qtSkinWeightTemplateAction")]
        command = _panel_command()
        self.open_menus(submenu("&File", others[0]), submenu("&Window", command, others[1]))
        self.assertTrue(self.s.open_cloth_layer_settings()["success"])
        self.assertEqual((command.triggered, [a.triggered for a in others]), (1, [0, 0]))

    def test_a_command_that_is_not_checkable_is_triggered_on_every_call(self):
        # Only a checkable command that is checked means "open". A plain command has no state to read: once per call.
        command = self.panel(checkable=False)
        for expected in (1, 2):
            r = self.s.open_cloth_layer_settings()
            self.assertEqual((r["success"], r["already_open"]), (True, False))
            self.assertEqual(command.triggered, expected)

    # --- the panel is open: it is never toggled shut ---

    def test_an_open_panel_is_left_open(self):
        command = self.panel(checked=True)
        r = self.s.open_cloth_layer_settings()
        self.assertEqual(r, {"success": True, "already_open": True, "object_name": CLOTH_LAYER,
                             "command": CLOTH_LAYER_TEXT})
        self.assertEqual(command.triggered, 0)              # a trigger would have closed the panel
        self.assertTrue(command.isChecked())
        self.assertEqual(self.timer_calls, [])

    def test_calling_it_again_does_not_close_the_panel_it_opened(self):
        command = self.panel(checked=False)
        results = [self.s.open_cloth_layer_settings() for _ in range(3)]
        self.assertEqual([r["already_open"] for r in results], [False, True, True])
        self.assertEqual(command.triggered, 1)
        self.assertTrue(command.isChecked())

    def test_a_panel_the_user_closed_is_opened_again(self):
        # What the tool goes by is the command's state now, not a memory of what it did before.
        command = self.panel(checked=False)
        self.assertFalse(self.s.open_cloth_layer_settings()["already_open"])
        command.trigger()                                   # the user closes the panel from the Window menu
        self.assertFalse(command.isChecked())
        r = self.s.open_cloth_layer_settings()
        self.assertEqual((r["success"], r["already_open"]), (True, False))
        self.assertTrue(command.isChecked())
        self.assertEqual(command.triggered, 3)              # open, the user's close, open again

    def test_an_open_panel_counts_as_open_even_when_its_command_is_disabled(self):
        # The command's state says the panel is open, and "disabled right now, so nothing was opened" would mislead.
        command = self.panel(checked=True, enabled=False)
        r = self.s.open_cloth_layer_settings()
        self.assertEqual((r["success"], r["already_open"], r["command"]), (True, True, CLOTH_LAYER_TEXT))
        self.assertEqual(command.triggered, 0)

    def test_an_open_panel_the_tools_own_look_missed_is_reported_open_as_the_helper_found_it(self):
        # The tool's own look is skipped when it finds no main window. trigger_menu_action then looks again, finds the
        # command checked and leaves it alone: the reply passes that on, so it never says the panel was opened now.
        command = self.panel(checked=True)
        self.rl.RUi.GetMainWindow.side_effect = [0, 4242]   # no main window at the first look, the window at the second
        r = self.s.open_cloth_layer_settings()
        self.assertEqual(r, {"success": True, "already_open": True, "object_name": CLOTH_LAYER,
                             "command": CLOTH_LAYER_TEXT})
        self.assertEqual(command.triggered, 0)
        self.assertTrue(command.isChecked())
        self.assertEqual(self.rl.RUi.GetMainWindow.call_count, 2)

    # --- nothing can open it: the shared helper's own texts ---

    def test_a_disabled_closed_command_opens_nothing_and_says_so(self):
        command = self.panel(checked=False, enabled=False)
        self.assertEqual(self.s.open_cloth_layer_settings(), {"success": False, "error": DISABLED})
        self.assertEqual(command.triggered, 0)

    def test_a_cc5_without_the_command_says_so(self):
        other = _Action("&Open", "qtOpenAction")
        self.open_menus(submenu("&File", other))
        self.assertEqual(self.s.open_cloth_layer_settings(),
                         {"success": False,
                          "error": f"CC5 has no menu command {CLOTH_LAYER} (update CC5 or the plug-in that adds it)."})
        self.assertEqual(other.triggered, 0)

    def test_no_main_window_is_not_reported_as_a_missing_command(self):
        command = self.panel()
        self.rl.RUi.GetMainWindow.return_value = 0          # RLPy has no main window to give
        self.assertEqual(self.s.open_cloth_layer_settings(), {"success": False, "error": NO_MAIN_WINDOW})
        self.assertEqual(command.triggered, 0)

    def test_the_menu_commands_error_comes_back_as_it_is(self):
        self.panel(checked=False)
        error = {"success": False, "error": "CC5 could not run its menu command.", "extra": "kept"}
        with mock.patch.object(self.api, "trigger_menu_action", return_value=error) as trigger:
            self.assertEqual(self.s.open_cloth_layer_settings(), error)
        trigger.assert_called_once_with(CLOTH_LAYER)

    def test_no_refusal_reads_as_a_dialog_stop(self):
        # A recipe or batch takes a plugin text that starts with one of build-session.ts's BLOCKED_PREFIXES for a CC5
        # window that is open, and stops.
        self.open_menus(submenu("&Window", _Action("&Open", "qtOpenAction")))
        texts = [self.s.open_cloth_layer_settings()["error"]]                       # the command is not there
        self.open_menus(submenu("&Window", _panel_command(checked=False, enabled=False)))
        texts.append(self.s.open_cloth_layer_settings()["error"])                   # the command is disabled
        self.rl.RUi.GetMainWindow.return_value = 0
        texts.append(self.s.open_cloth_layer_settings()["error"])                   # no main window
        self.set_version(5, 13, 2031)
        texts.append(self.s.open_cloth_layer_settings()["error"])                   # CC5 is older than 5.2
        self.assertEqual(len(set(texts)), 4)                                        # four different refusals
        for text in texts:
            for prefix in BLOCKED_PREFIXES:
                self.assertFalse(text.startswith(prefix), text)

    # --- what it never does ---

    def test_touches_neither_the_scene_nor_the_undo_history(self):
        for checked in (False, True):
            self.panel(checked=checked)
            self.assertTrue(self.s.open_cloth_layer_settings()["success"])
        self.assertEqual(self.rl.RScene.mock_calls, [])
        self.rl.RGlobal.BeginAction.assert_not_called()
        self.rl.RGlobal.ObjectModified.assert_not_called()

    def test_no_plugin_module_calls_set_clothe_type(self):
        # RICloth.SetClotheType returns Success and types the garment Upper for any value other than Shoes or Gloves (live,
        # CC5 5.2), so the user sets a type in the panel and nothing in the plugin calls it.
        for name in sorted(os.listdir(_support.PLUGIN_DIR)):
            if name.endswith(".py"):
                with open(os.path.join(_support.PLUGIN_DIR, name), encoding="utf-8-sig") as f:
                    self.assertNotRegex(f.read(), r"\.SetClotheType\s*\(", name)

    # --- the dispatch tables ---

    def test_dispatch_tables(self):
        self.assertEqual(self.s.POST_ROUTES["/scene/cloth_layer_settings"], "open_cloth_layer_settings")
        self.assertNotIn("open_cloth_layer_settings", self.s.REQUIRED_PARAMS)      # it takes no parameters
        command = self.panel()
        r = self.s.ACTIONS["open_cloth_layer_settings"]({})
        self.assertEqual((r["success"], r["already_open"], command.triggered), (True, False, 1))


class OpenClothLayerSettingsRouteTest(BridgeTestCase):
    """POST /scene/cloth_layer_settings as the MCP server calls it: through the real HTTP bridge and its command queue,
    with a thread standing in for CC5's main thread. server.start_server merges cc5_scene's tables (load_extensions)."""

    def setUp(self):
        self.rl = _support.install_fake_rlpy()          # before the bridge imports the plugin: it binds this RLPy
        self.rl.RApplication.GetProductVersion.return_value = [5, 20, 2228]
        self.rl.RUi.GetMainWindow.return_value = 4242
        super().setUp()

    def open_menus(self, command):
        patcher = mock.patch.dict(sys.modules, _fake_qt(window(submenu("&Window", command)), [], []))
        patcher.start()
        self.addCleanup(patcher.stop)
        return command

    def test_the_route_opens_a_closed_panel_and_answers_with_the_result(self):
        command = self.open_menus(_panel_command(checked=False))
        status, body = self.post("/scene/cloth_layer_settings", {})
        self.assertEqual(status, 200, body)
        self.assertEqual(body, {"result": {"success": True, "already_open": False, "object_name": CLOTH_LAYER,
                                           "command": CLOTH_LAYER_TEXT}})
        self.assertEqual(command.triggered, 1)

    def test_the_route_leaves_an_open_panel_open(self):
        command = self.open_menus(_panel_command(checked=True))
        status, body = self.post("/scene/cloth_layer_settings", {})
        self.assertEqual(status, 200, body)
        self.assertEqual(body, {"result": {"success": True, "already_open": True, "object_name": CLOTH_LAYER,
                                           "command": CLOTH_LAYER_TEXT}})
        self.assertEqual(command.triggered, 0)

    def test_a_second_call_does_not_close_the_panel_the_first_one_opened(self):
        command = self.open_menus(_panel_command(checked=False))
        first = self.post("/scene/cloth_layer_settings", {})
        second = self.post("/scene/cloth_layer_settings", {})
        self.assertEqual((first[0], second[0]), (200, 200))
        self.assertEqual((first[1]["result"]["already_open"], second[1]["result"]["already_open"]), (False, True))
        self.assertEqual(command.triggered, 1)
        self.assertTrue(command.isChecked())

    def test_a_refusal_is_http_400_with_the_plugins_own_text(self):
        # The MCP client throws this body's error as the BridgeHttpError text, and the tool shows it as it is.
        command = self.open_menus(_panel_command(checked=False, enabled=False))
        status, body = self.post("/scene/cloth_layer_settings", {})
        self.assertEqual((status, body), (400, {"success": False, "error": DISABLED}))
        self.assertEqual(command.triggered, 0)

    def test_a_cc5_below_5_2_is_refused_through_the_route_too(self):
        command = self.open_menus(_panel_command(checked=False))
        sys.modules["cc5_api"]._cc5_version_info = None      # the cc5_api the bridge loaded: read the version again
        self.rl.RApplication.GetProductVersion.return_value = [5, 13, 2031]
        status, body = self.post("/scene/cloth_layer_settings", {})
        self.assertEqual(status, 400)
        self.assertFalse(body["success"])
        self.assertIn("this CC5 reports 5.13.2031", body["error"])
        self.assertEqual(command.triggered, 0)


# --- conform_cloth (CC5 5.2, W5d) ---

# What CC5 5.2 read for the cloth conform settings of Slim Jeans worn by CC4 Kevin (live, Task 18). These five names are the
# only ones that read a value: an unknown name ("NoSuchSetting"), every name with a space ("Increase Size") and every other
# name tried (CloseFitting, ShrinkSettingsWeight, TuckInBlendRange, Range, Offset, Thickness, ...) read -1.0.
LIVE_CONFORM = {"IncreaseSize": 0.0, "Iteration": 1.0, "Margin": 0.1, "Smooth": 0.0, "SubdivisionLevel": 2.0}
CONFORM_NAMES = ("IncreaseSize", "Iteration", "Margin", "Smooth", "SubdivisionLevel")
VERIFIED_REFUSAL = ("Only these cloth conform settings are verified on CC5 5.2: IncreaseSize, Iteration, Margin, Smooth, "
                    "SubdivisionLevel.")
UNKNOWN_NAMES_TAIL = ("Live, CC5 read -1 for every other name tried (names with spaces too), so no other name can be "
                      "checked. Nothing was changed.")
SETTINGS_NEEDED = ('settings must give at least one of IncreaseSize, Iteration, Margin, Smooth, SubdivisionLevel with a '
                   'number, for example {"IncreaseSize": 1}. Nothing was changed.')
UNDO_STEP = "undo takes back this Conform Cloth step."


def _float32(value):
    """value as CC5 keeps it: a C float (live, F-13: 0.8 read back as 0.800000011920929)."""
    return struct.unpack("<f", struct.pack("<f", value))[0]


def _conform_garment(name, oid, log, values=None, enabled=True, store=None):
    """A worn garment with CC5 5.2's cloth conform state (live: Slim Jeans). GetClothConformValue reads the settings the
    garment holds (`values`, by default the live ones) and -1.0 for any other name; SetClothConformValue keeps a value as a C
    float for a setting the garment holds (`store` gives the value CC5 keeps instead of the one sent; another name is left
    alone) and answers an OK RStatus, and so does CalculateCollision. Each call goes into `log` in order, beside the
    BeginAction, EndAction and ObjectModified calls ConformClothTest records there."""
    garment = _obj(name, oid, "cloth")
    garment.conform = {setting: _float32(value) for setting, value in (LIVE_CONFORM if values is None else values).items()}
    garment.IsClothConformingEnable.return_value = enabled

    def read(setting):
        log.append(("get", name, setting))
        return garment.conform.get(setting, -1.0)

    def write(setting, value):
        log.append(("set", name, setting, value))
        if setting in garment.conform:
            garment.conform[setting] = _float32(store(setting, value) if store else value)
        return _ok_status()

    def calculate():
        log.append(("calculate", name))
        return _ok_status()

    garment.GetClothConformValue.side_effect = read
    garment.SetClothConformValue.side_effect = write
    garment.CalculateCollision.side_effect = calculate
    return garment


class ConformClothTest(unittest.TestCase):
    """conform_cloth sets a worn garment's cloth conform values and lets CC5 recalculate its fit. Live (CC5 5.2, Slim Jeans on
    CC4 Kevin, IsClothConformingEnable True): GetClothConformValue read the five names above and -1.0 for every other
    name tried; SetClothConformValue("IncreaseSize", 3.0) answered OK and read back 3.0; CalculateCollision answered OK
    and a capture showed the jeans visibly looser; and BeginAction("Conform Cloth") around the sets and
    CalculateCollision was ONE undo step (one undo restored IncreaseSize, Margin and the shape)."""

    def setUp(self):
        self.rl = _support.install_fake_rlpy()
        self.rl.RApplication.GetProductVersion.return_value = [5, 20, 2228]
        self.rl.EObjectModifiedType_Attribute = "attribute"
        self.s = _support.fresh_import("cc5_scene")
        self.api = self.s.cc5_api
        self.log = []
        rglobal = self.rl.RGlobal
        rglobal.BeginAction.side_effect = lambda *args: self.log.append(("BeginAction",) + args)
        rglobal.EndAction.side_effect = lambda *args: self.log.append(("EndAction",) + args)
        rglobal.ObjectModified.side_effect = lambda obj, kind: self.log.append(("ObjectModified", obj.GetName(), kind))
        self.accessories, self.clothes, self.hairs = [], [], []
        self.kevin = _worn_avatar("Kevin", 1, self.accessories, self.clothes, self.hairs)
        self.scene = FakeScene(self.rl, avatars=[self.kevin])
        self.jeans = self.wear("Slim Jeans", 61)

    def wear(self, name, oid, **kwargs):
        garment = _conform_garment(name, oid, self.log, **kwargs)
        self.clothes.append(garment)
        return garment

    def set_version(self, *version):
        self.api._cc5_version_info = None
        self.rl.RApplication.GetProductVersion.return_value = list(version)
        self.api.remember_cc5_version()

    def changes(self):
        """The log without its reads: what was sent to CC5, and the undo step around it."""
        return [entry for entry in self.log if entry[0] != "get"]

    def fail_on(self, method, setting=None, error=None, status=None):
        """Make the jeans' `method` raise `error` (or answer `status`), for `setting` only when one is given."""
        works = getattr(self.jeans, method).side_effect

        def call(*args):
            if setting is None or args[0] == setting:
                if error is not None:
                    raise error
                return status
            return works(*args)
        getattr(self.jeans, method).side_effect = call

    def reads_fail_after_the_change(self, error=RuntimeError("gone")):
        """The jeans' reads work before the change and raise `error` from the first read after it."""
        works = self.jeans.GetClothConformValue.side_effect
        reads = itertools.count()

        def read(setting):
            if next(reads) >= len(CONFORM_NAMES):
                raise error
            return works(setting)
        self.jeans.GetClothConformValue.side_effect = read

    def assertNothingChanged(self):
        self.assertEqual(self.changes(), [])
        self.rl.RGlobal.BeginAction.assert_not_called()
        self.rl.RGlobal.EndAction.assert_not_called()
        self.rl.RGlobal.ObjectModified.assert_not_called()
        for garment in self.clothes:
            garment.SetClothConformValue.assert_not_called()
            garment.CalculateCollision.assert_not_called()
            garment.SetClothConformingEnable.assert_not_called()
        self.assertEqual(self.jeans.conform, {setting: _float32(value) for setting, value in LIVE_CONFORM.items()})

    # --- the conform ---

    def test_sets_the_value_and_recalculates_the_fit_in_one_undo_step(self):
        r = self.s.conform_cloth("Slim Jeans", {"IncreaseSize": 3.0})
        self.assertEqual(r, {"success": True, "item": "Slim Jeans", "before": LIVE_CONFORM,
                             "after": {**LIVE_CONFORM, "IncreaseSize": 3.0}, "notes": []})
        self.assertEqual(self.changes(), [
            ("BeginAction", "Conform Cloth"),
            ("set", "Slim Jeans", "IncreaseSize", 3.0),
            ("calculate", "Slim Jeans"),
            ("ObjectModified", "Slim Jeans", "attribute"),
            ("EndAction",),
        ])

    def test_every_value_is_read_before_and_after_the_undo_step_never_inside_it(self):
        self.s.conform_cloth("Slim Jeans", {"IncreaseSize": 3.0, "Margin": 0.2})
        begin = self.log.index(("BeginAction", "Conform Cloth"))
        end = self.log.index(("EndAction",))
        self.assertEqual([entry[2] for entry in self.log[:begin]], list(CONFORM_NAMES))         # all five, before
        self.assertEqual([entry[2] for entry in self.log[end + 1:]], list(CONFORM_NAMES))       # all five, after
        self.assertNotIn("get", [entry[0] for entry in self.log[begin:end]])

    def test_several_settings_go_in_the_same_undo_step_in_the_verified_order_as_floats(self):
        # The order the caller wrote them in does not matter: they are set in VERIFIED_CONFORM_NAMES order, then CC5
        # recalculates once.
        r = self.s.conform_cloth("Slim Jeans", {"SubdivisionLevel": 1, "Margin": 0.2, "IncreaseSize": 3})
        self.assertTrue(r["success"], r)
        self.assertEqual(self.changes(), [
            ("BeginAction", "Conform Cloth"),
            ("set", "Slim Jeans", "IncreaseSize", 3.0),
            ("set", "Slim Jeans", "Margin", 0.2),
            ("set", "Slim Jeans", "SubdivisionLevel", 1.0),
            ("calculate", "Slim Jeans"),
            ("ObjectModified", "Slim Jeans", "attribute"),
            ("EndAction",),
        ])
        self.assertEqual([type(entry[3]) for entry in self.log if entry[0] == "set"], [float, float, float])
        self.assertEqual(r["after"], {"IncreaseSize": 3.0, "Iteration": 1.0, "Margin": 0.2, "Smooth": 0.0,
                                      "SubdivisionLevel": 1.0})
        self.assertEqual(r["notes"], [])

    def test_the_bounds_are_the_ranges_of_cc5s_own_conform_controls(self):
        # Ruling R31, live (read-only Qt probe, 2026-10-31): Increase Size 0-5 (a double spin box), the collision margin
        # 0-3, the collision iteration 0-3 and the subdivision level 0-3 (spin boxes, whole numbers), and the smooth
        # iterations 0-5 (spin boxes). As (lowest, highest, whole number), in the verified order.
        self.assertEqual(self.s.CONFORM_BOUNDS, {"IncreaseSize": (0, 5, False), "Iteration": (0, 3, True),
                                                 "Margin": (0, 3, False), "Smooth": (0, 5, True),
                                                 "SubdivisionLevel": (0, 3, True)})
        self.assertEqual(tuple(self.s.CONFORM_BOUNDS), CONFORM_NAMES)

    def test_a_value_within_cc5s_own_range_is_sent_as_it_is(self):
        for settings in ({"IncreaseSize": 0, "Iteration": 0, "Margin": 0, "Smooth": 0, "SubdivisionLevel": 0},
                         {"IncreaseSize": 5, "Iteration": 3, "Margin": 3, "Smooth": 5, "SubdivisionLevel": 3},
                         {"IncreaseSize": 2.75, "Iteration": 2.0, "Margin": 0.25, "Smooth": 4, "SubdivisionLevel": 1}):
            with self.subTest(settings=settings):
                self.log.clear()
                r = self.s.conform_cloth("Slim Jeans", settings)
                self.assertTrue(r["success"], r)
                self.assertEqual({entry[2]: entry[3] for entry in self.log if entry[0] == "set"},
                                 {name: float(value) for name, value in settings.items()})
                self.assertEqual(r["notes"], [])

    def test_a_value_outside_cc5s_own_range_is_refused_before_anything_is_looked_up(self):
        # Ruling R31: a count out of range (or a fraction) scales CalculateCollision's work on CC5's main thread; no value
        # CC5's own controls do not allow is sent.
        cases = [("IncreaseSize", -0.5, "a number from 0 to 5"), ("IncreaseSize", 5.01, "a number from 0 to 5"),
                 ("Margin", -1, "a number from 0 to 3"), ("Margin", 3.5, "a number from 0 to 3"),
                 ("Iteration", -1, "a whole number from 0 to 3"), ("Iteration", 4, "a whole number from 0 to 3"),
                 ("Iteration", 1000, "a whole number from 0 to 3"), ("Iteration", 1.5, "a whole number from 0 to 3"),
                 ("SubdivisionLevel", 40, "a whole number from 0 to 3"),
                 ("SubdivisionLevel", 2.5, "a whole number from 0 to 3"),
                 ("Smooth", 6, "a whole number from 0 to 5"), ("Smooth", 0.5, "a whole number from 0 to 5")]
        for name, value, bound in cases:
            with self.subTest(name=name, value=value):
                r = self.s.conform_cloth("Slim Jeans", {"IncreaseSize": 1.0, name: value})
                self.assertEqual(r, {"success": False,
                                     "error": f"{name} must be {bound}, the range of CC5's own conform control for it, "
                                              f"not {value!r}. Nothing was changed."})
        self.assertNothingChanged()
        self.rl.RScene.GetAvatars.assert_not_called()

    def test_float32_rounding_is_not_reported_as_another_value(self):
        # CC5 keeps a C float: 0.3 reads back as 0.30000001192092896. The values come back rounded to 4 decimals (F-13).
        r = self.s.conform_cloth("Slim Jeans", {"IncreaseSize": 0.1234567, "Margin": 0.3})
        self.assertTrue(r["success"], r)
        self.assertEqual(r["notes"], [])
        self.assertEqual((r["after"]["IncreaseSize"], r["after"]["Margin"]), (0.1235, 0.3))
        self.assertEqual(r["before"]["Margin"], 0.1)

    def test_a_value_cc5_keeps_a_tenth_of_a_percent_off_is_reported(self):
        # Only the float32 rounding of the value asked is let through: 3 kept as 3.003 is another value.
        self.clothes.remove(self.jeans)
        self.jeans = self.wear("Slim Jeans", 61, store=lambda setting, value: value * 1.001)
        r = self.s.conform_cloth("Slim Jeans", {"IncreaseSize": 3.0})
        self.assertEqual(r["notes"], ["WARNING: CC5 reads IncreaseSize as 3.003 after the change, not the 3 asked."])

    def test_a_value_cc5_keeps_otherwise_is_reported_with_what_cc5_reads(self):
        self.clothes.remove(self.jeans)
        self.jeans = self.wear("Slim Jeans", 61, store=lambda setting, value: min(value, 2.0))
        r = self.s.conform_cloth("Slim Jeans", {"IncreaseSize": 3.0, "Margin": 0.25})
        self.assertTrue(r["success"], r)                  # CC5 ran it: what it kept is in the reply, not an error
        self.assertEqual((r["after"]["IncreaseSize"], r["after"]["Margin"]), (2.0, 0.25))
        self.assertEqual(r["notes"], ["WARNING: CC5 reads IncreaseSize as 2 after the change, not the 3 asked."])

    def test_the_value_asked_is_quoted_as_it_was_given(self):
        self.clothes.remove(self.jeans)
        self.jeans = self.wear("Slim Jeans", 61, store=lambda setting, value: 0.5)
        r = self.s.conform_cloth("Slim Jeans", {"Margin": 0.123456})
        self.assertEqual(r["notes"], ["WARNING: CC5 reads Margin as 0.5 after the change, not the 0.123456 asked."])

    def test_a_setting_the_garment_does_not_hold_reads_minus_one_and_the_note_says_so(self):
        self.wear("Cape", 62, values={k: v for k, v in LIVE_CONFORM.items() if k != "Smooth"})
        r = self.s.conform_cloth("Cape", {"Smooth": 2})
        self.assertTrue(r["success"], r)
        self.assertEqual((r["before"]["Smooth"], r["after"]["Smooth"]), (-1.0, -1.0))
        self.assertEqual(r["notes"], [
            "WARNING: CC5 read -1 for Smooth before the change, which is what it reads for a setting name it does not "
            "know (live), so Cape may not have this setting.",
            "WARNING: CC5 reads Smooth as -1 after the change, not the 2 asked. CC5 reads -1 for a setting name it does "
            "not know (live), so Cape may not have this setting."])

    # m9: a -1 read before the change was shown as the old value, with no note.
    def test_a_minus_one_read_before_the_change_gets_a_note_even_when_cc5_then_keeps_the_value_asked(self):
        self.clothes.remove(self.jeans)
        self.jeans = self.wear("Slim Jeans", 61, values={**LIVE_CONFORM, "Margin": -1.0, "Iteration": -1.0})
        r = self.s.conform_cloth("Slim Jeans", {"IncreaseSize": 3.0, "Margin": 0.2})
        self.assertTrue(r["success"], r)
        self.assertEqual((r["before"]["Margin"], r["after"]["Margin"]), (-1.0, 0.2))
        # Only for a setting that was sent: Iteration, not asked for, read -1 too and gets none.
        self.assertEqual(r["notes"], [
            "WARNING: CC5 read -1 for Margin before the change, which is what it reads for a setting name it does not "
            "know (live), so Slim Jeans may not have this setting."])

    def test_a_minus_one_read_before_the_change_keeps_its_note_when_nothing_can_be_read_back(self):
        self.clothes.remove(self.jeans)
        self.jeans = self.wear("Slim Jeans", 61, values={**LIVE_CONFORM, "Margin": -1.0})
        self.reads_fail_after_the_change()
        r = self.s.conform_cloth("Slim Jeans", {"Margin": 0.2})
        self.assertTrue(r["success"], r)
        self.assertEqual(r["notes"], [
            "WARNING: CC5 read -1 for Margin before the change, which is what it reads for a setting name it does not "
            "know (live), so Slim Jeans may not have this setting.",
            "WARNING: CC5 could not read the conform values back after the change (gone), so what it stored is not "
            "confirmed: check the fit with check_fit or captures."])

    def test_a_read_that_is_not_a_number_comes_back_as_none(self):
        # JSON cannot carry NaN: the bridge would send a body the MCP server cannot read.
        self.jeans.conform["Iteration"] = float("nan")
        r = self.s.conform_cloth("Slim Jeans", {"IncreaseSize": 3.0})
        self.assertTrue(r["success"], r)
        self.assertIsNone(r["before"]["Iteration"])
        self.assertIsNone(r["after"]["Iteration"])
        self.assertEqual(r["notes"], [])                  # a setting that was not asked for gets no note
        json.dumps(r, allow_nan=False)

    def test_values_that_cannot_be_read_back_after_the_change_are_a_warning_not_a_failure(self):
        self.reads_fail_after_the_change()
        r = self.s.conform_cloth("Slim Jeans", {"IncreaseSize": 3.0})
        self.assertEqual(r, {"success": True, "item": "Slim Jeans", "before": LIVE_CONFORM,
                             "after": {name: None for name in CONFORM_NAMES},
                             "notes": ["WARNING: CC5 could not read the conform values back after the change (gone), so "
                                       "what it stored is not confirmed: check the fit with check_fit or captures."]})
        self.jeans.CalculateCollision.assert_called_once_with()

    def test_the_selection_is_left_alone_and_conforming_is_never_switched(self):
        self.scene.selection = [self.kevin]
        self.assertTrue(self.s.conform_cloth("Slim Jeans", {"IncreaseSize": 3.0})["success"])
        self.assertEqual(self.scene.selection, [self.kevin])
        self.rl.RScene.ClearSelectObjects.assert_not_called()
        self.rl.RScene.SelectObject.assert_not_called()
        self.jeans.SetClothConformingEnable.assert_not_called()

    def test_no_plugin_module_switches_cloth_conforming(self):
        # A garment whose conforming is off is refused, never switched on: nothing in the plugin calls the setter.
        for name in sorted(os.listdir(_support.PLUGIN_DIR)):
            if name.endswith(".py"):
                with open(os.path.join(_support.PLUGIN_DIR, name), encoding="utf-8-sig") as f:
                    self.assertNotRegex(f.read(), r"\.SetClothConformingEnable\s*\(", name)

    # --- a failure inside the undo step ---

    def test_a_raise_in_a_set_still_ends_the_undo_step_and_says_what_cc5_reads_now(self):
        self.fail_on("SetClothConformValue", "Margin", error=RuntimeError("SWIG"))
        r = self.s.conform_cloth("Slim Jeans", {"IncreaseSize": 3.0, "Margin": 0.2})
        self.assertEqual(r, {"success": False, "error": "CC5 could not conform Slim Jeans: SetClothConformValue(Margin): SWIG. "
                                                        f"CC5 now reads IncreaseSize 0 -> 3: {UNDO_STEP}"})
        self.assertEqual(self.changes(), [("BeginAction", "Conform Cloth"), ("set", "Slim Jeans", "IncreaseSize", 3.0),
                                          ("EndAction",)])
        self.jeans.CalculateCollision.assert_not_called()

    def test_an_error_status_from_a_set_that_changed_nothing_does_not_advise_an_undo(self):
        # When nothing changed, CC5 may have recorded no undo step, and an undo would take back the user's last change.
        self.fail_on("SetClothConformValue", status=_error_status())
        r = self.s.conform_cloth("Slim Jeans", {"IncreaseSize": 3.0})
        self.assertEqual(r, {"success": False,
                             "error": "CC5 could not conform Slim Jeans: SetClothConformValue(IncreaseSize) reported an error "
                                      "status. CC5 reads the same conform values as before."})
        self.assertNotIn("undo", r["error"])
        self.assertEqual(self.changes(), [("BeginAction", "Conform Cloth"), ("EndAction",)])
        self.jeans.CalculateCollision.assert_not_called()

    def test_a_raise_in_calculate_collision_still_ends_the_undo_step(self):
        self.fail_on("CalculateCollision", error=RuntimeError("SWIG"))
        r = self.s.conform_cloth("Slim Jeans", {"IncreaseSize": 3.0})
        self.assertEqual(r, {"success": False, "error": "CC5 could not conform Slim Jeans: CalculateCollision: SWIG. "
                                                        f"CC5 now reads IncreaseSize 0 -> 3: {UNDO_STEP}"})
        self.assertEqual(self.changes(), [("BeginAction", "Conform Cloth"), ("set", "Slim Jeans", "IncreaseSize", 3.0),
                                          ("EndAction",)])
        self.rl.RGlobal.ObjectModified.assert_not_called()

    def test_an_error_status_from_calculate_collision_is_a_failure(self):
        self.fail_on("CalculateCollision", status=_error_status())
        r = self.s.conform_cloth("Slim Jeans", {"IncreaseSize": 3.0, "Margin": 0.2})
        self.assertEqual(r, {"success": False,
                             "error": "CC5 could not conform Slim Jeans: CalculateCollision reported an error status. "
                                      f"CC5 now reads IncreaseSize 0 -> 3, Margin 0.1 -> 0.2: {UNDO_STEP}"})
        self.assertEqual(self.changes()[-1], ("EndAction",))
        self.rl.RGlobal.ObjectModified.assert_not_called()

    def test_a_raise_in_object_modified_still_ends_the_undo_step(self):
        self.rl.RGlobal.ObjectModified.side_effect = RuntimeError("SWIG")
        r = self.s.conform_cloth("Slim Jeans", {"IncreaseSize": 3.0})
        self.assertEqual(r, {"success": False, "error": "CC5 could not conform Slim Jeans: ObjectModified: SWIG. "
                                                        f"CC5 now reads IncreaseSize 0 -> 3: {UNDO_STEP}"})
        self.assertEqual(self.changes()[-1], ("EndAction",))
        self.rl.RGlobal.EndAction.assert_called_once_with()

    def test_a_failure_whose_values_cannot_be_read_back_does_not_advise_a_blind_undo(self):
        self.fail_on("CalculateCollision", error=RuntimeError("SWIG"))
        self.reads_fail_after_the_change()
        r = self.s.conform_cloth("Slim Jeans", {"IncreaseSize": 3.0})
        self.assertEqual(r, {"success": False,
                             "error": "CC5 could not conform Slim Jeans: CalculateCollision: SWIG. Its conform values could "
                                      "not be read afterwards (gone), so whether CC5 changed them is not known: check with "
                                      "captures, and undo only a change you can see."})
        self.rl.RGlobal.EndAction.assert_called_once_with()

    # --- the refusals: nothing is changed ---

    def test_refuses_a_setting_that_is_not_verified_before_anything_is_looked_up(self):
        for settings in ({"Increase Size": 3.0}, {"CloseFitting": 1.0}, {"Thickness": 1.0}, {"increasesize": 3.0},
                         {"": 1.0}, {"IncreaseSize": 3.0, "Range": 1.0, "TuckInBlendRange": 0.5}):
            with self.subTest(settings=settings):
                r = self.s.conform_cloth("Slim Jeans", settings)
                bad = ", ".join(repr(k) for k in settings if k not in CONFORM_NAMES)
                self.assertEqual(r, {"success": False,
                                     "error": f"{VERIFIED_REFUSAL} Not sent: {bad}. {UNKNOWN_NAMES_TAIL}"})
        self.assertNothingChanged()
        self.rl.RScene.GetAvatars.assert_not_called()

    def test_the_verified_names_are_the_ones_cc5_read_live(self):
        self.assertEqual(self.s.VERIFIED_CONFORM_NAMES, CONFORM_NAMES)

    def test_refuses_a_value_that_is_not_a_finite_number(self):
        for value in (float("nan"), float("inf"), float("-inf"), "3", None, True, False, [3.0], {"v": 3}, 10 ** 400):
            with self.subTest(value=value):
                r = self.s.conform_cloth("Slim Jeans", {"IncreaseSize": 1.0, "Margin": value})
                self.assertEqual(r, {"success": False,
                                     "error": f"Margin must be a finite number, not {value!r}. Nothing was changed."})
        self.assertNothingChanged()
        self.rl.RScene.GetAvatars.assert_not_called()

    def test_refuses_settings_that_name_no_setting(self):
        for settings in ({}, None, [], "IncreaseSize", [("IncreaseSize", 3.0)], 3.0):
            with self.subTest(settings=settings):
                self.assertEqual(self.s.conform_cloth("Slim Jeans", settings), {"success": False, "error": SETTINGS_NEEDED})
        self.assertNothingChanged()
        self.rl.RScene.GetAvatars.assert_not_called()

    def test_refuses_an_accessory_and_hair_because_conform_is_for_clothing(self):
        hat = _obj("Hat_1", 31, "accessory")
        self.accessories.append(hat)
        bob = _obj("Bob", 51, "hair")
        self.hairs.append(bob)
        self.assertEqual(self.s.conform_cloth("Hat_1", {"IncreaseSize": 3.0}), {
            "success": False, "error": "Cloth conform works on clothing only: Hat_1 is an accessory, and only the garments "
                                       "list_clothes lists can be conformed. Nothing was changed."})
        self.assertEqual(self.s.conform_cloth("Bob", {"IncreaseSize": 3.0}), {
            "success": False, "error": "Cloth conform works on clothing only: Bob is hair, and only the garments "
                                       "list_clothes lists can be conformed. Nothing was changed."})
        for item in (hat, bob):
            item.IsClothConformingEnable.assert_not_called()
            item.GetClothConformValue.assert_not_called()
            item.SetClothConformValue.assert_not_called()
            item.CalculateCollision.assert_not_called()
        self.assertNothingChanged()

    def test_a_name_more_than_one_worn_item_has_is_refused_with_the_matches(self):
        amy_clothes = []
        self.scene.avatars.append(_worn_avatar("Amy", 2, [], amy_clothes, []))
        amy_jeans = _conform_garment("Slim Jeans", 71, self.log)
        amy_clothes.append(amy_jeans)
        r = self.s.conform_cloth("Slim Jeans", {"IncreaseSize": 3.0})
        self.assertFalse(r["success"])
        self.assertTrue(r["error"].startswith("2 worn items are named Slim Jeans: "), r)
        self.assertIn("Slim Jeans (clothing, worn by Kevin)", r["error"])
        self.assertIn("Slim Jeans (clothing, worn by Amy)", r["error"])
        self.assertIn("Nothing was changed", r["error"])
        amy_jeans.SetClothConformValue.assert_not_called()      # it never picks one of them
        self.assertNothingChanged()

    def test_a_name_a_garment_and_an_accessory_share_is_ambiguous_not_refused_as_an_accessory(self):
        self.accessories.append(_obj("Slim Jeans", 32, "accessory"))
        r = self.s.conform_cloth("Slim Jeans", {"IncreaseSize": 3.0})
        self.assertTrue(r["error"].startswith("2 worn items are named Slim Jeans: "), r)
        self.assertIn("Slim Jeans (accessory, worn by Kevin)", r["error"])
        self.assertIn("Slim Jeans (clothing, worn by Kevin)", r["error"])
        self.assertNothingChanged()

    def test_an_unknown_name_says_what_is_worn_now(self):
        self.hairs.append(_obj("Bob", 51, "hair"))
        self.assertEqual(self.s.conform_cloth("Slim Jean", {"IncreaseSize": 3.0}),
                         {"success": False, "error": "Item not found: Slim Jean. Worn now: Slim Jeans, Bob."})
        self.assertNothingChanged()

    def test_no_character_in_the_scene(self):
        self.scene.avatars.clear()
        self.assertEqual(self.s.conform_cloth("Slim Jeans", {"IncreaseSize": 3.0}),
                         {"success": False, "error": "No avatar in scene"})
        self.assertNothingChanged()

    def test_refuses_a_garment_whose_cloth_conforming_is_not_on_and_never_switches_it_on(self):
        for enabled in (False, None):
            with self.subTest(enabled=enabled):
                self.clothes[1:] = []
                boxers = self.wear("Boxers", 63, enabled=enabled)
                self.assertEqual(self.s.conform_cloth("Boxers", {"IncreaseSize": 3.0}), {
                    "success": False, "error": "Cloth conforming is not on for Boxers in CC5 (IsClothConformingEnable did "
                                               "not read True), so nothing was changed: this tool does not switch it on."})
                boxers.SetClothConformingEnable.assert_not_called()
                boxers.GetClothConformValue.assert_not_called()
        self.assertNothingChanged()

    def test_only_a_read_of_true_is_on(self):
        # m14: a read that is not True is refused like False, also when it is truthy (1, "yes", a SWIG object CC5 gives
        # back): only True says conforming is on.
        for enabled in (1, "yes", mock.MagicMock(name="RStatus"), 0, "", "True"):
            with self.subTest(enabled=enabled):
                self.clothes[1:] = []
                boxers = self.wear("Boxers", 63, enabled=enabled)
                self.assertEqual(self.s.conform_cloth("Boxers", {"IncreaseSize": 3.0}), {
                    "success": False, "error": "Cloth conforming is not on for Boxers in CC5 (IsClothConformingEnable did "
                                               "not read True), so nothing was changed: this tool does not switch it on."})
                boxers.SetClothConformingEnable.assert_not_called()
                boxers.GetClothConformValue.assert_not_called()
                boxers.SetClothConformValue.assert_not_called()
                boxers.CalculateCollision.assert_not_called()
        self.assertNothingChanged()

    def test_a_conforming_state_cc5_cannot_give_is_a_refusal(self):
        self.jeans.IsClothConformingEnable.side_effect = RuntimeError("SWIG")
        self.assertEqual(self.s.conform_cloth("Slim Jeans", {"IncreaseSize": 3.0}), {
            "success": False,
            "error": "CC5 could not say whether cloth conforming is on for Slim Jeans: SWIG. Nothing was changed."})
        self.assertNothingChanged()

    def test_values_cc5_cannot_read_before_the_change_stop_it(self):
        self.jeans.GetClothConformValue.side_effect = RuntimeError("SWIG")
        self.assertEqual(self.s.conform_cloth("Slim Jeans", {"IncreaseSize": 3.0}), {
            "success": False, "error": "CC5 could not read the conform values of Slim Jeans: SWIG. Nothing was changed."})
        self.assertNothingChanged()

    def test_a_worn_item_list_cc5_cannot_give_stops_the_conform(self):
        self.kevin.GetHairs.side_effect = RuntimeError("SWIG")
        self.assertEqual(self.s.conform_cloth("Slim Jeans", {"IncreaseSize": 3.0}),
                         {"success": False, "error": "CC5 could not list the worn items: SWIG"})
        self.assertNothingChanged()

    def test_bad_item_names_are_refused_before_cc5(self):
        for bad in ("", None, 5, ["Slim Jeans"], "x" * 300):
            with self.subTest(item_name=bad):
                r = self.s.conform_cloth(bad, {"IncreaseSize": 3.0})
                self.assertEqual(r, {"success": False, "error": f"Invalid item name: {bad!r}"})
        self.assertNothingChanged()
        self.rl.RScene.GetAvatars.assert_not_called()

    def test_refuses_below_5_2_before_anything_else(self):
        self.set_version(5, 13, 2031)
        for args in (("Slim Jeans", {"IncreaseSize": 3.0}), ("", {"Thickness": 1.0}), ("Slim Jeans", None)):
            with self.subTest(args=args):
                r = self.s.conform_cloth(*args)
                self.assertEqual(r, self.api.needs_cc5_52())
                self.assertIn("this CC5 reports 5.13.2031", r["error"])
        self.assertNothingChanged()
        self.rl.RScene.GetAvatars.assert_not_called()

    def test_refuses_when_the_version_is_unknown(self):
        self.api._cc5_version_info = None
        self.rl.RApplication.GetProductVersion.side_effect = RuntimeError("SWIG")
        r = self.s.conform_cloth("Slim Jeans", {"IncreaseSize": 3.0})
        self.assertFalse(r["success"])
        self.assertIn("no readable version", r["error"])
        self.assertNothingChanged()

    def test_no_refusal_or_failure_reads_as_a_dialog_stop(self):
        # A recipe or batch takes a plugin text that starts with one of build-session.ts's BLOCKED_PREFIXES for a CC5
        # window that is open, and stops.
        self.accessories.append(_obj("Hat_1", 31, "accessory"))
        self.wear("Boxers", 63, enabled=False)
        texts = [self.s.conform_cloth(*args)["error"] for args in (
            ("Hat_1", {"IncreaseSize": 3.0}),
            ("Boxers", {"IncreaseSize": 3.0}),
            ("Slim Jeans", {"Thickness": 1.0}),
            ("Slim Jeans", {"IncreaseSize": float("nan")}),
            ("Slim Jeans", {"Iteration": 4}),
            ("Slim Jeans", {}),
            ("Nobody", {"IncreaseSize": 3.0}),
            ("", {"IncreaseSize": 3.0}),
        )]
        self.fail_on("CalculateCollision", error=RuntimeError("SWIG"))
        texts.append(self.s.conform_cloth("Slim Jeans", {"IncreaseSize": 3.0})["error"])
        self.jeans.IsClothConformingEnable.side_effect = RuntimeError("SWIG")
        texts.append(self.s.conform_cloth("Slim Jeans", {"IncreaseSize": 3.0})["error"])
        self.set_version(5, 13, 2031)
        texts.append(self.s.conform_cloth("Slim Jeans", {"IncreaseSize": 3.0})["error"])
        self.assertEqual(len(set(texts)), 11)
        for text in texts:
            for prefix in BLOCKED_PREFIXES:
                self.assertFalse(text.startswith(prefix), text)

    # --- the dispatch tables ---

    def test_dispatch_tables(self):
        self.assertEqual(self.s.POST_ROUTES["/scene/conform_cloth"], "conform_cloth")
        self.assertEqual(self.s.REQUIRED_PARAMS["conform_cloth"], ["item_name", "settings"])
        r = self.s.ACTIONS["conform_cloth"]({"item_name": "Slim Jeans", "settings": {"IncreaseSize": 3.0}})
        self.assertEqual((r["success"], r["after"]["IncreaseSize"]), (True, 3.0))


class ConformClothRouteTest(BridgeTestCase):
    """POST /scene/conform_cloth as the MCP server calls it: through the real HTTP bridge and its command queue, with a thread
    standing in for CC5's main thread. server.start_server merges cc5_scene's tables (load_extensions)."""

    def setUp(self):
        self.rl = _support.install_fake_rlpy()          # before the bridge imports the plugin: it binds this RLPy
        self.rl.RApplication.GetProductVersion.return_value = [5, 20, 2228]
        self.clothes = []
        FakeScene(self.rl, avatars=[_worn_avatar("Kevin", 1, [], self.clothes, [])])
        super().setUp()
        self.jeans = _conform_garment("Slim Jeans", 61, [])
        self.clothes.append(self.jeans)

    def test_the_route_conforms_and_answers_with_the_result(self):
        status, body = self.post("/scene/conform_cloth", {"item_name": "Slim Jeans", "settings": {"IncreaseSize": 3}})
        self.assertEqual(status, 200, body)
        self.assertEqual(body, {"result": {"success": True, "item": "Slim Jeans", "before": LIVE_CONFORM,
                                           "after": {**LIVE_CONFORM, "IncreaseSize": 3.0}, "notes": []}})
        self.jeans.CalculateCollision.assert_called_once_with()

    def test_a_refusal_is_http_400_with_the_plugins_own_text(self):
        # The MCP client throws this body's error as the BridgeHttpError text, and the tool shows it as it is.
        status, body = self.post("/scene/conform_cloth", {"item_name": "Slim Jeans", "settings": {"Thickness": 1}})
        self.assertEqual((status, body), (400, {"success": False,
                                                "error": f"{VERIFIED_REFUSAL} Not sent: 'Thickness'. {UNKNOWN_NAMES_TAIL}"}))
        self.jeans.SetClothConformValue.assert_not_called()

    def test_item_name_and_settings_are_required(self):
        self.assertEqual(self.post("/scene/conform_cloth", {}),
                         (400, {"error": "Missing required field(s): item_name, settings"}))
        self.assertEqual(self.post("/scene/conform_cloth", {"item_name": "Slim Jeans"}),
                         (400, {"error": "Missing required field(s): settings"}))

    def test_a_cc5_below_5_2_is_refused_through_the_route_too(self):
        sys.modules["cc5_api"]._cc5_version_info = None      # the cc5_api the bridge loaded: read the version again
        self.rl.RApplication.GetProductVersion.return_value = [5, 13, 2031]
        status, body = self.post("/scene/conform_cloth", {"item_name": "Slim Jeans", "settings": {"IncreaseSize": 3}})
        self.assertEqual(status, 400)
        self.assertFalse(body["success"])
        self.assertIn("this CC5 reports 5.13.2031", body["error"])
        self.jeans.SetClothConformValue.assert_not_called()


if __name__ == "__main__":
    unittest.main()
