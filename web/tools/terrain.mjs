// Bake a valley: fbm + a basin, then a real droplet-based hydraulic erosion pass.
// Output: PNG, R = height high byte, G = height low byte, B = water flow, A = 255.
import { deflateSync } from "node:zlib";
import { writeFileSync } from "node:fs";

const N = 320;
const DROPLETS = 220000;

const h = new Float32Array(N * N);
const flow = new Float32Array(N * N);

// deterministic value noise
function hash2(x, y) {
  let n = Math.sin(x * 127.1 + y * 311.7) * 43758.5453123;
  return n - Math.floor(n);
}
const smooth = (t) => t * t * (3 - 2 * t);
function vnoise(x, y) {
  const xi = Math.floor(x), yi = Math.floor(y);
  const xf = x - xi, yf = y - yi;
  const a = hash2(xi, yi), b = hash2(xi + 1, yi), c = hash2(xi, yi + 1), d = hash2(xi + 1, yi + 1);
  const u = smooth(xf), v = smooth(yf);
  return a * (1 - u) * (1 - v) + b * u * (1 - v) + c * (1 - u) * v + d * u * v;
}
function fbm(x, y, oct = 5) {
  let s = 0, a = 0.5, f = 1;
  for (let i = 0; i < oct; i++) {
    s += a * vnoise(x * f, y * f);
    f *= 2.03;
    a *= 0.5;
  }
  return s;
}

for (let y = 0; y < N; y++) {
  for (let x = 0; x < N; x++) {
    const u = x / N, v = y / N;
    let e = 0.62 * fbm(u * 3.1, v * 3.1, 5) + 0.26 * fbm(u * 7.7 + 3.3, v * 7.7 + 1.1, 4) + 0.12 * fbm(u * 19.3, v * 19.3, 3);
    // ridge the high ground so there are shoulders, not blobs
    const ridge = 1 - Math.abs(fbm(u * 2.2 + 11, v * 2.2 + 7, 4) * 2 - 1);
    e = e * 0.72 + ridge * 0.42;
    // a valley, not a crater: a line from the near-left to the far-right that
    // the terrain falls into, with the shoulders rising either side
    const ax = 0.08, ay = 0.92, bx = 0.92, by = 0.10;
    const px = u - ax, py = v - ay;
    const vx = bx - ax, vy = by - ay;
    const t = Math.max(0, Math.min(1, (px * vx + py * vy) / (vx * vx + vy * vy)));
    const dLine = Math.hypot(px - vx * t, py - vy * t);
    e -= 0.66 * Math.exp(-Math.pow(dLine / 0.155, 2));
    // the shoulders: asymmetric, so it does not read as a ring
    e += 0.30 * Math.exp(-Math.pow((dLine - 0.30) / 0.13, 2)) * (0.55 + 0.45 * vnoise(u * 2.0, v * 2.0));
    h[y * N + x] = e;
  }
}

