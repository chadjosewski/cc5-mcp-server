"""
Scene selection: select scene items by name, read the selection, clear it. Also delete scene objects and
move or scale them, and (CC5 5.2) turn a worn accessory into skinned clothing with a skin-weight transfer, open the
Cloth Layer Settings panel, where the user sets a garment's Cloth Type, and set a worn garment's cloth conform values
and let CC5 recalculate its fit.

CC5 applies much of its content (eye, skin, cloth presets dragged from the Content Manager) to the selected
character, so scripts need to set the selection the way a user clicks in the viewport or Scene Manager.
Selection is not an edit: these calls add nothing to CC5's undo history.
"""

from __future__ import annotations

import math
from typing import Any, NamedTuple

import RLPy

import cc5_api

MAX_SELECT_NAMES = 100

# Scene object types searched by name, besides avatars and the items an avatar wears.
_SCENE_TYPES = ("EObjectType_Prop", "EObjectType_SpotLight", "EObjectType_PointLight",
                "EObjectType_DirectionalLight", "EObjectType_Camera")

_TYPE_LABELS = {
    "EObjectType_Avatar": "Avatar", "EObjectType_Prop": "Prop", "EObjectType_SpotLight": "SpotLight",
    "EObjectType_PointLight": "PointLight", "EObjectType_DirectionalLight": "DirectionalLight",
    "EObjectType_Camera": "Camera", "EObjectType_Cloth": "Cloth", "EObjectType_Hair": "Hair",
    "EObjectType_Accessory": "Accessory",
}


def _type_label(obj: Any) -> str:
    try:
        value = obj.GetType()
    except Exception:
        return "Unknown"
    for const, label in _TYPE_LABELS.items():
        if hasattr(RLPy, const) and getattr(RLPy, const) == value:
            return label
    return f"Other (type {value})"


def _scene_candidates() -> list[Any]:
    """Every object selection can target: avatars, what they wear, props, lights and cameras (no duplicates)."""
    return [obj for obj, _group in _grouped_candidates()]


# Where an object was found decides what delete_object / set_object_transform may do with it (an allow-list by
# origin, not by GetType(): a type CC5 does not report, or reports as something unknown, is refused, never let
# through). Light and camera FindObjects types map to these groups.
_GROUP_OF_TYPE = {"EObjectType_Prop": "prop", "EObjectType_SpotLight": "light", "EObjectType_PointLight": "light",
                  "EObjectType_DirectionalLight": "light", "EObjectType_Camera": "camera"}


def _grouped_candidates() -> list[tuple[Any, str]]:
    """(object, group) for avatars ("avatar"), what they wear ("worn"), props, lights and cameras; no duplicates."""
    found: list[tuple[Any, str]] = []
    seen: set[Any] = set()

    def add(obj: Any, group: str) -> None:
        try:
            key = obj.GetID()
        except Exception:
            key = id(obj)
        if key not in seen:
            seen.add(key)
            found.append((obj, group))

    try:
        avatars = list(RLPy.RScene.GetAvatars())
    except Exception as e:
        print(f"[CC5 MCP Bridge] selection: GetAvatars failed: {e}")
        avatars = []
    for avatar in avatars:
        add(avatar, "avatar")
        for getter in (avatar.GetClothes, avatar.GetHairs, lambda: avatar.GetAccessories(True)):
            try:
                for item in getter():
                    add(item, "worn")
            except Exception as e:
                print(f"[CC5 MCP Bridge] selection: avatar item getter failed: {e}")
    for const in _SCENE_TYPES:
        if not hasattr(RLPy, const):
            continue
        try:
            for obj in RLPy.RScene.FindObjects(getattr(RLPy, const)):
                add(obj, _GROUP_OF_TYPE.get(const, "other"))
        except Exception as e:
            print(f"[CC5 MCP Bridge] selection: FindObjects({const}) failed: {e}")
    return found


def _describe(objs: Any) -> list[dict[str, Any]]:
    out = []
    for obj in objs:
        try:
            out.append({"name": obj.GetName(), "id": obj.GetID(), "type": _type_label(obj)})
        except Exception as e:
            print(f"[CC5 MCP Bridge] selection: describe failed: {e}")
    return out


def _selected() -> list[Any]:
    return list(RLPy.RScene.GetSelectedObjects() or [])


def _apply_selection(objs: list[Any]) -> None:
    RLPy.RScene.ClearSelectObjects()
    if not objs:
        return
    if len(objs) == 1:
        RLPy.RScene.SelectObject(objs[0])
    else:
        RLPy.RScene.SelectObjects(objs)


