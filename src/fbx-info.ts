/**
 * Whether a binary FBX file carries an animation, read from its node records without loading the file.
 *
 * CC5 5.2 asked an "Import Settings" frame-rate question on every FBX import tried, and the answer only matters for a
 * file with an animation, so a caller needs to tell the two apart. The file is read at node offsets: the header, then
 * the top-level records one after another, each skipped by its end offset unless it is FBXHeaderExtension (the unit a
 * take's length counts), GlobalSettings (the frame rate) or Objects (the AnimationStack takes). Geometry, arrays and
 * every other property list are skipped by length, never decoded.
 */

import fs from "node:fs";

/**
 * "animated": a take longer than one frame. "static": no take, or only a one-frame take (CC5's pose). "unknown": any
 * file this reader cannot read safely (not a binary FBX, a frame rate it does not know, a bad offset). A caller that
 * must not mistake an animation for a pose treats "unknown" as animated.
 */
export type FbxAnimation = "animated" | "static" | "unknown";

/** The 21 bytes every binary FBX starts with. Two more bytes follow, then the version as a uint32 little endian. */
const MAGIC = "Kaydara FBX Binary  \0";
const VERSION_AT = 23;
/** Magic, the two bytes and the version: the top-level records start here. */
const HEADER_LENGTH = 27;
/** From FBX 7.5 a record header's end offset, property count and property list length are uint64 (uint32 before). */
const WIDE_FROM_VERSION = 7500;
/** A record's name is at most 255 bytes: its length is one byte. */
const MAX_NAME_LENGTH = 255;
/** Most of a P record's property list that is read. Its name, type, label, flags and value take under 100 bytes. */
const MAX_P_READ = 256;

/**
 * FbxTime's unit, the tick a KTime (an AnimationStack's span) counts: 1 / 46,186,158,000 second, and from FBX 2019.5
 * also 1 / 141,120,000 second. A file picks one with FBXHeaderExtension > OtherFlags > TCDefinition: 0 is the new unit,
 * 127 the old one. Without TCDefinition, a file before FBX 8000 counts the old unit and one from 8000 the new unit
 * (Blender 5.2's importer, fbx_utils.py and import_fbx.py). Read in the old unit, a new-unit take looks 327 times
 * shorter, so any other TCDefinition value makes the file unknown, where Blender takes it for the new unit. Blender
 * also reads TCDefinition only from FBXHeaderVersion 1004, the version that added it, and below that keeps the unit of
 * the file's version. So a TCDefinition that names the version's own unit changes nothing, at any header version, and
 * one that names the other unit counts only from FBXHeaderVersion 1004: under a lower one or none (or one that is not
 * one int32), Blender reads the take in one unit where the TCDefinition names the other, so the file is unknown, which
 * counts as animated. Every file seen with a TCDefinition had FBXHeaderVersion 1004.
 */
const OLD_TICKS_PER_SECOND = 46_186_158_000;
const NEW_TICKS_PER_SECOND = 141_120_000;
const TICKS_PER_SECOND_BY_TC_DEFINITION = new Map<number, number>([
  [0, NEW_TICKS_PER_SECOND],
  [127, OLD_TICKS_PER_SECOND],
]);
/** From this FBX version a file without TCDefinition counts the new unit. */
const NEW_UNIT_FROM_VERSION = 8000;
/** TCDefinition's one property, and FBXHeaderVersion's: an I type code and an int32. */
const TC_DEFINITION_LENGTH = 5;
/** The FBXHeaderVersion that added TCDefinition: Blender 5.2 reads a TCDefinition only from this header version on. */
const TC_DEFINITION_FROM_HEADER_VERSION = 1004;
/**
 * A take longer than this many frames is an animation. CC5 writes a pose as a one-frame take (DEC-9,
 * POSE_CLIP_MAX_FRAMES = 1), and the extra half frame leaves room for rounding.
 */
const ANIMATED_ABOVE_FRAMES = 1.5;

/** GlobalSettings' TimeMode is an FbxTime::EMode. Mode 14 is custom and takes CustomFrameRate; 0 is "default". */
const TIME_MODE_CUSTOM = 14;
const TIME_MODE_FPS = new Map<number, number>([
  [1, 120],
  [2, 100],
  [3, 60],
  [4, 50],
  [5, 48],
  [6, 30],
  [7, 30], // 30 drop frame
  [8, 29.97], // NTSC drop frame
  [9, 29.97], // NTSC full frame
  [10, 25], // PAL
  [11, 24],
  [12, 1000],
  [13, 23.976], // film full frame
  [15, 96],
  [16, 72],
  [17, 59.94],
]);

