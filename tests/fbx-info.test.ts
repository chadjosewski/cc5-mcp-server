import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterAll, beforeAll, describe, expect, it, vi } from "vitest";
import { readFbxAnimation, type FbxAnimation } from "../src/fbx-info.js";
import {
  animationStack,
  f64,
  f64Array,
  fbxBytes,
  globalSettings,
  headerExtension,
  i32,
  i64,
  p,
  properties70,
  str,
  writeBinaryFbx,
  type FbxNode,
} from "./helpers/fbx-writer.js";

const TICKS_PER_SECOND = 46_186_158_000;
/** One frame at 60 fps: CC5's one-frame take (a pose). */
const FRAME_60 = 769_769_300n;
const TWO_SECONDS = 92_372_316_000n;
/** Longer than any take under test at 60 fps. */
const LONG_TAKE = { localStop: 120n * FRAME_60 };
/** FBX 2019.5's unit: 141,120,000 ticks a second, for TCDefinition 0 and by default from FBX 8000. */
const NEW_TICKS_PER_SECOND = 141_120_000n;
/** Two seconds in FBX 2019.5's unit: 0.18 of a frame at 30 fps in the old one. */
const TWO_SECONDS_NEW = 2n * NEW_TICKS_PER_SECOND;
/** One frame at 30 fps in FBX 2019.5's unit. */
const FRAME_30_NEW = NEW_TICKS_PER_SECOND / 30n;

type Opts = Parameters<typeof writeBinaryFbx>[1];

let dir: string;
let counter = 0;

beforeAll(() => {
  dir = fs.mkdtempSync(path.join(os.tmpdir(), "fbx-info-"));
});

afterAll(() => {
  fs.rmSync(dir, { recursive: true, force: true });
});

/** A path for a new file in the temp dir. */
function nextPath(): string {
  return path.join(dir, `file${counter++}.fbx`);
}

/** Writes a minimal FBX from `opts` and reads it. */
function read(opts: Opts): FbxAnimation {
  const file = nextPath();
  writeBinaryFbx(file, opts);
  return readFbxAnimation(file);
}

/** Writes `bytes` to a new file and reads it. */
function readBytes(bytes: Buffer | string): FbxAnimation {
  const file = nextPath();
  fs.writeFileSync(file, bytes);
  return readFbxAnimation(file);
}

/** Ticks in `frames` frames at `fps`. */
function ticksFor(frames: number, fps: number): bigint {
  return BigInt(Math.round((frames * TICKS_PER_SECOND) / fps));
}

/** A GlobalSettings record whose Properties70 holds `records`. */
function settingsWith(...records: FbxNode[]): FbxNode {
  return { name: "GlobalSettings", children: [{ name: "Version", props: [i32(1000)] }, properties70(...records)] };
}

/** Objects holding `children`; with none it still holds the null record that real files write for an empty list. */
function objectsWith(...children: FbxNode[]): FbxNode {
  return { name: "Objects", children, emptyBlock: true };
}

describe("readFbxAnimation", () => {
  it("reads CC5's one-frame take at 60 fps as static", () => {
    expect(read({ timeMode: 3, stacks: [{ localStop: 769_769_300n }] })).toBe("static");
  });

  it("reads a two-second take at 30 fps as animated", () => {
    expect(read({ timeMode: 6, stacks: [{ localStop: 92_372_316_000n }] })).toBe("animated");
  });

  it("reads a file without an AnimationStack as static", () => {
    expect(read({ timeMode: 11, stacks: [] })).toBe("static");
  });

  it("reads a take with neither LocalStop nor ReferenceStop as static", () => {
    // F-82: a posed character exports a take with no length at all.
    expect(read({ timeMode: 3, stacks: [{}] })).toBe("static");
  });

  it("uses ReferenceStop when LocalStop is missing", () => {
    expect(read({ timeMode: 3, stacks: [{ referenceStop: 92_372_316_000n }] })).toBe("animated");
  });

  it("reads FBX 7500 (64-bit node headers) the same way", () => {
    expect(read({ version: 7500, timeMode: 6, stacks: [{ localStop: 92_372_316_000n }] })).toBe("animated");
    expect(read({ version: 7500, timeMode: 3, stacks: [{ localStop: FRAME_60 }] })).toBe("static");
    expect(read({ version: 7500, timeMode: 11, stacks: [] })).toBe("static");
  });

  it("uses CustomFrameRate for TimeMode 14", () => {
    // 2 frames at 10 fps.
    expect(read({ timeMode: 14, customFrameRate: 10, stacks: [{ localStop: 9_237_231_600n }] })).toBe("animated");
    // 1 frame at 10 fps, which would be 6 frames at the 60 fps that TimeMode 3 means.
    expect(read({ timeMode: 14, customFrameRate: 10, stacks: [{ localStop: 4_618_615_800n }] })).toBe("static");
  });

  it("returns unknown for ASCII FBX, a missing file, a truncated file and an unknown TimeMode", () => {
    const ascii = "; FBX 7.4.0 project file\n; ------------\n\nFBXHeaderExtension:  {\n\tFBXHeaderVersion: 1003\n}\n";
    expect(readBytes(ascii)).toBe("unknown");
    expect(readFbxAnimation(path.join(dir, "missing.fbx"))).toBe("unknown");
    const whole = nextPath();
    writeBinaryFbx(whole, { timeMode: 3, stacks: [{ localStop: TWO_SECONDS }] });
    expect(readBytes(fs.readFileSync(whole).subarray(0, 40))).toBe("unknown");
    expect(read({ timeMode: 99, stacks: [{ localStop: TWO_SECONDS }] })).toBe("unknown");
  });
});