def select_objects(names: Any, add: bool = False) -> dict[str, Any]:
    """Select scene items by name. All names must resolve to exactly one item, or nothing changes."""
    if not isinstance(names, list) or not names:
        return {"success": False, "error": "names must be a non-empty list of item names"}
    if len(names) > MAX_SELECT_NAMES:
        return {"success": False, "error": f"Too many names ({len(names)}, max {MAX_SELECT_NAMES})"}
    for name in names:
        if not isinstance(name, str) or not name or len(name) > cc5_api.MAX_ITEM_NAME_LENGTH:
            return {"success": False, "error": f"Invalid item name: {name!r}"}
    if not isinstance(add, bool):
        return {"success": False, "error": "add must be true or false"}

    try:
        candidates = _scene_candidates()
        targets: list[Any] = []
        missing: list[str] = []
        ambiguous: list[str] = []
        for name in dict.fromkeys(names):
            matches = [o for o in candidates if o.GetName() == name]
            if not matches:
                missing.append(name)
            elif len(matches) > 1:
                ambiguous.append(f"{name} ({len(matches)} items)")
            else:
                targets.append(matches[0])
        if missing:
            return {"success": False, "error": f"Object not found: {', '.join(missing)}"}
        if ambiguous:
            return {"success": False, "error": f"Name matches more than one item: {', '.join(ambiguous)}"}

        previous = _selected()
        wanted = (previous if add else []) + targets
        unique: list[Any] = []
        ids: set[Any] = set()
        for obj in wanted:
            if obj.GetID() not in ids:
                ids.add(obj.GetID())
                unique.append(obj)
    except Exception as e:
        return {"success": False, "error": str(e)}

    try:
        _apply_selection(unique)
        # CC5 reports nothing back from SelectObject(s); read the selection to prove it took.
        now = _selected()
        now_ids = {o.GetID() for o in now}
        not_selected = [o.GetName() for o in targets if o.GetID() not in now_ids]
        if not not_selected:
            return {"success": True, "selected": _describe(now)}
        error = f"CC5 did not select: {', '.join(not_selected)}"
    except Exception as e:
        error = str(e)
    _restore(previous)
    return {"success": False, "error": error, "selected": _describe(_selected_or_empty())}


def _restore(previous: list[Any]) -> None:
    """Best effort: put back the selection a failed select_objects started from."""
    try:
        _apply_selection(previous)
    except Exception as e:
        print(f"[CC5 MCP Bridge] selection: restoring the previous selection failed: {e}")


def _selected_or_empty() -> list[Any]:
    try:
        return _selected()
    except Exception:
        return []


def get_selection() -> dict[str, Any]:
    try:
        return {"success": True, "selected": _describe(_selected())}
    except Exception as e:
        return {"success": False, "error": str(e)}


def clear_selection() -> dict[str, Any]:
    try:
        RLPy.RScene.ClearSelectObjects()
        left = _selected()
        if left:
            return {"success": False, "error": "CC5 kept items selected after clearing",
                    "selected": _describe(left)}
        return {"success": True, "selected": []}
    except Exception as e:
        return {"success": False, "error": str(e)}


# --- Delete and place scene objects (flight 01, F-48 / F-49) ---
# Live CC5 5.13: RScene.RemoveObject inside BeginAction/EndAction is one undo step (a deleted prop came back with
# one undo), and so is GetControl("Transform").SetValue (a prop moved 150 cm and scaled 1.5 went back with one undo).

MAX_TRANSFORM_CM = 100000.0
MIN_SCALE, MAX_SCALE = 0.001, 1000.0


def _resolve_one(name: Any, candidates: list[tuple[Any, str]]) -> tuple[Any, str, str]:
    """(object, group, "") for a name that matches exactly one scene item, else (None, "", error)."""
    if not isinstance(name, str) or not name or len(name) > cc5_api.MAX_ITEM_NAME_LENGTH:
        return None, "", f"Invalid item name: {name!r}"
    matches = [(o, g) for o, g in candidates if o.GetName() == name]
    if not matches:
        return None, "", f"Object not found: {name}"
    if len(matches) > 1:
        return None, "", f"Name matches more than one item: {name} ({len(matches)} items)"
    return matches[0][0], matches[0][1], ""


_DELETABLE = {"prop", "light", "worn"}


def delete_object(names: Any) -> dict[str, Any]:
    """Delete props, lights and worn items by name, as one undo step. Characters and the camera are refused."""
    if not isinstance(names, list) or not names:
        return {"success": False, "error": "names must be a non-empty list of item names"}
    if len(names) > MAX_SELECT_NAMES:
        return {"success": False, "error": f"Too many names ({len(names)}, max {MAX_SELECT_NAMES})"}
    try:
        candidates = _grouped_candidates()
        targets: list[Any] = []
        for name in dict.fromkeys(names):
            obj, group, error = _resolve_one(name, candidates)
            if error:
                return {"success": False, "error": error}
            if group == "avatar":
                return {"success": False, "error": f"{name} is a character: use delete_avatar to delete characters"}
            if group == "camera":
                return {"success": False,
                        "error": f"{name} is the camera: CC5 cannot make another, so it is not deleted"}
            if group not in _DELETABLE:
                return {"success": False, "error": f"{name} is not a prop, light or worn item, so it is not deleted"}
            targets.append(obj)
    except Exception as e:
        return {"success": False, "error": str(e)}

    deleted = _describe(targets)
    removed: list[str] = []
    RLPy.RGlobal.BeginAction("Delete Object")
    try:
        for obj, info in zip(targets, deleted):
            # A parent's removal can take its children with it: never hand CC5 a handle that is gone.
            if info["id"] not in {o.GetID() for o, _g in _grouped_candidates()}:
                removed.append(info["name"])
                continue
            RLPy.RScene.RemoveObject(obj)
            removed.append(info["name"])
    except Exception as e:
        done = f" Already deleted: {', '.join(removed)}." if removed else ""
        return {"success": False, "error": f"CC5 could not delete: {e}.{done}"}
    finally:
        RLPy.RGlobal.EndAction()
    # RemoveObject reports nothing useful back: read the scene to prove the items are gone.
    try:
        left_ids = {o.GetID() for o in _scene_candidates()}
    except Exception as e:
        return {"success": False, "error": f"Deleted, but the scene could not be read back: {e}"}
    still_there = [d["name"] for d in deleted if d["id"] in left_ids]
    if still_there:
        return {"success": False, "error": f"CC5 did not delete: {', '.join(still_there)}",
                "deleted": [d for d in deleted if d["id"] not in left_ids]}
    return {"success": True, "deleted": deleted}


