"""create_actor_mixer drives ActorMIXER 1.1's "Create Mixer Assets" window (CC5 5.2), synchronously, as a bridge job.

Live on CC5 5.2 the window is a plain QWidget titled "Create Mixer Assets" (objectName CreateMixerSliderDlg), not modal,
and already visible when its menu command's trigger() returns (ruling R5). So the driver triggers the command directly,
fills in the 1.1 controls, and clicks Cancel (a dry run) or Create. Create's click returns when ActorMIXER is done, and
CC5's overwrite question (Yes / No: No saves the new set as <name>_0) appears inside it. No code here answers that
question or any other QMessageBox: the dialog lane reports it as the job's question and the user picks. The files a
create wrote are the difference of the two output folders (Custom/ActorMIXER and Custom/Actor/Avatar Control) taken
before and after the click, by size and modification time."""
from __future__ import annotations

import contextlib
import io
import os
import shutil
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

import _support

MIXER_NEEDS_11 = ("create_actor_mixer needs ActorMIXER 1.1, which comes with CC5 5.2: update CC5 and ActorMIXER in the "
                  "Reallusion Hub.")
TRIAL_REFUSAL = ("Cannot create ActorMIXER assets: the current avatar contains TRIAL content (IsTrialContentMode is "
                 "true). The plugin refuses to generate mixer presets from trial content. Replace the trial asset(s) "
                 "with owned/purchased equivalents, or load a non-trial avatar, then retry.")
FALLBACK_ROOT = "C:/Users/Public/Documents/Reallusion/Reallusion Custom"
FALLBACK_NOTE = f"CC5 did not give its Custom data path, so the files were looked for under {FALLBACK_ROOT}."
STILL_OPEN_NOTE = ("Create Mixer Assets was still open when Create returned, so CC5 may still be writing files: check "
                   "the window in CC5.")
ALREADY_OPEN = ("Create Mixer Assets is already open in CC5: ask the user to finish or close it there, then try again. "
                "Nothing was changed.")
AVATAR_PRESETS_NOTE = ("Save Avatar Presets is on: the avatar preset files a create writes are not listed, because where "
                       "ActorMIXER saves them was not checked live.")
# A recipe or a batch takes a plugin error that starts like one of these for a stop on a CC5 dialog
# (BLOCKED_PREFIXES, read from src/build-session.ts).
BLOCKED_PREFIXES = _support.BLOCKED_PREFIXES

# The window's controls by objectName, as found live on CC5 5.2 with ActorMIXER 1.1. They are spelled out here, apart
# from the plugin's own maps, so that a typo in the plugin is caught.
NAME, PATH = "qtSliderNameLineEdit", "qtSliderPathLineEdit"
PARTS_FOLDER = "qtUseUnderPartFolderCheckBox"
PART_GROUP = "qtPartGroupBoxWidget"           # Generate Mixer Sliders: not checkable, always on
PRESETS_GROUP, AVATAR_GROUP = "qtSavePresetGroupBox", "qtSaveAvatarPresetGroupBox"
CREATE, CANCEL = "qtCreatePushButton", "qtCancelPushButton"
BODY_SHAPE = "qtBodyShapeCheckBox"
HEAD_PARTS = {"eyes": "qtEyeCheckBox", "forehead": "qtBrowCheckBox", "chin": "qtChinCheckBox",
              "mouth": "qtMouthCheckBox", "ears": "qtEarCheckBox", "nose": "qtNoseCheckBox",
              "head_shape": "qtHeadAdjustCheckBox"}
BODY_PARTS = {"body_shape": BODY_SHAPE, "body_ratio": "qtBodyAdjustCheckBox"}
SAVE_PRESETS = {"character": "qtFullBodyPresetCheckBox", "head": "qtHeadPresetCheckBox",
                "head_parts": "qtHeadPartsPresetCheckBox", "body": "qtBodyPresetCheckBox",
                "body_parts": "qtBodyPartsPresetCheckBox"}
SAVE_AVATAR_PRESETS = {"full_body_morph": "qtFullBodyAvatarPresetCheckBox",
                       "head_morph_skin": "qtHeadMorphSkinAvatarPresetCheckBox",
                       "body_morph": "qtBodyAvatarPresetCheckBox",
                       "full_body_morph_skin": "qtFullBodyMorphSkinAvatarPresetCheckBox",
                       "head_morph": "qtHeadMorphAvatarPresetCheckBox"}
# What the window shows when it opens (CC5 5.2, ActorMIXER 1.1): these are checked, the avatar group and its children not.
DEFAULT_ON = {PARTS_FOLDER, *HEAD_PARTS.values(), *BODY_PARTS.values(), PRESETS_GROUP, *SAVE_PRESETS.values()}
DEFAULT_OFF = {AVATAR_GROUP, *SAVE_AVATAR_PRESETS.values()}


