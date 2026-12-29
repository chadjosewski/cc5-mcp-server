/**
 * Unit tests for registerAiMeshTools (CC5 5.2): transfer_skin_weights, open_ai_mesh_generator and list_ai_meshes.
 *
 * RIAccessory.TransferSkinWeight turns a worn accessory into skinned clothing. Live (CC5 5.2, Hat_Brown) it returned Success
 * for every template name tried, including one that does not exist, and the hat came out as clothing each time, typed Upper
 * unless the template was Gloves or Shoes; one undo put it back. The plugin therefore accepts only Default, Gloves and
 * Shoes (cc5_scene.py VERIFIED_TEMPLATES), refuses hair and a name that more than one worn item has, and reads the item's
 * group back from CC5 after the call. open_window=true transfers nothing: it selects the item and opens CC5's own command.
 *
 * open_ai_mesh_generator only runs a menu command, so the AI Mesh Generator panel (or its Task Queue window) is open for the
 * user: nothing is filled in, no button is clicked and no generation is started, because a generation spends the user's AI
 * Points. list_ai_meshes only reads the generator's output folders from disk (the layout is Reallusion's manual's; live on
 * CC5 5.2 one generation was saved as it says). The two notes the plugin sends with a successful open are read from
 * cc5_builder.py.
 */

import fs from "node:fs";
import { describe, it, expect, beforeEach } from "vitest";
import { z } from "zod";
import { BridgeHttpError, BridgeUnreachableError } from "../../src/cc5-bridge.js";
import { registerAiMeshTools } from "../../src/tools/ai-mesh.js";
import { createMockBridge } from "../helpers/mock-bridge.js";
import type { MockBridge } from "../helpers/mock-bridge.js";
import { createMockServer } from "../helpers/mock-server.js";

let bridge: MockBridge;
let server: ReturnType<typeof createMockServer>;

beforeEach(() => {
  bridge = createMockBridge();
  server = createMockServer();
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  registerAiMeshTools(server as any, bridge as any);
});

const UPPER_NOTE =
  "CC5 typed it Upper; if that is wrong, fix it in Window > Cloth Layer Settings (open_cloth_layer_settings).";
const REINSTALL =
  "The installed CC5 plugin predates transfer_skin_weights: reinstall it with install-plugin.ps1 (Administrator), then restart CC5.";

const transfer = () => server.getRegisteredTool("transfer_skin_weights");
const registered = () => server.tool.mock.calls.find((c) => c[0] === "transfer_skin_weights")!;
const description = () => registered()[1] as string;
const shape = () => registered()[2] as Record<string, z.ZodTypeAny>;

const HAT_NOW_CLOTHING = {
  success: true, item: "Hat_Brown", template: "Default", group: "clothing", cloth_type_name: "Upper", notes: [UPPER_NOTE],
};

describe("registerAiMeshTools", () => {
  it("registers transfer_skin_weights, open_ai_mesh_generator and list_ai_meshes", () => {
    expect(server.tool).toHaveBeenCalledTimes(3);
    expect(transfer()).toBeTypeOf("function");
    expect(server.getRegisteredTool("open_ai_mesh_generator")).toBeTypeOf("function");
    expect(server.getRegisteredTool("list_ai_meshes")).toBeTypeOf("function");
  });
});

