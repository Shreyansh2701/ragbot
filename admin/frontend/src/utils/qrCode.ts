/**
 * Zero-dependency ISO/IEC 18004 QR Code encoder (UTF-8 Byte mode, Error Correction Level M).
 * Keeps TOTP provisioning secrets strictly client-side with zero network calls.
 */

interface VersionSpec {
  version: number;
  totalCodewords: number;
  ecPerBlock: number;
  g1Blocks: number;
  g1Data: number;
  g2Blocks: number;
  g2Data: number;
  alignments: readonly number[];
}

// ISO/IEC 18004 Table 9 (EC Level M) & Annex E alignment coordinates for Versions 1..20.
// Version 20 supports up to 666 UTF-8 bytes at EC Level M (well beyond any otpauth:// URI).
const VERSION_SPECS: readonly VersionSpec[] = [
  { version: 1, totalCodewords: 26, ecPerBlock: 10, g1Blocks: 1, g1Data: 16, g2Blocks: 0, g2Data: 0, alignments: [] },
  { version: 2, totalCodewords: 44, ecPerBlock: 16, g1Blocks: 1, g1Data: 28, g2Blocks: 0, g2Data: 0, alignments: [6, 18] },
  { version: 3, totalCodewords: 70, ecPerBlock: 26, g1Blocks: 1, g1Data: 44, g2Blocks: 0, g2Data: 0, alignments: [6, 22] },
  { version: 4, totalCodewords: 100, ecPerBlock: 18, g1Blocks: 2, g1Data: 32, g2Blocks: 0, g2Data: 0, alignments: [6, 26] },
  { version: 5, totalCodewords: 134, ecPerBlock: 24, g1Blocks: 2, g1Data: 43, g2Blocks: 0, g2Data: 0, alignments: [6, 30] },
  { version: 6, totalCodewords: 172, ecPerBlock: 16, g1Blocks: 4, g1Data: 27, g2Blocks: 0, g2Data: 0, alignments: [6, 34] },
  { version: 7, totalCodewords: 196, ecPerBlock: 18, g1Blocks: 4, g1Data: 31, g2Blocks: 0, g2Data: 0, alignments: [6, 22, 38] },
  { version: 8, totalCodewords: 242, ecPerBlock: 22, g1Blocks: 2, g1Data: 38, g2Blocks: 2, g2Data: 39, alignments: [6, 24, 42] },
  { version: 9, totalCodewords: 292, ecPerBlock: 22, g1Blocks: 3, g1Data: 36, g2Blocks: 2, g2Data: 37, alignments: [6, 26, 46] },
  { version: 10, totalCodewords: 346, ecPerBlock: 26, g1Blocks: 4, g1Data: 43, g2Blocks: 1, g2Data: 44, alignments: [6, 28, 50] },
  { version: 11, totalCodewords: 404, ecPerBlock: 30, g1Blocks: 1, g1Data: 50, g2Blocks: 4, g2Data: 51, alignments: [6, 30, 54] },
  { version: 12, totalCodewords: 466, ecPerBlock: 22, g1Blocks: 6, g1Data: 36, g2Blocks: 2, g2Data: 37, alignments: [6, 32, 58] },
  { version: 13, totalCodewords: 532, ecPerBlock: 22, g1Blocks: 8, g1Data: 37, g2Blocks: 1, g2Data: 38, alignments: [6, 34, 62] },
  { version: 14, totalCodewords: 581, ecPerBlock: 24, g1Blocks: 4, g1Data: 40, g2Blocks: 5, g2Data: 41, alignments: [6, 26, 46, 66] },
  { version: 15, totalCodewords: 655, ecPerBlock: 24, g1Blocks: 5, g1Data: 41, g2Blocks: 5, g2Data: 42, alignments: [6, 26, 48, 70] },
  { version: 16, totalCodewords: 733, ecPerBlock: 28, g1Blocks: 7, g1Data: 45, g2Blocks: 3, g2Data: 46, alignments: [6, 26, 50, 74] },
  { version: 17, totalCodewords: 815, ecPerBlock: 28, g1Blocks: 10, g1Data: 46, g2Blocks: 1, g2Data: 47, alignments: [6, 30, 54, 78] },
  { version: 18, totalCodewords: 901, ecPerBlock: 26, g1Blocks: 9, g1Data: 43, g2Blocks: 4, g2Data: 44, alignments: [6, 30, 56, 82] },
  { version: 19, totalCodewords: 991, ecPerBlock: 26, g1Blocks: 3, g1Data: 44, g2Blocks: 11, g2Data: 45, alignments: [6, 30, 58, 86] },
  { version: 20, totalCodewords: 1085, ecPerBlock: 26, g1Blocks: 3, g1Data: 41, g2Blocks: 13, g2Data: 42, alignments: [6, 34, 62, 90] },
];

