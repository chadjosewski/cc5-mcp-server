/**
 * Small binary FBX files for the fbx-info tests: the 27-byte header, top-level node records, and the null record that
 * ends the top level. A node's end offset is an absolute file offset, so each node is encoded where it will sit.
 * Version 7500 and later use uint64 for the three node-header fields (end offset, property count, property list
 * length) and a 25-byte null record; earlier versions use uint32 and 13 bytes. The footer that real files have after
 * the top level is written only when asked for: the reader stops at the null record.
 */

import fs from "node:fs";

/**
 * One node record. `props` are encoded property values (str, i32, f64, i64, f64Array). A node with `children` ends
 * its nested records with a null record; a node without them has none, unless it is an `emptyBlock`.
 */
export interface FbxNode {
  name: string;
  props?: Buffer[];
  children?: FbxNode[];
  /** A nested list with no records, which real files write as a null record alone (`References`, `AnimationLayer`). */
  emptyBlock?: boolean;
}

/**
 * The KTime spans of one AnimationStack, in ticks (46,186,158,000 per second, or 141,120,000 in FBX 2019.5's unit). A
 * span left out is not written.
 */
export interface FbxStack {
  localStart?: bigint;
  localStop?: bigint;
  referenceStart?: bigint;
  referenceStop?: bigint;
}

function tagged(code: string, body: Buffer): Buffer {
  return Buffer.concat([Buffer.from(code, "latin1"), body]);
}

function u32(value: number): Buffer {
  const buf = Buffer.alloc(4);
  buf.writeUInt32LE(value);
  return buf;
}

/** An S property: a uint32 length, then the text. */
export function str(text: string): Buffer {
  return tagged("S", Buffer.concat([u32(Buffer.byteLength(text, "latin1")), Buffer.from(text, "latin1")]));
}

/** An I property (int32). */
export function i32(value: number): Buffer {
  const buf = Buffer.alloc(4);
  buf.writeInt32LE(value);
  return tagged("I", buf);
}

/** A D property (float64). */
export function f64(value: number): Buffer {
  const buf = Buffer.alloc(8);
  buf.writeDoubleLE(value);
  return tagged("D", buf);
}

/** An L property (int64), which is how a KTime is stored. */
export function i64(value: bigint): Buffer {
  const buf = Buffer.alloc(8);
  buf.writeBigInt64LE(value);
  return tagged("L", buf);
}

/** A d property, an uncompressed float64 array: the element count, encoding 0, the byte length, then the values. */
export function f64Array(values: number[]): Buffer {
  const data = Buffer.alloc(values.length * 8);
  values.forEach((value, i) => data.writeDoubleLE(value, i * 8));
  return tagged("d", Buffer.concat([u32(values.length), u32(0), u32(data.length), data]));
}

/** A P record of a Properties70 node: name, type, label and flags as strings, then the value. */
export function p(name: string, type: string, label: string, value: Buffer): FbxNode {
  return { name: "P", props: [str(name), str(type), str(label), str(""), value] };
}

export function properties70(...records: FbxNode[]): FbxNode {
  return { name: "Properties70", children: records };
}

/**
 * GlobalSettings as the FBX SDK writes it: a Version, then Properties70 with an axis and, when given, the TimeMode
 * (int) and the CustomFrameRate (double). A value left out is not written.
 */
export function globalSettings(opts: { timeMode?: number; customFrameRate?: number } = {}): FbxNode {
  const records = [p("UpAxis", "int", "Integer", i32(1))];
  if (opts.timeMode !== undefined) records.push(p("TimeMode", "enum", "", i32(opts.timeMode)));
  if (opts.customFrameRate !== undefined) {
    records.push(p("CustomFrameRate", "double", "Number", f64(opts.customFrameRate)));
  }
  return { name: "GlobalSettings", children: [{ name: "Version", props: [i32(1000)] }, properties70(...records)] };
}

/**
 * FBXHeaderExtension, the first top-level record, as FBX SDK 2020 writes it: the header and FBX versions, the
 * encryption type, a creation time stamp, the creator and, when `tcDefinition` is given, OtherFlags > TCDefinition with
 * those properties (FBX SDK 2020 writes one int32, 127, with FBXHeaderVersion 1004). CC5 exports with FBX SDK 2012,
 * which writes FBXHeaderVersion 1003 and no OtherFlags. A `headerVersion` left out writes no FBXHeaderVersion.
 */
export function headerExtension(opts: { headerVersion?: number; fbxVersion: number; tcDefinition?: Buffer[] }): FbxNode {
  const children: FbxNode[] = [
    ...(opts.headerVersion === undefined ? [] : [{ name: "FBXHeaderVersion", props: [i32(opts.headerVersion)] }]),
    { name: "FBXVersion", props: [i32(opts.fbxVersion)] },
    { name: "EncryptionType", props: [i32(0)] },
    {
      name: "CreationTimeStamp",
      children: [
        { name: "Version", props: [i32(1000)] },
        { name: "Year", props: [i32(2026)] },
      ],
    },
    { name: "Creator", props: [str("FBX SDK/FBX Plugins version 2020.3.7")] },
  ];
  if (opts.tcDefinition !== undefined) {
    children.push({ name: "OtherFlags", children: [{ name: "TCDefinition", props: opts.tcDefinition }] });
  }
  return { name: "FBXHeaderExtension", children };
}