describe("transfer_skin_weights handler", () => {
  it("reports the new group and the cloth type CC5 gave it", async () => {
    bridge.transferSkinWeights.mockResolvedValue(HAT_NOW_CLOTHING);
    const result = await transfer()({ item_name: "Hat_Brown", template: "Default", open_window: false });
    expect(bridge.transferSkinWeights).toHaveBeenCalledWith("Hat_Brown", "Default", false);
    expect(result.isError).toBeUndefined();
    expect(result.content).toHaveLength(1);
    expect(result.content[0].type).toBe("text");
    expect(result.content[0].text).toBe(
      "Skin weights were transferred to Hat_Brown with CC5's Default template (one CC5 undo step). It is listed as clothing, type Upper.\n" +
      UPPER_NOTE);
  });

  // A garment is clothing before the call too, and CC5 reports Success for any template name (ruling R9), so for a garment
  // only a new name or another cloth type than the one read before the call (`before`) shows that CC5 changed it.
  it("for a garment CC5 changed nothing visible on, says only that CC5 reported success and where it lists it", async () => {
    bridge.transferSkinWeights.mockResolvedValue({
      success: true, item: "Slim Jeans", template: "Default", group: "clothing", cloth_type_name: "Lower",
      before: { name: "Slim Jeans", cloth_type_name: "Lower" }, notes: [],
    });
    const result = await transfer()({ item_name: "Slim Jeans", template: "Default", open_window: false });
    expect(result.content[0].text).toBe(
      "CC5 reported success for Slim Jeans (template Default); it is listed as clothing, type Lower.");
    expect(result.content[0].text).not.toContain("Skin weights were transferred");
    expect(result.content[0].text).not.toContain("now clothing");
    expect(result.isError).toBeUndefined();
  });

  it("says the weights were transferred to a garment that CC5 renamed, typed otherwise, or both", async () => {
    // Live A7: the Gloves template renamed the worn Slim Jeans to Slim_Jeans and typed it Gloves.
    const typedGloves = {
      success: true, item: "Slim Jeans", template: "Gloves", group: "clothing", cloth_type_name: "Gloves",
      before: { name: "Slim Jeans", cloth_type_name: "Lower" }, notes: [],
    };
    bridge.transferSkinWeights.mockResolvedValue({ ...typedGloves, renamed_to: "Slim_Jeans" });
    expect((await transfer()({ item_name: "Slim Jeans", template: "Gloves", open_window: false })).content[0].text).toBe(
      "Skin weights were transferred to Slim Jeans with CC5's Gloves template (one CC5 undo step). It is listed as " +
      "clothing, renamed by CC5 to Slim_Jeans, type Gloves.");
    bridge.transferSkinWeights.mockResolvedValue(typedGloves);
    expect((await transfer()({ item_name: "Slim Jeans", template: "Gloves", open_window: false })).content[0].text).toBe(
      "Skin weights were transferred to Slim Jeans with CC5's Gloves template (one CC5 undo step). It is listed as " +
      "clothing, type Gloves.");
    bridge.transferSkinWeights.mockResolvedValue({
      ...typedGloves, template: "Default", renamed_to: "Slim_Jeans", cloth_type_name: "Lower",
    });
    expect((await transfer()({ item_name: "Slim Jeans", template: "Default", open_window: false })).content[0].text).toBe(
      "Skin weights were transferred to Slim Jeans with CC5's Default template (one CC5 undo step). It is listed as " +
      "clothing, renamed by CC5 to Slim_Jeans, type Lower.");
  });

  it("does not take a type it could not compare for a change", async () => {
    // The type before the call could not be read, or the type after it: no change of type can be shown.
    for (const [before, after] of [[undefined, "Gloves"], ["Lower", undefined], [undefined, undefined]] as const) {
      bridge.transferSkinWeights.mockResolvedValue({
        success: true, item: "Slim Jeans", template: "Gloves", group: "clothing",
        ...(after ? { cloth_type_name: after } : {}),
        before: { name: "Slim Jeans", ...(before ? { cloth_type_name: before } : {}) }, notes: [],
      });
      const text = (await transfer()({ item_name: "Slim Jeans", template: "Gloves", open_window: false })).content[0].text;
      expect(text, `${before} -> ${after}`).toBe(
        `CC5 reported success for Slim Jeans (template Gloves); it is listed as clothing${after ? `, type ${after}` : ""}.`);
    }
  });

  it("keeps the plugin's notes under a garment's head, the Upper note included", async () => {
    bridge.transferSkinWeights.mockResolvedValue({
      success: true, item: "Shirt", template: "Default", group: "clothing", cloth_type_name: "Upper",
      before: { name: "Shirt", cloth_type_name: "Upper" }, notes: [UPPER_NOTE],
    });
    const result = await transfer()({ item_name: "Shirt", template: "Default", open_window: false });
    expect(result.content[0].text).toBe(
      `CC5 reported success for Shirt (template Default); it is listed as clothing, type Upper.\n${UPPER_NOTE}`);
  });

  it("words an accessory that is now listed as clothing as before: its change of group was read", async () => {
    bridge.transferSkinWeights.mockResolvedValue({
      success: true, item: "Cap Red", template: "Default", group: "clothing", cloth_type_name: "Upper", notes: [],
    });
    const result = await transfer()({ item_name: "Cap Red", template: "Default", open_window: false });
    expect(result.content[0].text).toBe(
      "Skin weights were transferred to Cap Red with CC5's Default template (one CC5 undo step). It is listed as clothing, type Upper.");
  });

  it("sends the template that was asked for", async () => {
    bridge.transferSkinWeights.mockResolvedValue({
      success: true, item: "Work_Glove", template: "Gloves", group: "clothing", cloth_type_name: "Gloves", notes: [],
    });
    const result = await transfer()({ item_name: "Work_Glove", template: "Gloves", open_window: false });
    expect(bridge.transferSkinWeights).toHaveBeenCalledWith("Work_Glove", "Gloves", false);
    expect(result.content[0].text).toBe(
      "Skin weights were transferred to Work_Glove with CC5's Gloves template (one CC5 undo step). It is listed as clothing, type Gloves.");
  });

  it("leaves the type out when the plugin sent none", async () => {
    bridge.transferSkinWeights.mockResolvedValue({ success: true, item: "Odd", template: "Default", group: "clothing", notes: [] });
    const result = await transfer()({ item_name: "Odd", template: "Default", open_window: false });
    expect(result.content[0].text).toBe(
      "Skin weights were transferred to Odd with CC5's Default template (one CC5 undo step). It is listed as clothing.");
  });

  it("does not claim a group the plugin did not report", async () => {
    bridge.transferSkinWeights.mockResolvedValue({ success: true, item: "Odd", template: "Default", notes: [] });
    const result = await transfer()({ item_name: "Odd", template: "Default", open_window: false });
    expect(result.content[0].text).toBe(
      "CC5 reported success for Odd (template Default), but where CC5 lists it now was not confirmed.");
  });

  // Ruling R32: the plugin finds the item again by its ID, since CC5 can rename it (live A7: Gloves on the worn Slim Jeans
  // renamed it Slim_Jeans, the same item, and typed it Gloves; one undo put back both).
  it("gives the name CC5 renamed the item to", async () => {
    bridge.transferSkinWeights.mockResolvedValue({
      success: true, item: "Slim Jeans", template: "Gloves", group: "clothing", renamed_to: "Slim_Jeans",
      cloth_type_name: "Gloves", before: { name: "Slim Jeans", cloth_type_name: "Lower" }, notes: [],
    });
    const result = await transfer()({ item_name: "Slim Jeans", template: "Gloves", open_window: false });
    expect(result.content[0].text).toBe(
      "Skin weights were transferred to Slim Jeans with CC5's Gloves template (one CC5 undo step). It is listed as " +
      "clothing, renamed by CC5 to Slim_Jeans, type Gloves.");
  });

  it("claims no group, and shows the plugin's WARNING, when where CC5 lists the item could not be confirmed", async () => {
    const warning = "WARNING: CC5 reported success, but afterwards Kevin wears no garment or accessory with the ID Slim " +
      "Jeans had, and no garment named Slim Jeans, so where CC5 lists it now was not confirmed: check list_clothes and " +
      "list_accessories.";
    bridge.transferSkinWeights.mockResolvedValue({ success: true, item: "Slim Jeans", template: "Gloves", notes: [warning] });
    const result = await transfer()({ item_name: "Slim Jeans", template: "Gloves", open_window: false });
    expect(result.content[0].text).toBe(
      `CC5 reported success for Slim Jeans (template Gloves), but where CC5 lists it now was not confirmed.\n${warning}`);
    expect(result.content[0].text).not.toContain("listed as clothing");
    expect(result.content[0].text).not.toContain("listed as an accessory");
    expect(result.isError).toBeUndefined();
  });

  it("does not say clothing when the item is still listed as an accessory, and shows the plugin's WARNING", async () => {
    const warning = "WARNING: CC5 reported success, but Kevin still wears Halo as an accessory afterwards: check " +
      "list_clothes and list_accessories.";
    bridge.transferSkinWeights.mockResolvedValue({
      success: true, item: "Halo", template: "Default", group: "accessory", notes: [warning],
    });
    const result = await transfer()({ item_name: "Halo", template: "Default", open_window: false });
    expect(result.content[0].text).toBe(
      `CC5 reported success for Halo (template Default), but it is still listed as an accessory.\n${warning}`);
    expect(result.content[0].text).not.toContain("is now clothing");
    // The call ran, and repeating it would act on the item a second time: not an error result.
    expect(result.isError).toBeUndefined();
  });

  it("with open_window, says nothing was transferred and which command was asked for", async () => {
    const note = "Nothing was transferred: the user works in the window or panel CC5's command opens.";
    bridge.transferSkinWeights.mockResolvedValue({
      success: true, item: "Hat_Brown", command: "Transfer Skin Weights...", object_name: "qtSkinWeightTemplateAction",
      notes: [note],
    });
    const result = await transfer()({ item_name: "Hat_Brown", template: "Default", open_window: true });
    expect(bridge.transferSkinWeights).toHaveBeenCalledWith("Hat_Brown", "Default", true);
    expect(result.isError).toBeUndefined();
    expect(result.content[0].text).toBe(
      `Selected Hat_Brown and asked CC5 to run its menu command "Transfer Skin Weights...".\n${note}`);
    expect(result.content[0].text).not.toContain("is now clothing");
  });

  it("with open_window, says a command CC5 shows as checked was left alone, in case it is a toggle", async () => {
    // The plugin never runs a checked command (ruling R12), in case it is a toggle whose window or panel is open. Live only
    // Cloth Layer Settings' command was seen to toggle its panel shut; whether this one toggles was not recorded.
    const note = "Nothing was transferred: the user works in the window or panel CC5's command opens.";
    bridge.transferSkinWeights.mockResolvedValue({
      success: true, item: "Hat_Brown", command: "Transfer Skin Weights...", object_name: "qtSkinWeightTemplateAction",
      already_open: true, notes: [note],
    });
    const result = await transfer()({ item_name: "Hat_Brown", template: "Default", open_window: true });
    expect(result.content[0].text).toBe(
      "Selected Hat_Brown. CC5's menu command \"Transfer Skin Weights...\" is checked, so it was not run again, in case it " +
      `is a toggle whose window or panel is already open: running it again would close the window or panel.\n${note}`);
    expect(result.content[0].text).not.toContain("asked CC5 to run");
    expect(result.content[0].text).not.toContain("because that would close");
  });

  it("shows a failure the bridge returned as a result", async () => {
    bridge.transferSkinWeights.mockResolvedValue({ success: false, error: "Hair has no skin-weight transfer in CC5." });
    const result = await transfer()({ item_name: "Bob", template: "Default", open_window: false });
    expect(result.content[0].text).toBe("Failed: Hair has no skin-weight transfer in CC5.");
    expect(result.isError).toBe(true);
  });

  it("keeps CC5's own words for a refusal the bridge throws (it answers a failed command with 400)", async () => {
    for (const refusal of [
      "Hair has no skin-weight transfer in CC5.",
      "2 worn items are named Hat_Brown: Hat_Brown (accessory, worn by Kevin); Hat_Brown (accessory, worn by Amy). Nothing was changed: the name must match exactly one worn item.",
      "Only these templates are accepted: Default, Gloves, Shoes.",
      "This tool needs Character Creator 5.2 or later (CC5 5.20+); this CC5 reports 5.13.2031. Update CC5 in the Reallusion Hub.",
    ]) {
      bridge.transferSkinWeights.mockRejectedValue(new BridgeHttpError(refusal, 400));
      const result = await transfer()({ item_name: "Hat_Brown", template: "Default", open_window: false });
      expect(result.content[0].text).toBe(refusal);
      expect(result.isError).toBe(true);
    }
  });

  it("gives an older plugin the reinstall text, not 'CC5 bridge error: Not found'", async () => {
    bridge.transferSkinWeights.mockRejectedValue(new BridgeHttpError("Not found: /scene/transfer_skin_weights", 404));
    const result = await transfer()({ item_name: "Hat_Brown", template: "Default", open_window: false });
    expect(result.content[0].text).toBe(REINSTALL);
    expect(result.content[0].text).not.toContain("CC5 bridge error");
    expect(result.isError).toBe(true);
  });

  it("gives the reinstall text for a job action the older plugin does not have, too", async () => {
    bridge.transferSkinWeights.mockRejectedValue(new BridgeHttpError("Action cannot run as a job: transfer_skin_weights", 400));
    const result = await transfer()({ item_name: "Hat_Brown", template: "Default", open_window: false });
    expect(result.content[0].text).toBe(REINSTALL);
    expect(result.isError).toBe(true);
  });

  it("still says 'Is CC5 running' when CC5 could not be reached, and shows other errors as they are", async () => {
    bridge.transferSkinWeights.mockRejectedValue(new BridgeUnreachableError("fetch failed (connect ECONNREFUSED 127.0.0.1:5101)"));
    const down = await transfer()({ item_name: "Hat_Brown", template: "Default", open_window: false });
    expect(down.content[0].text).toBe(
      "CC5 bridge error: fetch failed (connect ECONNREFUSED 127.0.0.1:5101). Is CC5 running with the MCP Bridge plugin?");
    expect(down.isError).toBe(true);
    bridge.transferSkinWeights.mockRejectedValue(new Error("boom"));
    const other = await transfer()({ item_name: "Hat_Brown", template: "Default", open_window: false });
    expect(other.content[0].text).toBe("CC5 bridge error: boom");
    expect(other.isError).toBe(true);
  });
});