class _Widget:
    """A QWidget: objectName, enabled, visible."""

    def __init__(self, name=""):
        self._name = name
        self.enabled = True
        self.visible = True

    def objectName(self):
        return self._name

    def isEnabled(self):
        return self.enabled

    def isVisible(self):
        return self.visible


class _Checkable(_Widget):
    """What a check box and a group box have in common. log collects the objectName of every setChecked call."""

    def __init__(self, name, checked, log):
        super().__init__(name)
        self.checked = checked
        self._log = log

    def isChecked(self):
        return self.checked

    def setChecked(self, value):
        self._log.append(self._name)
        self.checked = bool(value)


class _CheckBox(_Checkable):
    pass


class _GroupBox(_Checkable):
    """A QGroupBox; setChecked does nothing when it is not checkable, as in Qt."""

    def __init__(self, name, checked, log, checkable=True):
        super().__init__(name, checked, log)
        self.checkable = checkable

    def setChecked(self, value):
        self._log.append(self._name)
        if self.checkable:
            self.checked = bool(value)


class _LineEdit(_Widget):
    def __init__(self, name, on_text=None):
        super().__init__(name)
        self.value = ""
        self._on_text = on_text

    def setText(self, text):
        self.value = text
        if self._on_text:
            self._on_text(text)

    def text(self):
        return self.value


class _Button(_Widget):
    def __init__(self, name, on_click=None):
        super().__init__(name)
        self.clicked = 0
        self.on_click = on_click

    def click(self):
        if not self.enabled:          # Qt: click() on a disabled button does nothing
            return
        self.clicked += 1
        if self.on_click:
            self.on_click()


class _MessageBox(_Widget):
    """A visible QMessageBox, as QApplication.allWidgets() lists it (the trial box, or CC5's overwrite question)."""

    def __init__(self):
        super().__init__("")
        self.buttons = {label: _Button(label) for label in ("OK", "Yes", "No")}

    def button(self, _which):
        return self.buttons["OK"]

    def findChild(self, _cls, name=""):
        return self.buttons.get(name)


class _Window(_Widget):
    """The Create Mixer Assets window: a QWidget with its controls by objectName."""

    def __init__(self):
        super().__init__("CreateMixerSliderDlg")
        self.visible = False
        self.controls = {}
        self.closed = 0

    def add(self, control):
        self.controls[control.objectName()] = control
        return control

    def findChild(self, cls, name):
        control = self.controls.get(name)
        return control if isinstance(control, cls) else None

    def close(self):
        self.closed += 1
        self.visible = False


def mixer_11_window(log, without=()):
    """ActorMIXER 1.1's window with the controls the live CC5 5.2 shows, each one the opposite of what the window opens
    with, so a test sees every control being set. `without` leaves controls out: an ActorMIXER with other controls."""
    window = _Window()
    create = _Button(CREATE)
    create.enabled = False            # live: disabled until a name is typed
    window.add(_LineEdit(NAME, on_text=lambda text: setattr(create, "enabled", bool(text))))
    window.add(_LineEdit(PATH))
    window.add(_GroupBox(PART_GROUP, True, log, checkable=False))
    for name in DEFAULT_ON:
        window.add(_GroupBox(name, False, log) if name == PRESETS_GROUP else _CheckBox(name, False, log))
    for name in DEFAULT_OFF:
        window.add(_GroupBox(name, True, log) if name == AVATAR_GROUP else _CheckBox(name, True, log))
    window.add(create)
    window.add(_Button(CANCEL, on_click=window.close))
    for name in without:
        del window.controls[name]
    return window


class _Action:
    """A QAction: its objectName, the submenu it opens, and what triggering it does."""

    def __init__(self, name="", menu=None, on_trigger=None):
        self._name, self._menu, self._on_trigger = name, menu, on_trigger
        self.triggered = 0

    def objectName(self):
        return self._name

    def menu(self):
        return self._menu

    def trigger(self):
        self.triggered += 1
        if self._on_trigger:
            self._on_trigger()


class _Menu:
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
    """Stands in for QtWidgets.QMainWindow, which shiboken2.wrapInstance is told to wrap CC5's main window as."""


