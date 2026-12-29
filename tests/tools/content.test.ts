import fs from "node:fs";
import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import { z } from "zod";
import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { InMemoryTransport } from "@modelcontextprotocol/sdk/inMemory.js";
import { BridgeHttpError, BridgeUnreachableError, CC5Bridge } from "../../src/cc5-bridge.js";
import {
  registerContentTools, isLiteHair, liteHairLabel, liteHairLast, CONFORM_BOUNDS, CONFORM_NAMES, LITE_HAIR_LABEL, NO_AVATAR,
} from "../../src/tools/content.js";
import { createMockBridge } from "../helpers/mock-bridge.js";
import type { MockBridge } from "../helpers/mock-bridge.js";
import { createMockServer } from "../helpers/mock-server.js";
import { PICK_RULE, STORE_HINT, STORE_RULE } from "../../src/prompts/content-rules.js";

let bridge: MockBridge;
let server: ReturnType<typeof createMockServer>;

beforeEach(() => {
  bridge = createMockBridge();
  server = createMockServer();
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  registerContentTools(server as any, bridge as any);
});

describe("browse_content", () => {
  it("does not promise overlay images from image_layer (live CC5 lists only .iImgLayer files there)", () => {
    const shape = server.tool.mock.calls.find((c) => c[0] === "browse_content")?.[2] as { folder_type: { description?: string } };
    expect(shape.folder_type.description).toContain("image_layer holds CC5 .iImgLayer");
    expect(shape.folder_type.description).not.toMatch(/image_layer\/texture/);
  });

  it("says when CC5 cut the list off at its cap, without counting the marker as a file", async () => {
    const files = Array.from({ length: 200 }, (_, i) => `C:/c/Shirt ${i}.ccCloth`);
    bridge.browseContent.mockResolvedValue([...files, "(truncated: more than 200 files matched; only the first 200 are listed)"]);
    const r = await server.getRegisteredTool("browse_content")({ folder_type: "cloth_upper" });
    expect(r.content[0].text).toContain("Found 200+ content file(s)");
    expect(r.content[0].text).toContain("use search_content");
    expect(r.content[0].text).not.toContain("(truncated");
  });

  it("lists a complete folder as before", async () => {
    bridge.browseContent.mockResolvedValue(["C:/s/Boots.ccShoes"]);
    const r = await server.getRegisteredTool("browse_content")({ folder_type: "shoes" });
    expect(r.content[0].text).toBe("Found 1 content file(s) for 'shoes':\n- C:/s/Boots.ccShoes");
  });

  it("lists the user's Custom content first, and gives the pick-list and store rules (F-72, I-02, I-03)", () => {
    const description = server.tool.mock.calls.find((c) => c[0] === "browse_content")?.[1] as string;
    expect(description).toContain("the user's own content from CC5's Custom tab (paths under 'Reallusion Custom', plus " +
      "'Shared Custom' and 'Shared Templates' when they hold content), the user's own first.");
    expect(description).toContain(PICK_RULE);
    expect(description).toContain(`If nothing listed fits, try search_content. ${STORE_RULE}`);
    expect(description).toContain("(pose/motion may be empty on a base install without content packs).");
    expect(description.length).toBeLessThan(2000);
  });

  it("answers an empty category as a result, not an error, and points to search_content and the store (I-02)", async () => {
    bridge.browseContent.mockResolvedValue([]);
    const r = await server.getRegisteredTool("browse_content")({ folder_type: "gloves" });
    expect(r.isError).toBeUndefined();
    expect(r.content[0].text).toBe(`No content files found for category 'gloves'. Try search_content. ${STORE_HINT}`);
  });

  // TS-10: the plugin answers a category CC5 resolves no folder for (or only the Custom root, which it leaves out) with
  // that one message in the list (cc5_api.browse_content). It is no file to load.
  it("answers 'No content folder resolved' like an empty category, never as a file found", async () => {
    bridge.browseContent.mockResolvedValue(["No content folder resolved for 'pose'"]);
    const r = await server.getRegisteredTool("browse_content")({ folder_type: "pose" });
    expect(r.isError).toBeUndefined();
    expect(r.content[0].text).toBe(`No content files found for category 'pose'. Try search_content. ${STORE_HINT}`);
    expect(r.content[0].text).not.toContain("Found 1 content file(s)");
  });

  it("still shows the plugin's other in-list errors as they are", async () => {
    for (const message of ["Unknown folder type: gown. Available: cloth_upper", "Error browsing content: boom",
      "Content browsing not available for 'pose' in this CC5 version"]) {
      bridge.browseContent.mockResolvedValue([message]);
      const r = await server.getRegisteredTool("browse_content")({ folder_type: "pose" });
      expect(r.content[0].text).toBe(message);
    }
  });
});

describe("worn-item lists (F-40)", () => {
  it("say plainly when nothing is applied", async () => {
    bridge.listClothes.mockResolvedValue([]);
    bridge.listHair.mockResolvedValue([]);
    bridge.listAccessories.mockResolvedValue([]);
    bridge.getAvatars.mockResolvedValue([{ name: "Kevin", id: "1", type: "avatar" }]);
    expect((await server.getRegisteredTool("list_clothes")({})).content[0].text).toBe("No clothes are applied.");
    expect((await server.getRegisteredTool("list_hair")({})).content[0].text).toBe("No hair is applied.");
    expect((await server.getRegisteredTool("list_accessories")({})).content[0].text).toBe("No accessories are applied.");
  });

  it("list what is applied by name and ID, without CC5's numeric type", async () => {
    // Live: Boxers and Slim Jeans were both type 1, the T-shirt and the socks both 4: not a garment kind.
    bridge.listClothes.mockResolvedValue([{ name: "Boxers", id: 11, type: 1 }, { name: "Basic T-shirts", id: 12, type: 4 }]);
    bridge.listHair.mockResolvedValue([{ name: "Oval Afro", id: 21, type: 1 }]);
    const clothes = (await server.getRegisteredTool("list_clothes")({})).content[0].text;
    expect(clothes).toBe("Clothes applied (2):\n- Boxers (ID: 11)\n- Basic T-shirts (ID: 12)");
    expect((await server.getRegisteredTool("list_hair")({})).content[0].text).toBe("Hair applied (1):\n- Oval Afro (ID: 21)");
  });

  it("list_clothes shows CC5 5.2's cloth type", async () => {
    // CC5 5.2 (plugin: cloth_type_name): the plugin sends type_name, and live CC4 Kevin's Boxers read LowerUnderwear.
    bridge.listClothes.mockResolvedValue([
      { name: "Boxers", id: 7, type: "7", type_name: "LowerUnderwear" },
      { name: "Boots", id: 8, type: "2", type_name: "Shoes" },
    ]);
    const clothes = (await server.getRegisteredTool("list_clothes")({})).content[0].text;
    expect(clothes).toBe("Clothes applied (2):\n- Boxers (ID: 7, type: LowerUnderwear)\n- Boots (ID: 8, type: Shoes)");
  });

  it("list_clothes shows the type only for the items the plugin named (a type the plugin could not name stays out)", async () => {
    bridge.listClothes.mockResolvedValue([
      { name: "Boxers", id: 7, type: "7", type_name: "LowerUnderwear" },
      { name: "Odd Cape", id: 9, type: "99" },
    ]);
    const clothes = (await server.getRegisteredTool("list_clothes")({})).content[0].text;
    expect(clothes).toBe("Clothes applied (2):\n- Boxers (ID: 7, type: LowerUnderwear)\n- Odd Cape (ID: 9)");
  });
});