describe("transfer_skin_weights schema", () => {
  const schema = () => z.object(shape());

  it("takes the item name, a template that defaults to Default, and open_window that defaults to false", () => {
    expect(schema().parse({ item_name: "Hat_Brown" })).toEqual({ item_name: "Hat_Brown", template: "Default", open_window: false });
    expect(schema().parse({ item_name: "Work_Glove", template: "Gloves", open_window: true }))
      .toEqual({ item_name: "Work_Glove", template: "Gloves", open_window: true });
  });

  it("refuses an empty, missing or very long item name, and a non-boolean open_window", () => {
    expect(() => schema().parse({})).toThrow();
    expect(() => schema().parse({ item_name: "" })).toThrow();
    expect(() => schema().parse({ item_name: "x".repeat(257) })).toThrow();
    expect(() => schema().parse({ item_name: "Hat_Brown", open_window: "yes" })).toThrow();
  });

  it("leaves the template to the plugin: any text goes through, and the plugin refuses what is not verified", () => {
    expect(schema().parse({ item_name: "Hat_Brown", template: "Dress" }).template).toBe("Dress");
  });
});

describe("transfer_skin_weights description", () => {
  it("stays under 2,000 characters", () => {
    expect(description().length).toBeLessThan(2000);
  });

  it("says it needs CC5 5.2 and what it does", () => {
    expect(description()).toContain("CC5 5.2");
    expect(description()).toContain("accessory");
    expect(description()).toContain("skinned clothing");
  });

  it("says one CC5 undo step puts the item back", () => {
    expect(description()).toContain("one CC5 undo step");
    expect(description()).toContain("undo");
  });

  it("says which templates are verified and why the others are refused", () => {
    expect(description()).toContain("Default, Gloves or Shoes");
    expect(description()).toContain("CC5 accepts any template name");
    expect(shape().template.description).toContain("Default, Gloves or Shoes");
  });

  it("names the refusals: hair, and a name that more than one worn item has (never guessed)", () => {
    expect(description()).toContain("Hair is refused");
    expect(description()).toContain("more than one worn item");
    expect(description()).toContain("never picks one");
  });

  it("points to Cloth Layer Settings for a type that comes out wrong", () => {
    expect(description()).toContain("Window > Cloth Layer Settings");
    expect(description()).toContain("open_cloth_layer_settings");
  });

  it("describes open_window as selecting the item and opening CC5's command, transferring nothing and not using the template", () => {
    expect(shape().open_window.description).toContain("transfers nothing");
    expect(shape().open_window.description).toContain("Transfer Skin Weights");
    expect(description()).toContain("open_window");
    expect(description()).toContain("template is not used");
    // Live, a CC5 window or panel opened; what it offers (a template choice or not) was not recorded.
    expect(description()).toContain("what that offers was not recorded live");
    expect(description()).not.toContain("choose the template");
  });

  it("says a worn garment was checked live too: renamed, typed by the template, and one undo put both back", () => {
    expect(description()).toContain(
      "A worn garment was checked live too: the Gloves template on the worn Slim Jeans renamed it Slim_Jeans, typed it " +
      "Gloves, and one undo put back its name and its type");
    expect(description()).not.toContain("only the accessory case was checked live");
    expect(description()).toContain("found again by its ID, as CC5 can rename it");
  });

  it("lists exactly the templates the plugin verifies (cc5_scene.py VERIFIED_TEMPLATES)", () => {
    const plugin = fs.readFileSync(new URL("../../cc5-plugin/cc5_scene.py", import.meta.url), "utf-8");
    const line = /^VERIFIED_TEMPLATES = \(([^)]*)\)\r?$/m.exec(plugin)?.[1] ?? "";
    const verified = [...line.matchAll(/"([^"]+)"/g)].map((m) => m[1]);
    expect(verified).toEqual(["Default", "Gloves", "Shoes"]);
    expect(description()).toContain(`${verified.slice(0, -1).join(", ")} or ${verified.at(-1)}`);
    expect(shape().template.description).toContain(`${verified.slice(0, -1).join(", ")} or ${verified.at(-1)}`);
  });
});

