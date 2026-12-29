"""trigger_menu_action: one helper finds a CC5 menu command by its QAction objectName and triggers it.

CC5 5.2 opens several of its windows only through a menu command (Skin Weight Template, AI Mesh, Cloth Layer Settings,
Create Mixer Assets). The command is triggered directly, never through QTimer.singleShot (F-84: a deferred trigger let
the reply go out before the command ran, so it could not say what opened), and only while it is enabled (F-87: a
disabled action's trigger() does nothing, so a reply that said it ran would be false)."""
from __future__ import annotations

import sys
import types
import unittest
from unittest import mock

import _support

SKIN_WEIGHTS = "qtSkinWeightTemplateAction"
MIXER = "qtCreateMixerSliderAction"
NO_MAIN_WINDOW = "Could not resolve CC5 main window (RUi.GetMainWindow / shiboken2)"


class _Action:
    """A QAction; menu is the QMenu it opens, if any. A checkable one toggles when it is triggered, as a real QAction does:
    triggering a checked command unchecks it (Cloth Layer Settings: that closes the panel)."""

    def __init__(self, text="", name="", enabled=True, menu=None, checkable=False, checked=False):
        self._text, self._name, self._enabled, self._menu = text, name, enabled, menu
        self._checkable, self._checked = checkable, checked
        self.triggered = 0

    def text(self):
        return self._text

    def objectName(self):
        return self._name

    def isEnabled(self):
        return self._enabled

    def menu(self):
        return self._menu

    def isCheckable(self):
        return self._checkable

    def isChecked(self):
        return self._checked

    def trigger(self):
        self.triggered += 1
        if self._checkable:
            self._checked = not self._checked


class _Menu:
    """A QMenu or the QMenuBar."""

    def __init__(self, *actions):
        self._actions = list(actions)

    def actions(self):
        return list(self._actions)


class _MainWindow:
    def __init__(self, menubar):
        self._menubar = menubar

    def menuBar(self):
        return self._menubar


class _QMainWindow:
    """Stands in for QtWidgets.QMainWindow: shiboken2.wrapInstance is told to wrap the window's address as this."""


def submenu(text, *actions, name=""):
    """A menu entry that opens a submenu of these actions."""
    return _Action(text, name, menu=_Menu(*actions))


def window(*bar_entries):
    """CC5's main window with these entries in its menu bar."""
    return _MainWindow(_Menu(*bar_entries))


def _fake_qt(main_window, timer_calls, wrapped):
    qtwidgets = types.ModuleType("PySide2.QtWidgets")
    qtwidgets.QMainWindow = _QMainWindow
    qtcore = types.ModuleType("PySide2.QtCore")
    # Recorded, never run: a command scheduled this way never runs here, so it fails the test (F-84).
    qtcore.QTimer = types.SimpleNamespace(singleShot=lambda *args: timer_calls.append(args))
    pkg = types.ModuleType("PySide2")
    pkg.QtWidgets, pkg.QtCore = qtwidgets, qtcore
    shiboken = types.ModuleType("shiboken2")
    shiboken.wrapInstance = lambda address, cls: wrapped.append((address, cls)) or main_window
    return {"PySide2": pkg, "PySide2.QtWidgets": qtwidgets, "PySide2.QtCore": qtcore, "shiboken2": shiboken}


class _MenuTestCase(unittest.TestCase):
    def setUp(self):
        self.rl = _support.install_fake_rlpy()
        self.rl.RUi.GetMainWindow.return_value = 4242  # the main window's address, as RLPy gives it
        self.api = _support.fresh_import("cc5_api")
        self.timer_calls: list = []
        self.wrapped: list = []

    def open_menus(self, *bar_entries):
        """CC5 with these entries in its menu bar, reached through fake RLPy, shiboken2 and PySide2."""
        main_window = window(*bar_entries)
        patcher = mock.patch.dict(sys.modules, _fake_qt(main_window, self.timer_calls, self.wrapped))
        patcher.start()
        self.addCleanup(patcher.stop)
        return main_window