// --- hydraulic erosion (droplet, Beyer-style)
const rand = (() => { let s = 1337; return () => (s = (s * 16807) % 2147483647) / 2147483647; })();
const inertia = 0.045, capFactor = 4.2, minSlope = 0.012, erode = 0.32, deposit = 0.28, evap = 0.012, grav = 4, life = 34;
const grad = (x, y, out) => {
  const xi = Math.floor(x), yi = Math.floor(y);
  const fx = x - xi, fy = y - yi;
  const h00 = h[yi * N + xi], h10 = h[yi * N + xi + 1], h01 = h[(yi + 1) * N + xi], h11 = h[(yi + 1) * N + xi + 1];
  out[0] = (h10 - h00) * (1 - fy) + (h11 - h01) * fy;
  out[1] = (h01 - h00) * (1 - fx) + (h11 - h10) * fx;
  out[2] = h00 * (1 - fx) * (1 - fy) + h10 * fx * (1 - fy) + h01 * (1 - fx) * fy + h11 * fx * fy;
};
const g = [0, 0, 0];
for (let i = 0; i < DROPLETS; i++) {
  let x = rand() * (N - 2) + 1, y = rand() * (N - 2) + 1;
  let dx = 0, dy = 0, water = 1, sediment = 0, speed = 1;
  for (let l = 0; l < life; l++) {
    grad(x, y, g);
    dx = dx * inertia - g[0] * (1 - inertia);
    dy = dy * inertia - g[1] * (1 - inertia);
    const len = Math.hypot(dx, dy) || 1;
    dx /= len; dy /= len;
    const nx = x + dx, ny = y + dy;
    if (nx < 1 || ny < 1 || nx >= N - 2 || ny >= N - 2) break;
    grad(nx, ny, g);
    const dh = g[2] - g[2];
    const deltaH = (() => {
      const xi = Math.floor(nx), yi = Math.floor(ny);
      const fx = nx - xi, fy = ny - yi;
      return h[yi * N + xi] * (1 - fx) * (1 - fy) + h[yi * N + xi + 1] * fx * (1 - fy) + h[(yi + 1) * N + xi] * (1 - fx) * fy + h[(yi + 1) * N + xi + 1] * fx * fy;
    })() - g[2];
    const cap = Math.max(-deltaH, minSlope) * speed * water * capFactor;
    if (sediment > cap || deltaH > 0) {
      const amt = deltaH > 0 ? Math.min(deltaH, sediment) : (sediment - cap) * deposit;
      sediment -= amt;
      const xi = Math.floor(x), yi = Math.floor(y);
      const fx = x - xi, fy = y - yi;
      h[yi * N + xi] += amt * (1 - fx) * (1 - fy);
      h[yi * N + xi + 1] += amt * fx * (1 - fy);
      h[(yi + 1) * N + xi] += amt * (1 - fx) * fy;
      h[(yi + 1) * N + xi + 1] += amt * fx * fy;
    } else {
      const amt = Math.min((cap - sediment) * erode, -deltaH);
      const xi = Math.floor(x), yi = Math.floor(y);
      const fx = x - xi, fy = y - yi;
      h[yi * N + xi] -= amt * (1 - fx) * (1 - fy);
      h[yi * N + xi + 1] -= amt * fx * (1 - fy);
      h[(yi + 1) * N + xi] -= amt * (1 - fx) * fy;
      h[(yi + 1) * N + xi + 1] -= amt * fx * fy;
      sediment += amt;
    }
    speed = Math.sqrt(Math.max(0, speed * speed - deltaH * grav));
    water *= 1 - evap;
    flow[Math.floor(ny) * N + Math.floor(nx)] += water * 0.02;
    x = nx; y = ny;
  }
}

// light smoothing on the flow field, then normalise both fields
const flow2 = new Float32Array(N * N);
for (let y = 1; y < N - 1; y++)
  for (let x = 1; x < N - 1; x++) {
    let s = 0;
    for (let j = -1; j <= 1; j++) for (let i = -1; i <= 1; i++) s += flow[(y + j) * N + x + i];
    flow2[y * N + x] = s / 9;
  }
let fmax = 0;
for (let i = 0; i < flow2.length; i++) fmax = Math.max(fmax, flow2[i]);
let hmin = Infinity, hmax = -Infinity;
for (let i = 0; i < h.length; i++) { hmin = Math.min(hmin, h[i]); hmax = Math.max(hmax, h[i]); }
const range = hmax - hmin;
console.log("height range", hmin.toFixed(3), hmax.toFixed(3), "flow max", fmax.toFixed(3));

