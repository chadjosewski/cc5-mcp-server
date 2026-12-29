from __future__ import annotations

import ast
import contextlib
import glob
import io
import os
import re
import sys
import types
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SCRIPTS = os.path.join(ROOT, "scripts")
RECOVERY_GUIDANCE = ('If CC5 shows "Unsaved project data found", answer it yourself: '
                     'OK restores the auto-saved changes, Cancel discards them.')
# Windows PowerShell 5.1 (powershell.exe, which runs these scripts) also calls Invoke-WebRequest iwr, curl and wget;
# curl.exe is curl itself.
WEB_REQUEST = re.compile(r"(?<![\w$.-])(?:Invoke-WebRequest|iwr|curl|wget)(?![\w.-])", re.IGNORECASE)
USE_BASIC_PARSING = re.compile(r"(?<![\w-])-UseBasicParsing\b", re.IGNORECASE)
# What PowerShell does not run: block comments and here-strings (blanked first, keeping the line breaks), then on each
# line quoted text and a comment (a '#' that starts a word).
NOT_RUN_BLOCKS = re.compile(r"""<#.*?#>|@(["'])[ \t]*\r?\n.*?\r?\n\1@""", re.DOTALL)
NOT_RUN_ON_LINE = re.compile(r"""'[^']*'?|"(?:`.|[^"`])*"?|(?<![^\s;({|])#.*""")


def read(name: str) -> str:
    with open(os.path.join(SCRIPTS, name), encoding="utf-8") as f:
        return f.read()


def ps_statements(text: str) -> list[tuple[int, str]]:
    """(first line, code) for each statement of a PowerShell script: what PowerShell does not run is blanked out, and
    a line ending in a backtick is joined to the next one. A word found in the code is one the script runs."""
    text = NOT_RUN_BLOCKS.sub(lambda m: re.sub(r"[^\r\n]", " ", m.group()), text)
    statements, parts, start = [], [], 0
    for number, line in enumerate(text.split("\n"), 1):
        code = NOT_RUN_ON_LINE.sub(lambda m: " " * len(m.group()), line.rstrip("\r"))
        if not parts:
            start = number
        if code.endswith("`"):
            parts.append(code[:-1])
            continue
        parts.append(code)
        statements.append((start, " ".join(parts)))
        parts = []
    if parts:
        statements.append((start, " ".join(parts)))
    return statements


def web_requests_without_basic_parsing(text: str) -> list[tuple[int, str]]:
    """(line, code) of each statement that calls Invoke-WebRequest, by any of its names, without -UseBasicParsing."""
    return [(line, code.strip()) for line, code in ps_statements(text)
            if WEB_REQUEST.search(code) and not USE_BASIC_PARSING.search(code)]


def posted_routes(statements: list[ast.stmt]) -> set[str]:
    """The bridge routes these statements of live_smoke_test.py POST to with call("POST", "<route>", ...)."""
    routes = set()
    for statement in statements:
        for node in ast.walk(statement):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "call"
                    and len(node.args) >= 2 and all(isinstance(arg, ast.Constant) for arg in node.args[:2])
                    and node.args[0].value == "POST"):
                routes.add(node.args[1].value)
    return routes


def function_named(tree: ast.Module, name: str) -> ast.FunctionDef:
    """The top-level function `name` of a parsed live_smoke_test.py."""
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError(f"live_smoke_test.py has no function {name}()")


def source_of(text: str, node: ast.AST) -> str:
    """The source text of `node` in `text` (the text the tree was parsed from), or "" for a node without a position."""
    return ast.get_source_segment(text, node) or ""


def strings_in(node: ast.AST) -> set[str]:
    """Every string constant in the code under `node`, the literal pieces of its f-strings too; not its docstring."""
    prose = {id(n.value) for n in ast.walk(node) if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)}
    return {n.value for n in ast.walk(node)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in prose}


def assigned(nodes: list[ast.AST], name: str) -> list[ast.Assign]:
    """The assignments among `nodes` that set the variable `name`, also inside `a, b = ...`."""
    return [n for n in nodes if isinstance(n, ast.Assign)
            and any(isinstance(sub, ast.Name) and sub.id == name for target in n.targets for sub in ast.walk(target))]