describe("the length of a take", () => {
  it("measures from LocalStart to LocalStop", () => {
    const stop = 11n * FRAME_60;
    expect(read({ timeMode: 3, stacks: [{ localStart: 10n * FRAME_60, localStop: stop }] })).toBe("static");
    expect(read({ timeMode: 3, stacks: [{ localStart: 0n, localStop: stop }] })).toBe("animated");
  });

  it("uses the longer of the local and the reference span", () => {
    // CC5's own exports write the same one frame in both spans.
    expect(read({ timeMode: 3, stacks: [{ localStop: FRAME_60, referenceStop: FRAME_60 }] })).toBe("static");
    // Spans that disagree read as the longer one, so the file goes to the user: which span CC5 imports is not known.
    expect(read({ timeMode: 3, stacks: [{ localStop: FRAME_60, referenceStop: 120n * FRAME_60 }] })).toBe("animated");
    expect(read({ timeMode: 3, stacks: [{ localStop: 0n, referenceStop: 120n * FRAME_60 }] })).toBe("animated");
    expect(read({ timeMode: 3, stacks: [{ localStop: 120n * FRAME_60, referenceStop: FRAME_60 }] })).toBe("animated");
  });

  it("measures the reference span from ReferenceStart to ReferenceStop", () => {
    const stop = 11n * FRAME_60;
    expect(read({ timeMode: 3, stacks: [{ referenceStart: 10n * FRAME_60, referenceStop: stop }] })).toBe("static");
    expect(read({ timeMode: 3, stacks: [{ referenceStart: 0n, referenceStop: stop }] })).toBe("animated");
    // Each span starts at its own start: LocalStart does not shorten the reference span.
    const localPose = { localStart: 10n * FRAME_60, localStop: stop, referenceStop: stop };
    expect(read({ timeMode: 3, stacks: [localPose] })).toBe("animated");
  });

  it("is animated when any take is longer than 1.5 frames", () => {
    const pose = { localStop: FRAME_60 };
    expect(read({ timeMode: 3, stacks: [pose, LONG_TAKE] })).toBe("animated");
    expect(read({ timeMode: 3, stacks: [LONG_TAKE, pose] })).toBe("animated");
    expect(read({ timeMode: 3, stacks: [pose, {}, pose] })).toBe("static");
  });

  it("is animated only past 1.5 frames, not at 1.5", () => {
    expect(read({ timeMode: 3, stacks: [{ localStop: 1_154_653_950n }] })).toBe("static");
    expect(read({ timeMode: 3, stacks: [{ localStop: 1_154_653_951n }] })).toBe("animated");
  });

  it("returns unknown for a take that ends before it starts", () => {
    const stack = { localStart: 5n * FRAME_60, localStop: FRAME_60 };
    expect(read({ timeMode: 3, stacks: [stack] })).toBe("unknown");
    const reference = { localStop: FRAME_60, referenceStart: 5n * FRAME_60, referenceStop: FRAME_60 };
    expect(read({ timeMode: 3, stacks: [reference] })).toBe("unknown");
  });

  it("takes a missing stop for the FbxAnimStack template's default, 0", () => {
    // A Properties70 entry that is left out takes its template's default, and an FbxAnimStack's stops are 0 there. A
    // take from two seconds before 0 to 0, written without its stops, is two seconds long.
    expect(read({ timeMode: 3, stacks: [{ localStart: -120n * FRAME_60 }] })).toBe("animated");
    expect(read({ timeMode: 3, stacks: [{ referenceStart: -120n * FRAME_60 }] })).toBe("animated");
    expect(read({ timeMode: 3, stacks: [{ localStart: -FRAME_60 }] })).toBe("static");
    // A start past 0 with no stop ends before it starts.
    expect(read({ timeMode: 3, stacks: [{ localStart: 10n * FRAME_60 }] })).toBe("unknown");
    expect(read({ timeMode: 3, stacks: [{ referenceStart: 10n * FRAME_60 }] })).toBe("unknown");
    // No start and no stop is still a take of no length.
    expect(read({ timeMode: 3, stacks: [{}] })).toBe("static");
    expect(read({ timeMode: 3, stacks: [{ localStart: 0n }] })).toBe("static");
  });

  it("returns unknown for a ReferenceStart that is not an int64, even without a ReferenceStop", () => {
    const intStart = properties70(p("ReferenceStart", "KTime", "Time", i32(0)));
    const stack: FbxNode = { name: "AnimationStack", children: [intStart] };
    expect(readBytes(fbxBytes(7400, [globalSettings({ timeMode: 3 }), objectsWith(stack)]))).toBe("unknown");
  });
});

describe("the frame rate", () => {
  const FRAME_RATES: Array<[number, number]> = [
    [1, 120],
    [2, 100],
    [3, 60],
    [4, 50],
    [5, 48],
    [6, 30],
    [7, 30],
    [8, 29.97],
    [9, 29.97],
    [10, 25],
    [11, 24],
    [12, 1000],
    [13, 23.976],
    [15, 96],
    [16, 72],
    [17, 59.94],
  ];

  it.each(FRAME_RATES)("reads TimeMode %i as %f fps", (timeMode, fps) => {
    expect(read({ timeMode, stacks: [{ localStop: ticksFor(1.4, fps) }] })).toBe("static");
    expect(read({ timeMode, stacks: [{ localStop: ticksFor(1.6, fps) }] })).toBe("animated");
  });

  it("returns unknown when the frame rate is not known, even for a file without a take", () => {
    expect(read({ stacks: [LONG_TAKE] })).toBe("unknown"); // no TimeMode written
    expect(read({ timeMode: 0, stacks: [LONG_TAKE] })).toBe("unknown");
    expect(read({ timeMode: 18, stacks: [LONG_TAKE] })).toBe("unknown");
    expect(read({ timeMode: -1, stacks: [LONG_TAKE] })).toBe("unknown");
    expect(read({ timeMode: 99, stacks: [] })).toBe("unknown");
  });

  it("returns unknown for TimeMode 14 without a usable CustomFrameRate", () => {
    const stacks = [LONG_TAKE];
    expect(read({ timeMode: 14, stacks })).toBe("unknown");
    expect(read({ timeMode: 14, customFrameRate: -1, stacks })).toBe("unknown");
    expect(read({ timeMode: 14, customFrameRate: 0, stacks })).toBe("unknown");
    expect(read({ timeMode: 14, customFrameRate: Number.NaN, stacks })).toBe("unknown");
    expect(read({ timeMode: 14, customFrameRate: Number.POSITIVE_INFINITY, stacks })).toBe("unknown");
  });
});