class _World:
    """CC5's Qt as the driver reaches it: the menu with the Create Mixer Assets command, QApplication and its widgets.

    shows_after: 0 = triggering the command shows the window (live); n = the nth QApplication.processEvents() does;
    None = it never shows."""

    def __init__(self, window, shows_after=0, has_command=True):
        self.window = window
        self.shows_after = shows_after
        self.widgets = []              # QApplication.allWidgets()
        self.pumps = 0                 # QApplication.processEvents() calls
        self.timer_calls = []          # QTimer.singleShot calls: recorded, never run
        self.missing_qt_names = []     # names asked of PySide2.QtWidgets that this fake does not define
        self.wrapped = []
        self.command = _Action("qtCreateMixerSliderAction", on_trigger=self._opened_by_command)
        commands = [self.command] if has_command else []
        plugins = _Menu(_Action("qtAboutAction"), _Action("menuActorMixer", menu=_Menu(*commands)))
        self.main_window = _MainWindow(_Menu(_Action("menuFile", menu=_Menu(_Action("qtOpenAction"))),
                                             _Action("menuPlugins", menu=plugins)))

    def _opened_by_command(self):
        if self.shows_after == 0:
            self.show()

    def pump(self):
        self.pumps += 1
        if self.shows_after == self.pumps:
            self.show()

    def show(self):
        self.window.visible = True
        if self.window not in self.widgets:
            self.widgets.append(self.window)

    def modules(self):
        widgets = types.ModuleType("PySide2.QtWidgets")
        app = types.SimpleNamespace(allWidgets=lambda: list(self.widgets))
        widgets.QApplication = types.SimpleNamespace(instance=lambda: app, processEvents=self.pump)
        widgets.QMainWindow = _QMainWindow
        widgets.QCheckBox, widgets.QGroupBox = _CheckBox, _GroupBox
        widgets.QLineEdit, widgets.QPushButton = _LineEdit, _Button

        def unknown(name):             # PEP 562: reached only for a name this fake does not define
            if not name.startswith("__"):
                self.missing_qt_names.append(name)
            raise AttributeError(name)

        widgets.__getattr__ = unknown
        core = types.ModuleType("PySide2.QtCore")
        core.QTimer = types.SimpleNamespace(singleShot=lambda *args: self.timer_calls.append(args))
        package = types.ModuleType("PySide2")
        package.QtWidgets, package.QtCore = widgets, core
        shiboken = types.ModuleType("shiboken2")
        shiboken.wrapInstance = lambda address, cls: self.wrapped.append((address, cls)) or self.main_window
        return {"PySide2": package, "PySide2.QtWidgets": widgets, "PySide2.QtCore": core, "shiboken2": shiboken}