class RestartScriptsTest(unittest.TestCase):
    """The scripts are never run here: they start and stop the real Character Creator 5."""

    def test_no_script_sends_keys_or_clicks_to_cc5(self):
        # Keys sent to CC5 answer its "Unsaved project data found" question for the user (Enter = OK restores,
        # Escape = Cancel discards). The plugin's Export Head helper (cc5-plugin) is upstream and not scanned.
        scripts = glob.glob(os.path.join(SCRIPTS, "**", "*.ps1"), recursive=True)
        self.assertTrue(scripts)
        for path in scripts:
            with open(path, encoding="utf-8") as f:
                text = f.read()
            for api in ("SendKeys", "SetForegroundWindow", "keybd_event", "SendInput"):
                with self.subTest(script=os.path.relpath(path, ROOT), api=api):
                    self.assertNotRegex(text, re.compile(re.escape(api), re.IGNORECASE))

    def test_every_invoke_webrequest_passes_usebasicparsing(self):
        # F-93: in Windows PowerShell 5.1, Invoke-WebRequest without -UseBasicParsing threw on every answer, and the
        # wait loop's empty catch hid it: every launch waited the whole limit and said the bridge had not answered,
        # while it had been up after about 70 s. Invoke-RestMethod (launch_cc5_for_test.ps1) was not affected.
        scripts = glob.glob(os.path.join(SCRIPTS, "**", "*.ps1"), recursive=True)
        self.assertTrue(scripts)
        for path in scripts:
            with open(path, encoding="utf-8-sig") as f:
                calls = web_requests_without_basic_parsing(f.read())
            with self.subTest(script=os.path.relpath(path, ROOT)):
                self.assertEqual(calls, [], "add -UseBasicParsing (F-93), or call curl.exe for curl itself")

    def test_restart_does_not_kill_cc5_without_force(self):
        text = read("cc5-restart.ps1")
        self.assertIn("[switch]$Force", text)
        refusal_at = text.index("if (-not $Force)")
        refusal = text[refusal_at:text.index("}", refusal_at)]
        self.assertIn("close CC5 yourself", refusal)
        self.assertIn("exit 1", refusal)
        self.assertLess(refusal_at, text.index("Stop-Process"))
        self.assertIn("Unsaved work is lost", text[refusal_at:text.index("Stop-Process")])

    def test_restart_tells_the_user_to_answer_the_recovery_prompt_when_asked_to(self):
        text = read("cc5-restart.ps1")
        self.assertIn(RECOVERY_GUIDANCE, text)
        self.assertIn('if ($RecoveryAnswer -eq "ask")', text)

    def test_restart_has_the_plugin_answer_the_recovery_prompt_by_default(self):
        # Chad, 2026-10-05 (F-52): when Claude launches CC5, "Unsaved project data found" is answered Cancel.
        text = read("cc5-restart.ps1")
        self.assertIn('[ValidateSet("cancel", "ok", "ask")]', text)
        self.assertIn('[string]$RecoveryAnswer = "cancel"', text)
        self.assertLess(text.index("$env:CC5_RECOVERY_ANSWER = $RecoveryAnswer"), text.index("Start-Process $cc5Path"))

    def test_force_leaves_the_recovery_prompt_to_the_user_unless_told_otherwise(self):
        # -Force kills CC5: the recovery prompt is then the only way back to that work (review of F-52).
        text = read("cc5-restart.ps1")
        self.assertIn('if ($Force -and -not $PSBoundParameters.ContainsKey("RecoveryAnswer")) {', text)
        self.assertLess(text.index('$RecoveryAnswer = "ask"'), text.index("Start-Process $cc5Path"))

    def test_restart_timeout_points_at_the_cc5_window_not_at_a_slow_start(self):
        # Review of F-93: no live start took over two minutes (they took up to about 70 s), so a bridge silent after
        # 240 s is no slow start: the message names what to check in the CC5 window.
        for name in ("cc5-restart.ps1", "launch_cc5_for_test.ps1"):
            with self.subTest(script=name):
                self.assertNotIn("over two minutes", read(name))
        text = read("cc5-restart.ps1")
        timeout = text[text.index("if (-not $up)"):]
        self.assertNotIn("may still be starting", timeout)
        self.assertIn('"[CC5] The bridge did not answer within $BridgeWaitSeconds s (live starts took up to about '
                      '70 s)."', timeout)
        self.assertIn('"[CC5] Check the CC5 window (the 3D Creator / AI Studio chooser, a startup dialog), and check '
                      'the bridge with: curl.exe http://127.0.0.1:5101/health"', timeout)

    def test_restart_measures_the_time_to_the_bridge(self):
        # Live it printed "Bridge up after 34s" and "16s": a count of the 2 s sleeps, which left out one sleep and the
        # time of every health request. A stopwatch started right after the launch measures it.
        text = read("cc5-restart.ps1")
        launch = text.index("Start-Process $cc5Path")
        clock = text.index("$clock = [System.Diagnostics.Stopwatch]::StartNew()")
        between = text[launch:clock].splitlines()[1:]
        self.assertLess(launch, clock)
        self.assertTrue(all(not line.strip() or line.strip().startswith("#") for line in between), between)
        self.assertLess(clock, text.index("for ($i = 0;"))
        self.assertIn('Write-Host "[CC5] Bridge up after $([math]::Floor($clock.Elapsed.TotalSeconds))s"', text)
        self.assertNotIn("$i * 2", text)

    def test_launch_script_does_not_restart_cc5_and_prints_the_guidance(self):
        text = read("launch_cc5_for_test.ps1")
        self.assertNotIn("cc5-restart.ps1", text)
        self.assertIn(RECOVERY_GUIDANCE, text)

    def test_launch_script_measures_the_wait(self):
        # As in cc5-restart.ps1: a wait counted from the 2 s sleeps leaves out the time of each request.
        text = read("launch_cc5_for_test.ps1")
        clock = text.index("$clock = [System.Diagnostics.Stopwatch]::StartNew()")
        self.assertLess(text.index("Start-Process -FilePath $exe"), clock)
        self.assertLess(clock, text.index("for ($i = 0;"))
        self.assertIn("$waited = [math]::Floor($clock.Elapsed.TotalSeconds)", text)
        self.assertIn('"[launch] bridge UP at http://127.0.0.1:5101 after ${waited}s"', text)
        self.assertIn('"[launch] bridge DOWN after ${waited}s - ', text)


