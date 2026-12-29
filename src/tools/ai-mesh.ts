/**
 * AI meshes and skin weights for CC5 5.2 (every tool here needs CC5 5.2 or later; the plugin refuses below it).
 *
 * transfer_skin_weights turns a worn accessory into skinned clothing with RIAccessory.TransferSkinWeight. Live (CC5 5.2,
 * the hat Hat_Brown) CC5 returned Success for every template name tried, including one that does not exist, and the hat
 * came out as clothing each time, typed Upper unless the template was Gloves or Shoes; one undo put it back. So the plugin
 * accepts only Gloves and Shoes, whose result can be told apart from a made-up name's, and CC5's own Default (ruling
 * R9, cc5_scene.py VERIFIED_TEMPLATES), refuses hair and a name that more than one worn item has, and reads the item's
 * group back from CC5 after the call, finding the item by its ID (ruling R32: live, A7, RICloth.TransferSkinWeight renamed
 * the worn Slim Jeans to Slim_Jeans and typed it by the template): the reply never says "clothing" on the word of CC5's
 * status alone, and names no group when the plugin could not confirm one. The plugin answers a refusal with HTTP 400, which
 * the client throws with the plugin's own text; an installed plugin older than this tool answers 404, which
 * missingActionText turns into the reinstall text.
 *
 * open_ai_mesh_generator opens CC5's AI Mesh Generator panel (or its Task Queue window) for the user with a menu command and
 * nothing else: no field is filled in, no button is clicked and no generation is started, because a generation spends the
 * user's AI Points. Live neither window is modal, so get_cc5_dialog does not report them and answer_cc5_dialog cannot click in
 * them. list_ai_meshes only reads the generator's output folders from disk; that layout is Reallusion's manual's, and live
 * (CC5 5.2, Task 18) one generation was saved as it says, under Props/AI Mesh.
 */