def _vector(value: Any, what: str) -> tuple[list[float] | None, str]:
    if not isinstance(value, (list, tuple)) or len(value) != 3 or any(isinstance(v, bool) for v in value):
        return None, f"{what} must be a list of 3 numbers"
    try:
        out = [float(v) for v in value]
    except (TypeError, ValueError):
        return None, f"{what} must be a list of 3 numbers"
    if any(v != v or abs(v) == float("inf") for v in out):
        return None, f"{what} must be finite numbers"
    return out, ""


def _read_transform(control: Any) -> Any:
    tr = RLPy.RTransform()
    control.GetValue(RLPy.RGlobal.GetTime(), tr)
    return tr


def _transform_dict(tr: Any) -> dict[str, list[float]]:
    t, s = tr.T(), tr.S()
    return {"position": [round(float(t.x), 2), round(float(t.y), 2), round(float(t.z), 2)],
            "scale": [round(float(s.x), 4), round(float(s.y), 4), round(float(s.z), 4)]}


_PLACEABLE = {"prop", "light", "avatar"}


def _transform_control(name: Any) -> tuple[Any, Any, str]:
    obj, group, error = _resolve_one(name, _grouped_candidates())
    if error:
        return None, None, error
    if group == "camera":
        return None, None, f"{name} is the camera: use frame_camera to change the view"
    if group == "worn":
        return None, None, (f"{name} is worn by a character and moves with it: "
                            "only props, lights and characters can be placed")
    if group not in _PLACEABLE:
        return None, None, f"{name} is not a prop, light or character, so it cannot be placed"
    control = obj.GetControl("Transform") if hasattr(obj, "GetControl") else None
    if control is None:
        return None, None, f"{name} has no transform CC5 lets a script change"
    return obj, control, ""


def get_object_transform(name: Any) -> dict[str, Any]:
    """Position (cm) and scale of a prop, light or character."""
    try:
        obj, control, error = _transform_control(name)
        if error:
            return {"success": False, "error": error}
        return {"success": True, "name": obj.GetName(), **_transform_dict(_read_transform(control))}
    except Exception as e:
        return {"success": False, "error": str(e)}


def set_object_transform(name: Any, position: Any = None, scale: Any = None) -> dict[str, Any]:
    """Move (position, cm) and/or scale a prop, light or character, keeping its rotation. One undo step."""
    if position is None and scale is None:
        return {"success": False, "error": "Give position, scale or both"}
    pos, error = _vector(position, "position") if position is not None else (None, "")
    if error:
        return {"success": False, "error": error}
    if pos and any(abs(v) > MAX_TRANSFORM_CM for v in pos):
        return {"success": False, "error": f"position must be within +/-{MAX_TRANSFORM_CM:g} cm"}
    if isinstance(scale, (int, float)) and not isinstance(scale, bool):
        scale = [scale, scale, scale]
    scl, error = _vector(scale, "scale") if scale is not None else (None, "")
    if error:
        return {"success": False, "error": error}
    if scl and any(not MIN_SCALE <= v <= MAX_SCALE for v in scl):
        return {"success": False, "error": f"scale must be between {MIN_SCALE:g} and {MAX_SCALE:g}"}
    try:
        obj, control, error = _transform_control(name)
        if error:
            return {"success": False, "error": error}
        current = _read_transform(control)
        before = _transform_dict(current)
        t, s = current.T(), current.S()
        new_pos = RLPy.RVector3(*pos) if pos else RLPy.RVector3(t.x, t.y, t.z)
        new_scale = RLPy.RVector3(*scl) if scl else RLPy.RVector3(s.x, s.y, s.z)
        RLPy.RGlobal.BeginAction("Set Object Transform")
        try:
            control.SetValue(RLPy.RGlobal.GetTime(), RLPy.RTransform(new_scale, current.R(), new_pos))
            RLPy.RGlobal.ObjectModified(obj, RLPy.EObjectModifiedType_Transform)
        finally:
            RLPy.RGlobal.EndAction()
        after = _transform_dict(_read_transform(control))
        wanted = {"position": [round(v, 2) for v in pos] if pos else before["position"],
                  "scale": [round(v, 4) for v in scl] if scl else before["scale"]}
        off = [k for k in ("position", "scale") if any(abs(a - b) > 0.01 for a, b in zip(after[k], wanted[k]))]
        if off:
            return {"success": False, "error": f"CC5 did not apply the {' and '.join(off)}",
                    "before": before, "after": after}
        return {"success": True, "name": obj.GetName(), "before": before, "after": after}
    except Exception as e:
        return {"success": False, "error": str(e)}


# --- Skin-weight transfer: a worn accessory becomes skinned clothing (CC5 5.2, W7a) ---
#
# RIAccessory.TransferSkinWeight(template) turns a worn accessory into a skinned garment. Live (CC5 5.2, the hat Hat_Brown):
# it returned Success for every template name tried, including one that does not exist; each time the hat left
# GetAccessories for GetClothes, and ONE undo put it back. CC5 does not check the name: Default and every unknown name typed
# the garment Upper (0), and only "Gloves" (3) and "Shoes" (2) typed it otherwise. So only those two, whose effect
# somebody can check, and CC5's own Default are accepted. The call is not wrapped in BeginAction/EndAction: CC5 records
# its own undo step, and a second one of ours would nest inside it. RICloth has a method of the same name, and live (A7,
# 2026-10-31) Gloves on the worn Slim Jeans worked: CC5 renamed the garment to Slim_Jeans (the same ID) and typed it
# Gloves, and one undo put back both the name and its type, Lower.
#
# The accessory object is stale after the call, and CC5 can rename the item, so the item is found again by the ID it had
# before the call (ruling R32); whether a hat's garment keeps the hat's ID was not recorded (the hat kept its name, Hat_1).

