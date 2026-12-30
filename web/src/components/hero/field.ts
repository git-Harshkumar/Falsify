// The hero field: a lattice of candidate inputs, most of which fall away while
// a handful narrow into one, and that one locks red. Raw WebGL2 and nothing
// else: one instanced draw call, no dependency, about 9 kB of the bundle.
//
// The whole timeline lives in the vertex shader, driven by a single uTime
// uniform, so a frame costs one uniform write and one draw. JS only keeps the
// clock, the camera and a count for the readout.

type Vec3 = [number, number, number];

export type FieldState = {
  /** seconds since the first frame, 0 before it starts */
  t: number;
  /** candidates still standing */
  remaining: number;
  total: number;
  /** 0..1 across the search, 1 once the winner is locked */
  progress: number;
  locked: boolean;
  /** where the locked candidate sits, in CSS pixels inside the canvas box */
  lockX: number;
  lockY: number;
};

export type FieldOptions = {
  /** called every frame; mutate the DOM here, never setState */
  onFrame?: (state: FieldState) => void;
  /** how many candidates the lattice holds */
  total?: number;
  /** jump straight to the settled frame and never animate */
  still?: boolean;
};

export type FieldHandle = {
  start: () => void;
  pause: () => void;
  resume: () => void;
  setPointer: (x: number, y: number) => void;
  dispose: () => void;
};

// ------------------------------------------------------------------ timeline
const T_ELIMINATE = 0.55; // sweep starts
const T_SWEEP = 2.35; // how long the sweep takes to cross the field
const T_CONVERGE = 2.85;
const T_CONVERGE_DUR = 1.0;
const T_DROP = 3.78; // the losing survivors wink out
const T_LOCK = 3.9; // the winner snaps red
const T_LOCK_DUR = 0.34;
const SETTLED = T_LOCK + T_LOCK_DUR + 0.25;

// ------------------------------------------------------------------ matrices
type Mat4 = Float32Array;

function perspective(fovY: number, aspect: number, near: number, far: number): Mat4 {
  const f = 1 / Math.tan(fovY / 2);
  const out = new Float32Array(16);
  out[0] = f / aspect;
  out[5] = f;
  out[10] = (far + near) / (near - far);
  out[11] = -1;
  out[14] = (2 * far * near) / (near - far);
  return out;
}

function lookAt(eye: Vec3, at: Vec3, up: Vec3): Mat4 {
  const zx = eye[0] - at[0];
  const zy = eye[1] - at[1];
  const zz = eye[2] - at[2];
  const zl = Math.hypot(zx, zy, zz) || 1;
  const z: Vec3 = [zx / zl, zy / zl, zz / zl];
  const xx = up[1] * z[2] - up[2] * z[1];
  const xy = up[2] * z[0] - up[0] * z[2];
  const xz = up[0] * z[1] - up[1] * z[0];
  const xl = Math.hypot(xx, xy, xz) || 1;
  const x: Vec3 = [xx / xl, xy / xl, xz / xl];
  const y: Vec3 = [
    z[1] * x[2] - z[2] * x[1],
    z[2] * x[0] - z[0] * x[2],
    z[0] * x[1] - z[1] * x[0],
  ];
  const out = new Float32Array(16);
  out[0] = x[0];
  out[1] = y[0];
  out[2] = z[0];
  out[3] = 0;
  out[4] = x[1];
  out[5] = y[1];
  out[6] = z[1];
  out[7] = 0;
  out[8] = x[2];
  out[9] = y[2];
  out[10] = z[2];
  out[11] = 0;
  out[12] = -(x[0] * eye[0] + x[1] * eye[1] + x[2] * eye[2]);
  out[13] = -(y[0] * eye[0] + y[1] * eye[1] + y[2] * eye[2]);
  out[14] = -(z[0] * eye[0] + z[1] * eye[1] + z[2] * eye[2]);
  out[15] = 1;
  return out;
}