class LiveSmokeTestScriptTest(unittest.TestCase):
    """scripts/live_smoke_test.py needs a running CC5, so it is read here, not run."""

    def test_the_light_checks_set_the_light_back(self):
        # Live 2026-10-07 the script left "Key Light - Up" red at multiplier 1: the colour and the multiplier are set
        # back in a finally, so also when a check in between fails.
        tree = ast.parse(read("live_smoke_test.py"))
        tries = [node for node in ast.walk(tree)
                 if isinstance(node, ast.Try) and "/light/color" in posted_routes(node.body)]
        self.assertEqual(len(tries), 1)
        self.assertIn("/light/multiplier", posted_routes(tries[0].body))
        self.assertLessEqual({"/light/color", "/light/multiplier"}, posted_routes(tries[0].finalbody))

    def test_exec_python_is_judged_by_the_bridge_answer(self):
        # Live 2026-10-07 CC5 ran with CC5_DEV_MODE=1 while the script did not, so "exec_python blocked without dev
        # mode" FAILed: CC5's environment decides whether exec_python runs, so the bridge's answer decides the check.
        text = read("live_smoke_test.py")
        self.assertNotIn("exec_python blocked without dev mode", text)
        exec_check = text[text.index('call("POST", "/exec/python"'):text.index("STATUS_TIMES = []")]
        self.assertIn('ok("exec_python (CC5 allows it)", True', exec_check)
        self.assertIn('elif s == 403:\n    ok("exec_python blocked (CC5 runs without dev mode)", True', exec_check)

    def test_output_is_line_buffered(self):
        # A run that stops or hangs must have shown everything before that point, also when stdout is a pipe or a file
        # (Python then writes it out in blocks). A statement of the script, not a mention in a comment.
        text = read("live_smoke_test.py")
        statements = {source_of(text, node.value) for node in ast.parse(text).body if isinstance(node, ast.Expr)}
        self.assertTrue("sys.stdout.reconfigure(line_buffering=True)" in statements,
                        "no module-level sys.stdout.reconfigure(line_buffering=True)")

    def test_job_answers_only_the_fbx_fps_question(self):
        # CC5 5.2 stopped every FBX import tried in its "Import Settings" window (the project frame rate; buttons
        # Convert All and Cancel). The script imports its own export, which has a one-frame take, so that is the one
        # question job() answers: by the action of the waiting job, through the bridge's dialog lane.
        tree = ast.parse(read("live_smoke_test.py"))
        tables = assigned(tree.body, "EXPECTED_QUESTIONS")
        self.assertEqual(len(tables), 1)
        self.assertEqual(ast.literal_eval(tables[0].value), {"import_fbx": ("Convert All", "FBX Import Settings")})
        job = function_named(tree, "job")
        self.assertIn("/dialog/answer", posted_routes([job]))
        self.assertIn("EXPECTED_QUESTIONS", {node.id for node in ast.walk(job) if isinstance(node, ast.Name)})

    def test_job_stops_on_an_unexpected_dialog(self):
        # A job that waits in a CC5 window blocks every command after it (live, the run hung there for 25 minutes). So a
        # window that is not the expected question ends the run: a STOP line, the summary, exit code 2.
        text = read("live_smoke_test.py")
        job = function_named(ast.parse(text), "job")
        strings = strings_in(job)
        self.assertIn("dialog_message", strings)
        self.assertTrue(any("STOP: " in s for s in strings), strings)
        self.assertTrue(any("waits in a CC5 window nobody expected: " in s for s in strings), strings)
        calls = [node for node in ast.walk(job) if isinstance(node, ast.Call)]
        exits = [node.lineno for node in calls if source_of(text, node) == "sys.exit(2)"]
        summaries = [node.lineno for node in calls if source_of(text, node) == "print_summary()"]
        self.assertEqual(len(exits), 1)
        self.assertEqual(len(summaries), 1)
        self.assertLess(summaries[0], exits[0])

    def test_the_summary_is_printed_by_one_function(self):
        # job() prints the PASS / FAIL / SKIP lines when it stops the run, and the end of the script prints them too:
        # one function, so the two cannot drift apart.
        text = read("live_smoke_test.py")
        tree = ast.parse(text)
        lines = [node for node in ast.walk(tree)
                 if isinstance(node, ast.JoinedStr) and "PASS /" in source_of(text, node)]
        self.assertEqual(len(lines), 1)
        self.assertIn(lines[0], list(ast.walk(function_named(tree, "print_summary"))))
        statements = {source_of(text, node.value) for node in tree.body if isinstance(node, ast.Expr)}
        self.assertTrue("print_summary()" in statements, "the end of the script does not call print_summary()")


