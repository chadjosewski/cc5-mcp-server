/**
 * The routes and job actions the MCP server sends, against the CC5 plugin's own tables, read as text on both sides:
 * each path CC5Bridge requests (src/cc5-bridge.ts) must be one the plugin serves on that method, and each action a tool
 * or recipe step starts as a job must be one the plugin runs as a job (server.py and the extension modules it loads).
 * Each side pins its own strings in its own tests, so a rename on one side alone, or a typo, passed both suites; the
 * tool then got a 404 or 400, and missingActionText told the user to reinstall a plugin that would answer the same.
 * missingActionText's own words are checked against server.py's refusals here too.
 */

import fs from "node:fs";
import { afterEach, describe, expect, it, vi } from "vitest";
import { BridgeHttpError, CC5Bridge } from "../src/cc5-bridge.js";
import { missingActionText } from "../src/util.js";

const read = (relative: string): string => fs.readFileSync(new URL(relative, import.meta.url), "utf-8");

const SERVER = read("../cc5-plugin/server.py");
/** server.EXTENSION_MODULES: the modules whose ACTIONS and POST_ROUTES load_extensions merges into server.py's. */
const MODULES = [...(/^EXTENSION_MODULES: list\[str\] = \[([^\]]*)\]/m.exec(SERVER)?.[1] ?? "").matchAll(/"(\w+)"/g)]
  .map((m) => m[1]);
const PLUGIN = [SERVER, ...MODULES.map((name) => read(`../cc5-plugin/${name}.py`))];

/** The lines of a top-level dict literal (`NAME: type = {` up to its `}` at column 0), or "" when there is none. */
function dictBody(src: string, name: string): string {
  return new RegExp(String.raw`^${name}(?::[^=]*)? = \{\r?\n([\s\S]*?)^\}`, "m").exec(src)?.[1] ?? "";
}
/** The keys of a dict body: its quoted strings at the first indentation level. */
const keysOf = (body: string): string[] => [...body.matchAll(/^ {4}"([^"]+)"\s*:/gm)].map((m) => m[1]);
/** The entries of a dict body whose values are strings or None, as [key, value]. */
const entriesOf = (body: string): Array<[string, string | null]> =>
  [...body.matchAll(/^ {4}"([^"]+)"\s*:\s*(?:"([^"]*)"|None)/gm)].map((m) => [m[1], m[2] ?? null]);

/** Every action the plugin runs: server.py's ACTION_MAP and each extension module's ACTIONS. */
const ACTIONS = new Set(PLUGIN.flatMap((src) =>
  [...keysOf(dictBody(src, "ACTION_MAP")), ...keysOf(dictBody(src, "ACTIONS"))]));
/** POST path -> action, from server.py and the extension modules; GET path -> action (None: answered inline). */
const POST_ROUTES = new Map(PLUGIN.flatMap((src) => entriesOf(dictBody(src, "POST_ROUTES"))));
const GET_ROUTES = new Map(entriesOf(dictBody(SERVER, "GET_ROUTES")));
/** The POST paths do_POST answers itself before it looks in POST_ROUTES (/jobs/start, /jobs/status). */
const DO_POST = /^ {4}def do_POST\(self\)[\s\S]*?(?=^ {4}def |^class )/m.exec(SERVER)?.[0] ?? "";
const INLINE_POST = [...DO_POST.matchAll(/path == "([^"]+)"/g)].map((m) => m[1]);
/** The actions server.py _start_job never runs as a job. */
const JOB_FORBIDDEN = [...(/^JOB_FORBIDDEN = \{([^}]*)\}/m.exec(SERVER)?.[1] ?? "").matchAll(/"(\w+)"/g)]
  .map((m) => m[1]);