function multiply(a: Mat4, b: Mat4): Mat4 {
  const out = new Float32Array(16);
  for (let c = 0; c < 4; c += 1) {
    for (let r = 0; r < 4; r += 1) {
      out[c * 4 + r] =
        a[r] * b[c * 4] +
        a[4 + r] * b[c * 4 + 1] +
        a[8 + r] * b[c * 4 + 2] +
        a[12 + r] * b[c * 4 + 3];
    }
  }
  return out;
}

// project a world point with a view-projection matrix, into css pixels
function project(m: Mat4, p: Vec3, w: number, h: number): [number, number] {
  const x = m[0] * p[0] + m[4] * p[1] + m[8] * p[2] + m[12];
  const y = m[1] * p[0] + m[5] * p[1] + m[9] * p[2] + m[13];
  const cw = m[3] * p[0] + m[7] * p[1] + m[11] * p[2] + m[15];
  const wl = cw || 1;
  return [((x / wl) * 0.5 + 0.5) * w, (0.5 - (y / wl) * 0.5) * h];
}

function mulberry32(seed: number) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// ------------------------------------------------------------------- shaders
const VERT = `#version 300 es
precision highp float;

in vec3 aCorner;
in vec3 aNormal;
in vec3 aStart;
in vec3 aFall;
in float aOrder;   // 0..1, position in the elimination sweep
in float aRnd;     // per-instance noise
in float aKind;    // 0 falls away, 1 survivor that drops, 2 the winner

uniform mat4 uViewProj;
uniform float uTime;
uniform float uSize;
uniform float uPass;
uniform vec3 uLock;

out vec3 vColor;
out vec3 vNormal;
out float vFade;
out vec3 vViewPos;

const vec3 DIM = vec3(0.155, 0.182, 0.218);
const vec3 COOL = vec3(0.305, 0.350, 0.415);
const vec3 RED = vec3(1.0, 0.42, 0.42);

float easeOutCubic(float x) { return 1.0 - pow(1.0 - x, 3.0); }
float easeInCubic(float x) { return x * x * x; }
float easeInOut(float x) { return x < 0.5 ? 2.0*x*x : 1.0 - pow(-2.0*x + 2.0, 2.0) * 0.5; }
float easeOutBack(float x) {
  float c1 = 1.9; float c3 = c1 + 1.0;
  return 1.0 + c3 * pow(x - 1.0, 3.0) + c1 * pow(x - 1.0, 2.0);
}

void main() {
  float t = uTime;

  float appear = clamp((t - (0.10 + aRnd * 0.30)) / 0.42, 0.0, 1.0);
  appear = easeOutCubic(appear);

  vec3 pos = aStart;
  float scale = uSize * (0.42 + 0.58 * aRnd);
  float fade = appear;
  vec3 color = mix(DIM, COOL, aRnd * 0.55) * (0.72 + 0.5 * aRnd);

  if (uPass > 0.5) {
    // the trace pass: every position the search ever held, left behind as a pin
    pos = aStart;
    scale = uSize * 0.16 * (0.7 + 0.6 * aRnd);
    fade = 0.5 * appear * (aKind > 1.5 ? 0.0 : 1.0);
    color = vec3(0.34, 0.39, 0.46);
  } else if (aKind < 0.5) {
    // the sweep: fall out of the lattice and out of the picture
    float te = clamp((t - (${T_ELIMINATE.toFixed(2)} + aOrder * ${T_SWEEP.toFixed(2)})) / 0.85, 0.0, 1.0);
    float e = easeInCubic(te);
    pos = mix(aStart, aFall, e);
    scale *= 1.0 - smoothstep(0.0, 0.75, te);
    fade *= 1.0 - smoothstep(0.35, 1.0, te);
  } else {
    // the survivors narrow into one point
    float tc = clamp((t - (${T_CONVERGE.toFixed(2)} + aOrder * 0.30)) / ${T_CONVERGE_DUR.toFixed(2)}, 0.0, 1.0);
    float ec = easeInOut(tc);
    pos = mix(aStart, uLock, ec);
    pos.y += sin(ec * 3.14159) * 0.16;
    scale *= mix(1.0, 0.62, ec);
    color = mix(color, COOL * 1.35, ec * 0.7);

    if (aKind > 1.5) {
      // the winner: snaps in, warms to red, and stays
      float tl = clamp((t - ${T_LOCK.toFixed(2)}) / ${T_LOCK_DUR.toFixed(2)}, 0.0, 1.0);
      scale *= mix(0.62, 2.6, easeOutBack(tl));
      color = mix(color, RED, clamp(tl * 1.6, 0.0, 1.0));
      pos.y += sin(t * 1.15) * 0.012;
    } else {
      // the runners-up wink out just before the lock
      float td = clamp((t - ${T_DROP.toFixed(2)} - aRnd * 0.10) / 0.22, 0.0, 1.0);
      scale *= 1.0 - easeInCubic(td);
      fade *= 1.0 - td;
    }
  }

  vec3 world = pos + aCorner * scale;
  vec4 view = uViewProj * vec4(world, 1.0);
  gl_Position = view;
  vViewPos = world;
  vNormal = aNormal;
  vColor = color;
  vFade = fade * appear;
}`;