// FBX 2019.5 added a second KTime unit, 141,120,000 ticks a second. A file opts in with FBXHeaderExtension >
// OtherFlags > TCDefinition 0 (127 keeps the old unit), and from FBX 8000 the new unit is the default (Blender 5.2's
// importer). Measured in the wrong unit, a take of up to about 16 s at 30 fps reads 327 times shorter, so "static".
describe("the unit a KTime counts", () => {
  /** FBX 7700 with FBXHeaderVersion 1004 and TCDefinition `tc`, at 30 fps. */
  const fbx7700 = (tc: number): Opts => ({
    version: 7700,
    header: { headerVersion: 1004, tcDefinition: tc },
    timeMode: 6,
  });

  it("counts FBX 2019.5's unit when TCDefinition is 0", () => {
    expect(read({ ...fbx7700(0), stacks: [{ localStop: TWO_SECONDS_NEW }] })).toBe("animated");
    expect(read({ ...fbx7700(0), stacks: [{ localStop: FRAME_30_NEW }] })).toBe("static");
    // 1.5 frames at 30 fps are 7,056,000 ticks in that unit: animated only past them.
    expect(read({ ...fbx7700(0), stacks: [{ localStop: 7_056_000n }] })).toBe("static");
    expect(read({ ...fbx7700(0), stacks: [{ localStop: 7_056_001n }] })).toBe("animated");
  });

  it("counts the old unit when TCDefinition is 127, as FBX SDK 2020 writes it", () => {
    expect(read({ ...fbx7700(127), stacks: [{ localStop: 92_372_316_000n }] })).toBe("animated");
    expect(read({ ...fbx7700(127), stacks: [{ localStop: TWO_SECONDS_NEW }] })).toBe("static");
  });

  it("counts the old unit before FBX 8000 when there is no TCDefinition", () => {
    for (const header of [undefined, { headerVersion: 1003 }, { headerVersion: 1004 }]) {
      const file: Opts = { version: 7700, header, timeMode: 6 };
      expect(read({ ...file, stacks: [{ localStop: TWO_SECONDS_NEW }] }), JSON.stringify(header)).toBe("static");
      expect(read({ ...file, stacks: [{ localStop: 92_372_316_000n }] }), JSON.stringify(header)).toBe("animated");
    }
  });

  it("counts FBX 2019.5's unit from FBX 8000 when there is no TCDefinition", () => {
    for (const header of [undefined, { headerVersion: 1004 }]) {
      const file: Opts = { version: 8000, header, timeMode: 6 };
      expect(read({ ...file, stacks: [{ localStop: TWO_SECONDS_NEW }] }), JSON.stringify(header)).toBe("animated");
      expect(read({ ...file, stacks: [{ localStop: FRAME_30_NEW }] }), JSON.stringify(header)).toBe("static");
    }
    // TCDefinition 127 keeps the old unit there too.
    const optOut: Opts = { version: 8000, header: { headerVersion: 1004, tcDefinition: 127 }, timeMode: 6 };
    expect(read({ ...optOut, stacks: [{ localStop: TWO_SECONDS_NEW }] })).toBe("static");
  });

  // Blender 5.2 reads TCDefinition only from FBXHeaderVersion 1004, the version that added it (import_fbx.py), and keeps
  // the file version's own unit below it. A TCDefinition that names the other unit is then read one way by Blender and
  // the other way by the writer that put it there, and one of the two makes a take 327 times shorter.
  it("counts a TCDefinition that names the other unit only from FBXHeaderVersion 1004, and is unknown below it", () => {
    const file = (version: number, headerVersion: number | undefined, tcDefinition: number): Opts => ({
      version,
      header: { headerVersion, tcDefinition },
      timeMode: 6,
    });
    // TCDefinition 0, the new unit, in FBX 7700, whose own unit is the old one.
    expect(read({ ...file(7700, 1003, 0), stacks: [{ localStop: TWO_SECONDS_NEW }] })).toBe("unknown");
    expect(read({ ...file(7700, 1003, 0), stacks: [{ localStop: FRAME_30_NEW }] })).toBe("unknown");
    expect(read({ ...file(7700, undefined, 0), stacks: [{ localStop: TWO_SECONDS_NEW }] })).toBe("unknown");
    // TCDefinition 127, the old unit, in FBX 8000, whose own unit is the new one.
    expect(read({ ...file(8000, 1003, 127), stacks: [{ localStop: TWO_SECONDS_NEW }] })).toBe("unknown");
    expect(read({ ...file(8000, undefined, 127), stacks: [{ localStop: TWO_SECONDS_NEW }] })).toBe("unknown");
    // From FBXHeaderVersion 1004 each counts, as Blender reads it.
    expect(read({ ...file(7700, 1004, 0), stacks: [{ localStop: TWO_SECONDS_NEW }] })).toBe("animated");
    expect(read({ ...file(7700, 1005, 0), stacks: [{ localStop: TWO_SECONDS_NEW }] })).toBe("animated");
    expect(read({ ...file(8000, 1004, 127), stacks: [{ localStop: TWO_SECONDS_NEW }] })).toBe("static");
  });

  it("counts an FBXHeaderVersion that is not one int32 as below 1004", () => {
    const header = headerExtension({ fbxVersion: 7700, tcDefinition: [i32(0)] });
    header.children?.unshift({ name: "FBXHeaderVersion", props: [i64(1004n)] });
    const take = objectsWith(animationStack({ localStop: TWO_SECONDS_NEW }));
    expect(readBytes(fbxBytes(7700, [header, globalSettings({ timeMode: 6 }), take]))).toBe("unknown");
  });

  it("reads a TCDefinition that names the version's own unit by the take's span, at any header version", () => {
    for (const headerVersion of [1003, undefined, 1004]) {
      // 127 in FBX 7700: the old unit, which that version counts anyway.
      const old: Opts = { version: 7700, header: { headerVersion, tcDefinition: 127 }, timeMode: 6 };
      expect(read({ ...old, stacks: [{ localStop: TWO_SECONDS }] }), `7700, ${headerVersion}`).toBe("animated");
      expect(read({ ...old, stacks: [{ localStop: TWO_SECONDS_NEW }] }), `7700, ${headerVersion}`).toBe("static");
      // 0 in FBX 8000: the new unit, which that version counts anyway.
      const fresh: Opts = { version: 8000, header: { headerVersion, tcDefinition: 0 }, timeMode: 6 };
      expect(read({ ...fresh, stacks: [{ localStop: TWO_SECONDS_NEW }] }), `8000, ${headerVersion}`).toBe("animated");
      expect(read({ ...fresh, stacks: [{ localStop: FRAME_30_NEW }] }), `8000, ${headerVersion}`).toBe("static");
    }
  });

  it("reads files shaped like CC5's own exports as before", () => {
    // LiveTest, LivePosed, F100_A, F100_B and LiveTex: FBX 7200, FBXHeaderVersion 1003 and no OtherFlags (FBX SDK
    // 2012), and one take whose LocalStop and ReferenceStop are both one frame at 60 fps. Task 18's 61-frame export
    // has the same header.
    const cc5: Opts = { version: 7200, header: { headerVersion: 1003 }, timeMode: 3 };
    expect(read({ ...cc5, stacks: [{ localStop: FRAME_60, referenceStop: FRAME_60 }] })).toBe("static");
    expect(read({ ...cc5, stacks: [{ localStop: 61n * FRAME_60, referenceStop: 61n * FRAME_60 }] })).toBe("animated");
  });

  it("returns unknown for a TCDefinition that is not one int32, 0 or 127", () => {
    // Without a take the file is static in either unit, so only the TCDefinition can make it unknown.
    const withTc = (props: Buffer[]): Buffer => fbxBytes(7700, [
      headerExtension({ headerVersion: 1004, fbxVersion: 7700, tcDefinition: props }),
      globalSettings({ timeMode: 6 }),
      objectsWith(),
    ]);
    expect(readBytes(withTc([i32(0)]))).toBe("static");
    expect(readBytes(withTc([i32(127)]))).toBe("static");
    const float32Zero = Buffer.concat([Buffer.from("F", "latin1"), Buffer.alloc(4)]); // as long as an int32 property
    // 256, 383 and 65536 have the low byte of 0 or 127: a read of fewer bytes than the int32 would take them for those.
    const wrong: Array<[string, Buffer[]]> = [
      ["1", [i32(1)]],
      ["128", [i32(128)]],
      ["-1", [i32(-1)]],
      ["256", [i32(256)]],
      ["383", [i32(383)]],
      ["65536", [i32(65536)]],
      ["a float32 0", [float32Zero]],
      ["a double 0", [f64(0)]],
      ["a double 127", [f64(127)]],
      ["an int64 127", [i64(127n)]],
      ["a string", [str("127")]],
      ["no value", []],
      ["two values", [i32(127), i32(0)]],
    ];
    for (const [what, props] of wrong) expect(readBytes(withTc(props)), what).toBe("unknown");
  });

  it("returns unknown when two TCDefinitions name different units", () => {
    const withTcs = (...values: number[]): Buffer => {
      const header = headerExtension({ headerVersion: 1004, fbxVersion: 7700 });
      const flags = values.map((value): FbxNode => ({ name: "TCDefinition", props: [i32(value)] }));
      header.children?.push({ name: "OtherFlags", children: flags });
      const take = objectsWith(animationStack({ localStop: TWO_SECONDS_NEW }));
      return fbxBytes(7700, [header, globalSettings({ timeMode: 6 }), take]);
    };
    expect(readBytes(withTcs(0, 127))).toBe("unknown");
    expect(readBytes(withTcs(127, 0))).toBe("unknown");
    expect(readBytes(withTcs(0, 0))).toBe("animated");
  });

  it("skips the other records in OtherFlags", () => {
    const header = headerExtension({ headerVersion: 1004, fbxVersion: 7700 });
    const flags: FbxNode[] = [{ name: "SomeFlag", props: [i32(1)] }, { name: "TCDefinition", props: [i32(0)] }];
    header.children?.push({ name: "OtherFlags", children: flags });
    const take = objectsWith(animationStack({ localStop: TWO_SECONDS_NEW }));
    expect(readBytes(fbxBytes(7700, [header, globalSettings({ timeMode: 6 }), take]))).toBe("animated");
  });

  it("reads TCDefinition only in FBXHeaderExtension's OtherFlags, as Blender's importer does", () => {
    const header = headerExtension({ headerVersion: 1004, fbxVersion: 7700 });
    header.children?.push({ name: "SceneInfo", children: [{ name: "TCDefinition", props: [i32(0)] }] });
    const take = objectsWith(animationStack({ localStop: TWO_SECONDS_NEW }));
    expect(readBytes(fbxBytes(7700, [header, globalSettings({ timeMode: 6 }), take]))).toBe("static");
  });

  it("returns unknown when FBXHeaderExtension holds no list", () => {
    // Every real file's FBXHeaderExtension holds one. Without it, the records that belong in it read as top-level ones,
    // and a TCDefinition 0 among them would not be read.
    const leaf: FbxNode = { name: "FBXHeaderExtension" };
    const take = objectsWith(animationStack({ localStop: TWO_SECONDS_NEW }));
    expect(readBytes(fbxBytes(7700, [globalSettings({ timeMode: 6 }), take, leaf]))).toBe("unknown");
  });
});

