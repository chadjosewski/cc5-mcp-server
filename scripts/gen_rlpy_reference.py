"""Write the RLPy API reference (docs/rlpy-api-reference.md) from CC5's RLPy.py.

    py -3 -I scripts/gen_rlpy_reference.py <RLPy.py> <out.md> [--since <earlier reference.md>] [--cc5-version X.Y.Z]

RLPy.py is the SWIG wrapper in CC5's Bin64 folder. This script reads it with ast and never imports it, so it runs
without CC5. It writes the format of the first reference (commit 9f0f6d3, made from CC5.1 by a generator that was never
committed). These rules were reconstructed from that file: run on CC5 5.2's RLPy.py, they give every row of it in
order, apart from the counts and the 8 signatures 5.2 changed.

- The header counts every class in the file (also _SwigNonDynamicMeta and SwigPyIterator) and the constants and
  functions listed below it.
- Enums: every module-level `NAME = value` whose name does not start with "_". A name that starts with E, a capital
  and more letters, then "_", is in the enum group of those letters (so EExportFbxOptions2_* is not); the others are
  Constants (Non-Enum). Groups are in Python's string order, rows in file order, and a value loses a leading "_RLPy.".
  Assignments to attributes (RTime.ZERO = ...) are not listed.
- Classes: every class whose name starts with neither "_" nor "Swig". Names that end in "Vector" share one table, with
  the methods of the first of them in file order. The other classes follow in string order, each with its bases other
  than object and every def in its body, the parameters as the def line writes them. Properties, docstrings (the
  overloads and return types) and decorators are not shown.
- Global Functions: every module-level def except names with one leading "_" (dunders stay). A name that starts with a
  class name and "_" is in that class's group (groups in string order); the rest are Other Functions, in file order.

The header names the CC5 version: --cc5-version, else the product version of the CharacterCreator.exe beside RLPy.py
(read with Windows' version.dll). With --since, a row the earlier reference does not have ends with
" *(new since <its version>)*", and a row it has in another form (a signature or value that changed) with
" *(changed since <its version>)*". Its version is the one its header names; the first reference names none and is the
CC5.1 reference. The earlier reference is read before anything is written, so it may be the output file itself. Rows
only the earlier reference has are listed on stdout, since the new reference cannot show them.

Keep this script to Python 3.8 (CC5's own) and the standard library: tests/py/test_gen_rlpy_reference.py runs
test_py38_compat's checks on it.
"""
from __future__ import annotations

import argparse
import ast
import ctypes
import os
import re
import sys

SCRIPT = "scripts/gen_rlpy_reference.py"
# The first reference (commit 9f0f6d3) names no CC5 version in its header. It dates from CC5.1 (5.10.1723), but it lacks
# calls CC5.1 had: ECameraLocationType and RICamera.SetCameraLocation, which frame_camera ran live on 5.10.1723 (05fb303).
# So a mark says only what the earlier reference lists, never in which CC5 release a row came (LEGEND).
FIRST_REFERENCE = "CC5.1"
LEGEND = ("> A row marked *(new since {label})* is not in the {label} reference, and one marked *(changed since "
          "{label})* reads differently there. Neither mark says in which CC5 release the row came.")

ENUM_GROUP = re.compile(r"^(E[A-Z][A-Za-z]*)_")
DEF_HEAD = re.compile(r"def\s+\w+\s*\((.*?)\)\s*(?:->[^:]*)?:", re.S)
LINE_BREAK = re.compile(r"\s*\n\s*")
VERSION = re.compile(r"^\d+(?:\.\d+)+$")
HEADER_VERSION = re.compile(r"\(CC5 (\d+(?:\.\d+)+)\)")
MARK = re.compile(r" \*\((?:new|changed) since [^)]*\)\*")
TOC_ROW = re.compile(r"^( *)- \[([^\]]*)\]\(#[^)]*\)$")
VALUE_ROW = re.compile(r"^- `([^`]*)` = `")
CALL_ROW = re.compile(r"^- `([^`(]*)\(")
TABLE_ROW = re.compile(r"^\| `([^`]*)` \|")