# The template names accepted (ruling R9): Gloves and Shoes, whose result can be told apart from a made-up name's, and CC5's
# own Default. One line: tests/tools/ai-mesh.test.ts reads it by regex.
VERIFIED_TEMPLATES = ("Default", "Gloves", "Shoes")
# CC5 5.2's Modify > Transfer Skin Weights command, which works on the selected item.
SKIN_WEIGHT_WINDOW_ACTION = "qtSkinWeightTemplateAction"
HAIR_REFUSED = "Hair has no skin-weight transfer in CC5."
UPPER_TYPE_NOTE = ("CC5 typed it Upper; if that is wrong, fix it in Window > Cloth Layer Settings "
                   "(open_cloth_layer_settings).")
# Live (CC5 5.2, 2026-10-31) the command opened a window or panel, not a modal dialog; what it offers was not recorded.
OPEN_WINDOW_NOTE = "Nothing was transferred: the user works in the window or panel CC5's command opens."

# What a character can wear, by the getter that lists it, and the word the replies use for it.
_WORN_GETTERS = (
    ("accessory", lambda avatar: avatar.GetAccessories(True)),
    ("cloth", lambda avatar: avatar.GetClothes()),
    ("hair", lambda avatar: avatar.GetHairs()),
)
_KIND_LABELS = {"accessory": "accessory", "cloth": "clothing", "hair": "hair"}


class _Worn(NamedTuple):
    item: Any
    kind: str      # "accessory", "cloth" or "hair"
    avatar: Any
    owner: str     # the character's name


def _resolve_worn(name: str) -> tuple[_Worn | None, str]:
    """(the one worn accessory, garment or hair item called `name`, "") or (None, the reason there is none).

    It looks at everything every character wears (props, lights and cameras are not worn) and never picks one of several:
    a name that more than one worn item has is an error that lists them. Nothing is changed by looking.
    """
    try:
        avatars = list(RLPy.RScene.GetAvatars() or [])
        if not avatars:
            return None, "No avatar in scene"
        worn = [_Worn(item, kind, avatar, str(avatar.GetName()))
                for avatar in avatars for kind, getter in _WORN_GETTERS for item in getter(avatar)]
        named = [w for w in worn if w.item.GetName() == name]
    except Exception as e:
        return None, f"CC5 could not list the worn items: {e}"
    if not named:
        names = list(dict.fromkeys(str(w.item.GetName()) for w in worn))
        hint = f" Worn now: {', '.join(names)}." if names else " Nothing is worn."
        return None, f"Item not found: {name}.{hint}"
    if len(named) > 1:
        listing = "; ".join(f"{name} ({_KIND_LABELS[w.kind]}, worn by {w.owner})" for w in named)
        return None, (f"{len(named)} worn items are named {name}: {listing}. "
                      "Nothing was changed: the name must match exactly one worn item.")
    return named[0], ""


def _read_or_none(read: Any) -> Any:
    """What `read()` gives, or None when it raises (a deleted C++ object, a SWIG error)."""
    try:
        return read()
    except Exception:
        return None


def _with_id(items: list[Any], item_id: Any) -> Any:
    """The one item among `items` whose GetID() is item_id; None when there is no ID to look for, or no such item."""
    if item_id is None:
        return None
    found = [item for item in items if _read_or_none(item.GetID) == item_id]
    return found[0] if len(found) == 1 else None


def _item_after(worn: _Worn, name: str, item_id: Any) -> dict[str, Any]:
    """Where the item is listed after the transfer, read from CC5 (ruling R32): {group?, renamed_to?, cloth_type_name?,
    notes}.

    The item is looked for by the ID it had before the call (item_id), among the character's clothes and then among its
    accessories, since CC5 can rename it (live, A7). When no item has that ID, the one garment with the item's old name is
    taken: before the call no other worn item had that name. "clothing" comes with the garment's CC5 cloth type, and with
    the name it has now when that is another; "accessory", when the ID is still among the accessories, with a WARNING.
    Anything else gives no group and a WARNING that says how many garments have the old name (none, or several, of which
    none is taken), so nothing is claimed that was not read.
    """
    check = "check list_clothes and list_accessories"
    try:
        clothes = list(worn.avatar.GetClothes())
    except Exception as e:
        return {"notes": [f"WARNING: CC5 reported success, but {worn.owner}'s clothes could not be read afterwards ({e}), "
                          f"so where CC5 lists {name} now was not confirmed: {check}."]}
    garment = _with_id(clothes, item_id)
    named: list[Any] = []
    if garment is None:
        accessories = _read_or_none(lambda: list(worn.avatar.GetAccessories(True))) or []
        if _with_id(accessories, item_id) is not None:
            return {"group": "accessory",
                    "notes": [f"WARNING: CC5 reported success, but {worn.owner} still wears {name} as an accessory "
                              f"afterwards: {check}."]}
        named = [c for c in clothes if _read_or_none(c.GetName) == name]
        garment = named[0] if len(named) == 1 else None
    if garment is None:
        garments = f"{len(named)} garments named {name}" if named else f"no garment named {name}"
        looked = (f"no garment or accessory with the ID {name} had, and {garments}" if item_id is not None
                  else f"{garments} (its ID could not be read before the call)")
        return {"notes": [f"WARNING: CC5 reported success, but afterwards {worn.owner} wears {looked}, so where CC5 lists "
                          f"it now was not confirmed: {check}."]}
    found: dict[str, Any] = {"group": "clothing"}
    now = _read_or_none(garment.GetName)
    if isinstance(now, str) and now and now != name:
        found["renamed_to"] = now
    type_name = _read_or_none(lambda: cc5_api.cloth_type_name(garment.GetClotheType()))
    if type_name:
        found["cloth_type_name"] = type_name
    found["notes"] = [UPPER_TYPE_NOTE] if type_name == "Upper" else []
    return found