// ── open_ai_mesh_generator and list_ai_meshes ─────────────────────────────────

const builderSource = fs.readFileSync(new URL("../../cc5-plugin/cc5_builder.py", import.meta.url), "utf-8");
/** A one-line string constant of cc5_builder.py: these tests check the plugin's own text, not a copy of it. */
const builderText = (name: string): string => new RegExp(`^${name} = "([^"]*)"\\r?$`, "m").exec(builderSource)?.[1] ?? "";
const AI_POINTS_NOTE = builderText("AI_POINTS_NOTE");
const WINDOW_NOTE = builderText("AI_MESH_WINDOW_NOTE");

const reinstall = (tool: string) =>
  `The installed CC5 plugin predates ${tool}: reinstall it with install-plugin.ps1 (Administrator), then restart CC5.`;
const openTool = () => server.getRegisteredTool("open_ai_mesh_generator");
const listTool = () => server.getRegisteredTool("list_ai_meshes");
const callOf = (name: string) => server.tool.mock.calls.find((c) => c[0] === name)!;
const descriptionOf = (name: string) => callOf(name)[1] as string;
const shapeOf = (name: string) => callOf(name)[2] as Record<string, z.ZodTypeAny>;

describe("the plugin's AI Mesh notes (cc5_builder.py)", () => {
  it("AI_POINTS_NOTE is the fixed text: AI Points are spent, Free plan output is public, the MCP never generates", () => {
    expect(AI_POINTS_NOTE).toBe(
      "Generating spends your AI Points (100 points = 1 USD); output made on the Free plan is for evaluation only and public. " +
      "The MCP never starts a generation.");
  });

  it("AI_MESH_WINDOW_NOTE says nothing was filled in and that the bridge neither reports nor clicks in the window", () => {
    expect(WINDOW_NOTE).toBe(
      "Nothing was filled in or started. The window is not a modal dialog, so get_cc5_dialog does not report it and " +
      "answer_cc5_dialog cannot click in it: the user works in it.");
  });
});