describe("the records around the ones it reads", () => {
  /** A file shaped like a real one: other top-level nodes, arrays, unrelated P records, spans outside the stack. */
  function realistic(stack: Parameters<typeof animationStack>[0]): FbxNode[] {
    const settings = settingsWith(
      { name: "P", props: [i32(7)] }, // its first property is not a string
      { name: "P" }, // no properties at all
      p("X".repeat(400), "int", "Integer", i32(0)), // a name longer than anything it looks for
      p("UpAxis", "int", "Integer", i32(1)),
      p("DefaultCamera", "KString", "", str("Producer Perspective")), // a value that is a string
      { name: "P", props: [str("AmbientColor"), str("ColorRGB"), str("Color"), str(""), f64(0), f64(0), f64(0)] },
      p("TimeMode", "enum", "", i32(3)),
      p("TimeSpanStop", "KTime", "Time", i64(46_186_158_000n)),
      p("CustomFrameRate", "double", "Number", f64(-1)),
    );
    const geometry: FbxNode = {
      name: "Geometry",
      props: [i64(1n), str("Mesh\0\u0001Geometry"), str("Mesh")],
      children: [
        { name: "Vertices", props: [f64Array([0, 1, 2, 3, 4, 5, 6, 7, 8])] },
        { name: "LayerElementNormal", children: [{ name: "Version", props: [i32(101)] }] },
      ],
    };
    const model: FbxNode = {
      name: "Model",
      props: [i64(2n), str("Hips\0\u0001Model"), str("LimbNode")],
      // A span outside an AnimationStack says nothing about the take.
      children: [properties70(p("LocalStop", "KTime", "Time", i64(1000n * FRAME_60)))],
    };
    const header: FbxNode = {
      name: "FBXHeaderExtension",
      children: [{ name: "FBXHeaderVersion", props: [i32(1003)] }, { name: "Creator", props: [str("x")] }],
    };
    const count: FbxNode = { name: "Count", props: [i32(1)] };
    const definitions: FbxNode = {
      name: "Definitions",
      children: [{ name: "ObjectType", props: [str("AnimationStack")], children: [count] }],
    };
    return [
      header,
      { name: "Creator", props: [str("FBX SDK/FBX Plugins version 2012.1 build=20110303")] },
      settings,
      definitions,
      objectsWith(geometry, model, animationStack(stack), { name: "AnimationCurve", props: [i64(5n), str("")] }),
      { name: "Connections", children: [{ name: "C", props: [str("OO"), i64(1n), i64(0n)] }] },
    ];
  }

  it("skips unrelated nodes, arrays and properties", () => {
    for (const version of [7400, 7500]) {
      expect(readBytes(fbxBytes(version, realistic({ localStop: TWO_SECONDS })))).toBe("animated");
      expect(readBytes(fbxBytes(version, realistic({ localStop: FRAME_60 })))).toBe("static");
    }
  });

  it("does not need GlobalSettings to come first", () => {
    const [header, creator, settings, definitions, objects, connections] = realistic({ localStop: TWO_SECONDS });
    const reordered = [header, objects, creator, definitions, settings, connections];
    expect(readBytes(fbxBytes(7400, reordered))).toBe("animated");
  });

  it("counts the takes of every Objects record", () => {
    const objects = objectsWith(animationStack(LONG_TAKE));
    const pose = objectsWith(animationStack({ localStop: FRAME_60 }));
    expect(readBytes(fbxBytes(7400, [globalSettings({ timeMode: 3 }), objects, pose]))).toBe("animated");
  });

  it("returns unknown without GlobalSettings or without Objects", () => {
    expect(readBytes(fbxBytes(7400, [objectsWith(animationStack({ localStop: TWO_SECONDS }))]))).toBe("unknown");
    expect(readBytes(fbxBytes(7400, [globalSettings({ timeMode: 3 })]))).toBe("unknown");
    expect(readBytes(fbxBytes(7400, []))).toBe("unknown");
  });

  it("returns unknown for a value of the wrong type or a P record cut short", () => {
    const pose = objectsWith(animationStack({ localStop: FRAME_60 }));
    const withMode = (mode: Buffer): FbxNode => settingsWith(p("TimeMode", "enum", "", mode));
    // TimeMode stored as an int64 instead of an int32.
    expect(readBytes(fbxBytes(7400, [withMode(i64(3n)), pose]))).toBe("unknown");
    // TimeMode stored as a string.
    expect(readBytes(fbxBytes(7400, [withMode(str("3")), pose]))).toBe("unknown");
    // TimeMode 14 with CustomFrameRate stored as an int64 instead of a double.
    const custom = settingsWith(p("TimeMode", "enum", "", i32(14)), p("CustomFrameRate", "double", "Number", i64(10n)));
    expect(readBytes(fbxBytes(7400, [custom, pose]))).toBe("unknown");
    // A KTime stored as an int32 instead of an int64.
    const intStop = properties70(p("LocalStop", "KTime", "Time", i32(5)));
    const stack: FbxNode = { name: "AnimationStack", children: [intStop] };
    expect(readBytes(fbxBytes(7400, [withMode(i32(3)), objectsWith(stack)]))).toBe("unknown");
    // A TimeMode record with a name and a type but no label, flags or value.
    const cut: FbxNode = { name: "P", props: [str("TimeMode"), str("enum")] };
    expect(readBytes(fbxBytes(7400, [settingsWith(cut), pose]))).toBe("unknown");
  });

  it("reads only P records in a Properties70", () => {
    // After the real TimeMode 3 (60 fps), a record that is not a P and says TimeMode 5 (48 fps). 1.6 frames at 60 fps
    // are 1.28 frames at 48 fps, so reading the impostor would turn "animated" into "static".
    const impostor: FbxNode = { name: "Q", props: [str("TimeMode"), str("enum"), str(""), str(""), i32(5)] };
    const settings = settingsWith(p("TimeMode", "enum", "", i32(3)), impostor);
    const objects = objectsWith(animationStack({ localStop: ticksFor(1.6, 60) }));
    expect(readBytes(fbxBytes(7400, [settings, objects]))).toBe("animated");
  });

  it("does not read a P record whose name is longer than its property list as the name it starts with", () => {
    // An S property that says it holds 1000 bytes, in a property list that holds 13: its text is cut off at "TimeMode".
    const cutOff = Buffer.concat([Buffer.from("S"), Buffer.from([0xe8, 0x03, 0, 0]), Buffer.from("TimeMode")]);
    const settings = settingsWith({ name: "P", props: [cutOff] }, p("TimeMode", "enum", "", i32(3)));
    const objects = objectsWith(animationStack({ localStop: TWO_SECONDS }));
    expect(readBytes(fbxBytes(7400, [settings, objects]))).toBe("animated");
  });

  it("reads an AnimationStack that has no Properties70 as a take of no length", () => {
    const bare: FbxNode = { name: "AnimationStack", props: [i64(1n), str("Take 001"), str("")] };
    expect(readBytes(fbxBytes(7400, [globalSettings({ timeMode: 3 }), objectsWith(bare)]))).toBe("static");
  });

  it("reads a record whose nested list holds only a null record", () => {
    // Real exports write an empty block that way (AnimationLayer, References); a record with no block ends at its
    // properties, as the AnimationStack above does.
    const layer: FbxNode = {
      name: "AnimationLayer",
      props: [i64(7n), str("BaseLayer\0\u0001AnimLayer"), str("")],
      emptyBlock: true,
    };
    const noSpans: FbxNode = {
      name: "AnimationStack",
      props: [i64(8n), str("Take 001"), str("")],
      children: [{ name: "Properties70", emptyBlock: true }],
    };
    for (const version of [7400, 7500]) {
      const settings = globalSettings({ timeMode: 3 });
      const longTake = objectsWith(layer, animationStack({ localStop: TWO_SECONDS }));
      expect(readBytes(fbxBytes(version, [settings, longTake])), `${version} with a take`).toBe("animated");
      const noSpan = objectsWith(layer, noSpans);
      expect(readBytes(fbxBytes(version, [settings, noSpan])), `${version} no spans`).toBe("static");
      const empty: FbxNode = { name: "Objects", emptyBlock: true };
      expect(readBytes(fbxBytes(version, [settings, empty])), `${version} empty Objects`).toBe("static");
    }
  });

  it("reads a file with a footer after its top level", () => {
    // Real files have a footer of 161 to 173 bytes (five CC5 exports), so the null record that closes the top level is
    // not at the end of the file.
    for (const version of [7400, 7500]) {
      expect(readBytes(fbxBytes(version, realistic({ localStop: TWO_SECONDS }), true))).toBe("animated");
      expect(readBytes(fbxBytes(version, realistic({ localStop: FRAME_60 }), true))).toBe("static");
    }
  });
});

