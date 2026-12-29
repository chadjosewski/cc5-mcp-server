/**
 * Unit tests for formatCC5Version: the "CC5 version" line that check_cc5_connection puts second in its reply.
 * /health gives the version (cc5_version: [major, minor, build], integers); /api gives the edition.
 */

import { describe, it, expect } from "vitest";
import { formatCC5Version } from "../src/cc5-version.js";
import type { ApiInfo, HealthInfo } from "../src/types.js";

const NOT_REPORTED = "CC5 version: not reported (the installed CC5 plugin predates version reporting: " +
  "reinstall it with install-plugin.ps1 (Administrator), then restart CC5).";
const UNKNOWN = "CC5 version: unknown (CC5 did not report it).";

const health52: HealthInfo = { status: "ok", service: "cc5-mcp-bridge", version: "1.1.0", cc5_version: [5, 20, 2228] };
const api52: ApiInfo = { service: "cc5-mcp-bridge", version: "1.1.0", cc5_version: [5, 20, 2228], cc5_edition: "CC5PIPE" };

describe("formatCC5Version", () => {
  it("gives the version and the edition", () => {
    expect(formatCC5Version(health52, api52)).toBe("CC5 version: 5.20.2228 (edition CC5PIPE).");
  });

  it("omits the edition when /api did not give one", () => {
    const line = "CC5 version: 5.20.2228.";
    expect(formatCC5Version(health52)).toBe(line);
    expect(formatCC5Version(health52, undefined)).toBe(line);
    expect(formatCC5Version(health52, null)).toBe(line);
    // An older plugin's /api has no cc5_edition key; a CC5 that gave no edition sends null.
    expect(formatCC5Version(health52, { service: "cc5-mcp-bridge", version: "1.1.0" })).toBe(line);
    expect(formatCC5Version(health52, { cc5_edition: null })).toBe(line);
  });

  it("counts an empty edition text as no edition, so the line has no empty \"(edition )\"", () => {
    expect(formatCC5Version(health52, { cc5_edition: "" })).toBe("CC5 version: 5.20.2228.");
  });

  it("writes the version parts as the integers they are: 5.2 reads minor 20, 5.13 reads minor 13", () => {
    expect(formatCC5Version({ status: "ok", cc5_version: [5, 13, 2031] }, api52))
      .toBe("CC5 version: 5.13.2031 (edition CC5PIPE).");
    expect(formatCC5Version({ status: "ok", cc5_version: [5, 20, 0] })).toBe("CC5 version: 5.20.0.");
    // The plugin always sends three parts; two are the least that read as a version (as in cc5_api._version_tuple).
    expect(formatCC5Version({ status: "ok", cc5_version: [5, 20] })).toBe("CC5 version: 5.20.");
  });

  it("says a plugin that sends no cc5_version predates version reporting", () => {
    expect(formatCC5Version({ status: "ok", service: "cc5-mcp-bridge", version: "1.1.0" })).toBe(NOT_REPORTED);
    // /api cannot make up for it: an older plugin sends neither key, and its edition is not shown without the version.
    expect(formatCC5Version({ status: "ok" }, api52)).toBe(NOT_REPORTED);
  });

  it("says unknown when CC5 gave no version (cc5_version null)", () => {
    expect(formatCC5Version({ status: "ok", cc5_version: null })).toBe(UNKNOWN);
    expect(formatCC5Version({ status: "ok", cc5_version: null }, api52)).toBe(UNKNOWN);
  });

  it("says unknown for a cc5_version that is not a version, instead of printing it", () => {
    // The plugin sends [major, minor, build] of integers or null (cc5_api._version_tuple); nothing else is a version.
    for (const cc5_version of [[], [5], ["5", "20", "2228"], [5, 20.5, 1], [5, null, 1]]) {
      expect(formatCC5Version({ status: "ok", cc5_version } as unknown as HealthInfo, api52)).toBe(UNKNOWN);
    }
  });

  it("says unknown when /health could not be read at all (null), not that the plugin is old", () => {
    expect(formatCC5Version(null)).toBe(UNKNOWN);
    expect(formatCC5Version(null, api52)).toBe(UNKNOWN);
  });
});