# CC5 5.2's "Import Settings" window as /jobs/status shows it (the fixture of tests/fbx-question.test.ts), another
# window, and the replies the bridge gives to the click.
FPS_WINDOW = {"title": "Import Settings",
              "text": "FBX Import Settings\nfps\n(Project fps: 60)\nExtreme discrepancies in project and motion file "
                      "fps may cause fractional timing or loss of animation data.\nImport Settings",
              "buttons": ["Convert All", "Cancel"], "text_read": True}
REPLACE_WINDOW = {"title": "Character Creator 5", "text": "The target object layer already exists",
                  "buttons": ["Replace", "Material Only", "Cancel"], "text_read": True}
FPS_MESSAGE = ('CC5 is waiting for an answer to "FBX Import Settings fps (Project fps: 60)". '
               'Buttons: Convert All, Cancel. The command is still running as job 7.')
FPS_ANSWER = {"button": "Convert All", "expect": "FBX Import Settings"}
CLICKED = (200, {"result": {"success": True, "clicked": "Convert All", "dialog": FPS_WINDOW}})
RUNNING = {"job_id": "7", "status": "running"}
FINISHED = {"job_id": "7", "status": "done", "result": {"success": True, "fbx": "LiveTest.fbx"}}


def waiting(dialog: dict = FPS_WINDOW, message: str = FPS_MESSAGE, **more) -> dict:
    """A /jobs/status answer for a job that waits in a CC5 window; `more` adds to it or replaces a field."""
    return {"job_id": "7", "status": "running", "dialog": dialog, "dialog_message": message, **more}