describe("a file it cannot read safely", () => {
  /** A record that sits in Objects before the take, which the reader skips. */
  const MODEL: FbxNode = {
    name: "Model",
    props: [i64(2n), str("Hips\0\u0001Model"), str("LimbNode")],
    children: [properties70(p("LocalStop", "KTime", "Time", i64(1000n * FRAME_60)))],
  };

  /** GlobalSettings, Objects with `beforeTake` and then a two-second take, and then a Connections record. */
  function withTrailer(beforeTake: FbxNode[] = []): FbxNode[] {
    const connection = { name: "C", props: [str("OO"), i64(1n), i64(0n)] };
    return [
      globalSettings({ timeMode: 3 }),
      objectsWith(...beforeTake, animationStack({ localStop: TWO_SECONDS })),
      { name: "Connections", children: [connection, connection] },
    ];
  }

  /**
   * `nodes` as bytes, with the header of their `record` changed by `change(bytes, headerAt, headerLength)`. A list of
   * names is a record nested in another: each name is looked for after the one before it.
   */
  function damage(
    version: number,
    nodes: FbxNode[],
    change: (buf: Buffer, header: number, headerLength: number) => void,
    record: string | string[],
  ): Buffer {
    const buf = Buffer.from(fbxBytes(version, nodes));
    const headerLength = version >= 7500 ? 25 : 13;
    let nameAt = 27;
    for (const name of [record].flat()) nameAt = buf.indexOf(name, nameAt + 1, "latin1");
    change(buf, nameAt - headerLength, headerLength);
    return buf;
  }

  /** The file withTrailer makes, damaged as `damage` does. */
  function corrupt(
    version: 7400 | 7500,
    change: (buf: Buffer, header: number, headerLength: number) => void,
    record: string | string[] = "Objects",
    beforeTake: FbxNode[] = [],
  ): Buffer {
    return damage(version, withTrailer(beforeTake), change, record);
  }

  /** Field `index` of a record header (0 end offset, 1 property count, 2 property list length). */
  function getField(buf: Buffer, header: number, headerLength: number, index: number): number {
    if (headerLength === 25) return Number(buf.readBigUInt64LE(header + index * 8));
    return buf.readUInt32LE(header + index * 4);
  }

  /** Sets a field of a record header, numbered as in getField. */
  function setField(buf: Buffer, header: number, headerLength: number, index: number, value: number): void {
    if (headerLength === 25) buf.writeBigUInt64LE(BigInt(value), header + index * 8);
    else buf.writeUInt32LE(value, header + index * 4);
  }

  it("reads the file the corrupt cases start from", () => {
    expect(readBytes(corrupt(7400, () => {}))).toBe("animated");
    expect(readBytes(corrupt(7500, () => {}))).toBe("animated");
    expect(readBytes(corrupt(7400, () => {}, "Objects", [MODEL]))).toBe("animated");
    expect(readBytes(corrupt(7500, () => {}, "Objects", [MODEL]))).toBe("animated");
  });

  it.each([7400, 7500] as const)("returns unknown when a record's end offset is wrong (version %i)", (version) => {
    const pastTheEnd = corrupt(version, (buf, at, length) => setField(buf, at, length, 0, buf.length + 1000));
    expect(readBytes(pastTheEnd)).toBe("unknown");
    const atItsOwnStart = corrupt(version, (buf, at, length) => setField(buf, at, length, 0, at));
    expect(readBytes(atItsOwnStart)).toBe("unknown");
    // Objects ends 40 bytes into its children, so the take inside it ends past the end of Objects.
    const insideItsChildren = corrupt(version, (buf, at, length) => setField(buf, at, length, 0, at + 2 * length + 47));
    expect(readBytes(insideItsChildren)).toBe("unknown");
  });

  /**
   * End offsets that are wrong but stay inside the record's parent, so the record itself still fits. Each gives the
   * new value from the real end offset, from where the record's nested records start and from a null record's length.
   */
  const WRONG_ENDS: Array<[string, (end: number, nestedAt: number, nullLength: number) => number]> = [
    ["where its nested records start", (_end, nestedAt) => nestedAt],
    ["zero, which reads as a null record", () => 0],
    ["a null record short", (end, _nestedAt, nullLength) => end - nullLength],
    ["a byte short", (end) => end - 1],
    ["a byte too far", (end) => end + 1],
  ];
  /** The records the answer depends on: Objects, the take in it, and the list of spans inside the take. */
  const TAKE_RECORDS: Array<[string, string[]]> = [
    ["Objects", ["Objects"]],
    ["the AnimationStack", ["AnimationStack"]],
    ["the AnimationStack's Properties70", ["AnimationStack", "Properties70"]],
  ];
  const IN_RANGE_CASES = ([7400, 7500] as const).flatMap((version) =>
    TAKE_RECORDS.flatMap(([label, names]) =>
      WRONG_ENDS.map(([what, newEnd]) => [label, what, version, names, newEnd] as const),
    ),
  );

  /** A change that moves a record's end offset to `newEnd` of its end, its nested records' start and a null record. */
  const moveEnd =
    (newEnd: (end: number, nestedAt: number, nullLength: number) => number) =>
    (buf: Buffer, at: number, length: number): void => {
      const end = getField(buf, at, length, 0);
      const nestedAt = at + length + buf[at + length - 1] + getField(buf, at, length, 2);
      setField(buf, at, length, 0, newEnd(end, nestedAt, length));
    };

  // A wrong end offset that stays in range must not turn a take into "static": the walk would go on from the wrong
  // place, skip the take or its spans, and find nothing, where the file has a two-second take. Objects whose end is
  // where its nested records start reads as an Objects record with no list (R18's H1): its records then read as
  // top-level ones, and its null record ends the top level with no take found.
  it.each(IN_RANGE_CASES)(
    "returns unknown when the end offset of %s is %s (version %i)",
    (_label, _what, version, names, newEnd) => {
      expect(readBytes(corrupt(version, moveEnd(newEnd), names))).toBe("unknown");
    },
  );

  it("returns unknown for an Objects record that holds no list", () => {
    // Every real file's Objects holds one, if only its null record.
    expect(readBytes(fbxBytes(7400, [globalSettings({ timeMode: 3 }), { name: "Objects" }]))).toBe("unknown");
    expect(readBytes(fbxBytes(7500, [globalSettings({ timeMode: 3 }), { name: "Objects" }]))).toBe("unknown");
  });

  /** FBX 7700 whose two-second take at 30 fps is an animation only in the unit its TCDefinition 0 picks. */
  const NEW_UNIT_FILE: FbxNode[] = [
    headerExtension({ headerVersion: 1004, fbxVersion: 7700, tcDefinition: [i32(0)] }),
    globalSettings({ timeMode: 6 }),
    objectsWith(animationStack({ localStop: TWO_SECONDS_NEW })),
    { name: "Connections", children: [{ name: "C", props: [str("OO"), i64(1n), i64(0n)] }] },
  ];
  const HEADER_CASES = (
    [
      ["FBXHeaderExtension", ["FBXHeaderExtension"]],
      ["FBXHeaderExtension's OtherFlags", ["FBXHeaderExtension", "OtherFlags"]],
    ] as const
  ).flatMap(([label, names]) => WRONG_ENDS.map(([what, newEnd]) => [label, what, names, newEnd] as const));

  it("reads the file the damaged headers start from", () => {
    expect(readBytes(fbxBytes(7700, NEW_UNIT_FILE))).toBe("animated");
  });

  // The lists TCDefinition sits in are walked by the same rules: damage must not hide a TCDefinition 0, which would
  // measure the take in the old unit and read it "static".
  it.each(HEADER_CASES)(
    "returns unknown when the end offset of %s is %s (version 7700)",
    (_label, _what, names, newEnd) => {
      expect(readBytes(damage(7700, NEW_UNIT_FILE, moveEnd(newEnd), [...names]))).toBe("unknown");
    },
  );

  // Above, OtherFlags is the last record in FBXHeaderExtension, so an OtherFlags end moved past its own null record is
  // caught by FBXHeaderExtension's list. With a record after it, only OtherFlags' own list can show it: its null record
  // then sits before its end.
  it("returns unknown when OtherFlags' end offset is moved to the end of the record after it", () => {
    const header = headerExtension({ headerVersion: 1004, fbxVersion: 7700, tcDefinition: [i32(0)] });
    header.children?.push({
      name: "SceneInfo",
      props: [str("GlobalInfo\0\u0001SceneInfo"), str("UserData")],
      children: [{ name: "Type", props: [str("UserData")] }, { name: "Version", props: [i32(100)] }],
    });
    const nodes = [header, globalSettings({ timeMode: 6 }), objectsWith(animationStack({ localStop: FRAME_30_NEW }))];
    expect(readBytes(fbxBytes(7700, nodes))).toBe("static");
    const toSceneInfosEnd = (buf: Buffer, at: number, length: number): void => {
      const sceneInfo = buf.indexOf("SceneInfo", at, "latin1") - length;
      setField(buf, at, length, 0, getField(buf, sceneInfo, length, 0));
    };
    expect(readBytes(damage(7700, nodes, toSceneInfosEnd, ["FBXHeaderExtension", "OtherFlags"]))).toBe("unknown");
  });

  // Objects holds a Model and then the take. A list can also run to its parent's end with no null record: Objects is
  // cut off after the Model, or the Model reaches out to the end of Objects. Either way the take is never reached, and
  // only the missing null record shows it.
  it.each([7400, 7500] as const)("returns unknown when Objects ends where its first record does (%i)", (version) => {
    const objectsEndsEarly = corrupt(
      version,
      (buf, at, length) => {
        const model = buf.indexOf("Model", at, "latin1") - length;
        setField(buf, at, length, 0, getField(buf, model, length, 0));
      },
      "Objects",
      [MODEL],
    );
    expect(readBytes(objectsEndsEarly)).toBe("unknown");
  });

  it.each([7400, 7500] as const)("returns unknown when its first record ends where Objects does (%i)", (version) => {
    const modelEndsLate = corrupt(
      version,
      (buf, at, length) => {
        const objects = buf.indexOf("Objects", 27, "latin1") - length;
        setField(buf, at, length, 0, getField(buf, objects, length, 0));
      },
      "Model",
      [MODEL],
    );
    expect(readBytes(modelEndsLate)).toBe("unknown");
  });

  it.each([7400, 7500] as const)("returns unknown when a record after Objects is damaged (version %i)", (version) => {
    const pastTheEnd = (buf: Buffer, at: number, length: number) => setField(buf, at, length, 0, buf.length + 1000);
    expect(readBytes(corrupt(version, pastTheEnd, "Connections"))).toBe("unknown");
  });

  it.each([7400, 7500] as const)("returns unknown for a property list or name past the record (%i)", (version) => {
    const longList = corrupt(version, (buf, at, length) => setField(buf, at, length, 2, 0x7fffffff));
    expect(readBytes(longList)).toBe("unknown");
    const longName = corrupt(version, (buf, at, length) => buf.writeUInt8(255, at + length - 1));
    expect(readBytes(longName)).toBe("unknown");
  });

  it("returns unknown for a 64-bit field past 4 GiB, whose low 32 bits are valid", () => {
    // The high word is what makes these wrong: dropped, each would be the record's real value.
    const endPast4GiB = corrupt(7500, (buf, at) => buf.writeBigUInt64LE(buf.readBigUInt64LE(at) + 2n ** 32n, at));
    expect(readBytes(endPast4GiB)).toBe("unknown");
    const listPast4GiB = corrupt(7500, (buf, at) => {
      buf.writeBigUInt64LE(buf.readBigUInt64LE(at + 16) + 2n ** 32n, at + 16);
    });
    expect(readBytes(listPast4GiB)).toBe("unknown");
    const beyondSafeIntegers = corrupt(7500, (buf, at) => buf.writeBigUInt64LE(2n ** 63n + 1n, at));
    expect(readBytes(beyondSafeIntegers)).toBe("unknown");
  });

  it.each([7400, 7500] as const)("never throws on a truncated file (version %i)", (version) => {
    const nodes = withTrailer();
    const whole = fbxBytes(version, nodes);
    const nullLength = version === 7500 ? 25 : 13;
    // A cut before the null record that ends the top level damages a record, unless it falls exactly between two
    // records: a top level may simply end at the end of the file, and here that leaves GlobalSettings and Objects
    // whole. (A cut inside the null record leaves every record whole, so it is not asserted.)
    const afterObjects = fbxBytes(version, nodes.slice(0, 2)).length - nullLength;
    const file = nextPath();
    for (let length = 0; length < whole.length - nullLength; length++) {
      fs.writeFileSync(file, whole.subarray(0, length));
      const expected = length === afterObjects ? "animated" : "unknown";
      expect(readFbxAnimation(file), `${length} of ${whole.length} bytes`).toBe(expected);
    }
    fs.writeFileSync(file, whole);
    expect(readFbxAnimation(file)).toBe("animated");
  });

  it("returns unknown for a directory, an empty file and a file of zeros", () => {
    expect(readFbxAnimation(dir)).toBe("unknown");
    expect(readBytes(Buffer.alloc(0))).toBe("unknown");
    expect(readBytes(Buffer.alloc(4096))).toBe("unknown");
  });

  it("returns unknown for a header without the version or with another magic", () => {
    const whole = fbxBytes(7400, [globalSettings({ timeMode: 3 }), objectsWith()]);
    expect(readBytes(whole.subarray(0, 26))).toBe("unknown");
    const wrongMagic = Buffer.from(whole);
    wrongMagic.write("Kaydara FBX Binarz  ", 0, "latin1");
    expect(readBytes(wrongMagic)).toBe("unknown");
  });

  it("still answers when the file will not close", () => {
    const file = nextPath();
    writeBinaryFbx(file, { timeMode: 3, stacks: [{ localStop: TWO_SECONDS }] });
    const realClose = fs.closeSync;
    const close = vi.spyOn(fs, "closeSync").mockImplementation((fd) => {
      realClose(fd);
      throw new Error("EIO: i/o error, close");
    });
    try {
      expect(readFbxAnimation(file)).toBe("animated");
      expect(close).toHaveBeenCalledTimes(1);
    } finally {
      close.mockRestore();
    }
  });
});

describe("how much of the file it reads", () => {
  it("reads a few records, not the whole file", () => {
    const nodes: FbxNode[] = [
      settingsWith(
        p("Notes", "KString", "", str("x".repeat(1_000_000))), // 1 MB in a P record it does not want
        p("TimeMode", "enum", "", i32(3)),
      ),
      objectsWith(
        { name: "Geometry", props: [f64Array(new Array<number>(500_000).fill(1))] }, // 4 MB in one array
        animationStack({ localStop: TWO_SECONDS }),
      ),
    ];
    const file = nextPath();
    fs.writeFileSync(file, fbxBytes(7400, nodes));
    expect(fs.statSync(file).size).toBeGreaterThan(5_000_000);

    const readSync = vi.spyOn(fs, "readSync");
    try {
      expect(readFbxAnimation(file)).toBe("animated");
      const calls = readSync.mock.results;
      const bytesRead = calls.reduce((sum, call) => sum + (call.type === "return" ? Number(call.value) : 0), 0);
      expect(bytesRead).toBeLessThan(16_384);
    } finally {
      readSync.mockRestore();
    }
  });
});
