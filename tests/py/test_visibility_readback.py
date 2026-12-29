"""set_item_visible reads back where CC5 can; get_visual_settings reports the IBL image the bridge loaded (F-24)."""
from __future__ import annotations

import os
import tempfile
import unittest
from unittest import mock

import _support


class VisibilityReadbackTest(unittest.TestCase):
    def setUp(self):
        self.rl = _support.install_fake_rlpy()
        self.api = _support.fresh_import("cc5_api")

    def test_an_item_cc5_can_read_is_verified(self):
        prop = mock.MagicMock()
        prop.IsVisible.return_value = False
        r = self.api._visibility_result(prop, "Box_001", False)
        self.assertEqual((r["success"], r["verified"]), (True, True))
        self.assertNotIn("notes", r)

    def test_a_disagreeing_read_back_is_a_warning(self):
        prop = mock.MagicMock()
        prop.IsVisible.return_value = True
        r = self.api._visibility_result(prop, "Box_001", False)
        self.assertFalse(r["verified"])
        self.assertIn("WARNING", r["notes"][0])

    def test_worn_accessory_is_read_back(self):
        # CC5 5.2: RIAccessory has IsVisible(time), so what RScene.Hide did is checked. Its SetVisible returns Success
        # and changes nothing there, so the tool must never call it.
        hat = mock.MagicMock()
        hat.GetName.return_value = "Hat_Brown"
        hat.IsVisible.return_value = False
        avatar = mock.MagicMock()
        avatar.GetClothes.return_value = []
        avatar.GetHairs.return_value = []
        avatar.GetAccessories.return_value = [hat]
        with mock.patch.object(self.api, "get_first_avatar", return_value=avatar):
            r = self.api.set_item_visible("Hat_Brown", False)
        self.assertEqual((r["success"], r["visible"], r["verified"]), (True, False, True))
        self.assertNotIn("notes", r)
        self.rl.RScene.Hide.assert_called_once_with(hat)
        hat.IsVisible.assert_called_once_with(self.rl.RGlobal.GetTime.return_value)
        hat.SetVisible.assert_not_called()

    def test_worn_cloth_has_no_read_back(self):
        # RICloth has no IsVisible: none in CC5 5.2's RLPy class list (RIHair neither), and live on CC5 5.13 (Flight 01,
        # F-24) hiding the worn Boxers gave this very note. Whether 5.13's RIAccessory has one was not checked. The result
        # says so instead of claiming a check.
        cloth = mock.Mock(spec=["GetName"])
        r = self.api._visibility_result(cloth, "Boxers", False)
        self.assertIsNone(r["verified"])
        self.assertEqual(r["notes"], ["CC5 cannot report this item's visibility: check it with capture_viewport."])

    def test_no_plugin_module_calls_set_visible(self):
        # CC5 5.2's RIAccessory.SetVisible returns Success and changes nothing IsVisible reads (V-17), and RICloth and
        # RIHair have none: set_item_visible shows and hides with RScene.Show/Hide. RIProp and RIAvatar have SetVisible too
        # and stay on RScene.Show/Hide as well, so no plugin module calls SetVisible at all, as none calls SetClotheType.
        names = sorted(name for name in os.listdir(_support.PLUGIN_DIR) if name.endswith(".py"))
        self.assertIn("cc5_api.py", names)
        for name in names:
            with open(os.path.join(_support.PLUGIN_DIR, name), encoding="utf-8-sig") as f:
                self.assertNotRegex(f.read(), r"\.SetVisible\s*\(", name)

    def test_visual_settings_report_the_ibl_image_this_bridge_loaded(self):
        image = os.path.join(tempfile.mkdtemp(), "studio.hdr")
        open(image, "wb").close()
        self.assertIsNone(self.api.get_visual_settings()["ibl_image_loaded_by_bridge"])
        with mock.patch.object(self.api, "_validate_path", return_value=None):
            self.assertTrue(self.api.set_ibl(image, True)["success"])
        self.assertEqual(self.api.get_visual_settings()["ibl_image_loaded_by_bridge"], image)


if __name__ == "__main__":
    unittest.main()