class ScriptedBridge:
    """The bridge as job() sees it: the answers to /jobs/start, /jobs/status and /dialog/answer, and a record of the
    answers job() POSTed."""

    def __init__(self, statuses: list, answer: tuple):
        self.statuses, self.answer = list(statuses), answer  # one /jobs/status answer per poll, the last one for good
        self.posted, self.polls = [], 0

    def call(self, method, path, body=None, timeout=120, headers=None):
        if path == "/jobs/start":
            return 200, {"result": {"job_id": "7"}}
        if path == "/jobs/status":
            self.polls += 1
            status = self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]
            return status if isinstance(status, tuple) else (200, {"result": status})  # a tuple is a raw reply
        if path == "/dialog/answer":
            self.posted.append(body)
            return self.answer
        raise AssertionError(f"job() called {method} {path}")


class FakeClock:
    """time.time(), time.monotonic() and time.sleep() for job(): sleeping moves the clock, so no test waits."""

    def __init__(self):
        self.now = 0.0

    def time(self):
        return self.now

    monotonic = time

    def sleep(self, seconds):
        self.now += seconds


JOB_FUNCTIONS = {"res", "ok", "dialog_holds", "print_summary", "job"}
JOB_VARIABLES = {"EXPECTED_QUESTIONS", "STATUS_TIMES", "P", "F", "S"}


def run_job(action: str, statuses: list, answer: tuple = CLICKED, timeout: int = 600) -> types.SimpleNamespace:
    """Run job(action) of live_smoke_test.py against a scripted bridge: `statuses` are its /jobs/status answers in turn
    (the last one for good), `answer` the reply to its /dialog/answer POST. The rest of the script talks to a real CC5
    as it loads, so job() and what it uses are taken out of the file by name and run alone.

    Returns what job() returned, or the exit code of its stop; the answers it POSTed; how many times it polled; what
    it printed; and the checks it recorded as failed."""
    bridge = ScriptedBridge(statuses, answer)
    body = ast.parse(read("live_smoke_test.py")).body
    keep = [node for node in body if (isinstance(node, ast.FunctionDef) and node.name in JOB_FUNCTIONS)
            or any(assigned([node], name) for name in JOB_VARIABLES)]
    scope = {"call": bridge.call, "time": FakeClock(), "sys": sys}
    exec(compile(ast.Module(body=keep, type_ignores=[]), "live_smoke_test.py", "exec"), scope)
    missing = (JOB_FUNCTIONS | JOB_VARIABLES) - set(scope)
    if missing:
        raise AssertionError(f"live_smoke_test.py has no {', '.join(sorted(missing))}")
    printed, result, exit_code = io.StringIO(), None, None
    with contextlib.redirect_stdout(printed):
        try:
            result = scope["job"](action, {}, timeout)
        except SystemExit as stop:
            exit_code = stop.code
    return types.SimpleNamespace(result=result, exit_code=exit_code, posted=bridge.posted, polls=bridge.polls,
                                 printed=printed.getvalue(), failed=scope["F"])