class MixerTestCase(unittest.TestCase):
    def setUp(self):
        self.rl = _support.install_fake_rlpy()
        self.rl.RUi.GetMainWindow.return_value = 4242        # the main window's address, as RLPy gives it
        self.rl.RApplication.GetProductVersion.return_value = [5, 20, 2228]
        self.rl.RGlobal.IsTrialContentMode.return_value = False
        avatar = mock.MagicMock()
        avatar.GetName.return_value = "Camila"
        self.rl.RScene.GetAvatars.return_value = [avatar]
        self.custom = tempfile.mkdtemp(prefix="cc5-mixer-")
        self.addCleanup(shutil.rmtree, self.custom, ignore_errors=True)
        self.rl.RApplication.GetCustomDataPath.return_value = self.custom
        self.api = _support.fresh_import("cc5_api")
        self.api.remember_cc5_version()
        pause = mock.patch.object(self.api._time, "sleep")   # the pause between two looks for a window that is late
        pause.start()
        self.addCleanup(pause.stop)
        self.log = []                  # the objectName of every setChecked call, in order
        self._qt = None
        self.addCleanup(self._close_qt)
        self.open_cc5()

    def _close_qt(self):
        if self._qt is not None:
            self._qt.stop()
            self._qt = None

    def open_cc5(self, window=None, **world_options):
        """CC5's Qt with this window (ActorMIXER 1.1's, by default) behind the Create Mixer Assets command."""
        self._close_qt()
        self.window = window or mixer_11_window(self.log)
        self.world = _World(self.window, **world_options)
        self._qt = mock.patch.dict(sys.modules, self.world.modules())
        self._qt.start()
        return self.world

    def control(self, name):
        return self.window.controls[name]

    def create(self, params=None):
        """create_actor_mixer's result. An error it gives must not read like a CC5 dialog to a recipe or a batch."""
        result = self.api.create_actor_mixer(dict(params or {}))
        self.assertFalse(str(result.get("error", "")).startswith(BLOCKED_PREFIXES), result)
        return result

    def write(self, relative, text="x", mtime=None):
        """A file under the Custom data path; its path as the driver reports it (forward slashes)."""
        path = os.path.join(self.custom, *relative.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as handle:
            handle.write(text)
        if mtime is not None:
            os.utime(path, (mtime, mtime))
        return path.replace("\\", "/")

    def failure(self, error, dry_run, **extra):
        return {"success": False, "error": error, "created": False, "dry_run": dry_run, **extra}


class RefusalsTest(MixerTestCase):
    def test_the_refusal_is_a_one_line_literal(self):
        self.assertEqual(self.api.MIXER_NEEDS_11, MIXER_NEEDS_11)
        # TypeScript compares it by regex, so it stays on one line in the source.
        with open(os.path.join(_support.PLUGIN_DIR, "cc5_api.py"), encoding="utf-8") as source:
            self.assertIn(f'\nMIXER_NEEDS_11 = "{MIXER_NEEDS_11}"\n', source.read())

    def test_refuses_before_cc5_52(self):
        # CC5 5.2 comes first: before the trial check, and before any Qt call.
        self.rl.RGlobal.IsTrialContentMode.return_value = True
        get_version = self.rl.RApplication.GetProductVersion
        for label in ("5.13", "no readable version"):
            with self.subTest(label):
                self.api._cc5_version_info = None
                if label == "5.13":
                    get_version.side_effect, get_version.return_value = None, [5, 13, 2031]
                else:
                    get_version.side_effect = RuntimeError("SWIG")
                self.api.remember_cc5_version()
                for confirm in (False, True):
                    self.assertEqual(self.create({"confirm_create": confirm}),
                                     self.failure(MIXER_NEEDS_11, not confirm))
        self.rl.RUi.GetMainWindow.assert_not_called()
        self.assertEqual((self.world.wrapped, self.world.command.triggered, self.world.pumps), ([], 0, 0))

    def test_refuses_actor_mixer_10(self):
        # ActorMIXER 1.0 on CC5 5.2 has a window without the 1.1 controls. It is cancelled and nothing in it is touched.
        for lacking in ((BODY_SHAPE,), (AVATAR_GROUP,), (BODY_SHAPE, AVATAR_GROUP)):
            with self.subTest(lacking=lacking):
                self.log.clear()
                self.open_cc5(mixer_11_window(self.log, without=lacking))
                self.assertEqual(self.create({"confirm_create": True}), self.failure(MIXER_NEEDS_11, False))
                self.assertEqual((self.control(CANCEL).clicked, self.control(CREATE).clicked), (1, 0))
                self.assertFalse(self.window.visible)
                self.assertEqual((self.control(NAME).value, self.log), ("", []))

    def test_trial_content_keeps_its_refusal_and_opens_nothing(self):
        self.rl.RGlobal.IsTrialContentMode.return_value = True
        self.assertEqual(self.create({"confirm_create": True}),
                         self.failure(TRIAL_REFUSAL, False, trial_content=True))
        self.assertEqual((self.world.wrapped, self.world.command.triggered), ([], 0))

    def test_cc5_without_a_main_window_or_without_the_command(self):
        self.rl.RUi.GetMainWindow.return_value = 0
        self.assertEqual(self.create({"confirm_create": True}), self.failure(
            "Could not resolve CC5 main window (RUi.GetMainWindow / shiboken2)", False))
        self.rl.RUi.GetMainWindow.return_value = 4242
        self.open_cc5(has_command=False)
        self.assertEqual(self.create({"confirm_create": True}), self.failure(
            "Could not find 'qtCreateMixerSliderAction' (ActorMIXER PRO required)", False))
        self.assertEqual(self.world.pumps, 0)

    def test_only_a_json_true_opens_the_create_gate(self):
        for value in ("yes", 1, "false", None):
            with self.subTest(confirm_create=value):
                self.open_cc5()
                result = self.create({"confirm_create": value})
                self.assertEqual((result["success"], result["dry_run"], self.control(CREATE).clicked), (True, True, 0))


class WindowTest(MixerTestCase):
    def test_waits_for_a_late_window_in_up_to_20_rounds_of_the_event_loop(self):
        self.open_cc5(shows_after=3)
        self.assertTrue(self.create()["success"])
        self.assertEqual((self.world.command.triggered, self.world.pumps), (1, 3))

    def test_a_window_that_never_opens(self):
        self.open_cc5(shows_after=None)
        self.assertEqual(self.create({"confirm_create": True}),
                         self.failure("Create Mixer Assets did not open.", False))
        self.assertEqual((self.world.command.triggered, self.world.pumps), (1, 20))
        self.assertEqual(self.world.timer_calls, [])

    def test_a_window_that_is_there_at_once_needs_no_event_loop(self):
        self.assertTrue(self.create()["success"])
        self.assertEqual(self.world.pumps, 0)

    def test_a_window_the_user_already_has_open_is_left_alone(self):
        # The window is not modal, so neither the queue guard nor get_cc5_dialog sees it. One that is open before the call
        # is the user's, opened by hand in CC5: nothing is triggered, set or clicked in it, not even by a dry run.
        for confirm in (False, True):
            with self.subTest(confirm_create=confirm):
                self.log.clear()
                self.open_cc5()
                self.world.show()
                self.control(NAME).setText("Users_Own_Name")
                self.assertEqual(self.create({"confirm_create": confirm}), self.failure(ALREADY_OPEN, not confirm))
                self.assertEqual((self.world.command.triggered, self.world.pumps), (0, 0))
                self.assertEqual((self.control(CANCEL).clicked, self.control(CREATE).clicked), (0, 0))
                self.assertEqual((self.window.visible, self.window.closed), (True, 0))
                self.assertEqual((self.control(NAME).value, self.log), ("Users_Own_Name", []))
        self.assertEqual(os.listdir(self.custom), [])

    def test_a_window_closed_before_the_call_is_not_open(self):
        # Qt keeps a closed window among QApplication.allWidgets(): only a visible one is open.
        self.assertTrue(self.create()["success"])               # a dry run cancels the window, which hides it
        self.assertEqual((self.window in self.world.widgets, self.window.visible), (True, False))
        again = self.create()
        self.assertTrue(again["success"], again)
        self.assertEqual(self.world.command.triggered, 2)


class DryRunTest(MixerTestCase):
    def test_dry_run_sets_the_1_1_defaults_and_cancels(self):
        result = self.create({"confirm_create": False})
        for name in DEFAULT_ON:
            self.assertTrue(self.control(name).checked, name)
        for name in DEFAULT_OFF:
            self.assertFalse(self.control(name).checked, name)
        self.assertEqual(self.control(NAME).value, "Camila")          # the open avatar's name
        self.assertEqual(self.control(PATH).value, "")                # not asked for: left alone
        self.assertNotIn(PART_GROUP, self.log)                        # not checkable, always on: never set
        # A group box is set before its children.
        self.assertLess(self.log.index(AVATAR_GROUP), min(self.log.index(n) for n in SAVE_AVATAR_PRESETS.values()))
        self.assertLess(self.log.index(PRESETS_GROUP), min(self.log.index(n) for n in SAVE_PRESETS.values()))
        # Cancel, not Create, and the window is closed.
        self.assertEqual((self.control(CANCEL).clicked, self.control(CREATE).clicked), (1, 0))
        self.assertFalse(self.window.visible)
        self.assertEqual(set(result), {"success", "dry_run", "created", "morph_name", "settings", "notes"})
        self.assertEqual((result["success"], result["dry_run"], result["created"]), (True, True, False))
        self.assertEqual((result["morph_name"], result["notes"]), ("Camila", []))
        # The settings name each option as the tool's parameters do: 1 name, the parts folder, 7 + 2 + 6 + 6 boxes.
        self.assertEqual(len(result["settings"]), 23)
        for line in ("morph_name: Camila", "use_parts_folder: true", "head_parts.head_shape: true",
                     "body_parts.body_shape: true", "body_parts.body_ratio: true", "save_presets.enabled: true",
                     "save_presets.body_parts: true", "save_avatar_presets.enabled: false",
                     "save_avatar_presets.head_morph: false"):
            self.assertIn(line, result["settings"])
        # It all ran before the reply, and a dry run writes nothing.
        self.assertEqual((self.world.timer_calls, self.world.command.triggered), ([], 1))
        self.assertEqual(os.listdir(self.custom), [])

    def test_explicit_options_are_set_on_the_controls(self):
        result = self.create({
            "morph_name": "  Ranger 01 ", "slider_path": "Characters/Ranger", "use_parts_folder": False,
            "head_parts": {"eyes": False, "nose": False}, "body_parts": {"body_ratio": False},
            "save_presets": {"enabled": False, "head": False},
            "save_avatar_presets": {"enabled": True, "head_morph": True, "full_body_morph_skin": True}})
        off = {PARTS_FOLDER, HEAD_PARTS["eyes"], HEAD_PARTS["nose"], BODY_PARTS["body_ratio"], PRESETS_GROUP,
               SAVE_PRESETS["head"]}
        avatar_on = {AVATAR_GROUP, SAVE_AVATAR_PRESETS["head_morph"], SAVE_AVATAR_PRESETS["full_body_morph_skin"]}
        for name in DEFAULT_ON | DEFAULT_OFF:
            self.assertEqual(self.control(name).checked, name in (DEFAULT_ON - off) | avatar_on, name)
        self.assertEqual((self.control(NAME).value, self.control(PATH).value), ("Ranger 01", "Characters/Ranger"))
        self.assertEqual(result["morph_name"], "Ranger 01")
        self.assertEqual(len(result["settings"]), 24)
        for line in ("morph_name: Ranger 01", "slider_path: Characters/Ranger", "use_parts_folder: false",
                     "head_parts.eyes: false", "save_presets.enabled: false", "save_avatar_presets.head_morph: true"):
            self.assertIn(line, result["settings"])

    def test_null_options_mean_the_default(self):
        self.create({"use_parts_folder": None, "head_parts": {"eyes": None}, "save_presets": None})
        self.assertTrue(self.control(PARTS_FOLDER).checked)
        self.assertTrue(self.control(HEAD_PARTS["eyes"]).checked)
        self.assertTrue(self.control(PRESETS_GROUP).checked)

    def test_old_body_and_torso_names_map_with_a_note(self):
        # ActorMIXER 1.0's two body options keep working for one release: body is Body Ratio, torso is Body Shape.
        result = self.create({"body_parts": {"body": False, "torso": True}})
        self.assertFalse(self.control(BODY_PARTS["body_ratio"]).checked)
        self.assertTrue(self.control(BODY_PARTS["body_shape"]).checked)
        self.assertEqual(result["notes"], ["body_parts.body is now body_parts.body_ratio (ActorMIXER 1.1)",
                                           "body_parts.torso is now body_parts.body_shape (ActorMIXER 1.1)"])
        self.assertIn("body_parts.body_ratio: false", result["settings"])
        self.assertIn("body_parts.body_shape: true", result["settings"])
        self.assertEqual(len(result["settings"]), 23)               # the old names add no setting of their own

    def test_a_new_body_name_wins_over_its_old_one(self):
        result = self.create({"body_parts": {"body": False, "body_ratio": True, "torso": False, "body_shape": True}})
        self.assertTrue(self.control(BODY_PARTS["body_ratio"]).checked)
        self.assertTrue(self.control(BODY_PARTS["body_shape"]).checked)
        self.assertEqual(len(result["notes"]), 2)

    def test_new_body_names_add_no_note(self):
        self.assertEqual(self.create({"body_parts": {"body_shape": False}})["notes"], [])

    def test_save_avatar_presets_gets_a_note_that_its_files_are_not_listed(self):
        # Where Save Avatar Presets writes was not checked live (Task 18 left the group off), and a create lists only
        # what changed in ActorMIXER/ and Actor/Avatar Control/: a dry run says so before the create, and the create too.
        dry = self.create({"save_avatar_presets": {"enabled": True, "full_body_morph": True}})
        self.assertEqual(dry["notes"], [AVATAR_PRESETS_NOTE])
        self.open_cc5()
        self.control(CREATE).on_click = lambda: (self.write("ActorMIXER/Body/Camila_Body.ccMixerPreset"),
                                                 self.window.close())
        created = self.create({"confirm_create": True, "save_avatar_presets": {"enabled": True}})
        self.assertEqual((created["created"], created["notes"]), (True, [AVATAR_PRESETS_NOTE]))
        # Off, as the window opens, the group writes nothing: no note.
        for off in (None, {"enabled": False, "head_morph": True}, {"head_morph": True}, {"enabled": None}):
            with self.subTest(save_avatar_presets=off):
                self.open_cc5()
                self.assertEqual(self.create({"save_avatar_presets": off})["notes"], [])

    def test_missing_control_cancels_and_fails(self):
        for lacking, confirm in ((HEAD_PARTS["ears"], False), (SAVE_AVATAR_PRESETS["head_morph"], True),
                                 (SAVE_PRESETS["body_parts"], False), (PARTS_FOLDER, True), (NAME, True),
                                 (CREATE, True)):
            with self.subTest(lacking=lacking, confirm_create=confirm):
                self.log.clear()
                self.open_cc5(mixer_11_window(self.log, without=(lacking,)))
                self.assertEqual(self.create({"confirm_create": confirm}), self.failure(
                    f"Create Mixer Assets has no {lacking}: nothing was created.", not confirm))
                self.assertEqual(self.control(CANCEL).clicked, 1)
                self.assertFalse(self.window.visible)
                self.assertEqual(self.log, [])              # every control is found before any is set
                if CREATE in self.window.controls:
                    self.assertEqual(self.control(CREATE).clicked, 0)

    def test_a_dry_run_does_not_need_the_create_button(self):
        self.open_cc5(mixer_11_window(self.log, without=(CREATE,)))
        self.assertTrue(self.create({"confirm_create": False})["success"])

    def test_a_cancel_button_that_is_missing_closes_the_window_itself(self):
        self.open_cc5(mixer_11_window(self.log, without=(CANCEL,)))
        self.assertTrue(self.create({"confirm_create": False})["success"])
        self.assertEqual(self.window.closed, 1)

    def test_an_error_while_filling_in_still_closes_the_window(self):
        self.control(HEAD_PARTS["chin"]).setChecked = mock.Mock(side_effect=RuntimeError("deleted"))
        with self.assertRaisesRegex(RuntimeError, "deleted"):
            self.api.create_actor_mixer({"confirm_create": True})
        self.assertEqual(self.control(CANCEL).clicked, 1)
        self.assertEqual(self.control(CREATE).clicked, 0)


class RealCreateTest(MixerTestCase):
    def test_real_create_lists_the_files_written(self):
        old = self.write("ActorMIXER/Body/Old_Body.ccMixerPreset", mtime=time.time() - 3600)
        seen, written = {}, []

        def create_click():            # what Create does: ActorMIXER writes its files, then closes its window
            seen.update(name=self.control(NAME).value, parts_folder=self.control(PARTS_FOLDER).checked)
            written.append(self.write("ActorMIXER/Body/Camila_Body.ccMixerPreset"))
            written.append(self.write("Actor/Avatar Control/2026-10-30-12-00-00_camila_body.ccCustomSlider"))
            self.write("Actor/Character/Elsewhere.ccCustom")      # not one of the two folders
            self.window.close()

        self.control(CREATE).on_click = create_click
        result = self.create({"confirm_create": True})
        self.assertEqual(result, {"success": True, "created": True, "morph_name": "Camila",
                                  "files_written": sorted(written), "dry_run": False, "notes": []})
        self.assertNotIn(old, result["files_written"])
        self.assertEqual(seen, {"name": "Camila", "parts_folder": True})        # all set before Create was clicked
        self.assertEqual((self.control(CREATE).clicked, self.control(CANCEL).clicked), (1, 0))
        self.assertEqual((self.world.timer_calls, self.world.command.triggered), ([], 1))

    def test_overwrite_rewrites_show_as_written(self):
        hour_ago = time.time() - 3600
        body = self.write("ActorMIXER/Body/Camila_Body.ccMixerPreset", "same size", hour_ago)
        slider = self.write("Actor/Avatar Control/2026-10-30-11-00-00_camila_body.ccCustomSlider", "same size", hour_ago)
        self.write("ActorMIXER/Head/Camila_Head.ccMixerPreset", "untouched", hour_ago)

        def answered_yes():            # CC5 asked, the user said Yes: the same files again, same size, a newer time
            self.write("ActorMIXER/Body/Camila_Body.ccMixerPreset", "same size")
            self.write("Actor/Avatar Control/2026-10-30-11-00-00_camila_body.ccCustomSlider", "same size")
            self.window.close()

        self.control(CREATE).on_click = answered_yes
        result = self.create({"confirm_create": True})
        self.assertEqual(result["files_written"], sorted([body, slider]))
        self.assertTrue(result["created"])

    def test_overwrite_no_lists_only_the_new_set(self):
        hour_ago = time.time() - 3600
        self.write("ActorMIXER/Body/Camila_Body.ccMixerPreset", "first set", hour_ago)
        added = []

        def answered_no():             # No is not a cancel: the new set is saved as <name>_0
            added.append(self.write("ActorMIXER/Body/Camila_0_Body.ccMixerPreset", "second set"))
            self.window.close()

        self.control(CREATE).on_click = answered_no
        self.assertEqual(self.create({"confirm_create": True})["files_written"], added)

    def test_a_create_that_wrote_nothing_says_where_it_looked(self):
        self.rl.RApplication.GetCustomDataPath.side_effect = RuntimeError("SWIG")      # so: the fallback folders
        self.control(CREATE).on_click = self.window.close
        # The fallback folders are real paths on a machine with CC5: they are not read here.
        with mock.patch.object(self.api.os, "walk", side_effect=lambda folder: iter(())):
            result = self.create({"confirm_create": True})
        self.assertEqual(result, {
            "success": True, "created": False, "morph_name": "Camila", "files_written": [], "dry_run": False,
            "notes": [FALLBACK_NOTE, f"Create returned, but no file appeared or changed in {FALLBACK_ROOT}/ActorMIXER "
                                     f"or {FALLBACK_ROOT}/Actor/Avatar Control."]})

    def test_a_window_still_open_after_create_is_noted(self):
        self.control(CREATE).on_click = lambda: self.write("ActorMIXER/Body/Camila_Body.ccMixerPreset")
        result = self.create({"confirm_create": True})
        self.assertTrue(result["created"])
        self.assertEqual(result["notes"], [STILL_OPEN_NOTE])

    def test_create_disabled_is_a_failure(self):
        self.rl.RScene.GetAvatars.return_value = []         # no avatar to name the morph after, and none given
        self.assertEqual(self.create({"confirm_create": True}),
                         self.failure("Create stayed disabled (CC5 needs a Morph Name).", False))
        self.assertEqual((self.control(CREATE).clicked, self.control(CANCEL).clicked), (0, 1))
        self.assertFalse(self.window.visible)
        self.assertEqual(os.listdir(self.custom), [])

    def test_never_touches_a_message_box(self):
        # The old driver clicked OK on any visible QMessageBox. CC5's questions are the user's: the dialog lane reports
        # one as the job's question and the user picks. A dry run, a create and a refusal alike leave them alone.
        box, missing = _MessageBox(), []
        for params, trial in (({"confirm_create": False}, False), ({"confirm_create": True}, False),
                              ({"confirm_create": True}, True)):
            self.rl.RGlobal.IsTrialContentMode.return_value = trial
            self.open_cc5()
            self.world.widgets.append(box)
            self.create(params)
            missing += self.world.missing_qt_names
        self.assertEqual([button.clicked for button in box.buttons.values()], [0, 0, 0])
        self.assertEqual(missing, [])                                       # QMessageBox is never even looked up

    def test_a_real_create_clears_the_morph_caches_and_a_dry_run_does_not(self):
        self.api._morph_id_cache[1] = {"a"}
        self.create({"confirm_create": False})
        self.assertEqual(self.api._morph_id_cache, {1: {"a"}})
        self.open_cc5()
        self.control(CREATE).on_click = self.window.close
        self.create({"confirm_create": True})
        self.assertEqual(self.api._morph_id_cache, {})


class OutputFoldersTest(MixerTestCase):
    def test_the_folders_are_under_cc5s_custom_data_path(self):
        self.rl.RApplication.GetCustomDataPath.return_value = "D:\\Custom Data\\"
        self.assertEqual(self.api._mixer_output_folders(),
                         (["D:/Custom Data/ActorMIXER", "D:/Custom Data/Actor/Avatar Control"], []))

    def test_without_the_custom_data_path_it_falls_back_with_a_note(self):
        expected = ([f"{FALLBACK_ROOT}/ActorMIXER", f"{FALLBACK_ROOT}/Actor/Avatar Control"], [FALLBACK_NOTE])
        get_path = self.rl.RApplication.GetCustomDataPath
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
                self.assertEqual(self.api._mixer_output_folders(), expected)

    def test_a_snapshot_walks_the_folders_recursively_by_size_and_time(self):
        first = self.write("ActorMIXER/Body/A.ccMixerPreset", "12345", 1_000_000_000)
        second = self.write("Actor/Avatar Control/B.ccCustomSlider", "123", 1_000_000_001)
        folders = [os.path.join(self.custom, "ActorMIXER"), os.path.join(self.custom, "Actor", "Avatar Control"),
                   os.path.join(self.custom, "Missing")]
        self.assertEqual(self.api._mixer_snapshot(folders),
                         {first: (5, 1_000_000_000 * 10 ** 9), second: (3, 1_000_000_001 * 10 ** 9)})


class MixerBridgeTablesTest(unittest.TestCase):
    """The bridge runs create_actor_mixer as a job (/jobs/start): no route of its own, and no polling action."""

    def setUp(self):
        _support.install_fake_rlpy()
        self.srv = _support.fresh_import("server")

    def check_tables(self):
        srv = self.srv
        self.assertIn("create_actor_mixer", srv.ACTION_MAP)
        self.assertEqual(srv.REQUIRED_PARAMS["create_actor_mixer"], ["confirm_create"])
        self.assertNotIn("create_actor_mixer", srv.JOB_FORBIDDEN)
        self.assertNotIn("get_mixer_status", srv.ACTION_MAP)
        self.assertNotIn("get_mixer_status", srv.MODAL_SAFE_ACTIONS)
        self.assertNotIn("/actor_mixer/create", srv.POST_ROUTES)
        self.assertNotIn("/actor_mixer/status", srv.GET_ROUTES)
        self.assertFalse(hasattr(srv.cc5_api, "get_mixer_status"))

    def test_server_tables(self):
        self.check_tables()

    def test_a_reload_puts_none_of_the_removed_entries_back(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.srv.cc5_api._auto_patch_server()
        self.check_tables()

    def test_a_job_can_be_started_and_needs_confirm_create(self):
        self.assertEqual(self.srv._start_job("create_actor_mixer", {"confirm_create": False})[0], 200)
        status, body = self.srv._start_job("create_actor_mixer", {})
        self.assertEqual(status, 400)
        self.assertIn("confirm_create", body["error"])


if __name__ == "__main__":
    unittest.main()