import { z } from "zod";
import type { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import type { CC5Bridge } from "../cc5-bridge.js";
import type { AiMesh, ListAiMeshesResult, OpenAiMeshGeneratorResult, TransferSkinWeightsResult } from "../types.js";
import { bridgeErrorResult, errorResult, missingActionText } from "../util.js";

const TRANSFER_DESCRIPTION =
  "Turn a worn accessory (a hat, glasses) into skinned clothing with CC5 5.2's skin-weight transfer, or transfer a worn " +
  "garment's weights again; needs CC5 5.2 or later. " +
  "item_name is the exact name of a worn item (list_accessories, list_clothes). Hair is refused, as CC5 has no skin-weight " +
  "transfer for it, and so is a name that more than one worn item has: the matches are listed and the tool never picks one. " +
  "template is Default, Gloves or Shoes: CC5 accepts any template name (live, it returned Success for every name tried, a " +
  "made-up one too) and typed the item Upper unless the template was Gloves or Shoes, so no other name can be checked " +
  "and any other is refused. " +
  "The reply says where CC5 lists the item afterwards (clothing, or still an accessory), found again by its ID, as CC5 can " +
  "rename it, with the new name and its CC5 cloth type. CC5 gives most items Upper, so check the type and the look with " +
  "capture_viewport, and fix a wrong type in Window > Cloth Layer Settings (open_cloth_layer_settings). It is one CC5 undo " +
  "step: undo puts the item back as it was. A worn garment was checked live too: the Gloves template on the worn Slim " +
  "Jeans renamed it Slim_Jeans, typed it Gloves, and one undo put back its name and its type. With open_window true " +
  "nothing is transferred and template is not used: the item is selected and CC5's own Modify > Transfer Skin Weights " +
  "command is run, for the user to work in the window or panel it opens (what that offers was not recorded live).";

/**
 * Whether the read-back shows that CC5 changed a garment the transfer was sent to: a new name, or another cloth type than
 * the one read before the call (live, A7: the Gloves template renamed the worn Slim Jeans and typed it Gloves). A type that
 * was not read before or after the call is no change that can be shown.
 */
function garmentChanged(r: TransferSkinWeightsResult, before: NonNullable<TransferSkinWeightsResult["before"]>): boolean {
  if (r.renamed_to !== undefined && r.renamed_to !== before.name) return true;
  return before.cloth_type_name !== undefined && r.cloth_type_name !== undefined &&
    r.cloth_type_name !== before.cloth_type_name;
}

/**
 * The reply for a transfer: where the item is listed now, as the plugin read it back by the item's ID (ruling R32), then
 * the plugin's notes (the Upper note, any WARNING). "clothing" names the name CC5 gave the item when it renamed it; with no
 * group the plugin could not confirm where CC5 lists the item, and its WARNING says why. An accessory now listed as clothing
 * shows the transfer. A garment (`before`) was clothing before the call too, and CC5 reports Success for any template name
 * (ruling R9), so the reply says the weights were transferred only when CC5 renamed it or typed it otherwise; else it says
 * only that CC5 reported success, and where CC5 lists the garment.
 */
function transferredText(r: TransferSkinWeightsResult, item: string): string {
  const name = r.item ?? item;
  const template = r.template ?? "Default";
  let head: string;
  if (r.group === "clothing") {
    const listed = `listed as clothing${r.renamed_to ? `, renamed by CC5 to ${r.renamed_to}` : ""}` +
      `${r.cloth_type_name ? `, type ${r.cloth_type_name}` : ""}`;
    head = r.before && !garmentChanged(r, r.before)
      ? `CC5 reported success for ${name} (template ${template}); it is ${listed}.`
      : `Skin weights were transferred to ${name} with CC5's ${template} template (one CC5 undo step). It is ${listed}.`;
  } else if (r.group === "accessory") {
    head = `CC5 reported success for ${name} (template ${template}), but it is still listed as an accessory.`;
  } else {
    head = `CC5 reported success for ${name} (template ${template}), but where CC5 lists it now was not confirmed.`;
  }
  return [head, ...(r.notes ?? [])].join("\n");
}

/**
 * The reply for open_window: which command was asked for, or, when the plugin found that command checked, that it was left
 * alone in case it is a toggle whose window or panel is open (ruling R12: live only Cloth Layer Settings' command was seen
 * to toggle its panel shut, and whether this one toggles was not recorded); then the plugin's note that nothing was
 * transferred.
 */
function openedText(r: TransferSkinWeightsResult, item: string): string {
  const command = r.command ?? r.object_name ?? "(a command without a name)";
  const head = r.already_open
    ? `Selected ${r.item ?? item}. CC5's menu command "${command}" is checked, so it was not run again, in case it is a ` +
      "toggle whose window or panel is already open: running it again would close the window or panel."
    : `Selected ${r.item ?? item} and asked CC5 to run its menu command "${command}".`;
  return [head, ...(r.notes ?? [])].join("\n");
}

const OPEN_DESCRIPTION =
  "Open CC5 5.2's AI Mesh Generator panel beside the viewport for the user, or with queue true its Task Queue window instead; " +
  "needs CC5 5.2 or later. This only runs CC5's menu command: nothing is typed, no button is clicked and no generation is " +
  "started, and this MCP never starts one. Generating spends the user's AI Points (100 points = 1 USD); output made on the " +
  "Free plan is for evaluation only and public. Neither window is a modal dialog: get_cc5_dialog does not report them and " +
  "answer_cc5_dialog cannot click in them, so the user works in them. After a generation CC5 asks \"Rigging Options\" in " +
  "a modal window: that is the user's choice, made in CC5, and no MCP tool clicks in it. When a generation has finished, " +
  "list_ai_meshes lists what it saved and load_asset loads a result's .iProp.";

const LIST_DESCRIPTION =
  "List what CC5 5.2's AI Mesh Generator saved (needs CC5 5.2 or later), read from folders on disk below CC5's Custom data " +
  "folder: each result under Props/AI Mesh/<Mesh Type>/<entry> with its AI Mesh.json, .iProp, .fbx and .glb files, and the " +
  "concept images under Media/Texture/AI Mesh. It reads folders only: nothing is sent to CC5's generator and no AI Points " +
  "are spent. A folder that is not there gives an empty list, not an error, and the reply names the folders it looked in. " +
  "That layout is taken from Reallusion's manual: live on CC5 5.2, one generation was saved as Props/AI Mesh/Character/" +
  "<time>_<name> with its .iProp, .fbx, .glb and AI Mesh.json, and no Media/Texture/AI Mesh folder was made. Load a " +
  "result with load_asset on its .iProp path.";

/** What the reply of an empty list adds: the folders are the manual's, so a result saved elsewhere is not listed. */
const NOTHING_FOUND_NOTE =
  "These are the folders Reallusion's manual names for the AI Mesh Generator (live on CC5 5.2, a generation was saved " +
  "below the first of them); a result saved somewhere else is not listed. Generating spends the user's AI " +
  "Points and this MCP never starts one: the user generates in CC5's AI Mesh Generator (open_ai_mesh_generator opens it).";

/**
 * The reply for a successful open: which window, then the plugin's notes (generating spends AI Points; the bridge cannot
 * read or click in the window). The window is the one the plugin says it opened, else the one that was asked for. When the
 * plugin found the command checked, the reply says it was left alone in case it is a toggle whose window is open (ruling
 * R12: live only Cloth Layer Settings' command was seen to toggle its panel shut; the generator's command did not toggle,
 * A8, and whether the Task Queue's does was not recorded).
 */
function generatorOpenedText(r: OpenAiMeshGeneratorResult, queue: boolean): string {
  const isQueue = r.queue ?? queue;
  let head: string;
  if (r.already_open) {
    const owner = isQueue ? "The AI Mesh Task Queue's" : "The AI Mesh Generator's";
    const open = isQueue ? "window is already open" : "panel is already open beside the viewport";
    const command = r.command ? ` "${r.command}"` : "";
    head = `${owner} CC5 menu command${command} is checked, so it was not run again, in case it is a toggle whose ` +
      `${open}: running it again would close the ${isQueue ? "window" : "panel"}.`;
  } else {
    const command = r.command ? ` (CC5 menu command "${r.command}")` : "";
    head = isQueue
      ? `Opened the AI Mesh Task Queue window${command}.`
      : `Opened (or brought up) the AI Mesh Generator panel beside the viewport${command}.`;
  }
  return [head, ...(r.notes ?? [])].join("\n");
}

const plural = (n: number, one: string, many: string): string => `${n} ${n === 1 ? one : many}`;

/** One result folder: its name, type and folder, then the files it holds; no .iProp means load_asset has nothing to load. */
function meshLines(mesh: AiMesh, index: number): string[] {
  const lines = [`${index + 1}. ${mesh.name} (type ${mesh.type}), folder ${mesh.folder}`];
  lines.push(mesh.iprop ? `   iProp: ${mesh.iprop}` : "   iProp: none in this folder, so load_asset has nothing to load");
  for (const [label, path] of [["fbx", mesh.fbx], ["glb", mesh.glb], ["json", mesh.json]] as const) {
    if (path) lines.push(`   ${label}: ${path}`);
  }
  return lines;
}

/** The reply for list_ai_meshes: the results and images found, the folders looked in, then the plugin's notes. */
function listedText(r: ListAiMeshesResult): string {
  const meshes = r.meshes ?? [];
  const images = r.images ?? [];
  const lookedIn = r.looked_in ?? [];
  const looked = lookedIn.length > 0 ? `Looked in: ${lookedIn.join("; ")}.` : null;
  const notes = r.notes ?? [];
  if (meshes.length === 0 && images.length === 0) {
    return [`No AI meshes or concept images found.${looked ? ` ${looked}` : ""}`, NOTHING_FOUND_NOTE, ...notes].join("\n");
  }
  const counts = `${plural(meshes.length, "AI mesh", "AI meshes")}, ${plural(images.length, "concept image", "concept images")}`;
  const lines = [`${counts} (read from disk).`];
  meshes.forEach((mesh, index) => lines.push(...meshLines(mesh, index)));
  if (images.length > 0) lines.push("Concept images:", ...images.map((path) => `- ${path}`));
  if (meshes.some((mesh) => mesh.iprop)) lines.push("Load a mesh with load_asset on its iProp path.");
  if (looked) lines.push(looked);
  return [...lines, ...notes].join("\n");
}

export function registerAiMeshTools(server: McpServer, bridge: CC5Bridge) {
  server.tool(
    "transfer_skin_weights",
    TRANSFER_DESCRIPTION,
    {
      item_name: z.string().min(1).max(256)
        .describe("Exact name of the worn accessory or garment, from list_accessories or list_clothes"),
      template: z.string().max(64).default("Default")
        .describe("Skin-weight template: Default, Gloves or Shoes. The plugin refuses any other name, because CC5 accepts it and its result cannot be checked"),
      open_window: z.boolean().default(false)
        .describe("true transfers nothing: it selects the item and runs CC5's Modify > Transfer Skin Weights command for the user. Default false"),
    },
    async ({ item_name, template, open_window }) => {
      try {
        const r = await bridge.transferSkinWeights(item_name, template, open_window);
        if (!r.success) return errorResult(`Failed: ${r.error}`);
        const text = open_window ? openedText(r, item_name) : transferredText(r, item_name);
        return { content: [{ type: "text" as const, text }] };
      } catch (err) {
        const missing = missingActionText(err, "transfer_skin_weights");
        return missing === null ? bridgeErrorResult(err) : errorResult(missing);
      }
    }
  );

  server.tool(
    "open_ai_mesh_generator",
    OPEN_DESCRIPTION,
    {
      queue: z.boolean().default(false)
        .describe("true opens the AI Mesh Task Queue window instead of the generator panel. Default false"),
    },
    async ({ queue }) => {
      try {
        const r = await bridge.openAiMeshGenerator(queue);
        if (!r.success) return errorResult(`Failed: ${r.error}`);
        return { content: [{ type: "text" as const, text: generatorOpenedText(r, queue) }] };
      } catch (err) {
        const missing = missingActionText(err, "open_ai_mesh_generator");
        return missing === null ? bridgeErrorResult(err) : errorResult(missing);
      }
    }
  );

  server.tool(
    "list_ai_meshes",
    LIST_DESCRIPTION,
    {},
    async () => {
      try {
        const r = await bridge.listAiMeshes();
        if (!r.success) return errorResult(`Failed: ${r.error}`);
        return { content: [{ type: "text" as const, text: listedText(r) }] };
      } catch (err) {
        const missing = missingActionText(err, "list_ai_meshes");
        return missing === null ? bridgeErrorResult(err) : errorResult(missing);
      }
    }
  );
}
