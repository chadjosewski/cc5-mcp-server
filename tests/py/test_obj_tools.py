"""W8 (CC5 5.2): mesh_info, repair_obj and uv_unwrap_obj read and write OBJ files with RLPy.RMeshTool, never the scene.

Live on CC5 5.2 (the controller's probes, ruling R10): ComputeMeshInfo and RunBasicRepair failed on OBJs with quads (a
quad cube, and CC5's own multi-object export) and worked on a triangulated one (a cube: 8 vertices, 12 faces, 18 edges,
two-manifold, complete UVs); InspectObjUv read both. RunFixNonManifoldPoly ran on quads. Its output, and
RunBasicRepair's, had lost all UVs and the vertex order, and RunBasicRepair had flipped all 12 faces of the cube (its
report: merged_vertices, removed_degenerate_faces, connected_component_count, flipped_components, flipped_faces).
Uvatlas ran on quads and kept the vertex count and order. RUvatlasOption's own values, read live: Quality 1, MaxStretch
0.16667, GutterWidth 4.0, Width and Height 2048, PreservePolygons True (ruling R23: the tool sets no field the caller
did not pass). ComputeMeshInfo and InspectObjUv return a plain tuple (RStatus, info), as RLPy.py rebinds them, so these
fakes return tuples.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
import types
import unittest
from unittest import mock

import _support

# An OBJ laid out like CC5's export: a material library, a group, a material, quads with UVs.
QUAD_CUBE = "\n".join([
    "# quad cube",
    "mtllib cube.mtl",
    "g Cube",
    "v -1 -1 1", "v 1 -1 1", "v -1 1 1", "v 1 1 1", "v -1 1 -1", "v 1 1 -1", "v -1 -1 -1", "v 1 -1 -1",
    "vt 0 0", "vt 1 0", "vt 0 1", "vt 1 1",
    "usemtl Skin",
    "s off",
    "f 1/1 2/2 4/4 3/3", "f 3/1 4/2 6/4 5/3", "f 5/1 6/2 8/4 7/3",
    "f 7/1 8/2 2/4 1/3", "f 2/1 8/2 6/4 4/3", "f 7/1 1/2 3/4 5/3",
]) + "\n"
# The copy CC5 is given: each quad a fan of two triangles from its first corner, every corner with its v/vt as it was,
# every other line as it was, without mtllib and usemtl.
TRIANGULATED_CUBE = "\n".join([
    "# quad cube",
    "g Cube",
    "v -1 -1 1", "v 1 -1 1", "v -1 1 1", "v 1 1 1", "v -1 1 -1", "v 1 1 -1", "v -1 -1 -1", "v 1 -1 -1",
    "vt 0 0", "vt 1 0", "vt 0 1", "vt 1 1",
    "s off",
    "f 1/1 2/2 4/4", "f 1/1 4/4 3/3", "f 3/1 4/2 6/4", "f 3/1 6/4 5/3", "f 5/1 6/2 8/4", "f 5/1 8/4 7/3",
    "f 7/1 8/2 2/4", "f 7/1 2/4 1/3", "f 2/1 8/2 6/4", "f 2/1 6/4 4/3", "f 7/1 1/2 3/4", "f 7/1 3/4 5/3",
]) + "\n"
# RunBasicRepair's report JSON on the live cube.
LIVE_REPORT = {"merged_vertices": 0, "removed_degenerate_faces": 0, "connected_component_count": 1,
               "flipped_components": 1, "flipped_faces": 12}

# src/build-session.ts BLOCKED_PREFIXES (read from that file): a plugin refusal that starts with one is taken for a dialog
# stop by a recipe or a batch, so none of these tools' texts may.
BLOCKED_PREFIXES = _support.BLOCKED_PREFIXES


def _status(error: bool = False) -> mock.MagicMock:
    """An RStatus as RLPy returns it: IsError() says whether the call failed."""
    status = mock.MagicMock(name="RStatus")
    status.IsError.return_value = error
    return status


def _uv_info(**fields) -> types.SimpleNamespace:
    """RObjUvInfo of the quad cube (6 quads, complete UVs), with `fields` changed."""
    values = dict(face_count=6, texture_coordinate_count=4, face_corner_count=24, uv_face_corner_count=24,
                  missing_uv_face_corner_count=0, invalid_uv_index_count=0, non_finite_uv_coordinate_count=0,
                  zero_area_uv_face_count=0, usable_uv_face_count=6, has_uv=True, has_complete_uv=True,
                  has_usable_uv=True, has_any_usable_uv=True)
    values.update(fields)
    return types.SimpleNamespace(**values)


def _mesh_info(**fields) -> types.SimpleNamespace:
    """RMeshInfo of the triangulated cube as live CC5 5.2 read it (8 vertices, 12 faces, 18 edges, two-manifold)."""
    values = dict(vertex_count=8, face_count=12, edge_count=18, boundary_edge_count=0, boundary_loop_count=0,
                  non_manifold_edge_count=0, non_manifold_vertex_count=0, connected_component_count=1,
                  texture_coordinate_count=4, face_corner_count=36, uv_face_corner_count=36,
                  missing_uv_face_corner_count=0, invalid_uv_index_count=0, non_finite_uv_coordinate_count=0,
                  zero_area_uv_face_count=0, is_two_manifold=True, has_uv=True, has_complete_uv=True,
                  has_usable_uv=True, usable_uv_face_count=12, has_any_usable_uv=True)
    values.update(fields)
    return types.SimpleNamespace(**values)


class _UvatlasOption:
    """RLPy.RUvatlasOption as live CC5 5.2 makes it, with its own values. `assigned` records each field set on it."""

    LIVE = {"Quality": 1, "MaxStretch": 0.16666999459266663, "GutterWidth": 4.0, "Width": 2048, "Height": 2048,
            "PreservePolygons": True}

    def __init__(self):
        object.__setattr__(self, "assigned", {})
        for field, value in self.LIVE.items():
            object.__setattr__(self, field, value)

    def __setattr__(self, field, value):
        self.assigned[field] = value
        object.__setattr__(self, field, value)


class ObjToolsTestCase(unittest.TestCase):
    """The fake RMeshTool records what each call was given (and the file it read) in self.seen."""

    def setUp(self):
        self.rl = _support.install_fake_rlpy()
        # Not 0, 1 and 2: a quality mapped by number instead of by name would miss them.
        self.rl.EUvatlasQuality_Default = 20
        self.rl.EUvatlasQuality_Fast = 21
        self.rl.EUvatlasQuality_Quality = 22
        self.rl.RUvatlasOption.side_effect = _UvatlasOption
        self.pipe = _support.fresh_import("cc5_pipeline")
        self.api = self.pipe.cc5_api
        self.version(5, 20, 2228)
        self.dir = tempfile.mkdtemp(prefix="cc5-obj-tools-")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.cube = self.write("cube.obj", QUAD_CUBE)
        self.out = os.path.join(self.dir, "out", "cube_fixed.obj")
        self.seen: dict = {}
        self.inspect_result = (_status(), _uv_info())
        self.compute_result = (_status(), _mesh_info())
        self.run_status = _status()
        self.writes_output = True
        self.output_mtime: float | None = None  # the time the fakes date the file they write; None: now
        self.report = dict(LIVE_REPORT)
        tool = self.rl.RMeshTool
        tool.InspectObjUv.side_effect = self.fake_inspect
        tool.ComputeMeshInfo.side_effect = self.fake_compute
        tool.RunBasicRepair.side_effect = self.fake_repair
        tool.RunFixNonManifoldPoly.side_effect = self.fake_repair
        tool.Uvatlas.side_effect = self.fake_unwrap

    def version(self, *version):
        self.rl.RApplication.GetProductVersion.return_value = list(version)
        self.api.remember_cc5_version()

    def write(self, name: str, text: str) -> str:
        path = os.path.join(self.dir, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        return path

    @staticmethod
    def read(path: str) -> str:
        with open(path, encoding="utf-8", newline="") as f:
            return f.read()

    def new_out(self, name: str) -> str:
        """Another out path beside self.out: a tool refuses an out_path that exists, such as one a call before wrote."""
        return os.path.join(self.dir, "out", name + ".obj")

    def existing_out(self) -> bytes:
        """Write a file at self.out and return its bytes."""
        old = b"v 9 9 9\r\n# not UTF-8: \xff\n"
        os.makedirs(os.path.dirname(self.out), exist_ok=True)
        with open(self.out, "wb") as f:
            f.write(old)
        return old

    def out_bytes(self) -> bytes:
        with open(self.out, "rb") as f:
            return f.read()

    # --- the fake RLPy.RMeshTool ---

    def fake_inspect(self, path):
        self.seen["inspect"] = path
        return self.inspect_result

    def fake_compute(self, path):
        self.seen["compute"] = (path, self.read(path))
        return self.compute_result

    def write_output(self, out: str, text: str) -> None:
        """What the fake writes at `out` (nothing unless self.writes_output), dated self.output_mtime if that is set."""
        if not self.writes_output:
            return
        with open(out, "w", encoding="utf-8") as f:
            f.write(text)
        if self.output_mtime is not None:
            os.utime(out, (self.output_mtime, self.output_mtime))

    def fake_repair(self, source, out, report):
        self.seen["repair"] = (source, out, report, self.read(source))
        self.write_output(out, "v 0 0 0\n")
        if self.report is not None:
            with open(report, "w", encoding="utf-8") as f:
                json.dump(self.report, f)
        return self.run_status

    def fake_unwrap(self, source, out, option):
        self.seen["unwrap"] = (source, out, option)
        self.write_output(out, "v 0 0 0\nvt 0 0\n")
        return self.run_status

    def rlpy_calls_during(self, run) -> list[str]:
        """The names of the RLPy calls `run` makes (attribute reads are no calls)."""
        before = len(self.rl.mock_calls)
        run()
        return [name for name, _args, _kwargs in self.rl.mock_calls[before:]]


class GateTest(ObjToolsTestCase):
    def calls(self):
        """Each tool called with good arguments."""
        return (("mesh_info", lambda: self.pipe.mesh_info(self.cube)),
                ("repair_obj", lambda: self.pipe.repair_obj(self.cube, self.out)),
                ("uv_unwrap_obj", lambda: self.pipe.uv_unwrap_obj(self.cube, self.out, width=1024)))

    def assert_nothing_ran(self):
        self.assertEqual(self.seen, {})
        self.rl.RUvatlasOption.assert_not_called()
        self.assertFalse(os.path.exists(self.out))

    def test_refuses_below_5_2(self):
        self.version(5, 13, 2031)
        for tool, call in self.calls():
            with self.subTest(tool=tool):
                self.assertEqual(call(), {"success": False, "error": self.api.NEEDS_CC5_52.format(version="5.13.2031")})
        self.assert_nothing_ran()

    def test_refuses_when_the_version_cannot_be_read(self):
        self.rl.RApplication.GetProductVersion.side_effect = RuntimeError("SWIG")
        self.api._cc5_version_info = None
        for tool, call in self.calls():
            with self.subTest(tool=tool):
                r = call()
                self.assertFalse(r["success"])
                self.assertIn("no readable version", r["error"])
        self.assert_nothing_ran()

    def test_refuses_below_5_2_before_it_looks_at_the_arguments(self):
        self.version(5, 13, 2031)
        for r in (self.pipe.mesh_info("cube.obj"), self.pipe.repair_obj("a.fbx", "b.fbx", "full"),
                  self.pipe.uv_unwrap_obj("cube.obj", "b.obj", quality="best")):
            self.assertEqual(r["error"], self.api.NEEDS_CC5_52.format(version="5.13.2031"))

    def test_refuses_without_rmeshtool(self):
        del self.rl.RMeshTool
        for tool, call in self.calls():
            with self.subTest(tool=tool):
                r = call()
                self.assertFalse(r["success"])
                self.assertEqual(r["error"], self.pipe.NO_MESH_TOOL.format(tool=tool))
                self.assertIn(tool, r["error"])
                self.assertIn("RMeshTool", r["error"])
        self.assert_nothing_ran()

    def test_a_real_5_13_without_rmeshtool_gets_the_version_refusal(self):
        # CC5 5.13 has no RMeshTool either: the version is checked first, so the user is told to update CC5.
        del self.rl.RMeshTool
        self.version(5, 13, 2031)
        for tool, call in self.calls():
            with self.subTest(tool=tool):
                self.assertEqual(call(), {"success": False, "error": self.api.NEEDS_CC5_52.format(version="5.13.2031")})
        self.assert_nothing_ran()

    def test_no_refusal_starts_with_a_blocked_prefix(self):
        texts = [self.pipe.mesh_info("cube.obj")["error"],
                 self.pipe.mesh_info(os.path.join(self.dir, "missing.obj"))["error"],
                 self.pipe.repair_obj(self.cube, self.out, "full")["error"],
                 self.pipe.repair_obj(self.cube, self.cube)["error"],
                 self.pipe.uv_unwrap_obj(self.cube, self.out, width=10)["error"]]
        self.inspect_result = (_status(error=True), _uv_info())
        self.compute_result = (_status(error=True), _mesh_info())
        texts.append(self.pipe.mesh_info(self.cube)["error"])
        self.run_status = _status(error=True)
        texts.append(self.pipe.repair_obj(self.cube, self.out)["error"])  # the fake still wrote self.out
        texts.append(self.pipe.uv_unwrap_obj(self.cube, self.new_out("uv"))["error"])
        texts.append(self.pipe.uv_unwrap_obj(self.cube, self.out)["error"])  # self.out exists now
        self.rl.RUvatlasOption.side_effect = TypeError("in method 'new_RUvatlasOption'")
        texts.append(self.pipe.uv_unwrap_obj(self.cube, self.new_out("uv2"))["error"])
        with open(os.path.join(self.dir, "in_the_way"), "w") as f:
            f.write("a file where a folder would be")
        texts.append(self.pipe.repair_obj(self.cube, os.path.join(self.dir, "in_the_way", "a.obj"))["error"])
        self.version(5, 13, 2031)
        texts.append(self.pipe.mesh_info(self.cube)["error"])
        del self.rl.RMeshTool
        self.version(5, 20, 2228)
        texts.append(self.pipe.mesh_info(self.cube)["error"])
        for text in texts:
            for prefix in BLOCKED_PREFIXES:
                self.assertFalse(text.startswith(prefix), text)


class MeshInfoTest(ObjToolsTestCase):
    def test_mesh_info_reads_uv_and_counts(self):
        r = self.pipe.mesh_info(self.cube)
        self.assertEqual(r, {
            "success": True, "path": self.cube,
            "uv": {"faces": 6, "usable_uv_faces": 6, "missing_uv_face_corners": 0, "invalid_uv_indices": 0,
                   "complete": True},
            "counts": {"vertices": 8, "faces": 12, "edges": 18, "boundary_edges": 0, "boundary_loops": 0,
                       "non_manifold_edges": 0, "non_manifold_vertices": 0, "two_manifold": True},
            "not_read": [], "notes": [self.pipe.MESH_COUNTS_NOTE]})
        self.assertEqual(self.seen["inspect"], self.cube)  # the UVs are read from the file as it is

    def test_the_counts_are_labelled_as_counts_of_the_triangulated_copy(self):
        note = self.pipe.MESH_COUNTS_NOTE
        self.assertIn("each polygon split into triangles", note)
        self.assertIn("faces are triangles", note)
        self.assertIn("edges are the edges of that triangle mesh", note)

    def test_the_counts_note_says_the_copy_has_no_material_lines(self):
        # _triangulate_into leaves out mtllib and usemtl, and a basic repair is given the same kind of copy.
        note = self.pipe.MESH_COUNTS_NOTE
        self.assertIn("The copy has no mtllib or usemtl lines", note)
        self.assertIn("a basic repair's output has no material assignments", note)

    def test_keeps_the_uvs_when_no_temporary_folder_can_be_made(self):
        with mock.patch.object(self.pipe.tempfile, "mkdtemp", side_effect=OSError(28, "No space left on device")):
            r = self.pipe.mesh_info(self.cube)
        self.assertEqual(r, {
            "success": True, "path": self.cube,
            "uv": {"faces": 6, "usable_uv_faces": 6, "missing_uv_face_corners": 0, "invalid_uv_indices": 0,
                   "complete": True},
            "not_read": ["the counts (no triangulated copy of cube.obj could be made: [Errno 28] No space left on "
                         "device)"],
            "notes": []})
        self.rl.RMeshTool.ComputeMeshInfo.assert_not_called()

    def test_counts_a_triangulated_copy_then_deletes_it(self):
        self.pipe.mesh_info(self.cube)
        copy, text = self.seen["compute"]
        self.assertNotEqual(os.path.normcase(copy), os.path.normcase(self.cube))
        self.assertEqual(text, TRIANGULATED_CUBE)
        self.assertEqual(self.read(self.cube), QUAD_CUBE)  # the OBJ itself is not changed
        self.assertFalse(os.path.exists(copy))
        self.assertFalse(os.path.exists(os.path.dirname(copy)))  # nor its temporary folder

    def test_deletes_the_copy_when_compute_raises(self):
        def compute(path):
            self.seen["compute"] = (path, self.read(path))
            raise TypeError("in method 'RMeshTool_ComputeMeshInfo'")

        self.rl.RMeshTool.ComputeMeshInfo.side_effect = compute
        r = self.pipe.mesh_info(self.cube)
        self.assertTrue(r["success"])
        self.assertNotIn("counts", r)
        self.assertFalse(os.path.exists(self.seen["compute"][0]))
        self.assertEqual(r["not_read"], ["the counts (ComputeMeshInfo could not read a triangulated copy of cube.obj: "
                                         "in method 'RMeshTool_ComputeMeshInfo')"])

    def test_mesh_info_notes_a_failed_compute(self):
        self.compute_result = (_status(error=True), _mesh_info())
        r = self.pipe.mesh_info(self.cube)
        self.assertTrue(r["success"])
        self.assertNotIn("counts", r)
        self.assertEqual(r["uv"]["faces"], 6)
        self.assertEqual(r["not_read"], ["the counts (ComputeMeshInfo could not read a triangulated copy of cube.obj: "
                                         "CC5 reported an error status)"])
        self.assertEqual(r["notes"], [])  # no counts, so no note on what they are of

    def test_notes_a_failed_uv_read(self):
        self.inspect_result = (_status(error=True), _uv_info())
        r = self.pipe.mesh_info(self.cube)
        self.assertTrue(r["success"])
        self.assertNotIn("uv", r)
        self.assertEqual(r["counts"]["faces"], 12)
        self.assertEqual(r["not_read"], ["the UVs (InspectObjUv could not read cube.obj: CC5 reported an error status)"])

    def test_fails_when_nothing_was_read(self):
        self.inspect_result = (_status(error=True), _uv_info())
        self.compute_result = (_status(error=True), _mesh_info())
        r = self.pipe.mesh_info(self.cube)
        self.assertFalse(r["success"])
        self.assertEqual(r["error"], "CC5 read nothing from cube.obj: the UVs (InspectObjUv could not read cube.obj: "
                                     "CC5 reported an error status); the counts (ComputeMeshInfo could not read a "
                                     "triangulated copy of cube.obj: CC5 reported an error status)")

    def test_unpacks_the_tuple_and_never_reads_first(self):
        # RLPy.py rebinds both reads to return (RStatus, info); a raw RObjUvInfoResult is no tuple, and its .first and
        # .second are never used.
        raw = types.SimpleNamespace(first=_status(), second=_uv_info())
        self.inspect_result = raw
        r = self.pipe.mesh_info(self.cube)
        self.assertNotIn("uv", r)
        self.assertEqual(len(r["not_read"]), 1)
        self.assertTrue(r["not_read"][0].startswith("the UVs (InspectObjUv could not read cube.obj: "), r["not_read"])

    def test_reports_what_cc5_read(self):
        self.inspect_result = (_status(), _uv_info(face_count=40, usable_uv_face_count=31,
                                                   missing_uv_face_corner_count=28, invalid_uv_index_count=3,
                                                   has_complete_uv=False))
        self.compute_result = (_status(), _mesh_info(vertex_count=30, face_count=56, edge_count=85,
                                                     boundary_edge_count=4, boundary_loop_count=1,
                                                     non_manifold_edge_count=2, non_manifold_vertex_count=5,
                                                     is_two_manifold=False))
        r = self.pipe.mesh_info(self.cube)
        self.assertEqual(r["uv"], {"faces": 40, "usable_uv_faces": 31, "missing_uv_face_corners": 28,
                                   "invalid_uv_indices": 3, "complete": False})
        self.assertEqual(r["counts"], {"vertices": 30, "faces": 56, "edges": 85, "boundary_edges": 4,
                                       "boundary_loops": 1, "non_manifold_edges": 2, "non_manifold_vertices": 5,
                                       "two_manifold": False})
        json.dumps(r)  # the bridge sends it as JSON

    def test_refuses_a_path_that_is_no_existing_obj(self):
        for path, error in (("cube.obj", "Path must be absolute: cube.obj"),
                            (os.path.join(self.dir, "missing.obj"), "File not found: "),
                            (self.write("cube.fbx", "x"), "Unsupported file type. Allowed: .obj")):
            with self.subTest(path=path):
                r = self.pipe.mesh_info(path)
                self.assertFalse(r["success"])
                self.assertTrue(r["error"].startswith(error), r["error"])
        self.assertEqual(self.seen, {})

    def test_touches_nothing_but_rmeshtool(self):
        names = self.rlpy_calls_during(lambda: self.pipe.mesh_info(self.cube))
        self.assertEqual(sorted(names), ["RMeshTool.ComputeMeshInfo", "RMeshTool.InspectObjUv"])


class TriangulateTest(ObjToolsTestCase):
    def copy_of(self, text: str) -> str:
        source = self.write("in.obj", text)
        folder = tempfile.mkdtemp(dir=self.dir)
        return self.read(self.pipe._triangulate_into(source, folder))

    def test_splits_each_polygon_into_a_fan_and_keeps_its_references(self):
        text = "v 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\nv 0 2 0\nvn 0 0 1\n" \
               "f 1//1 2//1 3//1 4//1 5//1\nf 1 2 3\nf -5/1/1 -4/2/1 -3/3/1 -2/4/1\n"
        self.assertEqual(self.copy_of(text),
                         "v 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\nv 0 2 0\nvn 0 0 1\n"
                         "f 1//1 2//1 3//1\nf 1//1 3//1 4//1\nf 1//1 4//1 5//1\n"
                         "f 1 2 3\n"
                         "f -5/1/1 -4/2/1 -3/3/1\nf -5/1/1 -3/3/1 -2/4/1\n")

    def test_reads_crlf_lines(self):
        self.assertEqual(self.copy_of(QUAD_CUBE.replace("\n", "\r\n")), TRIANGULATED_CUBE)

    def test_keeps_the_vertex_lines_in_their_order(self):
        copy = self.copy_of(QUAD_CUBE)
        vertices = [line for line in copy.splitlines() if line.startswith("v ")]
        self.assertEqual(vertices, [line for line in QUAD_CUBE.splitlines() if line.startswith("v ")])

    def test_copies_a_commented_triangle_as_it_is(self):
        text = "v 0 0 0\nv 1 0 0\nv 1 1 0\nf 1 2 3 # tri\n"
        self.assertEqual(self.copy_of(text), text)

    def test_fans_a_commented_quad_with_no_comment_word_as_a_corner(self):
        self.assertEqual(self.copy_of("v 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\nf 1/1 2/2 3/3 4/4 # the quad\n"),
                         "v 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\nf 1/1 2/2 3/3\nf 1/1 3/3 4/4\n")

    def test_joins_a_continued_face(self):
        vertices = "v 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\nv 0 2 0\n"
        # A backslash at the end of a line continues it on the next, as the OBJ format allows: this face has 5 corners.
        self.assertEqual(self.copy_of(vertices + "f 1 2 3 \\\n 4 5\n"),
                         vertices + "f 1 2 3\nf 1 3 4\nf 1 4 5\n")
        # A continued triangle is copied as it is; a backslash in a comment continues nothing.
        text = vertices + "f 1 2\\\n3\n# ends with a backslash \\\nf 1 2 3 4\n"
        self.assertEqual(self.copy_of(text), vertices + "f 1 2\\\n3\n# ends with a backslash \\\nf 1 2 3\nf 1 3 4\n")

    def test_drops_a_first_line_mtllib_after_a_byte_order_mark(self):
        # The byte order mark is spelled out: a literal U+FEFF is invisible, and an editor that strips it would leave this
        # test passing without testing the utf-8-sig read.
        bom = chr(0xFEFF)
        self.assertEqual(self.copy_of(bom + "mtllib cube.mtl\nv 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\nusemtl Skin\n"
                                            "f 1 2 3 4\n"),
                         "v 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\nf 1 2 3\nf 1 3 4\n")

    def test_passes_bytes_that_are_not_utf_8_through(self):
        source = os.path.join(self.dir, "latin1.obj")
        with open(source, "wb") as f:
            f.write(b"g Caf\xe9\nv 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\nf 1 2 3 4\n")
        copy = self.pipe._triangulate_into(source, tempfile.mkdtemp(dir=self.dir))
        with open(copy, "rb") as f:
            self.assertEqual(f.read(), b"g Caf\xe9\nv 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\nf 1 2 3\nf 1 3 4\n")


class RepairTest(ObjToolsTestCase):
    def test_basic_repairs_a_triangulated_copy_and_reads_cc5s_report(self):
        r = self.pipe.repair_obj(self.cube, self.out)
        source, out, report, text = self.seen["repair"]
        self.assertNotEqual(os.path.normcase(source), os.path.normcase(self.cube))
        self.assertEqual(text, TRIANGULATED_CUBE)
        self.assertEqual(out, self.out)
        self.rl.RMeshTool.RunFixNonManifoldPoly.assert_not_called()
        self.assertEqual(r, {"success": True, "path": self.out, "mode": "basic", "report": LIVE_REPORT,
                             "notes": [self.pipe.REPAIR_BASIC_NOTE]})
        # The copy and CC5's report were in a temporary folder, deleted afterwards.
        self.assertFalse(os.path.exists(source))
        self.assertFalse(os.path.exists(report))
        self.assertFalse(os.path.exists(os.path.dirname(report)))
        self.assertEqual(self.read(self.cube), QUAD_CUBE)

    def test_non_manifold_repairs_the_file_as_it_is(self):
        self.report = {"fixed_vertices": 2}
        r = self.pipe.repair_obj(self.cube, self.out, "non_manifold")
        source, out, report, _text = self.seen["repair"]
        self.assertEqual(source, self.cube)
        self.assertEqual(out, self.out)
        self.rl.RMeshTool.RunBasicRepair.assert_not_called()
        self.assertEqual(r, {"success": True, "path": self.out, "mode": "non_manifold",
                             "report": {"fixed_vertices": 2}, "notes": [self.pipe.REPAIR_NON_MANIFOLD_NOTE]})
        self.assertFalse(os.path.exists(report))

    def test_each_repair_reply_states_what_the_output_loses(self):
        # Task 18, live on CC5's own multi-object export (18,135 vertices): both outputs had lost every g group line and
        # every usemtl line, the UVs and normals and the vertex order. replace_mesh_from_obj finds the mesh by its group.
        for mode, note in (("basic", self.pipe.REPAIR_BASIC_NOTE), ("non_manifold", self.pipe.REPAIR_NON_MANIFOLD_NOTE)):
            with self.subTest(mode=mode):
                self.assertIn(note, self.pipe.repair_obj(self.cube, self.new_out(mode), mode)["notes"])
                self.assertIn("lost every g group line", note)
                self.assertIn("usemtl", note)
                self.assertIn("all UVs and normals, and the vertex order", note)
                self.assertIn("cannot come back through replace_mesh_from_obj, which finds the mesh by its g group and "
                              "needs the same vertex count and order", note)
        self.assertIn("flipped faces", self.pipe.REPAIR_BASIC_NOTE)
        self.assertNotIn("flipped", self.pipe.REPAIR_NON_MANIFOLD_NOTE)
        # Basic repairs a triangulated copy, so its output has triangles only; live it also merged vertices.
        self.assertIn("triangles only", self.pipe.REPAIR_BASIC_NOTE)
        self.assertIn("merged vertices (62 of the 18,135", self.pipe.REPAIR_BASIC_NOTE)
        # Non_manifold kept the vertex count, but not the order.
        self.assertIn("every usemtl line (so it had no material assignments)", self.pipe.REPAIR_NON_MANIFOLD_NOTE)
        self.assertIn("it kept the vertex count", self.pipe.REPAIR_NON_MANIFOLD_NOTE)

    def test_the_basic_note_says_its_output_has_no_material_assignments(self):
        # The triangulated copy basic repairs has no mtllib or usemtl lines (_triangulate_into leaves them out).
        note = self.pipe.REPAIR_BASIC_NOTE
        self.assertIn("The copy has no mtllib or usemtl lines, so a basic repair's output has no material assignments",
                      note)
        self.assertEqual(self.pipe.repair_obj(self.cube, self.out)["notes"], [note])

    def test_repair_needs_a_written_output(self):
        self.writes_output = False
        r = self.pipe.repair_obj(self.cube, self.out)
        self.assertEqual(r, {"success": False, "error": f"CC5 reported success but did not write {self.out}"})

    def test_an_older_output_file_is_not_proof(self):
        # An existing out_path is refused before the call, so the fake writes the file during the call and dates it an
        # hour back: a file older than the call is no proof that CC5 wrote it.
        self.output_mtime = time.time() - 3600
        r = self.pipe.repair_obj(self.cube, self.out, "non_manifold")
        self.assertEqual(r["error"], f"CC5 reported success but did not write {self.out}")
        self.assertTrue(os.path.isfile(self.out))

    def test_refuses_an_existing_out_path_and_leaves_it_as_it_was(self):
        old = self.existing_out()
        for mode in ("basic", "non_manifold"):
            with self.subTest(mode=mode):
                with mock.patch.object(self.pipe.tempfile, "mkdtemp") as mkdtemp:
                    r = self.pipe.repair_obj(self.cube, self.out, mode)
                self.assertEqual(r, {"success": False, "error": f"{self.out} already exists: choose a new file name; "
                                                                "nothing was written."})
                mkdtemp.assert_not_called()  # refused before anything ran
        self.assertEqual(self.seen, {})
        self.assertEqual(self.out_bytes(), old)

    def test_words_an_output_folder_that_cannot_be_made(self):
        folder = os.path.dirname(self.out)
        with open(folder, "w") as f:
            f.write("a file where the folder would be")
        with self.assertRaises(OSError) as raised:
            os.makedirs(folder, exist_ok=True)
        for mode in ("basic", "non_manifold"):
            with self.subTest(mode=mode):
                self.assertEqual(self.pipe.repair_obj(self.cube, self.out, mode),
                                 {"success": False, "error": f"The folder {folder} could not be made, so nothing was "
                                                             f"repaired: {raised.exception}"})
        self.assertEqual(self.seen, {})

    def test_words_a_temporary_folder_that_cannot_be_made(self):
        # As mesh_info's (R24(d)): with %TEMP% full or not writable, the reply says that nothing was repaired, not a bare
        # error from server.py.
        for mode in ("basic", "non_manifold"):
            with self.subTest(mode=mode):
                with mock.patch.object(self.pipe.tempfile, "mkdtemp", side_effect=OSError(28, "No space left on device")):
                    r = self.pipe.repair_obj(self.cube, self.new_out(mode), mode)
                self.assertEqual(r, {"success": False, "error": "A temporary folder could not be made, so nothing was "
                                                                "repaired: [Errno 28] No space left on device"})
        self.assertEqual(self.seen, {})
        self.rl.RMeshTool.RunBasicRepair.assert_not_called()
        self.rl.RMeshTool.RunFixNonManifoldPoly.assert_not_called()

    def test_reports_an_error_status(self):
        self.run_status = _status(error=True)
        for mode, call in (("basic", "RunBasicRepair"), ("non_manifold", "RunFixNonManifoldPoly")):
            with self.subTest(mode=mode):
                r = self.pipe.repair_obj(self.cube, self.new_out(mode), mode)
                self.assertEqual(r, {"success": False,
                                     "error": f"{call} failed on cube.obj: CC5 reported an error status"})
                self.assertFalse(os.path.exists(self.seen["repair"][2]))  # the temporary folder is gone

    def test_a_missing_report_does_not_fail_the_repair(self):
        self.report = None
        r = self.pipe.repair_obj(self.cube, self.out)
        self.assertTrue(r["success"])
        self.assertEqual(r["report"], {})
        self.assertEqual(r["notes"], [self.pipe.REPAIR_BASIC_NOTE, self.pipe.REPORT_MISSING])

    def test_passes_on_the_reports_plain_values_and_names_the_others(self):
        self.report = {"merged_vertices": 3, "ok": True, "ratio": 0.5, "status": "done", "bad": float("nan"),
                       "faces": [1, 2, 3], "detail": {"a": 1}}
        r = self.pipe.repair_obj(self.cube, self.out)
        self.assertEqual(r["report"], {"merged_vertices": 3, "ok": True, "ratio": 0.5, "status": "done"})
        self.assertEqual(r["notes"][1:], ["CC5's report also holds bad, faces, detail, not shown here."])
        json.dumps(r, allow_nan=False)  # no NaN reaches the MCP server, which could not parse it

    def test_a_report_that_is_no_json_object_does_not_fail_the_repair(self):
        self.report = [1, 2]
        r = self.pipe.repair_obj(self.cube, self.out)
        self.assertTrue(r["success"])
        self.assertEqual(r["report"], {})
        self.assertEqual(r["notes"][1:], ["CC5's report is not a JSON object, so its counts are not given."])

    def test_makes_the_output_folder(self):
        self.assertFalse(os.path.isdir(os.path.dirname(self.out)))
        self.assertTrue(self.pipe.repair_obj(self.cube, self.out)["success"])
        self.assertTrue(os.path.isfile(self.out))

    def test_refuses_a_bad_mode_and_bad_paths(self):
        cases = [
            ((self.cube, self.out, "full"), "mode must be basic or non_manifold"),
            ((self.cube, self.out, None), "mode must be basic or non_manifold"),
            ((self.cube, os.path.join(self.dir, "out.fbx")), "out_path must end with .obj"),
            ((self.cube, "out.obj"), "Path must be absolute: out.obj"),
            ((self.cube, self.cube), "out_path must be a new file, not in_path: the original OBJ is kept"),
            ((os.path.join(self.dir, "missing.obj"), self.out), "File not found: "),
        ]
        if os.name == "nt":  # Windows paths ignore case: the same file
            cases.append(((self.cube, self.cube.upper()), "out_path must be a new file, not in_path"))
        for args, error in cases:
            with self.subTest(args=args):
                r = self.pipe.repair_obj(*args)
                self.assertFalse(r["success"])
                self.assertTrue(r["error"].startswith(error), r["error"])
        self.assertEqual(self.seen, {})

    def test_touches_nothing_but_rmeshtool(self):
        for mode, call in (("basic", "RMeshTool.RunBasicRepair"), ("non_manifold", "RMeshTool.RunFixNonManifoldPoly")):
            with self.subTest(mode=mode):
                out = self.new_out(mode)
                self.assertEqual(self.rlpy_calls_during(lambda: self.pipe.repair_obj(self.cube, out, mode)), [call])


class UvUnwrapTest(ObjToolsTestCase):
    def option(self) -> _UvatlasOption:
        return self.seen["unwrap"][2]

    def test_passes_the_paths_and_the_option_object(self):
        r = self.pipe.uv_unwrap_obj(self.cube, self.out)
        source, out, option = self.seen["unwrap"]
        self.assertEqual((source, out), (self.cube, self.out))
        self.assertIsInstance(option, _UvatlasOption)
        self.assertTrue(r["success"])
        self.assertEqual(r["path"], self.out)
        self.assertEqual(r["notes"], [self.pipe.UV_UNWRAP_NOTE])

    def test_an_omitted_option_stays_unset(self):
        r = self.pipe.uv_unwrap_obj(self.cube, self.out)
        self.assertEqual(self.option().assigned, {})
        self.assertEqual(r["set"], [])
        # CC5's own values, read back from the option object.
        self.assertEqual(r["options"], {"quality": 1, "quality_name": None, "max_stretch": 0.16666999459266663,
                                        "gutter": 4.0, "width": 2048, "height": 2048, "preserve_polygons": True})

    def test_sets_only_the_options_given(self):
        r = self.pipe.uv_unwrap_obj(self.cube, self.out, width=1024, gutter=0, preserve_polygons=False)
        self.assertEqual(self.option().assigned, {"GutterWidth": 0.0, "Width": 1024, "PreservePolygons": False})
        self.assertEqual(r["set"], ["gutter", "width", "preserve_polygons"])
        self.assertEqual(r["options"], {"quality": 1, "quality_name": None, "max_stretch": 0.16666999459266663,
                                        "gutter": 0.0, "width": 1024, "height": 2048, "preserve_polygons": False})

    def test_sets_every_option_given(self):
        r = self.pipe.uv_unwrap_obj(self.cube, self.out, "quality", 512, 256, 2.5, 0.0, True)
        self.assertEqual(self.option().assigned, {"Quality": 22, "MaxStretch": 0.0, "GutterWidth": 2.5, "Width": 512,
                                                  "Height": 256, "PreservePolygons": True})
        self.assertEqual(r["set"], ["quality", "max_stretch", "gutter", "width", "height", "preserve_polygons"])

    def test_quality_maps_by_name(self):
        for name, constant in (("default", 20), ("fast", 21), ("quality", 22)):
            with self.subTest(quality=name):
                r = self.pipe.uv_unwrap_obj(self.cube, self.new_out(name), quality=name)
                self.assertEqual(self.option().assigned, {"Quality": constant})
                self.assertEqual(r["options"]["quality"], constant)
                self.assertEqual(r["options"]["quality_name"], name)

    def test_names_cc5s_own_quality_by_rlpys_constant(self):
        self.rl.EUvatlasQuality_Fast = 1  # whichever constant is 1 names CC5's own value 1
        r = self.pipe.uv_unwrap_obj(self.cube, self.out)
        self.assertEqual(r["options"]["quality"], 1)
        self.assertEqual(r["options"]["quality_name"], "fast")

    def test_refuses_bad_options_before_cc5_sees_one(self):
        cases = (
            ({"quality": "best"}, "quality must be default, fast or quality"),
            ({"quality": 1}, "quality must be default, fast or quality"),
            ({"width": 63}, "width must be a whole number from 64 to 16384"),
            ({"width": 16385}, "width must be a whole number from 64 to 16384"),
            ({"width": 1024.0}, "width must be a whole number from 64 to 16384"),
            ({"width": True}, "width must be a whole number from 64 to 16384"),
            ({"height": 0}, "height must be a whole number from 64 to 16384"),
            ({"gutter": -1}, "gutter must be a number from 0 to 64"),
            ({"gutter": 65}, "gutter must be a number from 0 to 64"),
            ({"gutter": float("nan")}, "gutter must be a number from 0 to 64"),
            ({"gutter": "4"}, "gutter must be a number from 0 to 64"),
            ({"max_stretch": -0.1}, "max_stretch must be a number from 0 to 1"),
            ({"max_stretch": 1.5}, "max_stretch must be a number from 0 to 1"),
            ({"max_stretch": float("inf")}, "max_stretch must be a number from 0 to 1"),
            ({"max_stretch": False}, "max_stretch must be a number from 0 to 1"),
            ({"preserve_polygons": "yes"}, "preserve_polygons must be true or false"),
            ({"preserve_polygons": 1}, "preserve_polygons must be true or false"),
        )
        for options, error in cases:
            with self.subTest(options=options):
                self.assertEqual(self.pipe.uv_unwrap_obj(self.cube, self.out, **options),
                                 {"success": False, "error": error})
        self.rl.RUvatlasOption.assert_not_called()
        self.assertEqual(self.seen, {})

    def test_refuses_bad_paths(self):
        for args, error in (((self.cube, self.cube), "out_path must be a new file, not in_path"),
                            ((self.cube, os.path.join(self.dir, "out.png")), "out_path must end with .obj"),
                            (("cube.obj", self.out), "Path must be absolute: cube.obj")):
            with self.subTest(args=args):
                r = self.pipe.uv_unwrap_obj(*args)
                self.assertTrue(r["error"].startswith(error), r["error"])
        self.assertEqual(self.seen, {})

    def test_uv_unwrap_needs_a_written_output(self):
        self.writes_output = False
        r = self.pipe.uv_unwrap_obj(self.cube, self.out, width=1024)
        self.assertFalse(r["success"])
        self.assertEqual(r["error"], f"CC5 reported success but did not write {self.out}")
        self.assertEqual(r["set"], ["width"])

    def test_an_older_output_file_is_not_proof(self):
        # An existing out_path is refused before the call, so the fake writes the file during the call and dates it an
        # hour back: a file older than the call is no proof that CC5 wrote it.
        self.output_mtime = time.time() - 3600
        r = self.pipe.uv_unwrap_obj(self.cube, self.out, width=512)
        self.assertFalse(r["success"])
        self.assertEqual(r["error"], f"CC5 reported success but did not write {self.out}")
        self.assertTrue(os.path.isfile(self.out))

    def test_refuses_an_existing_out_path_and_leaves_it_as_it_was(self):
        old = self.existing_out()
        r = self.pipe.uv_unwrap_obj(self.cube, self.out, width=512)
        self.assertEqual(r, {"success": False, "error": f"{self.out} already exists: choose a new file name; nothing "
                                                        "was written."})
        self.rl.RUvatlasOption.assert_not_called()  # refused before anything ran
        self.assertEqual(self.seen, {})
        self.assertEqual(self.out_bytes(), old)

    def test_words_an_option_object_cc5_cannot_make(self):
        self.rl.RUvatlasOption.side_effect = TypeError("in method 'new_RUvatlasOption'")
        r = self.pipe.uv_unwrap_obj(self.cube, self.out, width=512)
        self.assertEqual(r, {"success": False, "error": "No RUvatlasOption could be made, so nothing was unwrapped: "
                                                        "in method 'new_RUvatlasOption'"})
        self.assertEqual(self.seen, {})
        self.assertFalse(os.path.exists(self.out))

    def test_words_an_output_folder_that_cannot_be_made(self):
        folder = os.path.dirname(self.out)
        with open(folder, "w") as f:
            f.write("a file where the folder would be")
        with self.assertRaises(OSError) as raised:
            os.makedirs(folder, exist_ok=True)
        r = self.pipe.uv_unwrap_obj(self.cube, self.out, width=512)
        self.assertEqual(r, {"success": False, "error": f"The folder {folder} could not be made, so nothing was "
                                                        f"unwrapped: {raised.exception}"})
        self.assertEqual(self.seen, {})

    def test_reports_an_error_status(self):
        self.run_status = _status(error=True)
        r = self.pipe.uv_unwrap_obj(self.cube, self.out)
        self.assertFalse(r["success"])
        self.assertEqual(r["error"], "Uvatlas failed on cube.obj: CC5 reported an error status")
        self.assertEqual(r["options"]["width"], 2048)

    def test_a_field_cc5_will_not_take_stops_before_the_unwrap(self):
        class Refusing(_UvatlasOption):
            def __setattr__(self, field, value):
                raise TypeError("in method 'RUvatlasOption_Width_set'")

        self.rl.RUvatlasOption.side_effect = Refusing
        r = self.pipe.uv_unwrap_obj(self.cube, self.out, width=1024)
        self.assertEqual(r, {"success": False, "error": "CC5's Uvatlas option Width could not be set (in method "
                                                        "'RUvatlasOption_Width_set'), so nothing was unwrapped."})
        self.assertNotIn("unwrap", self.seen)

    def test_an_option_cc5_cannot_read_back_is_none(self):
        class Unreadable(_UvatlasOption):
            def __getattribute__(self, field):
                if field == "MaxStretch":
                    raise RuntimeError("SWIG")
                return object.__getattribute__(self, field)

        self.rl.RUvatlasOption.side_effect = Unreadable
        r = self.pipe.uv_unwrap_obj(self.cube, self.out)
        self.assertIsNone(r["options"]["max_stretch"])
        self.assertEqual(r["options"]["width"], 2048)
        json.dumps(r, allow_nan=False)

    def test_the_note_claims_no_uv_adoption(self):
        note = self.pipe.UV_UNWRAP_NOTE
        self.assertIn("replace_mesh_from_obj", note)
        self.assertIn("same vertex count and order", note)
        self.assertIn("Uvatlas kept both", note)
        self.assertIn("Whether CC5 then uses the new UVs was not checked.", note)

    def test_touches_nothing_but_rmeshtool(self):
        names = self.rlpy_calls_during(lambda: self.pipe.uv_unwrap_obj(self.cube, self.out, quality="fast"))
        self.assertEqual(names, ["RUvatlasOption", "RMeshTool.Uvatlas"])


class ActionTablesTest(ObjToolsTestCase):
    def test_the_actions_pass_their_parameters(self):
        with mock.patch.object(self.pipe, "mesh_info", return_value={"success": True}) as info:
            self.pipe.ACTIONS["mesh_info"]({"obj_path": "C:\\a.obj"})
        info.assert_called_once_with("C:\\a.obj")
        with mock.patch.object(self.pipe, "repair_obj", return_value={"success": True}) as repair:
            self.pipe.ACTIONS["repair_obj"]({"in_path": "C:\\a.obj", "out_path": "C:\\b.obj"})
            self.pipe.ACTIONS["repair_obj"]({"in_path": "C:\\a.obj", "out_path": "C:\\b.obj", "mode": "non_manifold"})
        self.assertEqual(repair.call_args_list, [mock.call("C:\\a.obj", "C:\\b.obj", "basic"),
                                                 mock.call("C:\\a.obj", "C:\\b.obj", "non_manifold")])

    def test_the_unwrap_action_passes_only_the_options_given(self):
        with mock.patch.object(self.pipe, "uv_unwrap_obj", return_value={"success": True}) as unwrap:
            self.pipe.ACTIONS["uv_unwrap_obj"]({"in_path": "C:\\a.obj", "out_path": "C:\\b.obj", "width": 512})
            self.pipe.ACTIONS["uv_unwrap_obj"]({"in_path": "C:\\a.obj", "out_path": "C:\\b.obj"})
        # Not 1024 (the brief's old default): an option not given reaches uv_unwrap_obj as None, all six of them.
        self.assertEqual(unwrap.call_args_list,
                         [mock.call("C:\\a.obj", "C:\\b.obj", None, 512, None, None, None, None),
                          mock.call("C:\\a.obj", "C:\\b.obj", None, None, None, None, None, None)])


class BridgeTablesTest(unittest.TestCase):
    """The bridge runs the three tools as jobs (/jobs/start) only: no route of their own."""

    def setUp(self):
        _support.install_fake_rlpy()
        self.srv = _support.fresh_import("server")
        self.srv.load_extensions()  # as start_server does

    def test_registered_job_only(self):
        for action, required in (("mesh_info", ["obj_path"]), ("repair_obj", ["in_path", "out_path"]),
                                 ("uv_unwrap_obj", ["in_path", "out_path"])):
            with self.subTest(action=action):
                self.assertIn(action, self.srv.ACTION_MAP)
                self.assertEqual(self.srv.REQUIRED_PARAMS[action], required)
                self.assertNotIn(action, self.srv.POST_ROUTES.values())
                self.assertNotIn(action, self.srv.GET_ROUTES.values())
                self.assertNotIn(action, self.srv.JOB_FORBIDDEN)
                status, body = self.srv._start_job(action, {})
                self.assertEqual(status, 400)
                self.assertIn(required[0], body["error"])
                self.assertEqual(self.srv._start_job(action, {name: "C:\\a.obj" for name in required})[0], 200)


if __name__ == "__main__":
    unittest.main()