function gfMultiply(x: number, y: number): number {
  let z = 0;
  for (let bit = 7; bit >= 0; bit--) {
    z = (z << 1) ^ ((z >>> 7) * 0x11d);
    z ^= ((y >>> bit) & 1) * x;
  }
  return z;
}

function rsGeneratorDivisor(degree: number): Uint8Array {
  const result = new Uint8Array(degree);
  result[degree - 1] = 1;
  let root = 1;
  for (let i = 0; i < degree; i++) {
    for (let j = 0; j < degree; j++) {
      result[j] = gfMultiply(result[j], root);
      if (j + 1 < degree) {
        result[j] ^= result[j + 1];
      }
    }
    root = gfMultiply(root, 0x02);
  }
  return result;
}

function rsComputeRemainder(data: Uint8Array, divisor: Uint8Array): Uint8Array {
  const result = new Uint8Array(divisor.length);
  for (const b of data) {
    const factor = b ^ result[0];
    result.copyWithin(0, 1);
    result[result.length - 1] = 0;
    for (let i = 0; i < divisor.length; i++) {
      result[i] ^= gfMultiply(divisor[i], factor);
    }
  }
  return result;
}

function appendBits(val: number, len: number, target: number[]): void {
  for (let i = len - 1; i >= 0; i--) {
    target.push((val >>> i) & 1);
  }
}

function selectVersion(byteLength: number): VersionSpec {
  for (const spec of VERSION_SPECS) {
    const totalDataCodewords = spec.g1Blocks * spec.g1Data + spec.g2Blocks * spec.g2Data;
    const countBits = spec.version <= 9 ? 8 : 16;
    const usedBits = 4 + countBits + byteLength * 8;
    if (usedBits <= totalDataCodewords * 8) {
      return spec;
    }
  }
  throw new Error('Input exceeds maximum QR code byte capacity.');
}

function buildCodewords(bytes: Uint8Array, spec: VersionSpec): Uint8Array {
  const totalDataCodewords = spec.g1Blocks * spec.g1Data + spec.g2Blocks * spec.g2Data;
  const capacityBits = totalDataCodewords * 8;
  const countBits = spec.version <= 9 ? 8 : 16;

  const bits: number[] = [];
  appendBits(0b0100, 4, bits); // Byte mode indicator
  appendBits(bytes.length, countBits, bits);
  for (const b of bytes) {
    appendBits(b, 8, bits);
  }

  // Terminator (up to 4 zero bits) and pad to byte boundary
  const terminatorLen = Math.min(4, capacityBits - bits.length);
  for (let i = 0; i < terminatorLen; i++) {
    bits.push(0);
  }
  while (bits.length % 8 !== 0) {
    bits.push(0);
  }

  const dataBytes = new Uint8Array(totalDataCodewords);
  for (let i = 0; i < bits.length; i += 8) {
    let val = 0;
    for (let j = 0; j < 8; j++) {
      val = (val << 1) | bits[i + j];
    }
    dataBytes[i >>> 3] = val;
  }

  let padToggle = 0;
  for (let idx = bits.length >>> 3; idx < totalDataCodewords; idx++) {
    dataBytes[idx] = padToggle === 0 ? 0xec : 0x11;
    padToggle ^= 1;
  }

  // Split into blocks and compute Reed-Solomon EC codewords
  const divisor = rsGeneratorDivisor(spec.ecPerBlock);
  const blocks: { data: Uint8Array; ec: Uint8Array }[] = [];
  let offset = 0;

  for (let i = 0; i < spec.g1Blocks; i++) {
    const chunk = dataBytes.subarray(offset, offset + spec.g1Data);
    offset += spec.g1Data;
    blocks.push({ data: chunk, ec: rsComputeRemainder(chunk, divisor) });
  }
  for (let i = 0; i < spec.g2Blocks; i++) {
    const chunk = dataBytes.subarray(offset, offset + spec.g2Data);
    offset += spec.g2Data;
    blocks.push({ data: chunk, ec: rsComputeRemainder(chunk, divisor) });
  }

  // Interleave data codewords, then EC codewords
  const interleaved = new Uint8Array(spec.totalCodewords);
  let outIdx = 0;
  const maxDataLen = Math.max(spec.g1Data, spec.g2Data);
  for (let col = 0; col < maxDataLen; col++) {
    for (const blk of blocks) {
      if (col < blk.data.length) {
        interleaved[outIdx++] = blk.data[col];
      }
    }
  }
  for (let col = 0; col < spec.ecPerBlock; col++) {
    for (const blk of blocks) {
      interleaved[outIdx++] = blk.ec[col];
    }
  }
  return interleaved;
}