class LiveSmokeTestJobTest(unittest.TestCase):
    """job() of scripts/live_smoke_test.py, run against a scripted bridge and a fake clock. The rest of the script
    needs a running CC5, so only job() and what it uses are taken out of the file and run."""

    def assert_stopped(self, run: types.SimpleNamespace, action: str, posts: int) -> None:
        """job() ended the run: exit code 2 after `posts` answers, one STOP line, and the step named in the summary."""
        step = f"{action} (stopped in a CC5 window)"
        self.assertEqual(run.exit_code, 2, run.printed)
        self.assertEqual(len(run.posted), posts, run.posted)
        self.assertEqual(run.printed.count("STOP: "), 1, run.printed)
        self.assertEqual(run.failed, [step])
        self.assertIn(f"[FAIL] {step}", run.printed)
        self.assertIn("==== 0 PASS / 1 FAIL / 0 SKIP ====", run.printed)
        self.assertIn(f"FAILED: {step}", run.printed)

    def test_it_answers_the_fps_question_once(self):
        run = run_job("import_fbx", [RUNNING, waiting(), FINISHED])
        self.assertEqual(run.posted, [FPS_ANSWER])
        self.assertEqual(run.result, FINISHED["result"])
        self.assertIsNone(run.exit_code)
        self.assertEqual(run.failed, [])
        self.assertIn("answered 'Convert All'", run.printed)

    def test_it_keeps_polling_while_the_record_still_shows_the_question(self):
        # The job's record can show the question for a while after the click: that is no reason for a second click, and
        # none for a stop. The job goes on to finish with its result.
        run = run_job("import_fbx", [waiting()] * 8 + [FINISHED])
        self.assertEqual(run.posted, [FPS_ANSWER])
        self.assertEqual(run.result, FINISHED["result"])
        self.assertIsNone(run.exit_code)
        self.assertEqual(run.polls, 9)
        self.assertNotIn("STOP", run.printed)

    def test_the_question_back_after_a_status_without_it_is_not_answered_again(self):
        # The answer is POSTed once per job, also when a status without the window comes between two that show it.
        run = run_job("import_fbx", [waiting(), RUNNING, waiting(), FINISHED])
        self.assertEqual(run.posted, [FPS_ANSWER])
        self.assertEqual((run.result, run.exit_code, run.polls), (FINISHED["result"], None, 4))
        self.assertNotIn("STOP", run.printed)

    def test_the_question_is_matched_ignoring_case_and_spacing(self):
        run = run_job("import_fbx", [waiting(dict(FPS_WINDOW, text="fbx   IMPORT\nsettings\nfps")), FINISHED])
        self.assertEqual(run.posted, [FPS_ANSWER])
        self.assertEqual(run.result, FINISHED["result"])

    def test_a_different_window_after_the_click_stops(self):
        other = waiting(REPLACE_WINDOW, 'CC5 is waiting for an answer to "The target object layer already exists".')
        run = run_job("import_fbx", [waiting(), waiting(), other, FINISHED])
        self.assert_stopped(run, "import_fbx", posts=1)
        self.assertIn("nobody expected: " + other["dialog_message"], run.printed)

    def test_another_action_in_the_fps_window_stops_without_an_answer(self):
        for action in ("save_character", "export_for_unity", "load_asset"):
            with self.subTest(action=action):
                self.assert_stopped(run_job(action, [waiting()]), action, posts=0)

    def test_a_window_without_text_is_not_the_question(self):
        statuses = {
            "no text": waiting({key: value for key, value in FPS_WINDOW.items() if key != "text"}),
            "text that is no string": waiting(dict(FPS_WINDOW, text=None)),
            "empty text": waiting(dict(FPS_WINDOW, text="")),
            "no dialog at all": {"job_id": "7", "status": "running", "dialog_message": FPS_MESSAGE},
        }
        for name, status in statuses.items():
            with self.subTest(name):
                self.assert_stopped(run_job("import_fbx", [status]), "import_fbx", posts=0)

    def test_a_job_queued_behind_another_jobs_question_stops_instead_of_answering_it(self):
        message = "Job 7 has not started: it is queued behind job 6. " + FPS_MESSAGE
        run = run_job("import_fbx", [waiting(message=message, status="queued", blocked_by="6")])
        self.assert_stopped(run, "import_fbx", posts=0)
        self.assertIn("nobody expected: " + message, run.printed)

    def test_an_answer_the_bridge_does_not_confirm_stops_the_run(self):
        # A question that stays unanswered would be polled until job()'s own timeout: ten minutes. A 504 or no reply at
        # all does not say whether the click landed, so none of these is worded as a refusal, nor as a question left
        # unanswered: the bridge did not confirm the answer. Only a 200 whose result says success confirms it.
        slow = "CC5 is still working on this command. Check the scene before retrying; the command may still complete."
        for name, answer, words in [
                ("a 400 with success false", (400, {"success": False, "error": "No CC5 dialog is open"}),
                 ("HTTP 400", "No CC5 dialog is open")),
                ("a 200 with success false", (200, {"result": {"success": False}}),
                 ("HTTP 200", "success was not true")),
                ("no reply", (None, {"_err": "timed out"}), ("no reply", "timed out")),
                ("a 504", (504, {"state": "running", "error": slow}), ("HTTP 504", slow)),
                ("a 500 whose body says success", (500, {"result": {"success": True}}), ("HTTP 500",))]:
            with self.subTest(name):
                run = run_job("import_fbx", [waiting(), waiting(), FINISHED], answer)
                self.assert_stopped(run, "import_fbx", posts=1)
                self.assertNotIn("refused", run.printed)
                self.assertNotIn("not answered", run.printed)
                for word in ("the bridge did not confirm the answer",) + words:
                    self.assertIn(word, run.printed)
                if answer[0] == 500:
                    self.assertNotIn("success was not true", run.printed)      # its body did say success

    def test_a_status_without_a_window_keeps_polling(self):
        # Nothing to answer and nothing to stop for: a job that is queued or running, a poll that got no reply or an
        # error without a body.
        statuses = [{"job_id": "7", "status": "queued"}, RUNNING, (None, {"_err": "timed out"}), (500, None), RUNNING,
                    FINISHED]
        run = run_job("import_fbx", statuses)
        self.assertEqual(run.result, FINISHED["result"])
        self.assertEqual((run.posted, run.exit_code, run.failed, run.polls, run.printed), ([], None, [], 6, ""))


