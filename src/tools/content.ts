/**
 * Content management tools for CC5 (clothing, hair, accessories).
 *
 * open_cloth_layer_settings (CC5 5.2) opens the panel where the user sets each garment's Cloth Type. CC5's API cannot set
 * it: RICloth.SetClotheType returns Success and types the garment Upper for any value other than Shoes or Gloves, so nothing
 * here calls it. Live the panel's menu command is checkable and toggles a dock that is not modal, so the plugin triggers it
 * only while it is not checked (an open panel is left open) and answers already_open when it left one alone. The plugin
 * refuses below CC5 5.2; an installed plugin older than this tool answers 404, which missingActionText turns into the
 * reinstall text.
 *
 * conform_cloth (CC5 5.2) sets a worn garment's cloth conform values and lets CC5 recalculate its fit, in one undo step.
 * Live (Slim Jeans on CC4 Kevin) RICloth.GetClothConformValue read a value for exactly five names (CONFORM_NAMES) and -1 for
 * every other name tried, and only IncreaseSize was seen to change the fit. The schema takes only those five, each a finite
 * number in the range of CC5's own control for it (CONFORM_BOUNDS, ruling R31), and at least one; the plugin checks the
 * same, refuses accessories, hair, an ambiguous name and a garment whose conforming is not on, and reads every value back.
 * Its refusals and failures come back as HTTP 400 with its own text.
 */