/** An AnimationStack object whose Properties70 holds the KTime spans that are given. */
export function animationStack(stack: FbxStack = {}): FbxNode {
  const spans: FbxNode[] = [];
  if (stack.localStart !== undefined) spans.push(p("LocalStart", "KTime", "Time", i64(stack.localStart)));
  if (stack.localStop !== undefined) spans.push(p("LocalStop", "KTime", "Time", i64(stack.localStop)));
  if (stack.referenceStart !== undefined) spans.push(p("ReferenceStart", "KTime", "Time", i64(stack.referenceStart)));
  if (stack.referenceStop !== undefined) spans.push(p("ReferenceStop", "KTime", "Time", i64(stack.referenceStop)));
  return {
    name: "AnimationStack",
    props: [i64(4_090_226_832n), str("Default\0\u0001AnimStack"), str("")],
    children: [properties70(...spans)],
  };
}

/** `node` as bytes for a file offset `at`: header, name, properties, nested records, and their null record. */
function encodeNode(node: FbxNode, at: number, wide: boolean): Buffer {
  const headerLength = wide ? 25 : 13;
  const name = Buffer.from(node.name, "latin1");
  const props = Buffer.concat(node.props ?? []);
  const children = node.children ?? [];
  const nested: Buffer[] = [];
  let end = at + headerLength + name.length + props.length;
  for (const child of children) {
    const bytes = encodeNode(child, end, wide);
    nested.push(bytes);
    end += bytes.length;
  }
  if (children.length > 0 || node.emptyBlock) {
    nested.push(Buffer.alloc(headerLength));
    end += headerLength;
  }
  const header = Buffer.alloc(headerLength);
  const count = node.props?.length ?? 0;
  if (wide) {
    header.writeBigUInt64LE(BigInt(end), 0);
    header.writeBigUInt64LE(BigInt(count), 8);
    header.writeBigUInt64LE(BigInt(props.length), 16);
  } else {
    header.writeUInt32LE(end, 0);
    header.writeUInt32LE(count, 4);
    header.writeUInt32LE(props.length, 8);
  }
  header.writeUInt8(name.length, headerLength - 1);
  return Buffer.concat([header, name, props, ...nested]);
}

/**
 * The footer of a real CC5 export, as in LiveTest.fbx: an id, padding, the version, zeros and a magic. It is 161 bytes
 * there; the padding makes it up to 173 in other exports.
 */
function footerBytes(version: number): Buffer {
  const versionField = Buffer.alloc(4);
  versionField.writeUInt32LE(version);
  return Buffer.concat([
    Buffer.from("fabcaa0ad3c8d465b174f9861aff2878", "hex"),
    Buffer.alloc(5),
    versionField,
    Buffer.alloc(120),
    Buffer.from("f85a8c6adef5d97eece90ce3758f290b", "hex"),
  ]);
}

/** A whole binary FBX file: the header, `nodes` as the top level, the null record that ends it, a footer if asked. */
export function fbxBytes(version: number, nodes: FbxNode[], footer = false): Buffer {
  const wide = version >= 7500;
  const header = Buffer.alloc(27);
  header.write("Kaydara FBX Binary  \0", 0, "latin1");
  header.writeUInt8(0x1a, 21); // the two bytes after the magic are 1A 00
  header.writeUInt32LE(version, 23);
  const parts: Buffer[] = [header];
  let at = header.length;
  for (const node of nodes) {
    const bytes = encodeNode(node, at, wide);
    parts.push(bytes);
    at += bytes.length;
  }
  parts.push(Buffer.alloc(wide ? 25 : 13));
  if (footer) parts.push(footerBytes(version));
  return Buffer.concat(parts);
}

/**
 * Writes a minimal valid binary FBX: GlobalSettings with the TimeMode and CustomFrameRate given, and Objects with
 * one AnimationStack per entry of `stacks` (none by default; an Objects record with none still holds the null record
 * that real files write for an empty list). Version 7400 unless another is asked for. With `header`, an
 * FBXHeaderExtension comes first, with that FBXHeaderVersion (none when it is left out) and, when `tcDefinition` is
 * given, OtherFlags > TCDefinition holding it as an int32.
 */
export function writeBinaryFbx(
  path: string,
  opts: {
    version?: number;
    header?: { headerVersion?: number; tcDefinition?: number };
    timeMode?: number;
    customFrameRate?: number;
    stacks?: FbxStack[];
  },
): void {
  const version = opts.version ?? 7400;
  const nodes: FbxNode[] = [
    globalSettings({ timeMode: opts.timeMode, customFrameRate: opts.customFrameRate }),
    { name: "Objects", children: (opts.stacks ?? []).map((stack) => animationStack(stack)), emptyBlock: true },
  ];
  if (opts.header !== undefined) {
    const { headerVersion, tcDefinition } = opts.header;
    const tc = tcDefinition === undefined ? undefined : [i32(tcDefinition)];
    nodes.unshift(headerExtension({ headerVersion, fbxVersion: version, tcDefinition: tc }));
  }
  fs.writeFileSync(path, fbxBytes(version, nodes));
}