const BRIDGE = read("../src/cc5-bridge.ts");
/** Each request CC5Bridge makes, with its method (GET when none is given, as request's default). */
const REQUESTS = [...BRIDGE.matchAll(/this\.request(?:<[^()]*?>)?\(\s*"([^"]+)"(?:\s*,\s*"(GET|POST)")?/g)]
  .map((m) => ({ path: m[1], method: m[2] ?? "GET" }));

/** Every .ts file under `dir`, as paths relative to the repo. */
function sourceFiles(dir: string): string[] {
  return fs.readdirSync(new URL(`../${dir}/`, import.meta.url), { withFileTypes: true }).flatMap((entry) => {
    const file = `${dir}/${entry.name}`;
    if (entry.isDirectory()) return sourceFiles(file);
    return file.endsWith(".ts") ? [file] : [];
  });
}
/** Each action a tool or a recipe step starts as a job (runJob and its wrappers), with the file that starts it. */
const JOB_STARTS = sourceFiles("src").flatMap((file) =>
  [...read(`../${file}`).matchAll(/\b(?:runJob|runJobTool|runObjToolJob|runJobStep)\(\s*[\w.]+,\s*"(\w+)"/g)]
    .map((m) => ({ file, action: m[1] })));

describe("the routes and job actions the MCP server sends, against the plugin's tables", () => {
  it("reads the plugin's tables and every request and job start of the server", () => {
    // A scan that found nothing would pass every check below.
    expect(MODULES).toEqual(["cc5_pipeline", "cc5_skin", "cc5_builder", "cc5_scene"]);
    expect(ACTIONS.size).toBeGreaterThan(50);
    expect(POST_ROUTES.size).toBeGreaterThan(50);
    expect(GET_ROUTES.get("/health")).toBeNull();
    expect(INLINE_POST).toEqual(["/jobs/start", "/jobs/status"]);
    expect(JOB_FORBIDDEN).toEqual(["exec_python", "get_dialog", "answer_dialog"]);
    // Every this.request call was read: one whose path is not a plain string would escape the checks.
    expect(REQUESTS).toHaveLength((BRIDGE.match(/this\.request\b/g) ?? []).length);
    expect(JOB_STARTS.length).toBeGreaterThan(10);
  });

  it("requests only paths the plugin serves, each on the method it serves it on", () => {
    for (const { path, method } of REQUESTS) {
      if (method === "GET") expect(GET_ROUTES.has(path), `GET ${path}`).toBe(true);
      else expect(POST_ROUTES.has(path) || INLINE_POST.includes(path), `POST ${path}`).toBe(true);
    }
  });

  it("requests only POST routes whose action the plugin has", () => {
    for (const { path } of REQUESTS.filter((r) => r.method === "POST" && POST_ROUTES.has(r.path))) {
      expect(ACTIONS.has(POST_ROUTES.get(path) ?? ""), `POST ${path} -> ${POST_ROUTES.get(path)}`).toBe(true);
    }
  });

  it("starts as a job only actions the plugin runs as one", () => {
    for (const { file, action } of JOB_STARTS) {
      expect(ACTIONS.has(action), `${file}: ${action}`).toBe(true);
      expect(JOB_FORBIDDEN, `${file}: ${action}`).not.toContain(action);
    }
  });

  it("covers the routes and job actions of the tools added for CC5 5.2", () => {
    const posts = REQUESTS.filter((r) => r.method === "POST").map((r) => r.path);
    expect(posts).toEqual(expect.arrayContaining(["/scene/transfer_skin_weights", "/scene/cloth_layer_settings",
      "/scene/conform_cloth", "/builder/ai_mesh/open", "/builder/ai_mesh/list"]));
    expect(JOB_STARTS.map((j) => j.action)).toEqual(expect.arrayContaining(["mesh_info", "repair_obj", "uv_unwrap_obj",
      "search_store", "create_actor_mixer"]));
  });
});

describe("the refusals of a plugin older than a tool, as missingActionText reads them", () => {
  /** server.py _start_job's refusal of a job action it does not run: its status and the words before the action. */
  const JOB_REFUSAL = /return (\d{3}), \{"error": f"([^"{]*)\{action\}"\}/.exec(SERVER);
  /** do_GET's and do_POST's refusal of a path they do not serve. */
  const ROUTE_REFUSALS = [...SERVER.matchAll(/_send_json\((\d{3}), \{"error": f"([^"{]*)\{path\}"\}\)/g)];
  const reinstall = (tool: string) => `The installed CC5 plugin predates ${tool}: reinstall it with ` +
    "install-plugin.ps1 (Administrator), then restart CC5.";

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  /** The bridge answers every request with `status` and `body`. */
  const reply = (status: number, body: unknown) => vi.stubGlobal("fetch", vi.fn().mockResolvedValue({
    ok: status >= 200 && status < 300,
    status,
    json: () => Promise.resolve(body),
    text: () => Promise.resolve(JSON.stringify(body)),
  }));

  it("are server.py's: a 400 for a job action, a 404 for a path, on GET and on POST", () => {
    expect(JOB_REFUSAL?.slice(1)).toEqual(["400", "Action cannot run as a job: "]);
    expect(ROUTE_REFUSALS.map((m) => m.slice(1))).toEqual([["404", "Not found: "], ["404", "Not found: "]]);
  });

  it("each reads as an older plugin, through the client's own error", async () => {
    const [, jobStatus, jobWords] = JOB_REFUSAL ?? [];
    reply(Number(jobStatus), { error: `${jobWords}search_store` });
    const job = await new CC5Bridge("http://localhost:5101").startJob("search_store", {}).catch((e: unknown) => e);
    expect(job).toBeInstanceOf(BridgeHttpError);
    expect(missingActionText(job, "search_store")).toBe(reinstall("search_store"));

    for (const [, routeStatus, routeWords] of ROUTE_REFUSALS) {
      reply(Number(routeStatus), { error: `${routeWords}/scene/conform_cloth` });
      const route = await new CC5Bridge("http://localhost:5101").conformCloth("Slim Jeans", { IncreaseSize: 3 })
        .catch((e: unknown) => e);
      expect(route).toBeInstanceOf(BridgeHttpError);
      expect(missingActionText(route, "conform_cloth")).toBe(reinstall("conform_cloth"));
    }
  });
});