/** An open file and what a record header's layout depends on. */
interface Source {
  fd: number;
  wide: boolean;
  /** A record header is this long, and so is the null record that ends a list: 25 bytes from FBX 7.5, else 13. */
  headerLength: number;
}

/** A stretch of the file that holds records: from `childrenAt` up to `end`. The top level of the file is one. */
interface Span {
  childrenAt: number;
  end: number;
}

/** A record's header, read: its name, and where its property list and its nested records sit. */
interface NodeRecord extends Span {
  name: string;
  propsAt: number;
  propsLen: number;
}

/** Up to `length` bytes of the file starting at `position` (fewer at the end of the file). */
function readAt(fd: number, position: number, length: number): Buffer {
  const buf = Buffer.alloc(length);
  const n = fs.readSync(fd, buf, 0, length, position);
  return buf.subarray(0, n);
}

/** A uint64 little endian as a number: exact up to 2^53, and anything beyond is larger than any file here. */
function u64(buf: Buffer, at: number): number {
  return buf.readUInt32LE(at + 4) * 0x1_0000_0000 + buf.readUInt32LE(at);
}

/**
 * The record that starts at `at` in a list that ends at `limit`, or null for the null record (all zeros) that closes
 * a list of nested records. A record throws when its header, name and property list do not fit before its own end
 * offset, or when that end is past `limit`. Since `limit` never passes the end of the file (the top level's limit is
 * the file size, a nested list's is its parent's end, which passed this check), a record that passes lies inside the
 * file and ends past its own start, so a list read from record to record only moves forward. A file that ends inside
 * a header makes a read of one of its fields throw a RangeError, which makes the file unknown like any other bad
 * record.
 */
function readNode(src: Source, at: number, limit: number): NodeRecord | null {
  const { headerLength } = src;
  const head = readAt(src.fd, at, headerLength + MAX_NAME_LENGTH);
  const end = src.wide ? u64(head, 0) : head.readUInt32LE(0);
  if (end === 0) return null;
  const propsLen = src.wide ? u64(head, 16) : head.readUInt32LE(8);
  const nameLength = head.readUInt8(headerLength - 1);
  const propsAt = at + headerLength + nameLength;
  const childrenAt = propsAt + propsLen;
  if (childrenAt > end || end > limit) throw new Error("a record does not fit where it says it ends");
  return { name: head.toString("latin1", headerLength, headerLength + nameLength), propsAt, propsLen, childrenAt, end };
}

/**
 * The records nested directly in `span`, in file order. Nested records end with a null record exactly at the end
 * offset of the record that holds them (Blender's parser refuses any other layout: "scope length not reached"). A
 * null record anywhere else, or none, means an end offset is wrong, so this throws instead of going on from the wrong
 * place, which can skip an AnimationStack and read the file as "static". A record with no nested records has no null
 * record. The top level is the exception (`topLevel`): a footer follows its null record, and a file may end before it.
 *
 * Not caught: an end offset moved to another real record boundary. The walk enters only the records it needs and
 * skips the rest by their end offset alone, without descending into them (every child of Objects but an
 * AnimationStack, every child of FBXHeaderExtension but OtherFlags), so a skipped record whose end is moved to the end
 * of a later sibling hides the siblings between, an AnimationStack or OtherFlags among them, and every list still ends
 * where it should. The P records of a Properties70 are skipped the same way: a P record whose end is moved to the end
 * of a later one hides the records between, LocalStop or ReferenceStop among them, so the take reads shorter or with
 * no length.
 */
function* nodesIn(src: Source, span: Span, topLevel = false): Generator<NodeRecord> {
  let at = span.childrenAt;
  while (at < span.end) {
    const node = readNode(src, at, span.end);
    if (node === null) {
      if (!topLevel && at + src.headerLength !== span.end) throw new Error("a list ends before its parent does");
      return;
    }
    yield node;
    at = node.end;
  }
  if (!topLevel && span.childrenAt < span.end) throw new Error("a list of records has no null record");
}

/** The S property at `at` in a property list: its text and where the next property starts. Null if it is not one. */
function stringAt(props: Buffer, at: number): { text: string; next: number } | null {
  if (at + 5 > props.length || props[at] !== 0x53) return null;
  const next = at + 5 + props.readUInt32LE(at + 1);
  if (next > props.length) return null;
  return { text: props.toString("latin1", at + 5, next), next };
}

/**
 * The value of a P record whose name is in `wanted`, as [name, value]; null for any other P record. A P record is
 * its name, type, label and flags as S strings, then the value: an I (int32), D (float64) or L (int64) here.
 */