describe("open_ai_mesh_generator handler", () => {
  const GENERATOR_OPENED = {
    success: true, queue: false, object_name: "qtAiMeshMenuDlgAction", command: "AI Mesh Generator...",
    notes: [AI_POINTS_NOTE, WINDOW_NOTE],
  };
  const QUEUE_OPENED = {
    success: true, queue: true, object_name: "qtAiMeshTaskListAction", command: "AI Mesh Task Queue...",
    notes: [AI_POINTS_NOTE, WINDOW_NOTE],
  };

  it("open_ai_mesh_generator says it spends AI Points", async () => {
    bridge.openAiMeshGenerator.mockResolvedValue(GENERATOR_OPENED);
    const result = await openTool()({ queue: false });
    expect(result.isError).toBeUndefined();
    expect(result.content[0].text).toContain(AI_POINTS_NOTE);
    expect(result.content[0].text).toContain("spends your AI Points");
    expect(result.content[0].text).toContain("The MCP never starts a generation.");
    expect(descriptionOf("open_ai_mesh_generator")).toContain("spends the user's AI Points");
  });

  it("opens the generator panel by default and says where it is, then the plugin's notes", async () => {
    bridge.openAiMeshGenerator.mockResolvedValue(GENERATOR_OPENED);
    const result = await openTool()({ queue: false });
    expect(bridge.openAiMeshGenerator).toHaveBeenCalledWith(false);
    expect(result.content).toHaveLength(1);
    expect(result.content[0].type).toBe("text");
    expect(result.content[0].text).toBe(
      'Opened (or brought up) the AI Mesh Generator panel beside the viewport (CC5 menu command "AI Mesh Generator...").\n' +
      `${AI_POINTS_NOTE}\n${WINDOW_NOTE}`);
  });

  it("with queue, opens the Task Queue window instead", async () => {
    bridge.openAiMeshGenerator.mockResolvedValue(QUEUE_OPENED);
    const result = await openTool()({ queue: true });
    expect(bridge.openAiMeshGenerator).toHaveBeenCalledWith(true);
    expect(result.isError).toBeUndefined();
    expect(result.content[0].text).toBe(
      'Opened the AI Mesh Task Queue window (CC5 menu command "AI Mesh Task Queue...").\n' +
      `${AI_POINTS_NOTE}\n${WINDOW_NOTE}`);
    expect(result.content[0].text).not.toContain("Generator panel");
  });

  it("words the reply by the window the plugin says it opened", async () => {
    bridge.openAiMeshGenerator.mockResolvedValue({ ...QUEUE_OPENED, notes: [] });
    const result = await openTool()({ queue: false });
    expect(result.content[0].text).toBe('Opened the AI Mesh Task Queue window (CC5 menu command "AI Mesh Task Queue...").');
  });

  it("leaves the menu command out when the plugin sent no text for it", async () => {
    bridge.openAiMeshGenerator.mockResolvedValue({ success: true, queue: false, notes: [AI_POINTS_NOTE] });
    const result = await openTool()({ queue: false });
    expect(result.content[0].text).toBe(
      `Opened (or brought up) the AI Mesh Generator panel beside the viewport.\n${AI_POINTS_NOTE}`);
  });

  it("says a command CC5 shows as checked was left alone, in case it is a toggle whose window is open", async () => {
    // The plugin never runs a checked command (ruling R12), in case it is a toggle. Live only Cloth Layer Settings' command
    // was seen to toggle its panel shut; the generator's command did not toggle (A8), and the Task Queue's was not recorded.
    bridge.openAiMeshGenerator.mockResolvedValue({ ...QUEUE_OPENED, already_open: true });
    const queue = await openTool()({ queue: true });
    expect(queue.content[0].text).toBe(
      "The AI Mesh Task Queue's CC5 menu command \"AI Mesh Task Queue...\" is checked, so it was not run again, in case " +
      `it is a toggle whose window is already open: running it again would close the window.\n${AI_POINTS_NOTE}\n${WINDOW_NOTE}`);
    bridge.openAiMeshGenerator.mockResolvedValue({ ...GENERATOR_OPENED, already_open: true });
    const generator = await openTool()({ queue: false });
    expect(generator.content[0].text.split("\n")[0]).toBe(
      "The AI Mesh Generator's CC5 menu command \"AI Mesh Generator...\" is checked, so it was not run again, in case it " +
      "is a toggle whose panel is already open beside the viewport: running it again would close the panel.");
    bridge.openAiMeshGenerator.mockResolvedValue({ success: true, queue: false, already_open: true, notes: [] });
    expect((await openTool()({ queue: false })).content[0].text).toBe(
      "The AI Mesh Generator's CC5 menu command is checked, so it was not run again, in case it is a toggle whose panel " +
      "is already open beside the viewport: running it again would close the panel.");
    for (const text of [queue.content[0].text, generator.content[0].text]) {
      expect(text).not.toContain("because that would close");
      expect(text).not.toContain("Opened");
    }
  });

  it("shows a failure the bridge returned as a result", async () => {
    bridge.openAiMeshGenerator.mockResolvedValue({ success: false, error: "CC5 has no menu command qtAiMeshMenuDlgAction." });
    const result = await openTool()({ queue: false });
    expect(result.content[0].text).toBe("Failed: CC5 has no menu command qtAiMeshMenuDlgAction.");
    expect(result.isError).toBe(true);
  });

  it("keeps CC5's own words for a refusal the bridge throws (it answers a failed command with 400)", async () => {
    for (const refusal of [
      "This tool needs Character Creator 5.2 or later (CC5 5.20+); this CC5 reports 5.13.2031. Update CC5 in the Reallusion Hub.",
      "CC5's menu command \"AI Mesh Generator...\" is disabled right now, so nothing was opened.",
      "queue must be true or false",
    ]) {
      bridge.openAiMeshGenerator.mockRejectedValue(new BridgeHttpError(refusal, 400));
      const result = await openTool()({ queue: false });
      expect(result.content[0].text).toBe(refusal);
      expect(result.isError).toBe(true);
    }
  });

  it("gives an older plugin the reinstall text, not 'CC5 bridge error: Not found'", async () => {
    bridge.openAiMeshGenerator.mockRejectedValue(new BridgeHttpError("Not found: /builder/ai_mesh/open", 404));
    const result = await openTool()({ queue: false });
    expect(result.content[0].text).toBe(reinstall("open_ai_mesh_generator"));
    expect(result.content[0].text).not.toContain("CC5 bridge error");
    expect(result.isError).toBe(true);
  });

  it("still says 'Is CC5 running' when CC5 could not be reached, and shows other errors as they are", async () => {
    bridge.openAiMeshGenerator.mockRejectedValue(new BridgeUnreachableError("fetch failed (connect ECONNREFUSED 127.0.0.1:5101)"));
    const down = await openTool()({ queue: false });
    expect(down.content[0].text).toBe(
      "CC5 bridge error: fetch failed (connect ECONNREFUSED 127.0.0.1:5101). Is CC5 running with the MCP Bridge plugin?");
    expect(down.isError).toBe(true);
    bridge.openAiMeshGenerator.mockRejectedValue(new Error("boom"));
    const other = await openTool()({ queue: false });
    expect(other.content[0].text).toBe("CC5 bridge error: boom");
    expect(other.isError).toBe(true);
  });
});