function makeGrid<T>(size: number, fill: T): T[][] {
  return Array.from({ length: size }, () => Array<T>(size).fill(fill));
}

function setFunctionModule(
  modules: boolean[][],
  isFunction: boolean[][],
  row: number,
  col: number,
  dark: boolean
): void {
  modules[row][col] = dark;
  isFunction[row][col] = true;
}

function drawFinderPattern(
  modules: boolean[][],
  isFunction: boolean[][],
  size: number,
  centerRow: number,
  centerCol: number
): void {
  for (let dy = -4; dy <= 4; dy++) {
    for (let dx = -4; dx <= 4; dx++) {
      const r = centerRow + dy;
      const c = centerCol + dx;
      if (r < 0 || r >= size || c < 0 || c >= size) continue;
      const dist = Math.max(Math.abs(dx), Math.abs(dy));
      setFunctionModule(modules, isFunction, r, c, dist !== 2 && dist !== 4);
    }
  }
}

function drawAlignmentPattern(
  modules: boolean[][],
  isFunction: boolean[][],
  centerRow: number,
  centerCol: number
): void {
  for (let dy = -2; dy <= 2; dy++) {
    for (let dx = -2; dx <= 2; dx++) {
      const dist = Math.max(Math.abs(dx), Math.abs(dy));
      setFunctionModule(modules, isFunction, centerRow + dy, centerCol + dx, dist !== 1);
    }
  }
}

function drawFormatBits(modules: boolean[][], isFunction: boolean[][], size: number, maskId: number): void {
  // EC Level M = 0b00
  const data = maskId & 0x07;
  let rem = data;
  for (let i = 0; i < 10; i++) {
    rem = (rem << 1) ^ ((rem >>> 9) * 0x537);
  }
  const bits = ((data << 10) | rem) ^ 0x5412;

  // Copy 1 (around top-left finder): MSB (bit 14) at (8,0) -> LSB (bit 0) at (0,8)
  for (let i = 0; i <= 5; i++) {
    setFunctionModule(modules, isFunction, 8, i, ((bits >>> (14 - i)) & 1) !== 0);
  }
  setFunctionModule(modules, isFunction, 8, 7, ((bits >>> 8) & 1) !== 0);
  setFunctionModule(modules, isFunction, 8, 8, ((bits >>> 7) & 1) !== 0);
  setFunctionModule(modules, isFunction, 7, 8, ((bits >>> 6) & 1) !== 0);
  for (let i = 0; i <= 5; i++) {
    setFunctionModule(modules, isFunction, i, 8, ((bits >>> i) & 1) !== 0);
  }

  // Copy 2 (around bottom-left and top-right finders): MSB at (size-1,8) -> LSB at (8,size-1)
  for (let i = 0; i < 8; i++) {
    setFunctionModule(modules, isFunction, 8, size - 1 - i, ((bits >>> i) & 1) !== 0);
  }
  for (let i = 8; i < 15; i++) {
    setFunctionModule(modules, isFunction, size - 15 + i, 8, ((bits >>> i) & 1) !== 0);
  }
  setFunctionModule(modules, isFunction, size - 8, 8, true);
}

