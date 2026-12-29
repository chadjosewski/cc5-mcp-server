/**
 * The "CC5 version" line of check_cc5_connection's reply.
 */

import type { ApiInfo, HealthInfo } from "./types.js";

// /health's cc5_version comes from server.py, which CC5 loads only when it starts, so a reinstall needs a restart too.
const NOT_REPORTED = "CC5 version: not reported (the installed CC5 plugin predates version reporting: " +
  "reinstall it with install-plugin.ps1 (Administrator), then restart CC5).";
const UNKNOWN = "CC5 version: unknown (CC5 did not report it).";

/** The plugin sends [major, minor, build] as integers; at least two are a version (as in cc5_api._version_tuple). */
function isVersion(parts: unknown): parts is number[] {
  return Array.isArray(parts) && parts.length >= 2 && parts.every((part) => Number.isInteger(part));
}

/**
 * The line that follows "CC5 bridge is connected" in check_cc5_connection: the version from /health, with the
 * edition from /api when it gave one, as "CC5 version: 5.20.2228 (edition CC5PIPE)." Without `api` only the edition
 * is lost, and an empty edition text counts as no edition.
 *
 * What is not a version reads differently by cause. No `cc5_version` key in /health: a plugin older than version
 * reporting, so the line says to reinstall it. A null one, or one that is no version: CC5 gave none. No /health
 * answer at all (null): nothing is known of the plugin, so that reads "unknown" too, not "old".
 */
export function formatCC5Version(health: HealthInfo | null, api?: ApiInfo | null): string {
  if (health === null) return UNKNOWN;
  const version = health.cc5_version;
  if (version === undefined) return NOT_REPORTED;
  if (!isVersion(version)) return UNKNOWN;
  const edition = api?.cc5_edition;
  const editionPart = edition ? ` (edition ${edition})` : "";
  return `CC5 version: ${version.join(".")}${editionPart}.`;
}