// F-61: CC5 answers an empty list both when nothing is worn and when there is no character at all.
describe("worn-item lists with no character in the scene (F-61)", () => {
  const LISTS = ["list_clothes", "list_hair", "list_accessories"];

  it("say that the scene has no avatar, as a result, not an error", async () => {
    bridge.listClothes.mockResolvedValue([]);
    bridge.listHair.mockResolvedValue([]);
    bridge.listAccessories.mockResolvedValue([]);
    bridge.getAvatars.mockResolvedValue([]);
    for (const name of LISTS) {
      const r = await server.getRegisteredTool(name)({});
      expect(r.isError).toBeUndefined();
      expect(r.content[0].text).toBe(NO_AVATAR);
    }
    expect(NO_AVATAR).toBe("No avatar in the scene.");
  });

  it("read the avatars only when the list is empty", async () => {
    bridge.listClothes.mockResolvedValue([{ name: "Boxers", id: 11, type: 1 }]);
    bridge.listHair.mockResolvedValue([{ name: "Oval Afro", id: 21, type: 1 }]);
    bridge.listAccessories.mockResolvedValue([{ name: "Glasses", id: 31 }]);
    for (const name of LISTS) await server.getRegisteredTool(name)({});
    expect(bridge.getAvatars).not.toHaveBeenCalled();
  });

  it("report a failed avatar read, or a failed list, as a bridge error", async () => {
    bridge.listClothes.mockResolvedValue([]);
    bridge.getAvatars.mockRejectedValue(new Error("fetch failed"));
    const r = await server.getRegisteredTool("list_clothes")({});
    expect(r.isError).toBe(true);
    expect(r.content[0].text).toBe("CC5 bridge error: fetch failed");
    bridge.listHair.mockRejectedValue(new Error("fetch failed"));
    const hair = await server.getRegisteredTool("list_hair")({});
    expect(hair.isError).toBe(true);
    expect(hair.content[0].text).toContain("CC5 bridge error");
  });

  it("say so in their descriptions", () => {
    for (const name of LISTS) {
      const description = server.tool.mock.calls.find((c) => c[0] === name)?.[1] as string;
      expect(description.endsWith("or say that none are applied, or that the scene has no character.")).toBe(true);
    }
    for (const call of server.tool.mock.calls) expect((call[1] as string).length).toBeLessThan(2000);
  });
});

// I-07 (Chad, 2026-10-07): the Lite Hair sets are low-poly versions made for mobile games, "used only as a failsafe".
describe("browse_content's Lite Hair hairstyles (I-07)", () => {
  const LITE = "C:/Reallusion/Templates/Hair/Group/Lite Hair Female Vol. 1/Pixie.rlHair";
  const LITE_AFRO = "C:/Reallusion/Templates/Hair/Group/Lite Hair Afro Vol. 2/Puffs.rlHair";
  const BOB = "C:/Reallusion/Templates/Hair/Group/Prime Hairstyles/06_Ear length Bob.rlHair";
  const BUZZ = "C:/Reallusion/Templates/Hair/Group/Buzz Cut.rlHair";

  it("labels them and lists them after the other hairstyles, each group in its own order", async () => {
    bridge.browseContent.mockResolvedValue([LITE, BOB, LITE_AFRO, BUZZ]);
    const r = await server.getRegisteredTool("browse_content")({ folder_type: "hair" });
    expect(r.isError).toBeUndefined();
    expect(r.content[0].text).toBe("Found 4 content file(s) for 'hair':\n" + [
      `- ${BOB}`,
      `- ${BUZZ}`,
      `- ${LITE} - Lite Hair: low-poly mobile version, only as a fallback`,
      `- ${LITE_AFRO} - Lite Hair: low-poly mobile version, only as a fallback`,
    ].join("\n"));
  });

  it("shows the full-quality hairstyles first when the reply stops at 50", async () => {
    const lite = Array.from({ length: 30 }, (_, i) => `C:/T/Hair/Group/Lite Hair Male Vol. 1/Lite ${i}.rlHair`);
    const full = Array.from({ length: 30 }, (_, i) => `C:/T/Hair/Group/Prime Hairstyles/Prime ${i}.rlHair`);
    bridge.browseContent.mockResolvedValue([...lite, ...full]);
    const lines = (await server.getRegisteredTool("browse_content")({ folder_type: "hair" })).content[0].text.split("\n");
    expect(lines[0]).toBe("Found 60 content file(s) for 'hair':");
    expect(lines.slice(1, 31)).toEqual(full.map((f) => `- ${f}`));
    expect(lines[31]).toBe(`- ${lite[0]}${LITE_HAIR_LABEL}`);
    expect(lines.at(-1)).toBe("... and 10 more");
  });

  it("tells a Lite Hair folder by its name, with either slash, never by the file's own name", () => {
    expect(isLiteHair("C:\\T\\Hair\\Group\\Lite Hair Afro Vol. 1\\Puffs.rlHair")).toBe(true);
    expect(isLiteHair("$/Hair/Group/lite hair male vol. 3/Short.rlHair")).toBe(true);
    expect(isLiteHair("C:/T/Hair/Group/Prime Hairstyles/Lite Hair Bob.rlHair")).toBe(false);
    expect(isLiteHair("C:/T/Hair/Group/Satellite Hair/Bob.rlHair")).toBe(false);
    expect(liteHairLabel(LITE)).toBe(LITE_HAIR_LABEL);
    expect(liteHairLabel(BOB)).toBe("");
    expect(LITE_HAIR_LABEL).toBe(" - Lite Hair: low-poly mobile version, only as a fallback");
  });

  it("liteHairLast moves only the hair entries and leaves the others in place, as search_content's hits need", () => {
    const hits = [
      { folder: "cloth", path: "C:/T/Cloth/Shirt.ccCloth" },
      { folder: "hair", path: LITE },
      { folder: "hair", path: BOB },
      { folder: "hair", path: LITE_AFRO },
      { folder: "hair", path: BUZZ },
      { folder: "eye", path: "C:/T/Eye/Blue.ccEye" },
    ];
    expect(liteHairLast(hits, (h) => (h.folder === "hair" ? h.path : undefined)).map((h) => h.path))
      .toEqual(["C:/T/Cloth/Shirt.ccCloth", BOB, BUZZ, LITE, LITE_AFRO, "C:/T/Eye/Blue.ccEye"]);
    expect(hits[1].path).toBe(LITE);  // a new list: the hits themselves keep their order
  });

  it("labels and moves only the hair category's entries", async () => {
    bridge.browseContent.mockResolvedValue([LITE, "C:/s/Boots.ccShoes"]);
    const r = await server.getRegisteredTool("browse_content")({ folder_type: "shoes" });
    expect(r.content[0].text).toBe(`Found 2 content file(s) for 'shoes':\n- ${LITE}\n- C:/s/Boots.ccShoes`);
  });
});