describe("open_ai_mesh_generator schema", () => {
  const schema = () => z.object(shapeOf("open_ai_mesh_generator"));

  it("takes queue, which defaults to false", () => {
    expect(schema().parse({})).toEqual({ queue: false });
    expect(schema().parse({ queue: true })).toEqual({ queue: true });
  });

  it("refuses a queue that is not a boolean", () => {
    expect(() => schema().parse({ queue: "yes" })).toThrow();
    expect(() => schema().parse({ queue: 1 })).toThrow();
  });

  it("takes nothing that could fill in the generator's fields", () => {
    expect(Object.keys(shapeOf("open_ai_mesh_generator"))).toEqual(["queue"]);
  });
});

describe("open_ai_mesh_generator description", () => {
  const description = () => descriptionOf("open_ai_mesh_generator");

  it("stays under 2,000 characters", () => {
    expect(description().length).toBeLessThan(2000);
  });

  it("says what it opens and that it needs CC5 5.2", () => {
    expect(description()).toContain("AI Mesh Generator panel");
    expect(description()).toContain("Task Queue window");
    expect(description()).toContain("needs CC5 5.2 or later");
    expect(shapeOf("open_ai_mesh_generator").queue.description).toContain("Task Queue");
  });

  it("says it only runs the menu command: nothing is typed, clicked or started, and the MCP never generates", () => {
    expect(description()).toContain("only runs CC5's menu command");
    expect(description()).toContain("no generation is started");
    expect(description()).toContain("never starts one");
  });

  it("says generating spends the user's AI Points and what the Free plan means", () => {
    expect(description()).toContain("AI Points (100 points = 1 USD)");
    expect(description()).toContain("output made on the Free plan is for evaluation only and public");
  });

  it("says the bridge neither reports the window nor clicks in it", () => {
    expect(description()).toContain("get_cc5_dialog does not report them");
    expect(description()).toContain("answer_cc5_dialog cannot click in them");
    // R28: the modal window CC5 shows after a generation is the user's choice, made in CC5.
    expect(description()).toContain("\"Rigging Options\" in a modal window: that is the user's choice, made in CC5");
  });

  it("points to list_ai_meshes for the results and load_asset to load one", () => {
    expect(description()).toContain("list_ai_meshes");
    expect(description()).toContain("load_asset");
  });
});