def _garment_before(worn: _Worn, name: str) -> dict[str, Any]:
    """What a worn garment is before the transfer, read from CC5: {name, cloth_type_name?}.

    A garment is among the clothes before the call too, so "clothing" afterwards shows no transfer; what CC5 changed can
    only be seen in its name or its cloth type (live, A7: Gloves renamed the worn Slim Jeans and typed it Gloves). `name`
    is the name it was found by. The type is left out when it cannot be read or has no name, so nothing is compared that
    was not read.
    """
    before: dict[str, Any] = {"name": name}
    type_name = _read_or_none(lambda: cc5_api.cloth_type_name(worn.item.GetClotheType()))
    if type_name:
        before["cloth_type_name"] = type_name
    return before


def _open_skin_weight_window(item_name: str) -> dict[str, Any]:
    """Select the item and trigger CC5's Transfer Skin Weights command, which works on the selected item; transfer nothing.

    Live (CC5 5.2, Task 18) the menu-bar walk found the command and no modal dialog came: a CC5 window or panel opened, and
    the user closed it without applying. The selection's answer and trigger_menu_action's answer, an error included, come
    back as they are; already_open is true when CC5 showed the command as checked, left alone in case it is a toggle
    (whether it is one was not recorded live).
    """
    selected = select_objects([item_name])
    if not selected.get("success"):
        return selected
    opened = cc5_api.trigger_menu_action(SKIN_WEIGHT_WINDOW_ACTION)
    if not opened.get("success"):
        return opened
    return {"success": True, "item": item_name, "command": opened["text"], "object_name": opened["object_name"],
            "already_open": opened.get("already_open") is True, "notes": [OPEN_WINDOW_NOTE]}


def transfer_skin_weights(item_name: Any, template: Any = "Default", open_window: Any = False) -> dict[str, Any]:
    """Turn a worn accessory into skinned clothing with CC5 5.2's skin-weight transfer (CC5 5.20 or later), or transfer
    a worn garment's weights again.

    The item is found by name among everything every character wears. A name that more than one worn item has is refused
    with the matches listed (nothing is picked), and so is hair. `template` must be one of VERIFIED_TEMPLATES. CC5 records
    the transfer as one undo step of its own, so there is no BeginAction here.

    A success is {success, item, template, group?, renamed_to?, cloth_type_name?, before?, notes}, read back from CC5
    after the call by the item's ID (_item_after): `group` is "clothing" once the item is among the character's clothes,
    or "accessory" (with a WARNING note) while it still is one, and it is left out, with a WARNING note, when where CC5
    lists the item could not be confirmed; `renamed_to` is the name CC5 gave the item, when it renamed it, and
    `cloth_type_name` the CC5 cloth type of the garment. `before` comes only for an item that was a garment before the
    call: its name and its cloth type then (_garment_before), so that a reply can tell whether CC5 changed anything that
    can be seen. With open_window the item is selected and CC5's own Transfer Skin Weights command is triggered instead;
    nothing is transferred, `template` is not used, and the success is {success, item, command, object_name,
    already_open, notes}.
    """
    refusal = cc5_api.needs_cc5_52()
    if refusal is not None:
        return refusal
    if not isinstance(item_name, str) or not item_name or len(item_name) > cc5_api.MAX_ITEM_NAME_LENGTH:
        return {"success": False, "error": f"Invalid item name: {item_name!r}"}
    if not isinstance(open_window, bool):
        return {"success": False, "error": "open_window must be true or false"}
    if open_window:
        return _open_skin_weight_window(item_name)
    if template not in VERIFIED_TEMPLATES:
        return {"success": False,
                "error": (f"Only these templates are accepted: {', '.join(VERIFIED_TEMPLATES)}. {template!r} was "
                          "not sent: CC5 accepts any template name, including one that does not exist, and types the item "
                          "Upper unless the template is Gloves or Shoes, so no other name can be checked.")}

    worn, error = _resolve_worn(item_name)
    if worn is None:
        return {"success": False, "error": error}
    if worn.kind == "hair":
        return {"success": False, "error": HAIR_REFUSED}
    item_id = _read_or_none(worn.item.GetID)
    before = _garment_before(worn, item_name) if worn.kind == "cloth" else None
    try:
        cc5_api._raise_on_error(worn.item.TransferSkinWeight(template), "TransferSkinWeight")
    except Exception as e:
        return {"success": False, "error": f"CC5 could not transfer skin weights to {item_name}: {e}"}
    cc5_api._invalidate_caches()
    result = {"success": True, "item": item_name, "template": template, **_item_after(worn, item_name, item_id)}
    if before is not None:
        result["before"] = before
    return result