const FRAG = `#version 300 es
precision highp float;

in vec3 vColor;
in vec3 vNormal;
in float vFade;
in vec3 vViewPos;

uniform vec3 uBg;
uniform float uGlow;

out vec4 outColor;

void main() {
  vec3 n = normalize(vNormal);
  vec3 L = normalize(vec3(-0.45, 0.95, 0.55));
  float lam = max(dot(n, L), 0.0);
  vec3 V = normalize(vec3(0.0, 0.25, 3.6) - vViewPos);
  float rim = pow(1.0 - max(dot(n, V), 0.0), 2.6);

  vec3 col = vColor * (0.34 + 0.95 * lam) + vColor * rim * 0.9 + vec3(uGlow) * rim;

  // depth cue: the far end of the lattice sits back into the page
  float d = length(vViewPos - vec3(0.0, 0.4, 3.6));
  float fog = smoothstep(3.2, 7.6, d);
  col = mix(col, uBg, fog * 0.86);

  float a = vFade * (1.0 - fog * 0.8);
  outColor = vec4(col, a);
}`;

// ------------------------------------------------------------------- renderer
export function createField(
  canvas: HTMLCanvasElement,
  options: FieldOptions = {},
): FieldHandle | null {
  const gl = canvas.getContext("webgl2", {
    alpha: true,
    antialias: true,
    depth: true,
    powerPreference: "low-power",
    premultipliedAlpha: true,
  });
  if (!gl) return null;

  const COLS = 25;
  const ROWS = 12;
  const DEPTH = 6;
  const count = Math.min(options.total ?? COLS * ROWS * DEPTH, COLS * ROWS * DEPTH);
  const rand = mulberry32(0x5eed1e);
  const LOCK: Vec3 = [0.34, 0.02, 0.12];

  const start = new Float32Array(count * 3);
  const fall = new Float32Array(count * 3);
  const order = new Float32Array(count);
  const rnd = new Float32Array(count);
  const kind = new Float32Array(count);
  const elimTimes: number[] = [];

  const total = COLS * ROWS * DEPTH;
  const survivors = new Set<number>();
  const survivorPool: number[] = [];
  for (let i = 0; i < total; i += 1) survivorPool.push(i);
  // deterministic pick, spread across the lattice
  for (let s = 0; s < 14 && survivorPool.length; s += 1) {
    const pick = Math.floor(rand() * survivorPool.length);
    survivors.add(survivorPool.splice(pick, 1)[0]);
  }

  let winner = -1;
  let winnerDist = Infinity;

  let w = 0;
  for (let d = 0; d < DEPTH; d += 1) {
    for (let r = 0; r < ROWS; r += 1) {
      for (let c = 0; c < COLS; c += 1) {
        const i = (d * ROWS + r) * COLS + c;
        if (w >= count) break;
        const x = (c / (COLS - 1) - 0.5) * 3.5 + (rand() - 0.5) * 0.05;
        const y = (r / (ROWS - 1) - 0.5) * 1.72 + (rand() - 0.5) * 0.05;
        const z = 0.55 - (d / Math.max(DEPTH - 1, 1)) * 2.5 + (rand() - 0.5) * 0.05;
        start[w * 3] = x;
        start[w * 3 + 1] = y;
        start[w * 3 + 2] = z;

        const spread = rand();
        fall[w * 3] = x + Math.sign(x || 1) * (0.35 + spread * 0.55);
        fall[w * 3 + 1] = y - (1.35 + rand() * 1.15);
        fall[w * 3 + 2] = z - 0.35 * rand();

        const rv = rand();
        rnd[w] = rv;
        // a left-to-right sweep with enough jitter that it reads as a search,
        // not as a wipe
        order[w] = Math.min(1, Math.max(0, 0.74 * (c / (COLS - 1)) + 0.26 * rv));

        if (survivors.has(i)) {
          kind[w] = 1;
          const dist = Math.hypot(x - LOCK[0], y - LOCK[1], z - LOCK[2]);
          if (dist < winnerDist) {
            winnerDist = dist;
            winner = w;
          }
        } else {
          kind[w] = 0;
          elimTimes.push(T_ELIMINATE + order[w] * T_SWEEP + 0.85 * 0.35);
        }
        w += 1;
      }
    }
  }
  if (winner >= 0) kind[winner] = 2;
  elimTimes.sort((a, b) => a - b);

  // ---- geometry: one unit cube, flat normals
  const faces: { n: Vec3; v: Vec3[] }[] = [
    { n: [0, 0, 1], v: [[-0.5, -0.5, 0.5], [0.5, -0.5, 0.5], [0.5, 0.5, 0.5], [-0.5, 0.5, 0.5]] },
    { n: [0, 0, -1], v: [[0.5, -0.5, -0.5], [-0.5, -0.5, -0.5], [-0.5, 0.5, -0.5], [0.5, 0.5, -0.5]] },
    { n: [1, 0, 0], v: [[0.5, -0.5, 0.5], [0.5, -0.5, -0.5], [0.5, 0.5, -0.5], [0.5, 0.5, 0.5]] },
    { n: [-1, 0, 0], v: [[-0.5, -0.5, -0.5], [-0.5, -0.5, 0.5], [-0.5, 0.5, 0.5], [-0.5, 0.5, -0.5]] },
    { n: [0, 1, 0], v: [[-0.5, 0.5, 0.5], [0.5, 0.5, 0.5], [0.5, 0.5, -0.5], [-0.5, 0.5, -0.5]] },
    { n: [0, -1, 0], v: [[-0.5, -0.5, -0.5], [0.5, -0.5, -0.5], [0.5, -0.5, 0.5], [-0.5, -0.5, 0.5]] },
  ];
  const corners: number[] = [];
  const normals: number[] = [];
  const indices: number[] = [];
  faces.forEach((face, fi) => {
    face.v.forEach((v) => {
      corners.push(v[0], v[1], v[2]);
      normals.push(face.n[0], face.n[1], face.n[2]);
    });
    const b = fi * 4;
    indices.push(b, b + 1, b + 2, b, b + 2, b + 3);
  });

  function compile(type: number, src: string) {
    const sh = gl!.createShader(type);
    if (!sh) return null;
    gl!.shaderSource(sh, src);
    gl!.compileShader(sh);
    if (!gl!.getShaderParameter(sh, gl!.COMPILE_STATUS)) {
      gl!.deleteShader(sh);
      return null;
    }
    return sh;
  }

  const vs = compile(gl.VERTEX_SHADER, VERT);
  const fs = compile(gl.FRAGMENT_SHADER, FRAG);
  const program = gl.createProgram();
  if (!vs || !fs || !program) return null;
  gl.attachShader(program, vs);
  gl.attachShader(program, fs);
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return null;
  gl.useProgram(program);

  function buffer(data: Float32Array) {
    const b = gl!.createBuffer();
    gl!.bindBuffer(gl!.ARRAY_BUFFER, b);
    gl!.bufferData(gl!.ARRAY_BUFFER, data, gl!.STATIC_DRAW);
    return b;
  }
  function attrib(name: string, data: Float32Array, size: number, divisor = 1) {
    const loc = gl!.getAttribLocation(program!, name);
    if (loc < 0) return;
    gl!.bindBuffer(gl!.ARRAY_BUFFER, buffer(data));
    gl!.enableVertexAttribArray(loc);
    gl!.vertexAttribPointer(loc, size, gl!.FLOAT, false, 0, 0);
    gl!.vertexAttribDivisor(loc, divisor);
  }

  attrib("aCorner", new Float32Array(corners), 3, 0);
  attrib("aNormal", new Float32Array(normals), 3, 0);
  attrib("aStart", start, 3);
  attrib("aFall", fall, 3);
  attrib("aOrder", order, 1);
  attrib("aRnd", rnd, 1);
  attrib("aKind", kind, 1);

  const indexBuffer = gl.createBuffer();
  gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, indexBuffer);
  gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, new Uint16Array(indices), gl.STATIC_DRAW);

  const uViewProj = gl.getUniformLocation(program, "uViewProj");
  const uTime = gl.getUniformLocation(program, "uTime");
  const uSize = gl.getUniformLocation(program, "uSize");
  const uLock = gl.getUniformLocation(program, "uLock");
  const uPass = gl.getUniformLocation(program, "uPass");
  const uBg = gl.getUniformLocation(program, "uBg");
  const uGlow = gl.getUniformLocation(program, "uGlow");

  gl.enable(gl.DEPTH_TEST);
  gl.enable(gl.BLEND);
  gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
  gl.clearColor(0, 0, 0, 0);
  if (uLock) gl.uniform3f(uLock, LOCK[0], LOCK[1], LOCK[2]);
  if (uBg) gl.uniform3f(uBg, 0.039, 0.043, 0.051);

  let cssW = 1;
  let cssH = 1;
  let dpr = 1;
  let raf = 0;
  let running = false;
  let disposed = false;
  let clock = 0;
  let t0 = 0;
  let pausedFor = 0;
  let pausedAt = 0;
  let last = 0;
  let pointerX = 0;
  let pointerY = 0;
  let targetX = 0;
  let targetY = 0;
  let driftX = 0;
  let driftY = 0;

  function resize() {
    const rect = canvas.getBoundingClientRect();
    cssW = Math.max(1, Math.round(rect.width));
    cssH = Math.max(1, Math.round(rect.height));
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    const nw = Math.round(cssW * dpr);
    const nh = Math.round(cssH * dpr);
    if (canvas.width !== nw || canvas.height !== nh) {
      canvas.width = nw;
      canvas.height = nh;
    }
  }

  function countRemaining(t: number) {
    let lo = 0;
    let hi = elimTimes.length;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (elimTimes[mid] <= t) lo = mid + 1;
      else hi = mid;
    }
    const gone = lo;
    const dropped = t > T_DROP + 0.12 ? survivors.size - 1 : 0;
    return Math.max(1, total - gone - dropped);
  }

  function camera(t: number) {
    driftX = Math.sin(t * 0.19) * 0.10 + Math.sin(t * 0.07 + 1.7) * 0.06;
    driftY = Math.sin(t * 0.15 + 0.6) * 0.05;
    const eye: Vec3 = [driftX + pointerX * 0.28, 0.70 + driftY + pointerY * 0.16, 3.30];
    const at: Vec3 = [pointerX * 0.05, 0.02, -0.60];
    const proj = perspective((43 * Math.PI) / 180, cssW / cssH, 0.1, 40);
    const view = lookAt(eye, at, [0, 1, 0]);
    return multiply(proj, view);
  }

  function draw(t: number) {
    if (disposed) return;
    gl!.viewport(0, 0, canvas.width, canvas.height);
    gl!.clear(gl!.COLOR_BUFFER_BIT | gl!.DEPTH_BUFFER_BIT);
    const vp = camera(t);
    if (uViewProj) gl!.uniformMatrix4fv(uViewProj, false, vp);
    if (uTime) gl!.uniform1f(uTime, t);
    if (uSize) gl!.uniform1f(uSize, 0.072);
    const locked = t >= T_LOCK;
    if (uGlow) gl!.uniform1f(uGlow, locked ? 0.18 : 0.0);
    if (uPass) gl!.uniform1f(uPass, 1);
    gl!.drawElementsInstanced(gl!.TRIANGLES, indices.length, gl!.UNSIGNED_SHORT, 0, count);
    if (uPass) gl!.uniform1f(uPass, 0);
    gl!.drawElementsInstanced(gl!.TRIANGLES, indices.length, gl!.UNSIGNED_SHORT, 0, count);

    if (options.onFrame) {
      const [lx, ly] = project(vp, LOCK, cssW, cssH);
      options.onFrame({
        t,
        remaining: countRemaining(t),
        total,
        progress: Math.min(1, Math.max(0, (t - T_ELIMINATE) / (T_LOCK - T_ELIMINATE))),
        locked,
        lockX: lx,
        lockY: ly,
      });
    }
  }

  function frame(now: number) {
    if (!running) return;
    if (!t0) t0 = now;
    const dt = last ? Math.min((now - last) / 1000, 0.25) : 0.016;
    last = now;
    // the clock is wall time, not accumulated frames: a slow renderer draws
    // fewer frames, it does not stretch the animation
    clock = Math.max(0, (now - t0 - pausedFor) / 1000);
    pointerX += (targetX - pointerX) * Math.min(1, dt * 3.2);
    pointerY += (targetY - pointerY) * Math.min(1, dt * 3.2);
    draw(clock);
    raf = requestAnimationFrame(frame);
  }

  function measure() {
    resize();
    if (options.still) draw(SETTLED);
    else if (!running) draw(clock);
  }

  const ro = new ResizeObserver(measure);
  ro.observe(canvas);

  const handle: FieldHandle = {
    start() {
      if (running || disposed) return;
      running = true;
      last = 0;
      if (pausedAt) {
        pausedFor += performance.now() - pausedAt;
        pausedAt = 0;
      }
      raf = requestAnimationFrame(frame);
    },
    pause() {
      if (!running) return;
      running = false;
      pausedAt = performance.now();
      cancelAnimationFrame(raf);
    },
    resume() {
      if (disposed || options.still) return;
      last = 0;
      if (pausedAt) {
        pausedFor += performance.now() - pausedAt;
        pausedAt = 0;
      }
      if (!running) {
        running = true;
        raf = requestAnimationFrame(frame);
      }
    },
    setPointer(x: number, y: number) {
      targetX = Math.max(-1, Math.min(1, x));
      targetY = Math.max(-1, Math.min(1, y));
    },
    dispose() {
      disposed = true;
      running = false;
      cancelAnimationFrame(raf);
      ro.disconnect();
      gl!.deleteProgram(program);
      gl!.getExtension("WEBGL_lose_context")?.loseContext();
    },
  };

  resize();
  draw(options.still ? SETTLED : 0);
  return handle;
}

export const FIELD_TIMELINE = { SETTLED, T_LOCK, T_CONVERGE };