class TriggerMenuActionTest(_MenuTestCase):
    def test_finds_a_nested_action_and_triggers_it_directly(self):
        target = _Action("Skin &Weight Template...", SKIN_WEIGHTS)
        others = [_Action("&Open", "qtOpenAction"), _Action("Cloth Layer Settings", "qtAllClothLevelAction")]
        self.open_menus(submenu("&File", others[0], name="menuFile"),
                        submenu("&Window", others[1], submenu("&Tools", target, name="menuTools"), name="menuWindow"))
        result = self.api.trigger_menu_action(SKIN_WEIGHTS)
        # The text is the menu's, without its & mnemonic.
        self.assertEqual(result, {"success": True, "object_name": SKIN_WEIGHTS, "text": "Skin Weight Template...",
                                  "already_open": False})
        # Once, on the one action asked for, and now: a QTimer.singleShot would be recorded and never run (F-84).
        self.assertEqual(target.triggered, 1)
        self.assertEqual([action.triggered for action in others], [0, 0])
        self.assertEqual(self.timer_calls, [])
        # The window came from RLPy's address, wrapped as a QMainWindow.
        self.assertEqual(self.wrapped, [(4242, _QMainWindow)])

    def test_leaves_a_checked_command_alone(self):
        # Ruling R12, for every caller: a checkable command that is checked is not triggered, enabled or not, in case it is
        # a toggle whose window or panel is open. Live only Window > Cloth Layer Settings' command was seen to toggle its
        # dock shut; the AI Mesh Generator's did not toggle, and the others were not recorded.
        for enabled in (True, False):
            with self.subTest(enabled=enabled):
                target = _Action("Skin &Weight Template...", SKIN_WEIGHTS, enabled=enabled, checkable=True, checked=True)
                self.open_menus(submenu("&Window", target))
                result = self.api.trigger_menu_action(SKIN_WEIGHTS)
                self.assertEqual(result, {"success": True, "object_name": SKIN_WEIGHTS,
                                          "text": "Skin Weight Template...", "already_open": True})
                self.assertEqual(target.triggered, 0)
                self.assertTrue(target.isChecked())
        self.assertEqual(self.timer_calls, [])

    def test_triggers_a_toggle_that_is_not_checked_and_a_plain_command_once(self):
        for checkable in (True, False):
            with self.subTest(checkable=checkable):
                target = _Action("Skin &Weight Template...", SKIN_WEIGHTS, checkable=checkable)
                self.open_menus(submenu("&Window", target))
                result = self.api.trigger_menu_action(SKIN_WEIGHTS)
                self.assertEqual(result, {"success": True, "object_name": SKIN_WEIGHTS,
                                          "text": "Skin Weight Template...", "already_open": False})
                self.assertEqual(target.triggered, 1)
                self.assertEqual(target.isChecked(), checkable)     # a toggle is checked now: its window is open

    def test_refuses_a_disabled_action(self):
        target = _Action("Skin &Weight Template...", SKIN_WEIGHTS, enabled=False)
        self.open_menus(submenu("&Window", target))
        result = self.api.trigger_menu_action(SKIN_WEIGHTS)
        self.assertEqual(result, {"success": False, "error": "CC5's menu command \"Skin Weight Template...\" is "
                                                             "disabled right now, so nothing was opened."})
        self.assertEqual(target.triggered, 0)
        self.assertEqual(self.timer_calls, [])

    def test_unknown_action(self):
        other = _Action("&Open", "qtOpenAction")
        self.open_menus(submenu("&File", other))
        result = self.api.trigger_menu_action("qtNoSuchAction")
        self.assertEqual(result, {"success": False, "error": "CC5 has no menu command qtNoSuchAction (update CC5 or "
                                                             "the plug-in that adds it)."})
        self.assertEqual(other.triggered, 0)
        self.assertEqual(self.timer_calls, [])

    def test_no_main_window_is_not_reported_as_a_missing_command(self):
        # Not finding the window says nothing about the command, so "CC5 has no menu command" would be a false claim.
        target = _Action("Skin &Weight Template...", SKIN_WEIGHTS)
        self.open_menus(submenu("&Window", target))
        expected = {"success": False, "error": NO_MAIN_WINDOW}
        self.rl.RUi.GetMainWindow.return_value = 0  # RLPy has no main window to give
        self.assertEqual(self.api.trigger_menu_action(SKIN_WEIGHTS), expected)
        self.rl.RUi.GetMainWindow.return_value = 4242
        with mock.patch.dict(sys.modules, {"shiboken2": None}):  # shiboken2 cannot be imported
            self.assertEqual(self.api.trigger_menu_action(SKIN_WEIGHTS), expected)
        self.assertEqual(target.triggered, 0)

    def test_an_empty_name_triggers_nothing(self):
        # Separators and many menu entries have no objectName: matching "" would trigger whichever comes first, which is
        # the menu bar's own unnamed &File entry, before the walk ever reaches the unnamed entry inside it.
        unnamed = _Action("Some entry")
        file_menu = submenu("&File", unnamed, _Action("&Open", "qtOpenAction"))
        self.open_menus(file_menu)
        result = self.api.trigger_menu_action("")
        self.assertFalse(result["success"])
        self.assertEqual((file_menu.triggered, unnamed.triggered), (0, 0))