# --- Cloth Layer Settings: where the user sets a garment's Cloth Type (CC5 5.2, W5c) ---
#
# A garment's Cloth Type (Upper, Lower, Shoes, Gloves, Coat, ...) is set in CC5's Cloth Layer Settings panel. CC5's API cannot
# set it: RICloth.SetClotheType returns Success and types the garment Upper for any value other than Shoes or Gloves (live,
# CC5 5.2), so nothing in the plugin calls it and open_cloth_layer_settings only opens the panel for the user.
#
# Live (CC5 5.2) the menu command qtAllClothLevelAction (Window > Cloth Layer Settings) is CHECKABLE: it toggles a dock named
# "Cloth Layer Settings" (objectName ':/plugin/ICClothFitting/AllClothLevel.ui') beside the viewport. A trigger while the
# command is checked would close the panel, so a checked command is left alone. The dock is not modal, so get_cc5_dialog never
# sees it and answer_cc5_dialog cannot click in it.
CLOTH_LAYER_SETTINGS_ACTION = "qtAllClothLevelAction"


def open_cloth_layer_settings() -> dict[str, Any]:
    """Open CC5 5.2's Cloth Layer Settings panel for the user, where each garment's Cloth Type is set (CC5 5.20 or later).

    It changes no garment and calls no RICloth method. The menu command is a toggle (see above), so it is triggered once
    when it is not checked; a checked command means the panel is already open, and triggering it would close it. Whatever
    else keeps the command from running (CC5's main window could not be resolved, CC5 has no such command, it is disabled)
    is trigger_menu_action's own answer, with its error texts. That helper also leaves a checked command alone, and its
    already_open is passed on: it counts when this tool's own look found no main window and the helper's look then found
    the command checked.

    A success is {success, already_open, object_name, command}: `command` is the menu text, and `already_open` is true when
    the command was found checked and left alone.
    """
    refusal = cc5_api.needs_cc5_52()
    if refusal is not None:
        return refusal
    action = cc5_api._find_menu_action(cc5_api._mixer_find_main_window(), CLOTH_LAYER_SETTINGS_ACTION)
    if action is not None and action.isCheckable() and action.isChecked():
        return {"success": True, "already_open": True, "object_name": CLOTH_LAYER_SETTINGS_ACTION,
                "command": cc5_api._menu_text(action.text() or "")}
    opened = cc5_api.trigger_menu_action(CLOTH_LAYER_SETTINGS_ACTION)
    if not opened.get("success"):
        return opened
    return {"success": True, "already_open": opened.get("already_open") is True, "object_name": opened["object_name"],
            "command": opened["text"]}


# --- Cloth conform: a worn garment's conform values, then CC5's recalculated fit (CC5 5.2, W5d) ---
#
# Live (CC5 5.2, Task 18; Slim Jeans worn by CC4 Kevin, IsClothConformingEnable() True): RICloth.GetClothConformValue(name)
# read a value for exactly five names, IncreaseSize 0.0, Iteration 1.0, Margin 0.1, Smooth 0.0 and SubdivisionLevel 2.0, and
# -1.0 for every other name tried: an unknown one ("NoSuchSetting"), every name with a space ("Increase Size"), and
# CloseFitting, ShrinkSettingsWeight, TuckInBlendRange, Range, Offset and Thickness among others. SetClothConformValue
# ("IncreaseSize", 3.0) answered an OK RStatus and the value then read 3.0; CalculateCollision() answered OK, and a capture
# showed the jeans visibly looser (0.0 and another recalculation restored the capture). BeginAction("Conform Cloth") ...
# EndAction around the sets and CalculateCollision was ONE undo step: one undo restored IncreaseSize 0.0, Margin 0.1 and the
# shape. ObjectModified(garment, EObjectModifiedType_Attribute) ran after CalculateCollision in that probe. Only IncreaseSize
# was seen to change the fit; the other four names were only read back. A value must lie in the range of CC5's own conform
# control for it (ruling R31, CONFORM_BOUNDS), and every value is read back after the change.

# The setting names CC5 read a value for. One line: tests/tools/content.test.ts reads it by regex.
VERIFIED_CONFORM_NAMES = ("IncreaseSize", "Iteration", "Margin", "Smooth", "SubdivisionLevel")
# Ruling R31: the range of CC5's own control for each setting, as (lowest, highest, whole numbers only), read live
# (CC5 5.2, a read-only Qt probe of qtClothFittingWidget and qtCollisionSettingsGroupBox, 2026-10-31): "Increase Size" a
# double spin box 0.0-5.0; qtCollisionMarginDoubleSpinBoxEx 0.0-3.0; qtCollisionIterationSpinBoxEx 0-3;
# qtCollisionDensitySpinboxEx (Subdivision Level) 0-3; qtSmoothIterationSpinBoxEx and qtTaubinSmoothIterationSpinBoxEx
# 0-5. Iteration and SubdivisionLevel are counts that scale CalculateCollision's work on CC5's main thread, so nothing
# outside these ranges is sent. tests/tools/content.test.ts reads this table, one entry per line, to compare the schema's.
CONFORM_BOUNDS = {
    "IncreaseSize": (0, 5, False),
    "Iteration": (0, 3, True),
    "Margin": (0, 3, False),
    "Smooth": (0, 5, True),
    "SubdivisionLevel": (0, 3, True),
}
CONFORM_ACTION = "Conform Cloth"
NOT_CLOTHING = ("Cloth conform works on clothing only: {name} is {kind}, and only the garments list_clothes lists can be "
                "conformed. Nothing was changed.")
CONFORM_OFF = ("Cloth conforming is not on for {name} in CC5 (IsClothConformingEnable did not read True), so nothing was "
               "changed: this tool does not switch it on.")