function drawVersionBits(modules: boolean[][], isFunction: boolean[][], size: number, version: number): void {
  if (version < 7) return;
  let rem = version;
  for (let i = 0; i < 12; i++) {
    rem = (rem << 1) ^ ((rem >>> 11) * 0x1f25);
  }
  const bits = (version << 12) | rem;

  for (let i = 0; i < 18; i++) {
    const bit = ((bits >>> i) & 1) !== 0;
    const a = size - 11 + (i % 3);
    const b = Math.floor(i / 3);
    setFunctionModule(modules, isFunction, a, b, bit);
    setFunctionModule(modules, isFunction, b, a, bit);
  }
}

function drawFunctionPatterns(modules: boolean[][], isFunction: boolean[][], spec: VersionSpec, size: number): void {
  // Timing patterns
  for (let i = 0; i < size; i++) {
    setFunctionModule(modules, isFunction, 6, i, i % 2 === 0);
    setFunctionModule(modules, isFunction, i, 6, i % 2 === 0);
  }

  // Three finder patterns + 1px separators
  drawFinderPattern(modules, isFunction, size, 3, 3);
  drawFinderPattern(modules, isFunction, size, 3, size - 4);
  drawFinderPattern(modules, isFunction, size, size - 4, 3);

  // Alignment patterns (skipping corners overlapping finder zones)
  const coords = spec.alignments;
  for (let i = 0; i < coords.length; i++) {
    for (let j = 0; j < coords.length; j++) {
      const isCorner =
        (i === 0 && j === 0) ||
        (i === 0 && j === coords.length - 1) ||
        (i === coords.length - 1 && j === 0);
      if (!isCorner) {
        drawAlignmentPattern(modules, isFunction, coords[i], coords[j]);
      }
    }
  }

  // Placeholder format bits (actual maskId drawn after mask selection) and version bits
  drawFormatBits(modules, isFunction, size, 0);
  drawVersionBits(modules, isFunction, size, spec.version);
}

function placeCodewords(modules: boolean[][], isFunction: boolean[][], size: number, codewords: Uint8Array): void {
  let bitIdx = 0;
  const totalBits = codewords.length * 8;
  for (let right = size - 1; right >= 1; right -= 2) {
    if (right === 6) right = 5; // Skip vertical timing column
    for (let vert = 0; vert < size; vert++) {
      for (let j = 0; j < 2; j++) {
        const col = right - j;
        const upward = ((right + 1) & 2) === 0;
        const row = upward ? size - 1 - vert : vert;
        if (!isFunction[row][col] && bitIdx < totalBits) {
          const byte = codewords[bitIdx >>> 3];
          modules[row][col] = ((byte >>> (7 - (bitIdx & 7))) & 1) !== 0;
          bitIdx++;
        }
      }
    }
  }
}

function shouldFlipMask(maskId: number, row: number, col: number): boolean {
  switch (maskId) {
    case 0:
      return (row + col) % 2 === 0;
    case 1:
      return row % 2 === 0;
    case 2:
      return col % 3 === 0;
    case 3:
      return (row + col) % 3 === 0;
    case 4:
      return (Math.floor(row / 2) + Math.floor(col / 3)) % 2 === 0;
    case 5:
      return ((row * col) % 2) + ((row * col) % 3) === 0;
    case 6:
      return (((row * col) % 2) + ((row * col) % 3)) % 2 === 0;
    case 7:
      return (((row + col) % 2) + ((row * col) % 3)) % 2 === 0;
    default:
      return false;
  }
}

function applyMask(modules: boolean[][], isFunction: boolean[][], size: number, maskId: number): void {
  for (let r = 0; r < size; r++) {
    for (let c = 0; c < size; c++) {
      if (!isFunction[r][c] && shouldFlipMask(maskId, r, c)) {
        modules[r][c] = !modules[r][c];
      }
    }
  }
}