def read_rlpy(path: str):
    """RLPy.py's classes [(name, bases, [(method, parameters)])], constants [(name, value)] and functions
    [(name, parameters)], each in file order."""
    with open(path, encoding="utf-8") as f:
        text = f.read()
    tree = ast.parse(text, filename=path)
    lines = text.split("\n")  # ast counts lines the same way: open() has turned every line end into "\n"

    def source(first: int, start: int, last: int, end: int) -> str:
        """The text from line first, column start to line last, column end: lines count from 1 and columns are
        UTF-8 bytes, as in ast. A line break and the spaces around it become one space."""
        rows = [line.encode("utf-8") for line in lines[first - 1:last]]
        rows[-1] = rows[-1][:end]
        rows[0] = rows[0][start:]
        return LINE_BREAK.sub(" ", b"\n".join(rows).decode("utf-8"))

    def expression(node: ast.expr) -> str:
        return source(node.lineno, node.col_offset, node.end_lineno, node.end_col_offset)

    def parameters(node: ast.FunctionDef) -> str:
        """The parameters as the def line writes them (only the head is read: the body can be long)."""
        body = node.body[0]
        head = DEF_HEAD.match(source(node.lineno, node.col_offset, body.lineno, body.col_offset))
        if head is None:
            raise ValueError("%s:%d: cannot read the parameters of def %s" % (path, node.lineno, node.name))
        return head.group(1).strip()

    classes, constants, functions = [], [], []
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            methods = [(item.name, parameters(item)) for item in node.body if isinstance(item, ast.FunctionDef)]
            classes.append((node.name, [expression(base) for base in node.bases], methods))
        elif isinstance(node, ast.FunctionDef):
            functions.append((node.name, parameters(node)))
        elif isinstance(node, ast.Assign):
            value = expression(node.value)
            constants.extend((target.id, value) for target in node.targets if isinstance(target, ast.Name))
    return classes, constants, functions


def anchor(text: str) -> str:
    """The anchor the table of contents links a heading by."""
    return re.sub(r"[^a-z0-9 _-]", "", text.lower()).replace(" ", "-")


def render(classes, constants, functions, rlpy_path: str, version: str, since: str | None = None):
    """The reference's lines, and its (classes, constants, functions) counts. since: the earlier reference's label,
    for the legend of the marks."""
    enums = {}  # group -> [(name, value)]
    other_constants = []
    for name, value in constants:
        if name.startswith("_"):
            continue
        if value.startswith("_RLPy."):
            value = value[len("_RLPy."):]
        group = ENUM_GROUP.match(name)
        if group:
            enums.setdefault(group.group(1), []).append((name, value))
        else:
            other_constants.append((name, value))
    shown = [c for c in classes if not c[0].startswith(("_", "Swig"))]
    vectors = sorted((c for c in shown if c[0].endswith("Vector")), key=lambda c: c[0])
    core = sorted((c for c in shown if not c[0].endswith("Vector")), key=lambda c: c[0])
    class_names = {c[0] for c in classes}
    groups = {}  # class name -> [(function, parameters)]
    other_functions = []
    for name, params in functions:
        if name.startswith("_") and not (name.startswith("__") and name.endswith("__")):
            continue
        prefix = name.split("_", 1)[0]
        if "_" in name and prefix in class_names:
            groups.setdefault(prefix, []).append((name, params))
        else:
            other_functions.append((name, params))
    counts = (len(classes), sum(len(rows) for rows in enums.values()) + len(other_constants),
              sum(len(rows) for rows in groups.values()) + len(other_functions))

    out = ["# RLPy API Complete Reference", "",
           "> Auto-generated from `%s` (CC5 %s) by `%s`" % (rlpy_path, version, SCRIPT), "",
           "> SWIG-generated Python wrapper | %d classes | %d constants | %d functions" % counts, ""]
    if since:
        out += [LEGEND.format(label=since), ""]
    out += ["", "## Table of Contents", "", "- [Enums](#enums)"]
    out += ["  - [%s](#%s)" % (group, anchor(group)) for group in sorted(enums)]
    out += ["- [Constants (Non-Enum)](#constants-non-enum)", "- [Classes](#classes)",
            "  - [Vector/Container Types](#vectorcontainer-types)", "  - [Core API Classes](#core-api-classes)"]
    out += ["    - [%s](#%s)" % (c[0], anchor(c[0])) for c in core]
    out += ["- [Global Functions](#global-functions)"]
    out += ["  - [%s](#%s)" % (group, anchor(group)) for group in sorted(groups)]
    out += ["  - [Other Functions](#other-functions)", "", "---", "", "## Enums", ""]
    for group in sorted(enums):
        out += ["### %s" % group, ""] + ["- `%s` = `%s`" % row for row in enums[group]] + [""]
    out += ["---", "", "## Constants (Non-Enum)", ""] + ["- `%s` = `%s`" % row for row in other_constants]
    out += ["", "---", "", "## Classes", "", "### Vector/Container Types", "",
            "All vector types share identical interfaces (iterator, append, pop, size, etc.).", "",
            "| Type | Description |", "|------|-------------|"]
    out += ["| `%s` | Inherits from `%s` |" % (name, ", ".join(bases) or "object") for name, bases, _ in vectors]
    out += ["", "**Common Vector Methods** (shared by all vector types above):", ""]
    first_vector = next((c for c in shown if c[0].endswith("Vector")), None)  # in file order
    if first_vector:
        out += ["- `%s(%s)`" % method for method in first_vector[2]]
    out += ["", "### Core API Classes", ""]
    for name, bases, methods in core:
        out += ["#### %s" % name, ""]
        bases = [base for base in bases if base != "object"]
        if bases:
            out += ["**Inherits from:** %s" % ", ".join("`%s`" % base for base in bases), ""]
        out += ["**Methods:**", ""] + ["- `%s(%s)`" % method for method in methods] + [""]
    out += ["---", "", "## Global Functions", ""]
    for group in sorted(groups):
        out += ["### %s" % group, ""] + ["- `%s(%s)`" % row for row in groups[group]] + [""]
    out += ["### Other Functions", ""] + ["- `%s(%s)`" % row for row in other_functions]
    return out, counts