_NOT_CLOTHING_KINDS = {"accessory": "an accessory", "hair": "hair"}


def _finite(value: Any) -> float | None:
    """`value` as a float when it is a finite number, else None (a bool is no number here)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except OverflowError:          # an int too large for a float
        return None
    return number if math.isfinite(number) else None


def _out_of_bounds(name: str, value: float) -> str:
    """Why `value` is outside the range of CC5's own control for the setting `name` (CONFORM_BOUNDS), or ""."""
    low, high, whole = CONFORM_BOUNDS[name]
    if low <= value <= high and (not whole or value.is_integer()):
        return ""
    kind = "a whole number" if whole else "a number"
    return f"{name} must be {kind} from {low} to {high}, the range of CC5's own conform control for it"


def _conform_settings(settings: Any) -> tuple[list[tuple[str, float]], str]:
    """(the (name, value) pairs to set, in VERIFIED_CONFORM_NAMES order, "") or ([], the refusal). Nothing is sent to CC5.

    The order is the verified one whatever order `settings` came in, so the result does not depend on how a JSON object
    was written. Every name must be verified and every value a finite number within CONFORM_BOUNDS, or nothing is set.
    """
    if not isinstance(settings, dict) or not settings:
        return [], (f"settings must give at least one of {', '.join(VERIFIED_CONFORM_NAMES)} with a number, for example "
                    "{\"IncreaseSize\": 1}. Nothing was changed.")
    unknown = [key for key in settings if key not in VERIFIED_CONFORM_NAMES]
    if unknown:
        return [], (f"Only these cloth conform settings are verified on CC5 5.2: {', '.join(VERIFIED_CONFORM_NAMES)}. "
                    f"Not sent: {', '.join(repr(key) for key in unknown)}. Live, CC5 read -1 for every other name tried "
                    "(names with spaces too), so no other name can be checked. Nothing was changed.")
    wanted: list[tuple[str, float]] = []
    for name in VERIFIED_CONFORM_NAMES:
        if name in settings:
            value = _finite(settings[name])
            if value is None:
                return [], f"{name} must be a finite number, not {settings[name]!r}. Nothing was changed."
            bound = _out_of_bounds(name, value)
            if bound:
                return [], f"{bound}, not {settings[name]!r}. Nothing was changed."
            wanted.append((name, value))
    return wanted, ""


def _read_conform(garment: Any) -> dict[str, float]:
    """What CC5 reads for each verified conform setting of the garment, as floats. Raises when a read fails."""
    return {name: float(garment.GetClothConformValue(name)) for name in VERIFIED_CONFORM_NAMES}


def _shown(values: dict[str, float]) -> dict[str, float | None]:
    """Conform values as a result gives them: rounded to 4 decimals, as CC5's float32 reads are (F-13), and None for a read
    that is not a finite number, which JSON cannot carry."""
    return {name: round(value, 4) + 0.0 if math.isfinite(value) else None for name, value in values.items()}


def _number(value: float, digits: int | None = 4) -> str:
    """A conform value in a reply's words: rounded to `digits` decimals (None: as it is), without a trailing .0."""
    if not math.isfinite(value):
        return str(value)
    text = repr((value if digits is None else round(value, digits)) + 0.0)
    return text[:-2] if text.endswith(".0") else text


def _differs(read: float, expected: float) -> bool:
    """Whether CC5 reads another value than `expected`, beyond the rounding of the float32 CC5 keeps (F-13)."""
    if not (math.isfinite(read) and math.isfinite(expected)):
        return not (read == expected or (math.isnan(read) and math.isnan(expected)))
    return abs(read - expected) > 1e-5 * max(1.0, abs(expected))


def _conform_failure(item_name: str, failure: str, garment: Any, before: dict[str, float]) -> str:
    """The error of a conform that failed inside its undo step: what failed, then what CC5 reads now against before.

    An undo is advised only when a value changed. When none did, CC5 may have recorded no undo step at all, and an undo
    would then take back the user's previous change.
    """
    head = f"CC5 could not conform {item_name}: {failure}."
    try:
        now = _read_conform(garment)
    except Exception as e:
        return (f"{head} Its conform values could not be read afterwards ({e}), so whether CC5 changed them is not known: "
                "check with captures, and undo only a change you can see.")
    changed = [name for name in VERIFIED_CONFORM_NAMES if _differs(now[name], before[name])]
    if not changed:
        return f"{head} CC5 reads the same conform values as before."
    listing = ", ".join(f"{name} {_number(before[name])} -> {_number(now[name])}" for name in changed)
    return f"{head} CC5 now reads {listing}: undo takes back this {CONFORM_ACTION} step."