describe("browse_content categories (F-41, F-42)", () => {
  it("offers the clothing and accessory categories CC5 really has", () => {
    const shape = server.tool.mock.calls.find((c) => c[0] === "browse_content")?.[2] as {
      folder_type: { safeParse: (v: unknown) => { success: boolean } };
    };
    for (const category of ["underwear", "gloves", "cloth_other", "accessory_other", "accessory_body"]) {
      expect(shape.folder_type.safeParse(category).success).toBe(true);
    }
  });
});

// ── open_cloth_layer_settings (CC5 5.2) ───────────────────────────────────────
//
// A garment's Cloth Type is set in CC5 5.2's Cloth Layer Settings panel. CC5's API cannot set it: RICloth.SetClotheType
// returns Success and types the garment Upper for any value other than Shoes or Gloves, so the MCP never calls it and
// only opens the panel for the user. Live the menu command is checkable and toggles a dock that is not modal; the plugin
// triggers it only while it is not checked (an open panel is left open) and answers already_open when it left it alone.

const OPEN = "open_cloth_layer_settings";
const openTool = () => server.getRegisteredTool(OPEN);
const openCall = () => server.tool.mock.calls.find((c) => c[0] === OPEN)!;
const openDescription = () => openCall()[1] as string;
const openShape = () => openCall()[2] as Record<string, z.ZodTypeAny>;

const REINSTALL =
  "The installed CC5 plugin predates open_cloth_layer_settings: reinstall it with install-plugin.ps1 (Administrator), then restart CC5.";
const OPENED_NOW = {
  success: true, already_open: false, object_name: "qtAllClothLevelAction", command: "Cloth Layer Settings",
};
const ALREADY_OPEN = { ...OPENED_NOW, already_open: true };

// The parts of both replies, written out so that a reworded reply is a deliberate change.
const TYPE_NOTE =
  "The user sets each garment's Cloth Type there. CC5's API cannot: RICloth.SetClotheType returns Success but sets Upper " +
  "for any value other than Shoes or Gloves, so this MCP never calls it. No garment was changed.";
const PANEL_NOTE =
  "The panel is not a modal dialog, so get_cc5_dialog does not report it and answer_cc5_dialog cannot click in it. " +
  "Once the user has set the types, list_clothes shows each garment's type.";