function readP(src: Source, record: NodeRecord, wanted: readonly string[]): [string, number | bigint] | null {
  const props = readAt(src.fd, record.propsAt, Math.min(record.propsLen, MAX_P_READ));
  const name = stringAt(props, 0);
  if (name === null || !wanted.includes(name.text)) return null;
  let at = name.next;
  for (let i = 0; i < 3; i++) {
    const field = stringAt(props, at); // type, label, flags
    if (field === null) throw new Error(`${name.text} is not a name, type, label, flags and value`);
    at = field.next;
  }
  // The reads below throw past the end of `props`, which makes the file unreadable too.
  switch (props[at]) {
    case 0x49: // I
      return [name.text, props.readInt32LE(at + 1)];
    case 0x44: // D
      return [name.text, props.readDoubleLE(at + 1)];
    case 0x4c: // L
      return [name.text, props.readBigInt64LE(at + 1)];
    default:
      throw new Error(`${name.text} has a value of a type that is not read`);
  }
}

/** The values of the P records named in `wanted` that sit in `owner`'s Properties70, by name. */
function readProperties(src: Source, owner: Span, wanted: readonly string[]): Map<string, number | bigint> {
  const values = new Map<string, number | bigint>();
  for (const list of nodesIn(src, owner)) {
    if (list.name !== "Properties70") continue;
    for (const record of nodesIn(src, list)) {
      if (record.name !== "P") continue;
      const found = readP(src, record, wanted);
      if (found !== null) values.set(found[0], found[1]);
    }
  }
  return values;
}

/** Frames per second for a GlobalSettings TimeMode (and CustomFrameRate), or undefined when they do not give one. */
function framesPerSecond(mode: number | bigint | undefined, custom: number | bigint | undefined): number | undefined {
  if (typeof mode !== "number") return undefined;
  if (mode !== TIME_MODE_CUSTOM) return TIME_MODE_FPS.get(mode);
  return typeof custom === "number" && Number.isFinite(custom) && custom > 0 ? custom : undefined;
}

/** A KTime read from a P record: an int64, or undefined when the record is not there. */
function ticksOf(value: number | bigint | undefined): bigint | undefined {
  if (typeof value === "number") throw new Error("a KTime is not an int64");
  return value;
}

/**
 * A span's length in ticks, from its start to its stop. A Properties70 entry that is left out takes its template's
 * default, and the FbxAnimStack template's start and stop are 0 (in every file seen), so a missing start or stop is 0: a
 * take from a negative start with no stop runs to 0, and one from a start past 0 with no stop ends before it starts.
 */
function spanLength(start: number | bigint | undefined, stop: number | bigint | undefined): bigint {
  const from = ticksOf(start) ?? 0n;
  const to = ticksOf(stop) ?? 0n;
  if (to < from) throw new Error("a take ends before it starts");
  return to - from;
}

/**
 * The longest AnimationStack take in an Objects record, in ticks (0 with none). A take is as long as the longer of its
 * local span (LocalStart to LocalStop) and its reference span (ReferenceStart to ReferenceStop): which one CC5 imports
 * is not known, so spans that disagree read as an animation when either is one.
 */
function longestTake(src: Source, objects: Span): bigint {
  let longest = 0n;
  for (const object of nodesIn(src, objects)) {
    if (object.name !== "AnimationStack") continue;
    const spans = readProperties(src, object, ["LocalStart", "LocalStop", "ReferenceStart", "ReferenceStop"]);
    const local = spanLength(spans.get("LocalStart"), spans.get("LocalStop"));
    const reference = spanLength(spans.get("ReferenceStart"), spans.get("ReferenceStop"));
    const length = local > reference ? local : reference;
    if (length > longest) longest = length;
  }
  return longest;
}

/** Ticks per second for a TCDefinition record: its property list must be one int32 the table knows. */
function tcDefinitionTicks(src: Source, record: NodeRecord): number {
  if (record.propsLen !== TC_DEFINITION_LENGTH) throw new Error("TCDefinition is not one int32");
  const value = readAt(src.fd, record.propsAt, TC_DEFINITION_LENGTH);
  if (value[0] !== 0x49) throw new Error("TCDefinition is not one int32"); // I
  const ticks = TICKS_PER_SECOND_BY_TC_DEFINITION.get(value.readInt32LE(1));
  if (ticks === undefined) throw new Error("TCDefinition names a unit this reader does not know");
  return ticks;
}

/** A FBXHeaderVersion record's value: its one int32, or undefined for any other property list. */
function headerVersionOf(src: Source, record: NodeRecord): number | undefined {
  if (record.propsLen !== TC_DEFINITION_LENGTH) return undefined;
  const value = readAt(src.fd, record.propsAt, TC_DEFINITION_LENGTH);
  return value.length === TC_DEFINITION_LENGTH && value[0] === 0x49 ? value.readInt32LE(1) : undefined; // I
}

