"""list_clothes names each garment's CC5 5.2 cloth type; CC5 5.13 keeps the bare number (W5a)."""
from __future__ import annotations

import contextlib
import io
import unittest
from unittest import mock

import _support

# CC5 5.2 gave RICloth.GetClotheType a meaning (live: Upper 0, Shoes 2, Gloves 3, CC4 Kevin's Boxers 7). These are the
# RLPy constants in order, with the name list_clothes shows. The 5.13 RLPy has no Coat and no underwear constant.
FIVE_TWO = (
    ("EClotheType_Upper", 0, "Upper"),
    ("EClotheType_Lower", 1, "Lower"),
    ("EClotheType_Shoes", 2, "Shoes"),
    ("EClotheType_Gloves", 3, "Gloves"),
    ("EClotheType_Accessory", 4, "Accessory"),
    ("EClotheType_Coat", 5, "Coat"),
    ("EClotheType_UpperUnderwear", 6, "UpperUnderwear"),
    ("EClotheType_LowerUnderwear", 7, "LowerUnderwear"),
)
ONLY_IN_5_2 = ("EClotheType_Coat", "EClotheType_UpperUnderwear", "EClotheType_LowerUnderwear")


def _cloth(name, item_id, clothe_type):
    return mock.Mock(**{"GetName.return_value": name, "GetID.return_value": item_id,
                        "GetClotheType.return_value": clothe_type})


class ClothTypeTest(unittest.TestCase):
    def setUp(self):
        self.rl = _support.install_fake_rlpy()
        for constant, value, _name in FIVE_TWO:
            setattr(self.rl, constant, value)
        self.rl.EClotheType_Unknown = 8     # a real constant, but no name is made from it; 8 is only this fake's value
        self.api = _support.fresh_import("cc5_api")

    def _version(self, *version):
        self.rl.RApplication.GetProductVersion.return_value = list(version)
        self.api.remember_cc5_version()

    def _wears(self, *cloths):
        avatar = mock.MagicMock()
        avatar.GetClothes.return_value = list(cloths)
        patcher = mock.patch.object(self.api, "get_first_avatar", return_value=avatar)
        patcher.start()
        self.addCleanup(patcher.stop)
        return avatar

    def _as_5_13(self):
        for constant in ONLY_IN_5_2:
            delattr(self.rl, constant)
        self._version(5, 13, 2031)

    # --- CC5 5.2 ---

    def test_list_clothes_names_5_2_types(self):
        self._version(5, 20, 2228)
        self._wears(_cloth("Boxers", 11, 7))
        self.assertEqual(self.api.list_clothes(),
                         [{"name": "Boxers", "id": 11, "type": "7", "type_name": "LowerUnderwear"}])

    def test_every_5_2_cloth_type_is_named_and_the_number_stays(self):
        self._version(5, 20, 2228)
        self._wears(*[_cloth(f"item {value}", 100 + value, value) for _constant, value, _name in FIVE_TWO])
        got = self.api.list_clothes()
        self.assertEqual([(i["type"], i["type_name"]) for i in got],
                         [(str(value), name) for _constant, value, name in FIVE_TWO])

    def test_an_unknown_value_gets_no_type_name(self):
        self._version(5, 20, 2228)
        self._wears(_cloth("Unknown type", 21, self.rl.EClotheType_Unknown), _cloth("Far off", 22, 99),
                    _cloth("Below", 23, -1))
        got = self.api.list_clothes()
        self.assertEqual([i["type"] for i in got], ["8", "99", "-1"])
        for item in got:
            self.assertNotIn("type_name", item)

    def test_a_constant_this_rlpy_lacks_names_nothing_and_costs_the_others_nothing(self):
        self._version(5, 20, 2228)
        delattr(self.rl, "EClotheType_Coat")
        self._wears(_cloth("Jacket", 31, 5), _cloth("Boots", 32, 2), _cloth("Boxers", 33, 7))
        got = self.api.list_clothes()
        self.assertNotIn("type_name", got[0])
        self.assertEqual(got[1]["type_name"], "Shoes")
        self.assertEqual(got[2]["type_name"], "LowerUnderwear")   # found past the missing constant: only a guard does that

    def test_an_item_without_GetClotheType_stays_unknown_and_unnamed(self):
        self._version(5, 20, 2228)
        odd = mock.Mock(spec=["GetName", "GetID"])
        odd.GetName.return_value = "Odd"
        odd.GetID.return_value = 41
        self._wears(odd)
        self.assertEqual(self.api.list_clothes(), [{"name": "Odd", "id": 41, "type": "unknown"}])

    # --- before CC5 5.2 ---

    def test_no_type_name_before_5_2(self):
        # Live on 5.13: Boxers and Slim Jeans were both type 1, the T-shirt and the socks both 4: not a garment kind.
        self._as_5_13()
        self._wears(_cloth("Boxers", 11, 1), _cloth("Basic T-shirts", 12, 4))
        self.assertEqual(self.api.list_clothes(), [{"name": "Boxers", "id": 11, "type": "1"},
                                                   {"name": "Basic T-shirts", "id": 12, "type": "4"}])

    def test_the_version_decides_not_the_constants(self):
        # EClotheType_Lower exists in every RLPy and 1 matches it, but below 5.20 the number meant nothing.
        self._version(5, 19, 9)
        self._wears(_cloth("Boxers", 11, 1))
        self.assertNotIn("type_name", self.api.list_clothes()[0])
        self._version(5, 20, 0)
        self.assertEqual(self.api.list_clothes()[0]["type_name"], "Lower")

    def test_no_type_name_when_the_version_is_unknown(self):
        self.rl.RApplication.GetProductVersion.side_effect = RuntimeError("SWIG")
        self.api.remember_cc5_version()
        self._wears(_cloth("Boxers", 11, 7))
        self.assertNotIn("type_name", self.api.list_clothes()[0])

    # --- cloth_type_name and its table ---

    def test_the_table_holds_the_eight_named_constants_and_not_unknown(self):
        self.assertEqual(self.api.CLOTH_TYPE_NAMES, tuple((constant, name) for constant, _value, name in FIVE_TWO))

    def test_cloth_type_name_is_none_below_5_2(self):
        self._as_5_13()
        self.assertIsNone(self.api.cloth_type_name(0))
        self._version(5, 20, 2228)
        self.assertEqual(self.api.cloth_type_name(0), "Upper")

    def test_cloth_type_name_is_none_on_any_error(self):
        class Broken:
            def __int__(self):
                raise RuntimeError("SWIG")

        self._version(5, 20, 2228)
        for bad in (None, "abc", object(), Broken()):
            self.assertIsNone(self.api.cloth_type_name(bad), bad)

    # --- what the restructure keeps ---

    def test_a_failed_read_still_gives_an_empty_list(self):
        self._version(5, 20, 2228)
        avatar = self._wears(_cloth("Boxers", 11, 7))
        avatar.GetClothes.side_effect = RuntimeError("SWIG")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(self.api.list_clothes(), [])
        self.assertIn("list_clothes failed: SWIG", out.getvalue())

    def test_no_avatar_gives_an_empty_list(self):
        self._version(5, 20, 2228)
        with mock.patch.object(self.api, "get_first_avatar", return_value=None):
            self.assertEqual(self.api.list_clothes(), [])


if __name__ == "__main__":
    unittest.main()