describe("list_ai_meshes handler", () => {
  const FOLDER = "C:/Custom/Props/AI Mesh/Prop/1 Cowboy Hat";
  const HAT = {
    type: "Prop", name: "1 Cowboy Hat", folder: FOLDER, iprop: `${FOLDER}/Cowboy Hat.iProp`, fbx: `${FOLDER}/Cowboy Hat.fbx`,
    glb: `${FOLDER}/Cowboy Hat.glb`, json: `${FOLDER}/AI Mesh.json`,
  };
  const LOOKED_IN = ["C:/Custom/Props/AI Mesh", "C:/Custom/Media/Texture/AI Mesh"];
  const IMAGES = ["C:/Custom/Media/Texture/AI Mesh/concept_1.png", "C:/Custom/Media/Texture/AI Mesh/concept_2.jpg"];

  it("list_ai_meshes lists each mesh with its iProp", async () => {
    bridge.listAiMeshes.mockResolvedValue({ success: true, meshes: [HAT], images: IMAGES, looked_in: LOOKED_IN, notes: [] });
    const result = await listTool()({});
    expect(bridge.listAiMeshes).toHaveBeenCalledWith();
    expect(result.isError).toBeUndefined();
    expect(result.content).toHaveLength(1);
    expect(result.content[0].type).toBe("text");
    expect(result.content[0].text).toBe([
      "1 AI mesh, 2 concept images (read from disk).",
      `1. 1 Cowboy Hat (type Prop), folder ${FOLDER}`,
      `   iProp: ${FOLDER}/Cowboy Hat.iProp`,
      `   fbx: ${FOLDER}/Cowboy Hat.fbx`,
      `   glb: ${FOLDER}/Cowboy Hat.glb`,
      `   json: ${FOLDER}/AI Mesh.json`,
      "Concept images:",
      `- ${IMAGES[0]}`,
      `- ${IMAGES[1]}`,
      "Load a mesh with load_asset on its iProp path.",
      "Looked in: C:/Custom/Props/AI Mesh; C:/Custom/Media/Texture/AI Mesh.",
    ].join("\n"));
  });

  it("numbers several meshes and names each one's own type", async () => {
    const other = { type: "Character", name: "2 Robot", folder: "C:/Custom/Props/AI Mesh/Character/2 Robot",
      iprop: "C:/Custom/Props/AI Mesh/Character/2 Robot/Robot.iProp" };
    bridge.listAiMeshes.mockResolvedValue({ success: true, meshes: [HAT, other], images: [], looked_in: LOOKED_IN, notes: [] });
    const text = (await listTool()({})).content[0].text;
    expect(text).toContain("2 AI meshes, 0 concept images (read from disk).");
    expect(text).toContain(`1. 1 Cowboy Hat (type Prop), folder ${FOLDER}`);
    expect(text).toContain("2. 2 Robot (type Character), folder C:/Custom/Props/AI Mesh/Character/2 Robot");
    expect(text).toContain("   iProp: C:/Custom/Props/AI Mesh/Character/2 Robot/Robot.iProp");
    expect(text).not.toContain("Concept images:");
  });

  it("says a folder without an .iProp has nothing for load_asset to load", async () => {
    const pending = { type: "Prop", name: "3 Pending", folder: "C:/Custom/Props/AI Mesh/Prop/3 Pending",
      json: "C:/Custom/Props/AI Mesh/Prop/3 Pending/AI Mesh.json" };
    bridge.listAiMeshes.mockResolvedValue({ success: true, meshes: [pending], images: [], looked_in: LOOKED_IN, notes: [] });
    const text = (await listTool()({})).content[0].text;
    expect(text).toContain("   iProp: none in this folder, so load_asset has nothing to load");
    expect(text).toContain("   json: C:/Custom/Props/AI Mesh/Prop/3 Pending/AI Mesh.json");
    expect(text).not.toContain("Load a mesh with load_asset");
  });

  it("lists concept images when no mesh was found", async () => {
    bridge.listAiMeshes.mockResolvedValue({ success: true, meshes: [], images: IMAGES, looked_in: LOOKED_IN, notes: [] });
    const text = (await listTool()({})).content[0].text;
    expect(text).toBe([
      "0 AI meshes, 2 concept images (read from disk).",
      "Concept images:", `- ${IMAGES[0]}`, `- ${IMAGES[1]}`,
      "Looked in: C:/Custom/Props/AI Mesh; C:/Custom/Media/Texture/AI Mesh.",
    ].join("\n"));
  });

  it("when nothing is there, says what it looked in and that the folders are the manual's, and is no error", async () => {
    bridge.listAiMeshes.mockResolvedValue({ success: true, meshes: [], images: [], looked_in: LOOKED_IN, notes: [] });
    const result = await listTool()({});
    expect(result.isError).toBeUndefined();
    expect(result.content[0].text).toBe([
      "No AI meshes or concept images found. Looked in: C:/Custom/Props/AI Mesh; C:/Custom/Media/Texture/AI Mesh.",
      "These are the folders Reallusion's manual names for the AI Mesh Generator (live on CC5 5.2, a generation was saved " +
        "below the first of them); a result saved somewhere else is not listed. Generating spends the user's AI " +
        "Points and this MCP never starts one: the user generates in CC5's AI Mesh Generator (open_ai_mesh_generator opens it).",
    ].join("\n"));
  });

  it("shows the plugin's notes last", async () => {
    const fallback = "CC5 did not give its Custom data path, so the files were looked for under C:/Users/Public/Documents/Reallusion/Reallusion Custom.";
    const second = "Prop/1 Hat holds 2 .iProp files (a.iProp, b.iProp); only the first, a.iProp, is listed.";
    bridge.listAiMeshes.mockResolvedValue({ success: true, meshes: [HAT], images: [], looked_in: LOOKED_IN, notes: [fallback, second] });
    const text = (await listTool()({})).content[0].text;
    expect(text.endsWith(`Looked in: C:/Custom/Props/AI Mesh; C:/Custom/Media/Texture/AI Mesh.\n${fallback}\n${second}`)).toBe(true);
    bridge.listAiMeshes.mockResolvedValue({ success: true, meshes: [], images: [], looked_in: LOOKED_IN, notes: [fallback] });
    const empty = (await listTool()({})).content[0].text;
    expect(empty.endsWith(`\n${fallback}`)).toBe(true);
  });

  it("copes with a result that leaves its lists out", async () => {
    bridge.listAiMeshes.mockResolvedValue({ success: true });
    const result = await listTool()({});
    expect(result.isError).toBeUndefined();
    expect(result.content[0].text).toContain("No AI meshes or concept images found.");
  });

  it("shows a failure the bridge returned as a result", async () => {
    bridge.listAiMeshes.mockResolvedValue({ success: false, error: "Could not read the folders." });
    const result = await listTool()({});
    expect(result.content[0].text).toBe("Failed: Could not read the folders.");
    expect(result.isError).toBe(true);
  });

  it("keeps CC5's own words for a refusal the bridge throws", async () => {
    const refusal = "This tool needs Character Creator 5.2 or later (CC5 5.20+); this CC5 reports 5.13.2031. Update CC5 in the Reallusion Hub.";
    bridge.listAiMeshes.mockRejectedValue(new BridgeHttpError(refusal, 400));
    const result = await listTool()({});
    expect(result.content[0].text).toBe(refusal);
    expect(result.isError).toBe(true);
  });

  it("gives an older plugin the reinstall text, not 'CC5 bridge error: Not found'", async () => {
    bridge.listAiMeshes.mockRejectedValue(new BridgeHttpError("Not found: /builder/ai_mesh/list", 404));
    const result = await listTool()({});
    expect(result.content[0].text).toBe(reinstall("list_ai_meshes"));
    expect(result.content[0].text).not.toContain("CC5 bridge error");
    expect(result.isError).toBe(true);
  });

  it("still says 'Is CC5 running' when CC5 could not be reached, and shows other errors as they are", async () => {
    bridge.listAiMeshes.mockRejectedValue(new BridgeUnreachableError("fetch failed (connect ECONNREFUSED 127.0.0.1:5101)"));
    const down = await listTool()({});
    expect(down.content[0].text).toBe(
      "CC5 bridge error: fetch failed (connect ECONNREFUSED 127.0.0.1:5101). Is CC5 running with the MCP Bridge plugin?");
    expect(down.isError).toBe(true);
    bridge.listAiMeshes.mockRejectedValue(new Error("boom"));
    const other = await listTool()({});
    expect(other.content[0].text).toBe("CC5 bridge error: boom");
    expect(other.isError).toBe(true);
  });
});