/**
 * What a FBXHeaderExtension says about the unit a KTime counts: its first FBXHeaderVersion, as Blender reads it
 * (undefined when there is none or it is not one int32), and the units the TCDefinition records in its OtherFlags name,
 * in ticks per second.
 */
function readHeaderExtension(src: Source, header: Span): { headerVersion: number | undefined; units: number[] } {
  let headerVersion: number | undefined;
  let sawHeaderVersion = false;
  const units: number[] = [];
  for (const child of nodesIn(src, header)) {
    if (child.name === "FBXHeaderVersion" && !sawHeaderVersion) {
      sawHeaderVersion = true;
      headerVersion = headerVersionOf(src, child);
    } else if (child.name === "OtherFlags") {
      for (const flag of nodesIn(src, child)) {
        if (flag.name === "TCDefinition") units.push(tcDefinitionTicks(src, flag));
      }
    }
  }
  return { headerVersion, units };
}

/** The answer for an open file; it throws where the file's records do not add up. */
function classify(fd: number): FbxAnimation {
  const size = fs.fstatSync(fd).size;
  const header = readAt(fd, 0, HEADER_LENGTH);
  if (header.toString("latin1", 0, MAGIC.length) !== MAGIC) return "unknown";
  const version = header.readUInt32LE(VERSION_AT);
  const wide = version >= WIDE_FROM_VERSION;
  const src: Source = { fd, wide, headerLength: wide ? 25 : 13 };
  /** The unit the file's version counts without a TCDefinition, which Blender keeps below FBXHeaderVersion 1004. */
  const versionTicks = version >= NEW_UNIT_FROM_VERSION ? NEW_TICKS_PER_SECOND : OLD_TICKS_PER_SECOND;

  let fps: number | undefined;
  let tcTicks: number | undefined;
  let longest = 0n;
  let sawObjects = false;
  // The top level is the one list that is not checked against an end offset: its null record has a footer after it.
  for (const node of nodesIn(src, { childrenAt: HEADER_LENGTH, end: size }, true)) {
    // FBXHeaderExtension and Objects hold a list in every real file, Objects at least its null record. One whose end
    // offset leaves it none is damaged: the records it holds would read as top-level ones, and its null record would
    // end the top level, so a TCDefinition or a take in it would go unread.
    if ((node.name === "FBXHeaderExtension" || node.name === "Objects") && node.childrenAt === node.end) {
      throw new Error(`${node.name} holds no list of records`);
    }
    if (node.name === "FBXHeaderExtension") {
      const { headerVersion, units } = readHeaderExtension(src, node);
      const blenderReadsIt = headerVersion !== undefined && headerVersion >= TC_DEFINITION_FROM_HEADER_VERSION;
      for (const ticks of units) {
        if (tcTicks !== undefined && tcTicks !== ticks) throw new Error("two TCDefinitions name different units");
        if (ticks !== versionTicks && !blenderReadsIt) {
          throw new Error("a TCDefinition names the other unit below FBXHeaderVersion 1004, where Blender ignores it");
        }
        tcTicks = ticks;
      }
    } else if (node.name === "GlobalSettings") {
      const settings = readProperties(src, node, ["TimeMode", "CustomFrameRate"]);
      fps = framesPerSecond(settings.get("TimeMode"), settings.get("CustomFrameRate"));
    } else if (node.name === "Objects") {
      const take = longestTake(src, node);
      if (take > longest) longest = take;
      sawObjects = true;
    }
  }

  // Both records are needed: without Objects no take was looked for, and without a frame rate a take's length in ticks
  // says nothing about its frames. A TimeMode that is missing is as unknown as one this has no rate for.
  if (!sawObjects || fps === undefined) return "unknown";
  const ticksPerSecond = tcTicks ?? versionTicks;
  return Number(longest) > ANIMATED_ABOVE_FRAMES * (ticksPerSecond / fps) ? "animated" : "static";
}

/**
 * Whether the binary FBX at `file` carries an animation. It never throws: a file that cannot be opened or read, or
 * whose records do not add up, is "unknown".
 */
export function readFbxAnimation(file: string): FbxAnimation {
  let fd: number;
  try {
    fd = fs.openSync(file, "r");
  } catch {
    return "unknown";
  }
  try {
    return classify(fd);
  } catch {
    return "unknown";
  } finally {
    try {
      fs.closeSync(fd);
    } catch {
      // The answer is decided; a file that will not close changes nothing.
    }
  }
}