import { z } from "zod";
import type { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { isBrowseTruncation, type CC5Bridge } from "../cc5-bridge.js";
import type { ConformClothResult, ConformValues, OpenClothLayerSettingsResult } from "../types.js";
import { bridgeCall, bridgeErrorResult, errorResult, missingActionText, type ToolResult } from "../util.js";
import { PICK_RULE, STORE_HINT, STORE_RULE } from "../prompts/content-rules.js";
import { isBrowseError } from "./builder.js";

export const NO_AVATAR = "No avatar in the scene.";

// I-07 (Chad, 2026-10-07): "Some of those hairstyles are super low poly versions made for mobile games. These need to
// be classified as such and used only as a failsafe." CC5's Lite Hair sets (Hair/Group/Lite Hair Female Vol. 1-3,
// Lite Hair Male Vol. 1-3, Lite Hair Afro Vol. 1-2) are mobile versions: live, Lite Hair Female Vol. 1/Pixie.rlHair
// has 3,390 triangles and renders clay-like; Prime Hairstyles/06_Ear length Bob.rlHair has 15,808.
export const LITE_HAIR_LABEL = " - Lite Hair: low-poly mobile version, only as a fallback";

/** I-07: whether a content path lies in a folder whose name starts with "Lite Hair" (the file's own name is not looked at). */
export function isLiteHair(filePath: string): boolean {
  return filePath.split(/[\\/]/).slice(0, -1).some((folder) => /^lite hair/i.test(folder.trim()));
}

/** I-07: what follows a hair entry's path in a reply: LITE_HAIR_LABEL for a Lite Hair hairstyle, else nothing. */
export function liteHairLabel(filePath: string): string {
  return isLiteHair(filePath) ? LITE_HAIR_LABEL : "";
}

/**
 * I-07: `entries` with the Lite Hair hairstyles moved after the other hairstyles, each group in its own order.
 * `hairPath` gives a hair entry's path and undefined for any other entry, which keeps its place (search_content's hits
 * of other categories). For browse_content's hair list and search_content's hits. This module imports builder.ts, so
 * builder.ts may use these helpers inside its handlers only, never while the modules load.
 */
export function liteHairLast<T>(entries: T[], hairPath: (entry: T) => string | undefined): T[] {
  const places: number[] = [];
  const full: T[] = [];
  const lite: T[] = [];
  entries.forEach((entry, i) => {
    const p = hairPath(entry);
    if (p === undefined) return;
    places.push(i);
    (isLiteHair(p) ? lite : full).push(entry);
  });
  const ordered = [...entries];
  [...full, ...lite].forEach((entry, k) => {
    ordered[places[k]] = entry;
  });
  return ordered;
}

const BROWSE_DESCRIPTION =
  "Browse available CC5 content files by category. Returns file paths that can be loaded with load_asset. Wearables: " +
  "cloth_upper (shirts, coats), cloth_lower (pants, skirts), cloth (full-body outfits), underwear, gloves, cloth_other " +
  "(socks, outfit sets), shoes, accessory_head (hats, glasses), accessory_body (torso, arm and leg accessories), " +
  "accessory_other (handheld and outfit pieces), hair (.rlHair hairstyles), eye (.ccEye eye presets). Scene/animation: " +
  "pose, motion, expression, props, light, camera, character (pose/motion may be empty on a base install without " +
  "content packs). Lists CC5's template content and the user's own content from CC5's Custom tab (paths under " +
  "'Reallusion Custom', plus 'Shared Custom' and 'Shared Templates' when they hold content), the user's own first. " +
  PICK_RULE + " If nothing listed fits, try search_content. " + STORE_RULE;

const OPEN_CLOTH_LAYER_DESCRIPTION =
  "Open CC5 5.2's Cloth Layer Settings panel (Window > Cloth Layer Settings) beside the viewport for the user; needs CC5 5.2 " +
  "or later. A garment's Cloth Type (the type list_clothes shows) is set in that panel, by the user: CC5's API cannot set " +
  "it. RICloth.SetClotheType returns Success but types the garment Upper for any value other than Shoes or Gloves, so this " +
  "MCP never calls it. " +
  "Use this tool when list_clothes, a load's change report or transfer_skin_weights shows a wrong type (a garment typed as " +
  "underwear replaces the underwear instead of being worn over it), then check the type again with list_clothes once the " +
  "user has set it. The tool only runs CC5's menu command, which is a toggle: when the panel is already open it is left as " +
  "it is, because triggering the command again would close it, and the reply says so. The panel is not a modal dialog: " +
  "get_cc5_dialog does not report it and answer_cc5_dialog cannot click in it, so the user works in it.";

/** What both replies of open_cloth_layer_settings say after the panel: where the type is set, and why this MCP does not set it. */
const CLOTH_TYPE_NOTE =
  "The user sets each garment's Cloth Type there. CC5's API cannot: RICloth.SetClotheType returns Success but sets Upper " +
  "for any value other than Shoes or Gloves, so this MCP never calls it. No garment was changed.";

/** The other thing both replies say: the bridge cannot see or click in the panel, and where the result shows afterwards. */
const CLOTH_PANEL_NOTE =
  "The panel is not a modal dialog, so get_cc5_dialog does not report it and answer_cc5_dialog cannot click in it. " +
  "Once the user has set the types, list_clothes shows each garment's type.";

/**
 * The reply for open_cloth_layer_settings: whether the panel was opened now, or was already open and left alone (the plugin
 * does not trigger the toggle then, because that would close it), then the two notes. The menu command is named only when
 * the plugin sent its text.
 */
function clothLayerText(r: OpenClothLayerSettingsResult): string {
  const head = r.already_open
    ? "CC5's Cloth Layer Settings panel is already open beside the viewport: its menu command" +
      `${r.command ? ` "${r.command}"` : ""} is checked, so the command was not triggered again, because that would close the panel.`
    : `Opened CC5's Cloth Layer Settings panel beside the viewport${r.command ? ` (CC5 menu command "${r.command}")` : ""}.`;
  return [head, CLOTH_TYPE_NOTE, CLOTH_PANEL_NOTE].join("\n");
}

/** CC5 5.2's cloth conform settings that read a value live, in the plugin's order (cc5_scene.py VERIFIED_CONFORM_NAMES; a test compares them). */
export const CONFORM_NAMES = ["IncreaseSize", "Iteration", "Margin", "Smooth", "SubdivisionLevel"] as const satisfies
  ReadonlyArray<keyof ConformValues>;

/**
 * Ruling R31: the range of CC5's own control for each setting, read live (CC5 5.2, its cloth conform controls, 2026-10-31),
 * and whether that control takes whole numbers only (cc5_scene.py CONFORM_BOUNDS; a test compares them). Iteration and
 * SubdivisionLevel are counts that scale CC5's recalculation of the fit.
 */
export const CONFORM_BOUNDS = {
  IncreaseSize: { min: 0, max: 5, whole: false },
  Iteration: { min: 0, max: 3, whole: true },
  Margin: { min: 0, max: 3, whole: false },
  Smooth: { min: 0, max: 5, whole: true },
  SubdivisionLevel: { min: 0, max: 3, whole: true },
} as const satisfies Record<keyof ConformValues, { min: number; max: number; whole: boolean }>;

const ONLY_READ_BACK = "only its read-back was checked, not what it changes";
/** One setting: a finite number in the range of CC5's own control for it, a whole one where that control takes only those. */
const conformValue = (name: keyof ConformValues, what: string) => {
  const { min, max, whole } = CONFORM_BOUNDS[name];
  const number = z.number().finite().min(min).max(max);
  return (whole ? number.int() : number).optional()
    .describe(`${whole ? "A whole number" : "A number"} from ${min} to ${max}, as CC5's own control takes. ${what}`);
};

/** One or more of the five settings, each in the range of CC5's own control for it (CONFORM_BOUNDS), and no other name. */
const CONFORM_SETTINGS = z.object({
  IncreaseSize: conformValue("IncreaseSize", "Read 0 on Slim Jeans; 3 made them visibly looser (live)"),
  Iteration: conformValue("Iteration", `Read 1 on Slim Jeans; ${ONLY_READ_BACK}`),
  Margin: conformValue("Margin", `Read 0.1 on Slim Jeans; ${ONLY_READ_BACK}`),
  Smooth: conformValue("Smooth", `Read 0 on Slim Jeans; ${ONLY_READ_BACK}`),
  SubdivisionLevel: conformValue("SubdivisionLevel", `Read 2 on Slim Jeans; ${ONLY_READ_BACK}`),
}).strict().refine((settings) => Object.values(settings).some((value) => value !== undefined), {
  message: `Give at least one of ${CONFORM_NAMES.slice(0, -1).join(", ")} or ${CONFORM_NAMES[CONFORM_NAMES.length - 1]}`,
});

const CONFORM_DESCRIPTION =
  "Set a worn garment's cloth conform values and let CC5 recalculate its fit (RICloth.CalculateCollision); needs CC5 5.2 " +
  "or later. item_name is the exact name of a worn garment (list_clothes). Conform is for clothing: accessories and hair " +
  "are refused, and so is a name that more than one worn item has (the matches are listed; the tool never picks one). A " +
  "garment whose cloth conforming is not on in CC5 is refused, and this tool never switches it on. settings takes one or " +
  "more of the five names CC5's API read a value for live; every other name tried read -1 (not known to CC5), and any " +
  "other name is refused. Each value must lie in the range of CC5's own control for it (read live): IncreaseSize 0 to 5, " +
  "Margin 0 to 3, Iteration 0 to 3, SubdivisionLevel 0 to 3 and Smooth 0 to 5, the last three whole numbers; any other " +
  "value is refused before CC5 is asked anything. Live on Slim Jeans worn by CC4 Kevin: IncreaseSize read 0, and 3 made " +
  "the jeans visibly looser; Iteration read 1, Margin 0.1, Smooth 0 and SubdivisionLevel 2, but for these four only the " +
  "read-back was checked, not what they change. Every value is read back, and the reply says when CC5 holds another " +
  "value than the one asked. All the sets and the recalculation are one undo step (Conform Cloth): live, one undo put " +
  "the values and the shape back. The reply lists before -> after for each setting sent. Check the fit afterwards with " +
  "check_fit or captures, and show the user.";

/** A conform value as the reply shows it: the plugin's number, or "not read" when it sent none (a read that failed, or not a number). */
const conformValueText = (value: number | null | undefined): string => (typeof value === "number" ? String(value) : "not read");

/**
 * The head of conform_cloth's reply, for what CC5 read back. The undo step is promised only when a value changed: any
 * of the five, as the plugin's failure text counts them (cc5_scene.py _conform_failure). When every value sent reads as
 * before, CC5 kept them and the recalculation changed nothing; whether such a set records an undo step is not known (the
 * plugin's failure text: CC5 may have recorded none, and an undo would then take back the change before it), so that head
 * says nothing of undo, nor does the head for values that could not all be read.
 */
function conformHead(r: ConformClothResult, item: string, sent: ReadonlyArray<keyof ConformValues>): string {
  const both = (name: keyof ConformValues): [number, number] | undefined => {
    const before = r.before?.[name];
    const after = r.after?.[name];
    return typeof before === "number" && typeof after === "number" ? [before, after] : undefined;
  };
  const changed = CONFORM_NAMES.some((name) => {
    const read = both(name);
    return read !== undefined && read[0] !== read[1];
  });
  if (changed) {
    return `CC5 set the cloth conform values of ${item} and recalculated its fit, in one undo step (undo takes it back):`;
  }
  if (sent.every((name) => both(name) !== undefined)) {
    return `CC5 kept every value sent for ${item} as it was (it reads the same before and after), so its fit was ` +
      "recalculated and nothing changed:";
  }
  return `CC5 recalculated the fit of ${item}; not every value sent could be read before and after, so whether one ` +
    "changed is not known:";
}

/**
 * The reply for conform_cloth: what CC5 did, as its read-back shows (conformHead), then before -> after for each setting
 * that was sent (in the plugin's order, whatever order the caller gave), then the plugin's notes (a value CC5 reads back
 * otherwise, a read-back that failed), then where to check the fit.
 */
function conformedText(r: ConformClothResult, item: string, settings: ConformValues): string {
  const sent = CONFORM_NAMES.filter((name) => settings[name] !== undefined);
  const lines = [conformHead(r, r.item ?? item, sent)];
  for (const name of sent) {
    lines.push(`- ${name}: ${conformValueText(r.before?.[name])} -> ${conformValueText(r.after?.[name])}`);
  }
  return [...lines, ...(r.notes ?? []), "Check the fit with check_fit or captures, and show the user."].join("\n");
}

/**
 * A worn-item list (F-61): the plugin answers an empty list both when nothing is worn and when the scene has no
 * character, so an empty list is told apart by reading the avatars (only then).
 */
async function wornList<T extends { name: string; id: number; type_name?: string }>(
  bridge: Pick<CC5Bridge, "getAvatars">,
  list: () => Promise<T[]>,
  none: string,
  heading: string,
): Promise<ToolResult> {
  try {
    const items = await list();
    let text: string;
    if (items.length === 0) {
      const avatars = await bridge.getAvatars();
      text = avatars?.length ? none : NO_AVATAR;
    } else {
      // CC5 5.2's cloth type is shown by name when the plugin sends type_name; 5.13's number was no garment kind (live: Boxers and Slim Jeans 1, T-shirt and socks 4).
      const line = (i: T) => `- ${i.name} (ID: ${i.id}${i.type_name ? `, type: ${i.type_name}` : ""})`;
      text = `${heading} (${items.length}):\n${items.map(line).join("\n")}`;
    }
    return { content: [{ type: "text" as const, text }] };
  } catch (err) {
    return bridgeErrorResult(err);
  }
}

export function registerContentTools(server: McpServer, bridge: CC5Bridge) {
  server.tool(
    "list_clothes",
    "List the clothing (including shoes and socks) the avatar wears, by name and ID, and from CC5 5.2 each garment's cloth type (Upper, Lower, Shoes, Gloves, Accessory, Coat, UpperUnderwear or LowerUnderwear), or say that none are applied, or that the scene has no character.",
    {},
    async () => wornList(bridge, () => bridge.listClothes(), "No clothes are applied.", "Clothes applied")
  );

  server.tool(
    "list_hair",
    "List the hair the avatar wears, by name and ID, or say that none are applied, or that the scene has no character.",
    {},
    async () => wornList(bridge, () => bridge.listHair(), "No hair is applied.", "Hair applied")
  );

  server.tool(
    "list_accessories",
    "List the accessories the avatar wears, by name and ID, or say that none are applied, or that the scene has no character.",
    {},
    async () => wornList(bridge, () => bridge.listAccessories(), "No accessories are applied.", "Accessories applied")
  );

  server.tool(
    "remove_scene_item",
    "Remove a clothing, hair, or accessory item from the avatar by name. Use list_clothes, list_hair, or list_accessories first to find item names.",
    {
      item_name: z.string().max(256).describe("Name of the item to remove"),
    },
    async ({ item_name }) => bridgeCall(
      () => bridge.removeSceneItem(item_name),
      (result) => result.success
        ? `Removed item: ${result.removed}`
        : `Failed: ${result.error}`,
    )
  );

  server.tool(
    "browse_content",
    BROWSE_DESCRIPTION,
    {
      folder_type: z.enum([
        "cloth_upper", "cloth_lower", "cloth", "underwear", "gloves", "cloth_other", "shoes",
        "accessory_head", "accessory_body", "accessory_other",
        "pose", "motion", "expression", "props", "light", "camera", "character",
        "makeup_full", "makeup_foundation", "makeup_eye", "makeup_lip",
        "image_layer", "skingen", "wrinkle_mask", "texture", "hair", "eye",
      ]).default("cloth_upper")
        .describe("Content category. Wearables: cloth_upper/cloth_lower/cloth/underwear/gloves/cloth_other/shoes/accessory_head/accessory_body/accessory_other/hair/eye. Scene & animation: pose/motion/expression/props/light/camera/character. Skin & makeup: makeup_full/makeup_foundation/makeup_eye/makeup_lip/skingen. Image libraries texture/wrinkle_mask also list image files (for apply_skin_overlay and load_texture); image_layer holds CC5 .iImgLayer stage items, not overlay images. Load a returned content path with load_asset."),
    },
    async ({ folder_type }) => bridgeCall(
      () => bridge.browseContent(folder_type),
      (listing) => {
        const truncated = listing.length > 0 && isBrowseTruncation(listing[listing.length - 1]);
        const files = truncated ? listing.slice(0, -1) : listing;
        // TS-10: "No content folder resolved for '<category>'" (CC5 has no folder for it, or only the Custom root the
        // plugin leaves out) is an empty category, not a file.
        if (files.length === 0 || (files.length === 1 && files[0].startsWith("No content folder"))) {
          return `No content files found for category '${folder_type}'. Try search_content. ${STORE_HINT}`;
        }
        // CC5's other answers for a category it could not list (the prefixes search_content checks too): as they are.
        if (files.length === 1 && isBrowseError(files[0])) {
          return files[0];
        }
        // I-07: Lite Hair hairstyles are labelled and come after the others, so the 50 shown are full quality first.
        const hair = folder_type === "hair";
        const display = (hair ? liteHairLast(files, (f) => f) : files).slice(0, 50);
        let text = `Found ${files.length}${truncated ? "+" : ""} content file(s) for '${folder_type}':\n`;
        text += display.map(f => `- ${f}${hair ? liteHairLabel(f) : ""}`).join("\n");
        if (files.length > 50) {
          text += `\n... and ${files.length - 50} more`;
        }
        if (truncated) {
          text += `\nCC5 lists at most ${files.length} files per category, so some are not shown: use search_content with keywords to find a specific item.`;
        }
        return text;
      },
    )
  );

  server.tool(
    "open_cloth_layer_settings",
    OPEN_CLOTH_LAYER_DESCRIPTION,
    {},
    async () => {
      try {
        const r = await bridge.openClothLayerSettings();
        if (!r.success) return errorResult(`Failed: ${r.error}`);
        return { content: [{ type: "text" as const, text: clothLayerText(r) }] };
      } catch (err) {
        const missing = missingActionText(err, "open_cloth_layer_settings");
        return missing === null ? bridgeErrorResult(err) : errorResult(missing);
      }
    }
  );

  server.tool(
    "conform_cloth",
    CONFORM_DESCRIPTION,
    {
      item_name: z.string().min(1).max(256).describe("Exact name of the worn garment, from list_clothes"),
      settings: CONFORM_SETTINGS
        .describe("One or more of IncreaseSize, Iteration, Margin, Smooth and SubdivisionLevel, each in the range of CC5's own control for it; no other name"),
    },
    async ({ item_name, settings }) => {
      try {
        const r = await bridge.conformCloth(item_name, settings);
        if (!r.success) return errorResult(`Failed: ${r.error}`);
        return { content: [{ type: "text" as const, text: conformedText(r, item_name, settings) }] };
      } catch (err) {
        const missing = missingActionText(err, "conform_cloth");
        return missing === null ? bridgeErrorResult(err) : errorResult(missing);
      }
    }
  );
}