def row_keys(lines):
    """(index, key) of each row of a reference. A key names what the row is about, so the row can be found in another
    reference whatever its text: ("toc", parent entry, name), ("constant", name), ("vector", name),
    ("vector method", name), ("method", class, name) or ("function", name), whatever group it is in."""
    keys = []
    section = cls = parent = ""
    for i, line in enumerate(lines):
        if line.startswith("## "):
            section, cls = line[3:], ""
        elif line.startswith("### "):
            cls = ""
        elif line.startswith("#### "):
            cls = line[5:]
        elif section == "Table of Contents":
            row = TOC_ROW.match(line)
            if row and row.group(1):
                keys.append((i, ("toc", parent, row.group(2))))
            elif row:
                parent = row.group(2)
                keys.append((i, ("toc", "", parent)))
        elif section in ("Enums", "Constants (Non-Enum)"):
            row = VALUE_ROW.match(line)
            if row:
                keys.append((i, ("constant", row.group(1))))
        elif section == "Classes":
            row = TABLE_ROW.match(line)
            if row:
                keys.append((i, ("vector", row.group(1))))
                continue
            row = CALL_ROW.match(line)
            if row:
                keys.append((i, ("method", cls, row.group(1)) if cls else ("vector method", row.group(1))))
        elif section == "Global Functions":
            row = CALL_ROW.match(line)
            if row:
                keys.append((i, ("function", row.group(1))))
    return keys


def read_reference(path: str):
    """An earlier reference's rows, {key: {row text}} with any marks removed, and the label of its CC5 version."""
    with open(path, encoding="utf-8") as f:
        lines = [MARK.sub("", line) for line in f.read().splitlines()]
    rows = {}
    for i, key in row_keys(lines):
        rows.setdefault(key, set()).add(lines[i])
    label = FIRST_REFERENCE
    for line in lines:
        if line.startswith("> Auto-generated from"):
            version = HEADER_VERSION.search(line)
            if version:
                label = "CC5 " + version.group(1)
            break
    return rows, label


def mark(lines, earlier, label: str):
    """The lines with each row the earlier reference lacks (new) or has with another text (changed) marked; the
    {"new": n, "changed": n} counts; and the keys of the rows only the earlier reference has."""
    out = list(lines)
    counts = {"new": 0, "changed": 0}
    seen = set()
    for i, key in row_keys(lines):
        seen.add(key)
        texts = earlier.get(key)
        if texts is not None and lines[i] in texts:
            continue
        kind = "new" if texts is None else "changed"
        note = " *(%s since %s)*" % (kind, label)
        # A table row keeps its closing bar: the mark goes in its last cell.
        out[i] = (out[i][:-2] + note + " |") if out[i].endswith(" |") else (out[i] + note)
        counts[kind] += 1
    return out, counts, sorted(key for key in earlier if key not in seen)