describe("open_cloth_layer_settings", () => {
  it("is registered with the other content tools and takes no parameters", () => {
    expect(server.tool.mock.calls.map((c) => c[0])).toEqual([
      "list_clothes", "list_hair", "list_accessories", "remove_scene_item", "browse_content", OPEN, "conform_cloth",
    ]);
    expect(openTool()).toBeTypeOf("function");
    expect(Object.keys(openShape())).toEqual([]);
  });

  it("opens a closed panel: names it, says where it is and what the user does there", async () => {
    bridge.openClothLayerSettings.mockResolvedValue(OPENED_NOW);
    const result = await openTool()({});
    expect(bridge.openClothLayerSettings).toHaveBeenCalledWith();
    expect(result.isError).toBeUndefined();
    expect(result.content).toHaveLength(1);
    expect(result.content[0].type).toBe("text");
    expect(result.content[0].text).toBe([
      'Opened CC5\'s Cloth Layer Settings panel beside the viewport (CC5 menu command "Cloth Layer Settings").',
      TYPE_NOTE,
      PANEL_NOTE,
    ].join("\n"));
  });

  it("says an open panel was left open, and why: the command is a toggle that would close it", async () => {
    bridge.openClothLayerSettings.mockResolvedValue(ALREADY_OPEN);
    const result = await openTool()({});
    expect(result.isError).toBeUndefined();
    expect(result.content[0].text).toBe([
      'CC5\'s Cloth Layer Settings panel is already open beside the viewport: its menu command "Cloth Layer Settings" is ' +
        "checked, so the command was not triggered again, because that would close the panel.",
      TYPE_NOTE,
      PANEL_NOTE,
    ].join("\n"));
    expect(result.content[0].text).not.toContain("Opened");
  });

  it("tells the user to set the type there and says the API cannot, in both replies", async () => {
    for (const planned of [OPENED_NOW, ALREADY_OPEN]) {
      bridge.openClothLayerSettings.mockResolvedValue(planned);
      const text = (await openTool()({})).content[0].text;
      expect(text).toContain("Cloth Layer Settings panel");
      expect(text).toContain("beside the viewport");
      expect(text).toContain("The user sets each garment's Cloth Type there.");
      expect(text).toContain("CC5's API cannot: RICloth.SetClotheType returns Success but sets Upper for any value other " +
        "than Shoes or Gloves");
      expect(text).toContain("this MCP never calls it");
      expect(text).toContain("get_cc5_dialog does not report it and answer_cc5_dialog cannot click in it");
    }
  });

  it("leaves the menu command out when the plugin sent no text for it", async () => {
    bridge.openClothLayerSettings.mockResolvedValue({ success: true, already_open: false });
    expect((await openTool()({})).content[0].text.split("\n")[0])
      .toBe("Opened CC5's Cloth Layer Settings panel beside the viewport.");
    bridge.openClothLayerSettings.mockResolvedValue({ success: true, already_open: true });
    expect((await openTool()({})).content[0].text.split("\n")[0]).toBe(
      "CC5's Cloth Layer Settings panel is already open beside the viewport: its menu command is checked, so the command " +
      "was not triggered again, because that would close the panel.");
  });

  it("does not take a reply without already_open for a panel that was left open", async () => {
    bridge.openClothLayerSettings.mockResolvedValue({ success: true, object_name: "qtAllClothLevelAction" });
    expect((await openTool()({})).content[0].text.startsWith("Opened CC5's Cloth Layer Settings panel")).toBe(true);
  });

  it("shows a failure the bridge returned as a result", async () => {
    bridge.openClothLayerSettings.mockResolvedValue({ success: false, error: "CC5 has no menu command qtAllClothLevelAction." });
    const result = await openTool()({});
    expect(result.content[0].text).toBe("Failed: CC5 has no menu command qtAllClothLevelAction.");
    expect(result.isError).toBe(true);
  });

  it("keeps CC5's own words for a refusal the bridge throws (it answers a failed command with 400)", async () => {
    for (const refusal of [
      "This tool needs Character Creator 5.2 or later (CC5 5.20+); this CC5 reports 5.13.2031. Update CC5 in the Reallusion Hub.",
      "CC5's menu command \"Cloth Layer Settings\" is disabled right now, so nothing was opened.",
      "CC5 has no menu command qtAllClothLevelAction (update CC5 or the plug-in that adds it).",
      "Could not resolve CC5 main window (RUi.GetMainWindow / shiboken2)",
    ]) {
      bridge.openClothLayerSettings.mockRejectedValue(new BridgeHttpError(refusal, 400));
      const result = await openTool()({});
      expect(result.content[0].text).toBe(refusal);
      expect(result.isError).toBe(true);
    }
  });

  it("gives an older plugin the reinstall text, not 'CC5 bridge error: Not found'", async () => {
    bridge.openClothLayerSettings.mockRejectedValue(new BridgeHttpError("Not found: /scene/cloth_layer_settings", 404));
    const result = await openTool()({});
    expect(result.content[0].text).toBe(REINSTALL);
    expect(result.content[0].text).not.toContain("CC5 bridge error");
    expect(result.isError).toBe(true);
  });

  it("still says 'Is CC5 running' when CC5 could not be reached, and shows other errors as they are", async () => {
    bridge.openClothLayerSettings.mockRejectedValue(new BridgeUnreachableError("fetch failed (connect ECONNREFUSED 127.0.0.1:5101)"));
    const down = await openTool()({});
    expect(down.content[0].text).toBe(
      "CC5 bridge error: fetch failed (connect ECONNREFUSED 127.0.0.1:5101). Is CC5 running with the MCP Bridge plugin?");
    expect(down.isError).toBe(true);
    bridge.openClothLayerSettings.mockRejectedValue(new Error("boom"));
    const other = await openTool()({});
    expect(other.content[0].text).toBe("CC5 bridge error: boom");
    expect(other.isError).toBe(true);
  });
});

describe("open_cloth_layer_settings description", () => {
  it("stays under 2,000 characters", () => {
    expect(openDescription().length).toBeLessThan(2000);
  });

  it("says it needs CC5 5.2 and names the panel and where it is", () => {
    expect(openDescription()).toContain("needs CC5 5.2 or later");
    expect(openDescription()).toContain("Cloth Layer Settings panel (Window > Cloth Layer Settings)");
    expect(openDescription()).toContain("beside the viewport");
  });

  it("says the user sets each garment's Cloth Type there and the API cannot, so the MCP never calls SetClotheType", () => {
    expect(openDescription()).toContain("A garment's Cloth Type");
    expect(openDescription()).toContain("is set in that panel, by the user");
    expect(openDescription()).toContain("CC5's API cannot set it");
    expect(openDescription()).toContain("RICloth.SetClotheType returns Success but types the garment Upper for any value " +
      "other than Shoes or Gloves");
    expect(openDescription()).toContain("this MCP never calls it");
  });

  it("says when to use it: a wrong type shown by list_clothes, a load's change report or transfer_skin_weights", () => {
    expect(openDescription()).toContain("list_clothes");
    expect(openDescription()).toContain("change report");
    expect(openDescription()).toContain("transfer_skin_weights");
  });

  it("says the command is a toggle and an open panel is left open", () => {
    expect(openDescription()).toContain("a toggle");
    expect(openDescription()).toContain("when the panel is already open it is left as it is");
    expect(openDescription()).toContain("would close it");
  });

  it("says the panel is not a modal dialog: get_cc5_dialog does not report it and answer_cc5_dialog cannot click in it", () => {
    expect(openDescription()).toContain("not a modal dialog");
    expect(openDescription()).toContain("get_cc5_dialog does not report it");
    expect(openDescription()).toContain("answer_cc5_dialog cannot click in it");
  });
});