function scoreLinePenalty(getCell: (i: number) => boolean, length: number): number {
  let score = 0;

  // N1: 5+ consecutive same-color modules
  let runColor = getCell(0);
  let runLen = 1;
  for (let i = 1; i < length; i++) {
    const dark = getCell(i);
    if (dark === runColor) {
      runLen++;
      if (runLen === 5) score += 3;
      else if (runLen > 5) score += 1;
    } else {
      runColor = dark;
      runLen = 1;
    }
  }

  // N3: 1:1:3:1:1 finder-like ratio preceded or followed by 4 light modules
  const isFinderCore = (s: number): boolean =>
    getCell(s) &&
    !getCell(s + 1) &&
    getCell(s + 2) &&
    getCell(s + 3) &&
    getCell(s + 4) &&
    !getCell(s + 5) &&
    getCell(s + 6);

  for (let i = 0; i <= length - 11; i++) {
    const leftLight =
      !getCell(i) && !getCell(i + 1) && !getCell(i + 2) && !getCell(i + 3) && isFinderCore(i + 4);
    const rightLight =
      isFinderCore(i) && !getCell(i + 7) && !getCell(i + 8) && !getCell(i + 9) && !getCell(i + 10);
    if (leftLight || rightLight) {
      score += 40;
    }
  }
  return score;
}

function computePenaltyScore(modules: boolean[][], size: number): number {
  let score = 0;

  for (let r = 0; r < size; r++) {
    score += scoreLinePenalty((c) => modules[r][c], size);
  }
  for (let c = 0; c < size; c++) {
    score += scoreLinePenalty((r) => modules[r][c], size);
  }

  // N2: 2x2 blocks of identical color
  for (let r = 0; r < size - 1; r++) {
    for (let c = 0; c < size - 1; c++) {
      const color = modules[r][c];
      if (
        color === modules[r][c + 1] &&
        color === modules[r + 1][c] &&
        color === modules[r + 1][c + 1]
      ) {
        score += 3;
      }
    }
  }

  // N4: balance of dark modules
  let darkCount = 0;
  for (let r = 0; r < size; r++) {
    for (let c = 0; c < size; c++) {
      if (modules[r][c]) darkCount++;
    }
  }
  const total = size * size;
  const k = Math.floor(Math.abs(darkCount * 20 - total * 10) / total);
  score += k * 10;

  return score;
}

export interface QrMatrixResult {
  version: number;
  size: number;
  maskId: number;
  modules: boolean[][];
}

/**
 * Encodes a UTF-8 string into an ISO/IEC 18004 QR boolean matrix (true = dark module).
 */
export function encodeQrMatrix(text: string): QrMatrixResult {
  const bytes = new TextEncoder().encode(text);
  const spec = selectVersion(bytes.length);
  const size = spec.version * 4 + 17;
  const codewords = buildCodewords(bytes, spec);

  const modules = makeGrid(size, false);
  const isFunction = makeGrid(size, false);

  drawFunctionPatterns(modules, isFunction, spec, size);
  placeCodewords(modules, isFunction, size, codewords);

  let bestMask = 0;
  let minPenalty = Number.POSITIVE_INFINITY;
  for (let maskId = 0; maskId < 8; maskId++) {
    applyMask(modules, isFunction, size, maskId);
    drawFormatBits(modules, isFunction, size, maskId);
    const penalty = computePenaltyScore(modules, size);
    if (penalty < minPenalty) {
      minPenalty = penalty;
      bestMask = maskId;
    }
    applyMask(modules, isFunction, size, maskId);
  }

  applyMask(modules, isFunction, size, bestMask);
  drawFormatBits(modules, isFunction, size, bestMask);

  return {
    version: spec.version,
    size,
    maskId: bestMask,
    modules,
  };
}

/**
 * Builds a single compact SVG path string covering all dark modules with optional quiet-zone offset.
 */
export function buildQrSvgPath(modules: boolean[][], quietZone = 4): string {
  const parts: string[] = [];
  for (let r = 0; r < modules.length; r++) {
    const row = modules[r];
    let c = 0;
    while (c < row.length) {
      if (!row[c]) {
        c++;
        continue;
      }
      const start = c;
      while (c < row.length && row[c]) {
        c++;
      }
      const span = c - start;
      parts.push(`M${start + quietZone},${r + quietZone}h${span}v1h-${span}z`);
    }
  }
  return parts.join('');
}