def conform_cloth(item_name: Any, settings: Any) -> dict[str, Any]:
    """Set a worn garment's cloth conform values and let CC5 recalculate its fit, as one undo step (CC5 5.20 or later).

    The garment is found by name among everything every character wears, as transfer_skin_weights finds an item: a name
    that more than one worn item has is refused with the matches listed (nothing is picked), and an accessory or hair is
    refused, because conform is for clothing. `settings` maps one or more of VERIFIED_CONFORM_NAMES to a finite number in
    the range of CC5's own control for it (CONFORM_BOUNDS, ruling R31); any other name, or a value that is not such a
    number, is refused before an item is looked up. A garment whose cloth conforming is not on (anything but True from
    IsClothConformingEnable) is refused, and this never switches it on.

    All five values are read first. Then, inside one BeginAction("Conform Cloth") ... EndAction (EndAction in a finally),
    each value is set in VERIFIED_CONFORM_NAMES order, CalculateCollision runs once and ObjectModified tells the viewport;
    each RStatus is checked. All five are read again afterwards.

    A success is {success, item, before, after, notes}: `before` and `after` map each of the five names to what CC5 read
    (rounded to 4 decimals; None for a read that is not a finite number, and for every name when the read after the change
    failed, with a WARNING note). A value CC5 reads back other than the one asked gets a WARNING note, and so does a setting
    sent that read -1 before the change (what CC5 reads for a name it does not know). A failure inside the undo step says
    what CC5 reads now against before (_conform_failure).
    """
    refusal = cc5_api.needs_cc5_52()
    if refusal is not None:
        return refusal
    if not isinstance(item_name, str) or not item_name or len(item_name) > cc5_api.MAX_ITEM_NAME_LENGTH:
        return {"success": False, "error": f"Invalid item name: {item_name!r}"}
    wanted, error = _conform_settings(settings)
    if error:
        return {"success": False, "error": error}

    worn, error = _resolve_worn(item_name)
    if worn is None:
        return {"success": False, "error": error}
    if worn.kind != "cloth":
        return {"success": False, "error": NOT_CLOTHING.format(name=item_name, kind=_NOT_CLOTHING_KINDS[worn.kind])}
    garment = worn.item
    try:
        enabled = garment.IsClothConformingEnable()
    except Exception as e:
        return {"success": False,
                "error": f"CC5 could not say whether cloth conforming is on for {item_name}: {e}. Nothing was changed."}
    if enabled is not True:
        return {"success": False, "error": CONFORM_OFF.format(name=item_name)}
    try:
        before = _read_conform(garment)
    except Exception as e:
        return {"success": False, "error": f"CC5 could not read the conform values of {item_name}: {e}. Nothing was changed."}
    # m9: a setting sent that read -1 before the change: the reply shows -1 as its old value, while CC5 reads -1 for a
    # setting name it does not know (live), as the note after the change says for a -1 read back.
    notes: list[str] = [
        (f"WARNING: CC5 read -1 for {name} before the change, which is what it reads for a setting name it does not know "
         f"(live), so {item_name} may not have this setting.")
        for name, _value in wanted if before[name] == -1.0]

    failure = ""
    stage = ""
    RLPy.RGlobal.BeginAction(CONFORM_ACTION)
    try:
        for name, value in wanted:
            stage = f"SetClothConformValue({name})"
            cc5_api._raise_on_error(garment.SetClothConformValue(name, value), stage)
        stage = "CalculateCollision"
        cc5_api._raise_on_error(garment.CalculateCollision(), stage)
        stage = "ObjectModified"
        RLPy.RGlobal.ObjectModified(garment, RLPy.EObjectModifiedType_Attribute)
    except Exception as e:
        reason = str(e) or type(e).__name__
        failure = reason if reason.startswith(stage) else f"{stage}: {reason}"
    finally:
        RLPy.RGlobal.EndAction()
    if failure:
        return {"success": False, "error": _conform_failure(item_name, failure, garment, before)}

    result: dict[str, Any] = {"success": True, "item": item_name, "before": _shown(before)}
    try:
        after = _read_conform(garment)
    except Exception as e:
        result["after"] = {name: None for name in VERIFIED_CONFORM_NAMES}
        result["notes"] = notes + [f"WARNING: CC5 could not read the conform values back after the change ({e}), so what "
                                   "it stored is not confirmed: check the fit with check_fit or captures."]
        return result
    for name, value in wanted:
        if _differs(after[name], value):
            note = (f"WARNING: CC5 reads {name} as {_number(after[name])} after the change, not the "
                    f"{_number(value, None)} asked.")
            if after[name] == -1.0:
                note += (f" CC5 reads -1 for a setting name it does not know (live), so {item_name} may not have this "
                         "setting.")
            notes.append(note)
    result["after"] = _shown(after)
    result["notes"] = notes
    return result


ACTIONS: dict[str, Any] = {
    "select_objects": lambda p: select_objects(p["names"], p.get("add", False)),
    "get_selection": lambda p: get_selection(),
    "clear_selection": lambda p: clear_selection(),
    "delete_object": lambda p: delete_object(p["names"]),
    "get_object_transform": lambda p: get_object_transform(p["name"]),
    "set_object_transform": lambda p: set_object_transform(p["name"], p.get("position"), p.get("scale")),
    "transfer_skin_weights": lambda p: transfer_skin_weights(
        p["item_name"], p.get("template", "Default"), p.get("open_window", False)),
    "open_cloth_layer_settings": lambda p: open_cloth_layer_settings(),
    "conform_cloth": lambda p: conform_cloth(p["item_name"], p["settings"]),
}
POST_ROUTES: dict[str, str] = {
    "/scene/select": "select_objects",
    "/scene/selection": "get_selection",
    "/scene/selection/clear": "clear_selection",
    "/scene/delete": "delete_object",
    "/scene/transform": "get_object_transform",
    "/scene/transform/set": "set_object_transform",
    "/scene/transfer_skin_weights": "transfer_skin_weights",
    "/scene/cloth_layer_settings": "open_cloth_layer_settings",
    "/scene/conform_cloth": "conform_cloth",
}
REQUIRED_PARAMS: dict[str, list[str]] = {
    "select_objects": ["names"],
    "delete_object": ["names"],
    "get_object_transform": ["name"],
    "set_object_transform": ["name"],
    "transfer_skin_weights": ["item_name"],
    "conform_cloth": ["item_name", "settings"],
}