// Other texts already send the agent to this tool by name: the change report's underwear line, transfer_skin_weights'
// description and the plugin's Upper note. A name that is misspelled there, or a tool that was renamed, would send it to
// nothing, so every mention in the sources must be the name of a tool that is registered.
describe("every mention of open_cloth_layer_settings in src/ and cc5-plugin/", () => {
  const repoRoot = new URL("../../", import.meta.url);

  /** The files below `dir` (a folder of the repo) with one of these extensions: their path from the repo root, and text. */
  function sources(dir: string, ...extensions: string[]): Array<{ file: string; text: string }> {
    const folder = new URL(`${dir}/`, repoRoot);
    return (fs.readdirSync(folder, { recursive: true }) as string[])
      .map((name) => name.replace(/\\/g, "/"))
      .filter((name) => extensions.some((extension) => name.endsWith(extension)))
      .map((name) => ({ file: `${dir}/${name}`, text: fs.readFileSync(new URL(name, folder), "utf-8") }));
  }

  it("names a registered tool, exactly", () => {
    const registered = new Set(server.tool.mock.calls.map((c) => c[0] as string));
    expect(registered.has(OPEN)).toBe(true);
    // The stem is looser than the name, so a misspelling (open_cloth_layers, open_cloth_layer_setting) is found too.
    const mentions = [...sources("src", ".ts"), ...sources("cc5-plugin", ".py")]
      .flatMap(({ file, text }) => [...text.matchAll(/\bopen_cloth\w*/g)].map((m) => ({ file, name: m[0] })));
    for (const { file, name } of mentions) {
      expect(registered.has(name), `${file} mentions ${name}, which is not a registered tool`).toBe(true);
    }
    // The scan finds the texts that already point to the tool (it is not vacuous).
    const files = new Set(mentions.map((m) => m.file));
    for (const file of ["src/change-report.ts", "src/tools/ai-mesh.ts", "src/tools/content.ts", "cc5-plugin/cc5_scene.py"]) {
      expect(files.has(file), `${file} should mention ${OPEN}`).toBe(true);
    }
  });
});

// ── conform_cloth (CC5 5.2) ───────────────────────────────────────────────────
//
// Live (CC5 5.2, Slim Jeans worn by CC4 Kevin): RICloth.GetClothConformValue read a value for exactly five names and -1 for
// every other name tried. SetClothConformValue("IncreaseSize", 3) and CalculateCollision made the jeans visibly looser, and
// BeginAction("Conform Cloth") around the sets and the recalculation was one undo step. The plugin refuses any other name, an
// accessory, hair, a name that more than one worn item has and a garment whose conforming is not on, and reads every value
// back after the change.

const CONFORM = "conform_cloth";
const conformTool = () => server.getRegisteredTool(CONFORM);
const conformCall = () => server.tool.mock.calls.find((c) => c[0] === CONFORM)!;
const conformDescription = () => conformCall()[1] as string;
const conformShape = () => conformCall()[2] as z.ZodRawShape;
const conformSchema = () => z.object(conformShape());
/** The settings object inside the refinement that asks for at least one setting. */
const settingsFields = () =>
  (conformShape().settings as z.ZodEffects<z.ZodObject<z.ZodRawShape>>).innerType().shape as Record<string, z.ZodTypeAny>;

const CONFORM_REINSTALL =
  "The installed CC5 plugin predates conform_cloth: reinstall it with install-plugin.ps1 (Administrator), then restart CC5.";
const LIVE_CONFORM = { IncreaseSize: 0, Iteration: 1, Margin: 0.1, Smooth: 0, SubdivisionLevel: 2 };
const CONFORMED = {
  success: true, item: "Slim Jeans", before: LIVE_CONFORM, after: { ...LIVE_CONFORM, IncreaseSize: 3 }, notes: [],
};
// The parts of the reply, written out so that a reworded reply is a deliberate change.
const CONFORMED_HEAD =
  "CC5 set the cloth conform values of Slim Jeans and recalculated its fit, in one undo step (undo takes it back):";
// An undo step is promised only when the read-back shows a value changed. Whether a set that changed nothing records
// one is not known (the plugin's failure text says CC5 may then have recorded none), so these heads leave undo out.
const KEPT_HEAD = "CC5 kept every value sent for Slim Jeans as it was (it reads the same before and after), so its fit " +
  "was recalculated and nothing changed:";
const NOT_KNOWN_HEAD = "CC5 recalculated the fit of Slim Jeans; not every value sent could be read before and after, so " +
  "whether one changed is not known:";
const CHECK_FIT = "Check the fit with check_fit or captures, and show the user.";