def describe(key) -> str:
    if key[0] == "method":
        return "method %s.%s" % key[1:]
    if key[0] == "toc":
        return "contents entry %s" % " > ".join(part for part in key[1:] if part)
    return "%s %s" % key


class _FixedFileInfo(ctypes.Structure):
    """VS_FIXEDFILEINFO: the numbers of a Windows version resource."""
    _fields_ = [(name, ctypes.c_uint32) for name in (
        "dwSignature", "dwStrucVersion", "dwFileVersionMS", "dwFileVersionLS", "dwProductVersionMS",
        "dwProductVersionLS", "dwFileFlagsMask", "dwFileFlags", "dwFileOS", "dwFileType", "dwFileSubtype",
        "dwFileDateMS", "dwFileDateLS")]


def exe_product_version(exe: str) -> str | None:
    """The first three parts of an exe's product version ("5.20.2228"), or None where it cannot be read (no version
    resource, or not Windows)."""
    try:
        dll = ctypes.WinDLL("version")
        size = dll.GetFileVersionInfoSizeW(exe, None)
        if not size:
            return None
        data = ctypes.create_string_buffer(size)
        if not dll.GetFileVersionInfoW(exe, 0, size, data):
            return None
        info = ctypes.c_void_p()
        length = ctypes.c_uint()
        if not dll.VerQueryValueW(data, "\\", ctypes.byref(info), ctypes.byref(length)) or not info.value:
            return None
        fixed = ctypes.cast(info, ctypes.POINTER(_FixedFileInfo)).contents
    except (AttributeError, OSError):  # ctypes.WinDLL exists only on Windows
        return None
    if fixed.dwSignature != 0xFEEF04BD:
        return None
    major_minor, build = fixed.dwProductVersionMS, fixed.dwProductVersionLS
    return "%d.%d.%d" % (major_minor >> 16, major_minor & 0xFFFF, build >> 16)


def cc5_version(rlpy_path: str) -> str | None:
    """The version of the CC5 whose Bin64 folder holds RLPy.py, from CharacterCreator.exe beside it."""
    exe = os.path.join(os.path.dirname(os.path.abspath(rlpy_path)), "CharacterCreator.exe")
    return exe_product_version(exe) if os.path.isfile(exe) else None


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Write the RLPy API reference from CC5's RLPy.py.")
    parser.add_argument("rlpy", help="RLPy.py from CC5's Bin64 folder")
    parser.add_argument("out", help="the Markdown reference to write")
    parser.add_argument("--since", metavar="EARLIER_MD",
                        help="an earlier reference: mark the rows it does not have, or has in another form")
    parser.add_argument("--cc5-version", metavar="X.Y.Z",
                        help="the CC5 version to name (default: that of the CharacterCreator.exe beside RLPy.py)")
    args = parser.parse_args(argv)

    version = args.cc5_version or cc5_version(args.rlpy)
    if not version:
        parser.error("the CC5 version of %s is not known: there is no CharacterCreator.exe with a version beside it. "
                     "Pass --cc5-version (for example 5.20.2228)." % args.rlpy)
    if not VERSION.match(version):
        parser.error("--cc5-version takes numbers and dots (for example 5.20.2228), not %r" % version)
    earlier = label = None
    if args.since:
        earlier, label = read_reference(args.since)
        if not earlier:
            parser.error("%s has no reference rows to compare with" % args.since)

    lines, counts = render(*read_rlpy(args.rlpy), rlpy_path=os.path.normpath(args.rlpy), version=version,
                           since=label)
    if earlier is not None:
        lines, marked, gone = mark(lines, earlier, label)
    with open(args.out, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")

    print("Wrote %s: %d lines, %d classes | %d constants | %d functions (CC5 %s)"
          % ((args.out, len(lines)) + counts + (version,)))
    if earlier is not None:
        print("Since %s: %d rows new, %d changed, %d only in the earlier reference"
              % (label, marked["new"], marked["changed"], len(gone)))
        for key in gone:
            print("  only in the earlier reference: %s" % describe(key))
    return 0


if __name__ == "__main__":
    sys.exit(main())