class FindMenuActionTest(_MenuTestCase):
    """_find_menu_action only looks. Callers decide what to do with the action (a checkable one needs isChecked())."""

    def test_returns_the_action_itself_without_triggering_it(self):
        target = _Action("Cloth Layer Settings", "qtAllClothLevelAction")
        main_window = window(submenu("&Window", submenu("&Tools", target)))
        self.assertIs(self.api._find_menu_action(main_window, "qtAllClothLevelAction"), target)
        self.assertEqual(target.triggered, 0)

    def test_finds_nothing_for_a_name_no_action_has(self):
        main_window = window(submenu("&File", _Action("&Open", "qtOpenAction")))
        self.assertIsNone(self.api._find_menu_action(main_window, SKIN_WEIGHTS))

    def test_only_the_whole_object_name_matches(self):
        # A command whose objectName holds the one asked for, or starts like it, is another command, and so is one whose
        # objectName the one asked for holds: the walk never takes the first of those in menu order.
        real = _Action("Cloth Layer Settings", "qtAllClothLevelAction")
        decoys = [_Action("Decoy", "qtAllClothLevelActionEx"), _Action("Decoy", "XqtAllClothLevelAction"),
                  _Action("Decoy", "qtAllClothLevel")]
        self.assertIs(self.api._find_menu_action(window(submenu("&Window", *decoys, real)), "qtAllClothLevelAction"),
                      real)
        self.assertIsNone(self.api._find_menu_action(window(submenu("&Window", *decoys)), "qtAllClothLevelAction"))

    def test_an_entry_that_cannot_be_read_hides_no_other_command(self):
        # One bad QAction (a deleted C++ object raises) is skipped, and the walk goes on: in the menu bar, in the same
        # menu before the command, and with a name that cannot be read, whose submenu is still walked.
        class _NoMenu(_Action):
            def menu(self):
                raise RuntimeError("wrapped C/C++ object has been deleted")

        class _NoName(_Action):
            def objectName(self):
                raise RuntimeError("wrapped C/C++ object has been deleted")

        target = _Action("Skin &Weight Template...", SKIN_WEIGHTS)
        for label, main_window in (("in the menu bar", window(_NoMenu("&Bad"), submenu("&Window", target))),
                                   ("before it in its menu", window(submenu("&Window", _NoMenu("&Bad"), target))),
                                   ("a name", window(_NoName("&Window", menu=_Menu(target))))):
            with self.subTest(label):
                self.assertIs(self.api._find_menu_action(main_window, SKIN_WEIGHTS), target)

    def test_the_walk_goes_six_submenus_deep_and_no_deeper(self):
        for levels, found in ((1, True), (6, True), (7, False)):
            with self.subTest(levels=levels):
                target = _Action("Deep", SKIN_WEIGHTS)
                entry = target
                for _ in range(levels):  # the target sits in the menu `levels` below the menu bar
                    entry = _Action("Menu", menu=_Menu(entry))
                result = self.api._find_menu_action(window(entry), SKIN_WEIGHTS)
                self.assertIs(result, target if found else None)

    def test_an_empty_name_matches_no_action(self):
        unnamed = _Action("Some entry")
        main_window = window(submenu("&File", unnamed, _Action("&Open", "qtOpenAction")), unnamed)
        for name in ("", None):
            with self.subTest(name=name):
                self.assertIsNone(self.api._find_menu_action(main_window, name))

    def test_a_window_without_a_menu_bar_has_no_action(self):
        for label, main_window in (("no window", None), ("no menuBar()", object()),
                                   ("menuBar() is None", _MainWindow(None))):
            with self.subTest(label):
                self.assertIsNone(self.api._find_menu_action(main_window, SKIN_WEIGHTS))


class MixerLookupTest(_MenuTestCase):
    def test_mixer_lookup_still_finds_create_mixer_assets(self):
        mixer = _Action("Create Mixer Assets...", MIXER)
        main_window = window(submenu("&Plugins", _Action("&About", "qtAboutAction"), submenu("ActorMIXER PRO", mixer)))
        self.assertIs(self.api._mixer_find_action(main_window), mixer)
        # create_actor_mixer decides when to run it.
        self.assertEqual(mixer.triggered, 0)

    def test_mixer_lookup_finds_nothing_without_the_plug_in(self):
        main_window = window(submenu("&File", _Action("&Open", "qtOpenAction")))
        self.assertIsNone(self.api._mixer_find_action(main_window))


if __name__ == "__main__":
    unittest.main()