describe("list_ai_meshes schema and description", () => {
  const description = () => descriptionOf("list_ai_meshes");

  it("takes no parameters", () => {
    expect(Object.keys(shapeOf("list_ai_meshes"))).toEqual([]);
  });

  it("stays under 2,000 characters", () => {
    expect(description().length).toBeLessThan(2000);
  });

  it("says it needs CC5 5.2 and reads folders only: nothing is sent to the generator and no AI Points are spent", () => {
    expect(description()).toContain("needs CC5 5.2 or later");
    expect(description()).toContain("reads folders only");
    expect(description()).toContain("no AI Points are spent");
  });

  it("names the folders it reads", () => {
    expect(description()).toContain("Props/AI Mesh/<Mesh Type>/<entry>");
    expect(description()).toContain("AI Mesh.json, .iProp, .fbx and .glb");
    expect(description()).toContain("Media/Texture/AI Mesh");
  });

  it("says a missing folder is an empty list, and where the one live generation was saved", () => {
    expect(description()).toContain("empty list, not an error");
    expect(description()).toContain("live on CC5 5.2, one generation was saved as Props/AI Mesh/Character/<time>_<name>");
    expect(description()).toContain("no Media/Texture/AI Mesh folder was made");
  });

  it("points to load_asset for loading a result's .iProp", () => {
    expect(description()).toContain("load_asset");
    expect(description()).toContain(".iProp");
  });
});