describe("conform_cloth", () => {
  it("sends only the settings given, and lists before -> after for each", async () => {
    bridge.conformCloth.mockResolvedValue(CONFORMED);
    const result = await conformTool()({ item_name: "Slim Jeans", settings: { IncreaseSize: 3 } });
    expect(bridge.conformCloth).toHaveBeenCalledWith("Slim Jeans", { IncreaseSize: 3 });
    expect(result.isError).toBeUndefined();
    expect(result.content).toHaveLength(1);
    expect(result.content[0].type).toBe("text");
    expect(result.content[0].text).toBe([CONFORMED_HEAD, "- IncreaseSize: 0 -> 3", CHECK_FIT].join("\n"));
  });

  it("lists the settings in the plugin's order whatever order they came in, and none that was not sent", async () => {
    bridge.conformCloth.mockResolvedValue({ ...CONFORMED, after: { ...LIVE_CONFORM, IncreaseSize: 3, Margin: 0.2 } });
    const result = await conformTool()({ item_name: "Slim Jeans", settings: { Margin: 0.2, IncreaseSize: 3 } });
    expect(result.content[0].text).toBe(
      [CONFORMED_HEAD, "- IncreaseSize: 0 -> 3", "- Margin: 0.1 -> 0.2", CHECK_FIT].join("\n"));
    for (const name of ["Iteration", "Smooth", "SubdivisionLevel"]) expect(result.content[0].text).not.toContain(name);
  });

  it("shows the plugin's WARNING when CC5 reads back another value than the one asked, as a result, not an error", async () => {
    const warning = "WARNING: CC5 reads IncreaseSize as 2 after the change, not the 3 asked.";
    bridge.conformCloth.mockResolvedValue({ ...CONFORMED, after: { ...LIVE_CONFORM, IncreaseSize: 2 }, notes: [warning] });
    const result = await conformTool()({ item_name: "Slim Jeans", settings: { IncreaseSize: 3 } });
    expect(result.content[0].text).toBe([CONFORMED_HEAD, "- IncreaseSize: 0 -> 2", warning, CHECK_FIT].join("\n"));
    // CC5 ran the step: it is in CC5's undo history, so the reply is no error.
    expect(result.isError).toBeUndefined();
  });

  it("says 'not read' for a value the plugin could not give, next to its WARNING, and promises no undo step", async () => {
    const warning = "WARNING: CC5 could not read the conform values back after the change (gone), so what it stored is " +
      "not confirmed: check the fit with check_fit or captures.";
    const unread = { IncreaseSize: null, Iteration: null, Margin: null, Smooth: null, SubdivisionLevel: null };
    bridge.conformCloth.mockResolvedValue({ ...CONFORMED, after: unread, notes: [warning] });
    const result = await conformTool()({ item_name: "Slim Jeans", settings: { IncreaseSize: 3, Smooth: 1 } });
    expect(result.content[0].text).toBe([
      NOT_KNOWN_HEAD, "- IncreaseSize: 0 -> not read", "- Smooth: 0 -> not read", warning, CHECK_FIT,
    ].join("\n"));
    expect(result.content[0].text).not.toContain("undo");
  });

  it("does not say nothing changed when one value sent reads the same and another could not be read", async () => {
    bridge.conformCloth.mockResolvedValue({ ...CONFORMED, after: { ...LIVE_CONFORM, Iteration: null } });
    const result = await conformTool()({ item_name: "Slim Jeans", settings: { Margin: 0.1, Iteration: 1 } });
    expect(result.content[0].text).toBe(
      [NOT_KNOWN_HEAD, "- Iteration: 1 -> not read", "- Margin: 0.1 -> 0.1", CHECK_FIT].join("\n"));
  });

  it("claims no value the plugin did not send", async () => {
    bridge.conformCloth.mockResolvedValue({ success: true });
    const result = await conformTool()({ item_name: "Slim Jeans", settings: { Margin: 0.2 } });
    expect(result.content[0].text).toBe([NOT_KNOWN_HEAD, "- Margin: not read -> not read", CHECK_FIT].join("\n"));
  });

  // The head said "CC5 set the cloth conform values ... in one undo step (undo takes it back)" whatever CC5 read back.
  it("says plainly that CC5 kept every value, and promises no undo step, when each reads as before", async () => {
    // The value already held, and a value CC5 did not take (the plugin's WARNING says which).
    const kept = "WARNING: CC5 reads IncreaseSize as 0 after the change, not the 3 asked.";
    for (const [settings, notes] of [[{ IncreaseSize: 0, Margin: 0.1 }, []], [{ IncreaseSize: 3 }, [kept]]] as const) {
      bridge.conformCloth.mockResolvedValue({ ...CONFORMED, after: LIVE_CONFORM, notes: [...notes] });
      const result = await conformTool()({ item_name: "Slim Jeans", settings });
      const lines = Object.keys(settings).map((name) => `- ${name}: ${LIVE_CONFORM[name as keyof typeof LIVE_CONFORM]} ` +
        `-> ${LIVE_CONFORM[name as keyof typeof LIVE_CONFORM]}`);
      expect(result.content[0].text).toBe([KEPT_HEAD, ...lines, ...notes, CHECK_FIT].join("\n"));
      expect(result.content[0].text).not.toContain("undo");
      expect(result.isError).toBeUndefined();
    }
  });

  it("promises the undo step when one value sent changed, whatever the others read", async () => {
    bridge.conformCloth.mockResolvedValue({ ...CONFORMED, after: { ...LIVE_CONFORM, IncreaseSize: 3, Smooth: null } });
    const result = await conformTool()({ item_name: "Slim Jeans", settings: { IncreaseSize: 3, Margin: 0.1, Smooth: 1 } });
    expect(result.content[0].text).toBe([CONFORMED_HEAD, "- IncreaseSize: 0 -> 3", "- Margin: 0.1 -> 0.1",
      "- Smooth: 0 -> not read", CHECK_FIT].join("\n"));
    // A value read back changed that was not sent counts too, as the plugin's own failure text counts every value
    // (cc5_scene.py _conform_failure): there is a change to undo.
    bridge.conformCloth.mockResolvedValue({ ...CONFORMED, after: { ...LIVE_CONFORM, Iteration: 2 } });
    const unsent = await conformTool()({ item_name: "Slim Jeans", settings: { Margin: 0.1 } });
    expect(unsent.content[0].text).toBe([CONFORMED_HEAD, "- Margin: 0.1 -> 0.1", CHECK_FIT].join("\n"));
  });

  it("shows a failure the bridge returned as a result", async () => {
    const off = "Cloth conforming is not on for Boxers in CC5 (IsClothConformingEnable did not read True), so nothing " +
      "was changed: this tool does not switch it on.";
    bridge.conformCloth.mockResolvedValue({ success: false, error: off });
    const result = await conformTool()({ item_name: "Boxers", settings: { IncreaseSize: 3 } });
    expect(result.content[0].text).toBe(`Failed: ${off}`);
    expect(result.isError).toBe(true);
  });

  it("keeps the plugin's own words for a refusal the bridge throws (it answers a failed command with 400)", async () => {
    for (const refusal of [
      "Cloth conform works on clothing only: Hat_1 is an accessory, and only the garments list_clothes lists can be " +
        "conformed. Nothing was changed.",
      "Only these cloth conform settings are verified on CC5 5.2: IncreaseSize, Iteration, Margin, Smooth, " +
        "SubdivisionLevel. Not sent: 'Thickness'. Live, CC5 read -1 for every other name tried (names with spaces too), so " +
        "no other name can be checked. Nothing was changed.",
      "2 worn items are named Slim Jeans: Slim Jeans (clothing, worn by Kevin); Slim Jeans (clothing, worn by Amy). " +
        "Nothing was changed: the name must match exactly one worn item.",
      "CC5 could not conform Slim Jeans: CalculateCollision: SWIG. CC5 now reads IncreaseSize 0 -> 3: undo takes back " +
        "this Conform Cloth step.",
      "This tool needs Character Creator 5.2 or later (CC5 5.20+); this CC5 reports 5.13.2031. Update CC5 in the " +
        "Reallusion Hub.",
    ]) {
      bridge.conformCloth.mockRejectedValue(new BridgeHttpError(refusal, 400));
      const result = await conformTool()({ item_name: "Slim Jeans", settings: { IncreaseSize: 3 } });
      expect(result.content[0].text).toBe(refusal);
      expect(result.isError).toBe(true);
    }
  });

  it("gives an older plugin the reinstall text, not 'CC5 bridge error: Not found'", async () => {
    bridge.conformCloth.mockRejectedValue(new BridgeHttpError("Not found: /scene/conform_cloth", 404));
    const result = await conformTool()({ item_name: "Slim Jeans", settings: { IncreaseSize: 3 } });
    expect(result.content[0].text).toBe(CONFORM_REINSTALL);
    expect(result.content[0].text).not.toContain("CC5 bridge error");
    expect(result.isError).toBe(true);
  });

  it("gives the reinstall text for the 404 the real client gets from an older plugin's server.py", async () => {
    const body = { error: "Not found: /scene/conform_cloth" };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({
      ok: false, status: 404, json: () => Promise.resolve(body), text: () => Promise.resolve(JSON.stringify(body)),
    }));
    try {
      const real = createMockServer();
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      registerContentTools(real as any, new CC5Bridge("http://localhost:5101"));
      const result = await real.getRegisteredTool(CONFORM)({ item_name: "Slim Jeans", settings: { IncreaseSize: 3 } });
      expect(result.content[0].text).toBe(CONFORM_REINSTALL);
      expect(result.isError).toBe(true);
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("still says 'Is CC5 running' when CC5 could not be reached, and shows other errors as they are", async () => {
    bridge.conformCloth.mockRejectedValue(new BridgeUnreachableError("fetch failed (connect ECONNREFUSED 127.0.0.1:5101)"));
    const down = await conformTool()({ item_name: "Slim Jeans", settings: { IncreaseSize: 3 } });
    expect(down.content[0].text).toBe(
      "CC5 bridge error: fetch failed (connect ECONNREFUSED 127.0.0.1:5101). Is CC5 running with the MCP Bridge plugin?");
    expect(down.isError).toBe(true);
    bridge.conformCloth.mockRejectedValue(new Error("boom"));
    const other = await conformTool()({ item_name: "Slim Jeans", settings: { IncreaseSize: 3 } });
    expect(other.content[0].text).toBe("CC5 bridge error: boom");
    expect(other.isError).toBe(true);
  });
});

describe("conform_cloth schema", () => {
  const parse = (settings: unknown) => conformSchema().safeParse({ item_name: "Slim Jeans", settings });

  it("takes the garment's name and one or more of the five settings, each a number", () => {
    expect(conformSchema().parse({ item_name: "Slim Jeans", settings: { IncreaseSize: 3 } }))
      .toEqual({ item_name: "Slim Jeans", settings: { IncreaseSize: 3 } });
    const all = { IncreaseSize: 3, Iteration: 2, Margin: 0.2, Smooth: 1, SubdivisionLevel: 1 };
    expect(conformSchema().parse({ item_name: "Slim Jeans", settings: all }).settings).toEqual(all);
    for (const name of CONFORM_NAMES) expect(parse({ [name]: 1 }).success, name).toBe(true);
  });

  // Ruling R31: CC5's own conform controls (live, 2026-10-31) take IncreaseSize 0-5, Margin 0-3, Iteration 0-3,
  // SubdivisionLevel 0-3 and Smooth 0-5, the last three whole numbers. Iteration and SubdivisionLevel are counts that scale
  // CalculateCollision's work on CC5's main thread.
  it("takes each value only within the range of CC5's own control for it, a whole number where that control takes one", () => {
    const within = { IncreaseSize: [0, 0.123456, 2.75, 5], Iteration: [0, 1, 3], Margin: [0, 0.25, 3], Smooth: [0, 4, 5],
      SubdivisionLevel: [0, 2, 3] };
    const outside = { IncreaseSize: [-0.5, 5.01, 1000], Iteration: [-1, 4, 1000, 1.5], Margin: [-1, 3.5],
      Smooth: [-1, 6, 0.5], SubdivisionLevel: [-1, 4, 40, 2.5] };
    for (const [name, values] of Object.entries(within)) {
      for (const value of values) expect(parse({ [name]: value }).success, `${name} ${value}`).toBe(true);
    }
    for (const [name, values] of Object.entries(outside)) {
      for (const value of values) expect(parse({ [name]: value }).success, `${name} ${value}`).toBe(false);
    }
  });

  it("bounds each setting as the plugin does (cc5_scene.py CONFORM_BOUNDS)", () => {
    const plugin = fs.readFileSync(new URL("../../cc5-plugin/cc5_scene.py", import.meta.url), "utf-8");
    const block = /^CONFORM_BOUNDS = \{\r?\n([\s\S]*?)^\}/m.exec(plugin)?.[1] ?? "";
    const entries = [...block.matchAll(/^ {4}"(\w+)": \((\d+(?:\.\d+)?), (\d+(?:\.\d+)?), (True|False)\),\r?$/gm)]
      .map(([, name, min, max, whole]) => [name, { min: Number(min), max: Number(max), whole: whole === "True" }]);
    expect(entries).toHaveLength(5);
    expect(Object.fromEntries(entries)).toEqual(CONFORM_BOUNDS);
    expect(Object.keys(CONFORM_BOUNDS)).toEqual([...CONFORM_NAMES]);
    expect(CONFORM_BOUNDS).toEqual({
      IncreaseSize: { min: 0, max: 5, whole: false }, Iteration: { min: 0, max: 3, whole: true },
      Margin: { min: 0, max: 3, whole: false }, Smooth: { min: 0, max: 5, whole: true },
      SubdivisionLevel: { min: 0, max: 3, whole: true },
    });
  });

  it("refuses settings that name no setting, and says which it takes", () => {
    const r = parse({});
    expect(r.success).toBe(false);
    expect(r.error?.issues.map((issue) => issue.message))
      .toEqual(["Give at least one of IncreaseSize, Iteration, Margin, Smooth or SubdivisionLevel"]);
  });

  it("refuses any other name, also one with a space or in another case, alone or beside a verified one", () => {
    for (const name of ["Increase Size", "increasesize", "Thickness", "CloseFitting", "TuckInBlendRange", "Range", ""]) {
      expect(parse({ [name]: 1 }).success, name).toBe(false);
      expect(parse({ IncreaseSize: 3, [name]: 1 }).success, name).toBe(false);
    }
  });

  it("refuses a value that is not a finite number", () => {
    for (const value of [Number.NaN, Number.POSITIVE_INFINITY, Number.NEGATIVE_INFINITY, "3", null, true, [3]]) {
      expect(parse({ IncreaseSize: value }).success, String(value)).toBe(false);
    }
  });

  it("refuses a missing, empty or very long item name, and missing or non-object settings", () => {
    expect(conformSchema().safeParse({ settings: { IncreaseSize: 3 } }).success).toBe(false);
    expect(conformSchema().safeParse({ item_name: "", settings: { IncreaseSize: 3 } }).success).toBe(false);
    expect(conformSchema().safeParse({ item_name: "x".repeat(257), settings: { IncreaseSize: 3 } }).success).toBe(false);
    expect(conformSchema().safeParse({ item_name: "Slim Jeans" }).success).toBe(false);
    for (const settings of [3, "IncreaseSize", [3], null]) expect(parse(settings).success, String(settings)).toBe(false);
  });

  it("offers exactly the names the plugin verifies (cc5_scene.py VERIFIED_CONFORM_NAMES), in its order", () => {
    const plugin = fs.readFileSync(new URL("../../cc5-plugin/cc5_scene.py", import.meta.url), "utf-8");
    const line = /^VERIFIED_CONFORM_NAMES = \(([^)]*)\)\r?$/m.exec(plugin)?.[1] ?? "";
    const verified = [...line.matchAll(/"([^"]+)"/g)].map((m) => m[1]);
    expect(verified).toEqual(["IncreaseSize", "Iteration", "Margin", "Smooth", "SubdivisionLevel"]);
    expect([...CONFORM_NAMES]).toEqual(verified);
    expect(Object.keys(settingsFields())).toEqual(verified);
  });
});

describe("conform_cloth description", () => {
  it("stays under 2,000 characters", () => {
    expect(conformDescription().length).toBeLessThan(2000);
  });

  it("says it needs CC5 5.2, recalculates the fit, and is one undo step", () => {
    expect(conformDescription()).toContain("needs CC5 5.2 or later");
    expect(conformDescription()).toContain("let CC5 recalculate its fit");
    expect(conformDescription()).toContain("one undo step (Conform Cloth)");
    expect(conformDescription()).toContain("one undo put the values and the shape back");
  });

  it("says what each name is as far as live checks showed: IncreaseSize loosened the jeans, the other four only read back", () => {
    for (const name of CONFORM_NAMES) expect(conformDescription()).toContain(name);
    expect(conformDescription()).toContain("IncreaseSize read 0, and 3 made the jeans visibly looser");
    expect(conformDescription()).toContain(
      "Iteration read 1, Margin 0.1, Smooth 0 and SubdivisionLevel 2, but for these four only the read-back was checked, " +
      "not what they change");
    expect(settingsFields().IncreaseSize.description)
      .toBe("A number from 0 to 5, as CC5's own control takes. Read 0 on Slim Jeans; 3 made them visibly looser (live)");
    for (const [name, range, read] of [["Iteration", "A whole number from 0 to 3", "1"], ["Margin", "A number from 0 to 3", "0.1"],
      ["Smooth", "A whole number from 0 to 5", "0"], ["SubdivisionLevel", "A whole number from 0 to 3", "2"]]) {
      expect(settingsFields()[name].description, name)
        .toBe(`${range}, as CC5's own control takes. Read ${read} on Slim Jeans; only its read-back was checked, not what it changes`);
    }
  });

  it("says every other name tried read -1 and any other name is refused, and gives CC5's own range for each value", () => {
    expect(conformDescription())
      .toContain("every other name tried read -1 (not known to CC5), and any other name is refused");
    expect(conformDescription()).toContain(
      "Each value must lie in the range of CC5's own control for it (read live): IncreaseSize 0 to 5, Margin 0 to 3, " +
      "Iteration 0 to 3, SubdivisionLevel 0 to 3 and Smooth 0 to 5, the last three whole numbers; any other value is " +
      "refused before CC5 is asked anything");
    expect(conformDescription()).not.toContain("sets no limits of its own");
    expect(conformDescription()).not.toContain("ranges in CC5 are not known");
    expect(conformDescription()).toContain("the reply says when CC5 holds another value than the one asked");
  });

  it("names the refusals: accessories and hair, a name more than one worn item has, conforming that is not on", () => {
    expect(conformDescription()).toContain("accessories and hair are refused");
    expect(conformDescription()).toContain("more than one worn item");
    expect(conformDescription()).toContain("the tool never picks one");
    expect(conformDescription()).toContain("whose cloth conforming is not on in CC5 is refused, and this tool never switches it on");
  });

  it("says to check the fit with check_fit or captures", () => {
    expect(conformDescription()).toContain("Check the fit afterwards with check_fit or captures");
  });
});

describe("conform_cloth over the MCP SDK", () => {
  let client: Client;

  beforeEach(async () => {
    const sdkServer = new McpServer({ name: "cc5-test", version: "0.0.0" });
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    registerContentTools(sdkServer, bridge as any);
    const [clientSide, serverSide] = InMemoryTransport.createLinkedPair();
    client = new Client({ name: "test-client", version: "0.0.0" });
    await Promise.all([sdkServer.connect(serverSide), client.connect(clientSide)]);
  });

  afterEach(async () => {
    await client.close();
  });

  it("lists settings with exactly the five names, each a number within CC5's own range, and no other name", async () => {
    const { tools } = await client.listTools();
    const schema = tools.find((t) => t.name === CONFORM)?.inputSchema as {
      required?: string[];
      properties: Record<string, { properties?: Record<string, { type?: string }>; additionalProperties?: unknown }>;
    };
    expect(schema.required).toEqual(["item_name", "settings"]);
    const settings = schema.properties.settings;
    expect(Object.keys(settings.properties ?? {})).toEqual([...CONFORM_NAMES]);
    for (const name of CONFORM_NAMES) {
      const { min, max, whole } = CONFORM_BOUNDS[name];
      expect(settings.properties?.[name], name).toMatchObject({ type: whole ? "integer" : "number", minimum: min, maximum: max });
    }
    expect(settings.additionalProperties).toBe(false);
  });

  it("refuses settings that name no setting, or another name, before CC5 is asked anything", async () => {
    for (const settings of [{}, { Thickness: 1 }, { IncreaseSize: 3, "Increase Size": 1 }]) {
      const r = await client.callTool({ name: CONFORM, arguments: { item_name: "Slim Jeans", settings } });
      expect(r.isError, JSON.stringify(settings)).toBe(true);
    }
    expect(bridge.conformCloth).not.toHaveBeenCalled();
  });

  it("passes the settings it was given to the bridge", async () => {
    bridge.conformCloth.mockResolvedValue(CONFORMED);
    const r = await client.callTool({ name: CONFORM, arguments: { item_name: "Slim Jeans", settings: { IncreaseSize: 3 } } });
    expect(r.isError).toBeFalsy();
    expect(bridge.conformCloth).toHaveBeenCalledWith("Slim Jeans", { IncreaseSize: 3 });
  });
});