// --- PNG out: 16-bit height in R/G, flow in B
const raw = Buffer.alloc(N * (N * 4 + 1));
for (let y = 0; y < N; y++) {
  raw[y * (N * 4 + 1)] = 0;
  for (let x = 0; x < N; x++) {
    const v = Math.round(((h[y * N + x] - hmin) / range) * 65535);
    const f = Math.round(Math.min(1, Math.pow(flow2[y * N + x] / (fmax || 1), 0.55)) * 255);
    const o = y * (N * 4 + 1) + 1 + x * 4;
    raw[o] = (v >> 8) & 255;
    raw[o + 1] = v & 255;
    raw[o + 2] = f;
    raw[o + 3] = 255;
  }
}
const crcTable = (() => {
  const t = new Int32Array(256);
  for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; t[n] = c; }
  return t;
})();
const crc32 = (buf) => {
  let c = -1;
  for (let i = 0; i < buf.length; i++) c = crcTable[(c ^ buf[i]) & 255] ^ (c >>> 8);
  return (c ^ -1) >>> 0;
};
const chunk = (type, data) => {
  const len = Buffer.alloc(4); len.writeUInt32BE(data.length);
  const td = Buffer.concat([Buffer.from(type, "ascii"), data]);
  const crc = Buffer.alloc(4); crc.writeUInt32BE(crc32(td));
  return Buffer.concat([len, td, crc]);
};
const ihdr = Buffer.alloc(13);
ihdr.writeUInt32BE(N, 0); ihdr.writeUInt32BE(N, 4);
ihdr[8] = 8; ihdr[9] = 6; ihdr[10] = 0; ihdr[11] = 0; ihdr[12] = 0;
const png = Buffer.concat([
  Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]),
  chunk("IHDR", ihdr),
  chunk("IDAT", deflateSync(raw, { level: 9 })),
  chunk("IEND", Buffer.alloc(0)),
]);
// hillshade preview, so the erosion can be judged without a browser
{
  const pv = Buffer.alloc(N * (N * 3 + 1));
  const lx = -0.55, ly = 0.62, lz = 0.56;
  for (let y = 0; y < N; y++) {
    pv[y * (N * 3 + 1)] = 0;
    for (let x = 0; x < N; x++) {
      const hL = h[y * N + Math.max(0, x - 1)], hR = h[y * N + Math.min(N - 1, x + 1)];
      const hU = h[Math.max(0, y - 1) * N + x], hD = h[Math.min(N - 1, y + 1) * N + x];
      const nx = (hL - hR) * 12, ny = (hU - hD) * 12, nz = 1;
      const l = Math.hypot(nx, ny, nz);
      const d = Math.max(0, (nx * lx + ny * ly + nz * lz) / l);
      const t = (h[y * N + x] - hmin) / range;
      const wet = Math.min(1, Math.pow(flow2[y * N + x] / (fmax || 1), 0.55));
      const r = Math.round(255 * Math.min(1, (0.18 + d * 0.9) * (0.55 + t * 0.6) * (1 - wet * 0.35)));
      const g = Math.round(255 * Math.min(1, (0.16 + d * 0.85) * (0.5 + t * 0.55) * (1 - wet * 0.25)));
      const b = Math.round(255 * Math.min(1, (0.2 + d * 0.7) * (0.6 + t * 0.4) * (1 - wet * 0.1)));
      const o = y * (N * 3 + 1) + 1 + x * 3;
      pv[o] = r; pv[o + 1] = g; pv[o + 2] = b;
    }
  }
  const ihdr2 = Buffer.alloc(13);
  ihdr2.writeUInt32BE(N, 0); ihdr2.writeUInt32BE(N, 4);
  ihdr2[8] = 8; ihdr2[9] = 2;
  const png2 = Buffer.concat([
    Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]),
    chunk("IHDR", ihdr2),
    chunk("IDAT", deflateSync(pv, { level: 9 })),
    chunk("IEND", Buffer.alloc(0)),
  ]);
  writeFileSync("/workspace/shots/terrain-preview.png", png2);
}

const out = process.argv[2] || "/workspace/Falsify/web/src/components/cinematic/terrain.png";
writeFileSync(out, png);
console.log("wrote", out, (png.length / 1024).toFixed(1), "KB");