# Lines 4, 6, 8 and 13 call Invoke-WebRequest without -UseBasicParsing (8: curl is Invoke-WebRequest in Windows
# PowerShell 5.1; 13: there the switch is only text in a string). The rest is clean: comments (1 to 3), the switch
# (5), text in a string and a comment (7), curl.exe (9), Invoke-RestMethod (10), a call continued onto the next line
# (11 and 12) and a here-string (14 to 16).
WEB_REQUEST_SNIPPET = '''\
<# Invoke-WebRequest in a block comment
#>
# Invoke-WebRequest without -UseBasicParsing threw (F-93)
$a = Invoke-WebRequest -Uri "http://127.0.0.1:5101/health" -TimeoutSec 2 -ErrorAction SilentlyContinue
$b = Invoke-WebRequest -Uri "http://127.0.0.1:5101/health" -TimeoutSec 2 -UseBasicParsing
$c = iwr $health
Write-Host "Invoke-WebRequest failed" # iwr
curl http://127.0.0.1:5101/health
curl.exe http://127.0.0.1:5101/health
$d = Invoke-RestMethod -Uri $health -TimeoutSec 2
$e = Invoke-WebRequest -Uri "http://127.0.0.1:5101/#a" `
    -UseBasicParsing
$f = Invoke-WebRequest -Uri $health -Headers @{ "X" = "-UseBasicParsing" }
$g = @"
Invoke-WebRequest in a here-string
"@
'''


class WebRequestScanTest(unittest.TestCase):
    """The scan above finds what it looks for: a scan that never fires would pass any script."""

    def test_the_scan_finds_calls_without_usebasicparsing(self):
        found = web_requests_without_basic_parsing(WEB_REQUEST_SNIPPET)
        self.assertEqual([line for line, _code in found], [4, 6, 8, 13])

    def test_the_scan_sees_the_restart_scripts_health_check(self):
        text = read("cc5-restart.ps1")
        self.assertEqual(web_requests_without_basic_parsing(text), [])
        found = web_requests_without_basic_parsing(text.replace(" -UseBasicParsing", ""))
        self.assertEqual(len(found), 1, found)
        self.assertIn("Invoke-WebRequest -Uri", found[0][1])


if __name__ == "__main__":
    unittest.main()
