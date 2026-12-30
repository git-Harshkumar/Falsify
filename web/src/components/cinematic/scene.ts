import { CALLOUTS, HERO, type CalloutId } from "./data";

/* A small Canvas 2D flow field, built for this hero. The field is the curl of
   a seeded scalar potential. Particles begin wide, circulate through it, then
   the survivor set is drawn toward a single point as the search narrows. */
export const T = {
  probeIn: 5.5,
  touch: 7.5,
  fall: 7.55,
  converge: 8.2,
  slab: 9.3,
  crack: 10.0,
  callouts: 11.4,
  settle: 16.2,
  end: 16.6,
};

export type Phase = "searching" | "narrowing" | "locked";

export interface CalloutFrame {
  id: CalloutId;
  p: number;
  x: number;
  y: number;
}

export interface FrameState {
  t: number;
  phase: Phase;
  candidates: number;
  focus: number;
  callouts: CalloutFrame[];
  cue: number;
  strike: number;
  settled: boolean;
}

export interface FilmHooks {
  onFrame?: (state: FrameState) => void;
}

const clamp01 = (v: number) => (v < 0 ? 0 : v > 1 ? 1 : v);
const smooth = (a: number, b: number, v: number) => {
  const x = clamp01((v - a) / (b - a));
  return x * x * (3 - 2 * x);
};
const easeInOut = (x: number) => {
  const v = clamp01(x);
  return v < 0.5 ? 2 * v * v : 1 - Math.pow(-2 * v + 2, 2) / 2;
};
const easeOut = (x: number) => 1 - Math.pow(1 - clamp01(x), 3);
const lerp = (a: number, b: number, t: number) => a + (b - a) * t;

function random01(seed: number) {
  let x = seed | 0;
  x = Math.imul(x ^ (x >>> 16), 0x7feb352d);
  x = Math.imul(x ^ (x >>> 15), 0x846ca68b);
  return ((x ^ (x >>> 16)) >>> 0) / 4294967296;
}

function lattice(ix: number, iy: number, seed: number) {
  return random01(Math.imul(ix, 0x1f123bb5) ^ Math.imul(iy, 0x5f356495) ^ seed) * 2 - 1;
}

function potential(x: number, y: number, seed: number) {
  const ix = Math.floor(x);
  const iy = Math.floor(y);
  const fx = x - ix;
  const fy = y - iy;
  const ux = fx * fx * (3 - 2 * fx);
  const uy = fy * fy * (3 - 2 * fy);
  const a = lerp(lattice(ix, iy, seed), lattice(ix + 1, iy, seed), ux);
  const b = lerp(lattice(ix, iy + 1, seed), lattice(ix + 1, iy + 1, seed), ux);
  return lerp(a, b, uy);
}

const FIELD_W = 48;
const FIELD_H = 27;
const PARTICLE_COUNT = 720;
const SURVIVORS = 14;
const FIELD_SEED = 0x51f15e;

interface Particle {
  x: number;
  y: number;
  px: number;
  py: number;
  vx: number;
  vy: number;
  sx: number;
  sy: number;
  seed: number;
  survivor: boolean;
  rank: number;
}

const WIDE_ANCHORS: Record<CalloutId, [number, number]> = {
  input: [0.395, 0.365],
  expected: [0.605, 0.39],
  diff: [0.523, 0.505],
  minimised: [0.5, 0.31],
  verdict: [0.435, 0.635],
};

const PHONE_ANCHORS: Record<CalloutId, [number, number]> = {
  input: [0.40, 0.225],
  expected: [0.60, 0.22],
  diff: [0.52, 0.245],
  minimised: [0.56, 0.205],
  verdict: [0.43, 0.255],
};

export class Film {
  private canvas: HTMLCanvasElement;
  private ctx: CanvasRenderingContext2D;
  private hooks: FilmHooks;
  private field: Float32Array;
  private particles: Particle[] = [];
  private w = 0;
  private h = 0;
  private dpr = 1;
  private time = 0;
  private raf = 0;
  private running = false;
  private reduced = false;
  private disposed = false;
  private lastFrame = 0;
  private lastDrawMs = 0;
  private lastFrameMs = 0;
  private totalFrameMs = 0;
  private maxFrameMs = 0;
  private measuredFrames = 0;
  private frameCount = 0;
  private pointerX = 0;
  private pointerY = 0;
  private pointerTargetX = 0;
  private pointerTargetY = 0;

  constructor(canvas: HTMLCanvasElement, hooks: FilmHooks = {}) {
    this.canvas = canvas;
    this.hooks = hooks;
    const ctx = canvas.getContext("2d", { alpha: false, desynchronized: true });
    if (!ctx) throw new Error("Canvas 2D is unavailable");
    this.ctx = ctx;
    this.field = this.makeField();
    this.resetParticles();
    this.resize();
  }

  private makeField() {
    const out = new Float32Array(FIELD_W * FIELD_H * 2);
    const eps = 0.018;
    for (let y = 0; y < FIELD_H; y++) {
      for (let x = 0; x < FIELD_W; x++) {
        const nx = (x / (FIELD_W - 1)) * 4.4 + 0.21;
        const ny = (y / (FIELD_H - 1)) * 3.0 - 0.16;
        const dx = (potential(nx + eps, ny, FIELD_SEED) - potential(nx - eps, ny, FIELD_SEED)) / (2 * eps);
        const dy = (potential(nx, ny + eps, FIELD_SEED) - potential(nx, ny - eps, FIELD_SEED)) / (2 * eps);
        const mag = Math.hypot(dy, dx) || 1;
        const k = (y * FIELD_W + x) * 2;
        out[k] = dy / mag;
        out[k + 1] = -dx / mag;
      }
    }
    return out;
  }

  private resetParticles() {
    this.particles = Array.from({ length: PARTICLE_COUNT }, (_, i) => {
      const seed = i + 0x3f019;
      const survivor = i < SURVIVORS;
      return {
        x: 0,
        y: 0,
        px: 0,
        py: 0,
        vx: 0,
        vy: 0,
        sx: 0.17 + random01(seed * 7) * 0.66,
        sy: 0.255 + random01(seed * 13) * 0.39,
        seed,
        survivor,
        rank: i,
      };
    });
    this.placeParticles();
  }

  private placeParticles() {
    const phone = this.w / Math.max(this.h, 1) < 0.82;
    for (const p of this.particles) {
      p.x = phone ? 0.08 + random01(p.seed * 17) * 0.84 : p.sx;
      p.y = phone ? 0.145 + random01(p.seed * 19) * 0.05 : p.sy;
      p.px = p.x;
      p.py = p.y;
      p.vx = 0;
      p.vy = 0;
    }
  }

  private sampleField(x: number, y: number) {
    const gx = clamp01(x) * (FIELD_W - 1);
    const gy = clamp01(y) * (FIELD_H - 1);
    const x0 = Math.floor(gx);
    const y0 = Math.floor(gy);
    const x1 = Math.min(x0 + 1, FIELD_W - 1);
    const y1 = Math.min(y0 + 1, FIELD_H - 1);
    const tx = gx - x0;
    const ty = gy - y0;
    const a = (y0 * FIELD_W + x0) * 2;
    const b = (y0 * FIELD_W + x1) * 2;
    const c = (y1 * FIELD_W + x0) * 2;
    const d = (y1 * FIELD_W + x1) * 2;
    const fx = lerp(lerp(this.field[a], this.field[b], tx), lerp(this.field[c], this.field[d], tx), ty);
    const fy = lerp(lerp(this.field[a + 1], this.field[b + 1], tx), lerp(this.field[c + 1], this.field[d + 1], tx), ty);
    return [fx, fy] as const;
  }

  private advance(dt: number, t: number) {
    const phone = this.w / Math.max(this.h, 1) < 0.82;
    const targetX = 0.535 + this.pointerX * 0.012;
    const targetY = (phone ? 0.17 : 0.445) + this.pointerY * 0.009;
    const funnel = smooth(T.touch - 0.2, T.slab + 0.9, t);
    const glide = Math.min(dt * 2.6, 1);

    for (const p of this.particles) {
      p.px = p.x;
      p.py = p.y;
      const [fx, fy] = this.sampleField(p.x, p.y);
      let tx = 0;
      let ty = 0;
      let pull = 0;
      if (p.survivor) {
        const spread = (1 - funnel) * (0.045 + p.rank * 0.0018);
        const angle = p.rank * 2.399963;
        tx = targetX + Math.cos(angle) * spread;
        ty = targetY + Math.sin(angle) * spread * (phone ? 0.46 : 0.9);
        pull = 0.2 + funnel * 2.1;
      }
      const flow = p.survivor ? 0.2 * (1 - funnel * 0.78) : 0.26 * (1 - funnel * 0.34);
      const ax = fx * flow + (p.survivor ? (tx - p.x) * pull : 0);
      const ay = fy * flow + (p.survivor ? (ty - p.y) * pull : 0);
      p.vx = lerp(p.vx, ax, glide);
      p.vy = lerp(p.vy, ay, glide);
      p.x += p.vx * dt;
      p.y += p.vy * dt;

      if (p.survivor && phone) p.y = Math.max(0.13, Math.min(0.22, p.y));

      if (!p.survivor) {
        const yMin = phone ? 0.12 : 0.2;
        const yMax = phone ? 0.29 : 0.72;
        if (p.x < 0.04 || p.x > 0.96 || p.y < yMin || p.y > yMax) {
          p.x = phone ? 0.08 + random01(p.seed * 17 + Math.floor(t * 2)) * 0.84 : p.sx;
          p.y = phone ? 0.145 + random01(p.seed * 19 + Math.floor(t * 2)) * 0.05 : p.sy;
          p.px = p.x;
          p.py = p.y;
        }
      }
    }
    this.pointerX = lerp(this.pointerX, this.pointerTargetX, Math.min(1, dt * 2));
    this.pointerY = lerp(this.pointerY, this.pointerTargetY, Math.min(1, dt * 2));
  }

  private stateAt(t: number): FrameState {
    const first = Math.round(lerp(HERO.candidates, HERO.survivors, easeInOut(smooth(0.35, T.touch, t))));
    const last = Math.round(lerp(HERO.survivors, 1, easeInOut(smooth(T.converge, T.slab + 0.5, t))));
    const candidates = t < T.converge ? first : last;
    const callouts: CalloutFrame[] = [];
    if (t >= T.callouts) {
      const phone = this.w / Math.max(this.h, 1) < 0.82;
      const anchors = phone ? PHONE_ANCHORS : WIDE_ANCHORS;
      for (const c of CALLOUTS) {
        const p = easeOut(smooth(c.at, c.at + 0.42, t));
        if (p <= 0) continue;
        const [x, y] = anchors[c.id];
        callouts.push({ id: c.id, p, x: x * this.w, y: y * this.h });
      }
    }
    return {
      t,
      phase: t < T.touch ? "searching" : t < T.slab + 0.6 ? "narrowing" : "locked",
      candidates: Math.max(candidates, 1) * (t < 0.2 ? 0 : 1),
      focus: lerp(4.1, 0.78, smooth(1.8, T.callouts, t)),
      callouts,
      cue: smooth(T.settle + 0.2, T.settle + 0.8, t),
      strike: Math.exp(-Math.pow((t - T.crack) * 1.9, 2)),
      settled: t >= T.settle,
    };
  }

  private paint(t: number) {
    const started = performance.now();
    const ctx = this.ctx;
    const phone = this.w / Math.max(this.h, 1) < 0.82;
    const targetX = (0.535 + this.pointerX * 0.012) * this.w;
    const targetY = (phone ? 0.17 : 0.445) * this.h;
    const fadeOthers = smooth(T.slab + 0.05, T.slab + 1.25, t);
    const final = t >= T.end;

    ctx.globalCompositeOperation = "source-over";
    ctx.globalAlpha = 1;
    ctx.fillStyle = final ? "#0a0b0d" : "rgba(10,11,13,0.24)";
    ctx.fillRect(0, 0, this.w, this.h);

    if (final) {
      ctx.strokeStyle = "rgba(201,247,93,0.24)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.arc(targetX, targetY, Math.min(this.w, this.h) * 0.026, 0, Math.PI * 2);
      ctx.stroke();
      ctx.beginPath();
      ctx.moveTo(targetX - 15, targetY);
      ctx.lineTo(targetX + 15, targetY);
      ctx.moveTo(targetX, targetY - 15);
      ctx.lineTo(targetX, targetY + 15);
      ctx.stroke();
      ctx.fillStyle = "#c9f75d";
      ctx.beginPath();
      ctx.arc(targetX, targetY, 2.2, 0, Math.PI * 2);
      ctx.fill();
    } else {
      ctx.lineWidth = this.dpr > 1 ? 0.8 : 0.65;
      ctx.lineCap = "round";
      const candidates = this.stateAt(t).candidates;
      const ratio = candidates > 0 ? clamp01((candidates - SURVIVORS) / (HERO.candidates - SURVIVORS)) : 0;
      const visibleCount = candidates > 0 ? Math.min(PARTICLE_COUNT, SURVIVORS + Math.ceil((PARTICLE_COUNT - SURVIVORS) * ratio)) : 0;
      for (let i = 0; i < visibleCount; i++) {
        const p = this.particles[i];
        let alpha = p.survivor ? 0.72 : 0.34;
        if (p.survivor) {
          alpha *= 1 - fadeOthers * Math.max(0, (p.rank - 1) / SURVIVORS);
        } else {
          alpha *= 1 - smooth(T.converge - 0.55 + random01(p.seed) * 0.5, T.slab + 0.2, t) * 0.9;
        }
        if (alpha < 0.015) continue;
        ctx.strokeStyle = p.survivor ? `rgba(201,247,93,${alpha})` : `rgba(135,146,158,${alpha})`;
        ctx.beginPath();
        ctx.moveTo(p.px * this.w, p.py * this.h);
        ctx.lineTo(p.x * this.w, p.y * this.h);
        ctx.stroke();
      }

      const hit = Math.exp(-Math.pow((t - T.crack) * 1.9, 2));
      if (hit > 0.04) {
        ctx.strokeStyle = `rgba(201,247,93,${hit * 0.5})`;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.arc(targetX, targetY, 9 + (1 - hit) * 26, 0, Math.PI * 2);
        ctx.stroke();
      }
    }
    this.lastDrawMs = performance.now() - started;
    this.frameCount++;
  }

  private draw() {
    this.paint(this.time);
    this.hooks.onFrame?.(this.stateAt(this.time));
  }

  async load() {
    // Keep Hero's lazy-load lifecycle. This renderer needs no network resources.
  }

  resize() {
    const w = Math.max(1, this.canvas.clientWidth || this.canvas.parentElement?.clientWidth || 1);
    const h = Math.max(1, this.canvas.clientHeight || this.canvas.parentElement?.clientHeight || 1);
    const changed = w !== this.w || h !== this.h;
    this.w = w;
    this.h = h;
    this.dpr = Math.min(window.devicePixelRatio || 1, 1.5);
    const bw = Math.round(w * this.dpr);
    const bh = Math.round(h * this.dpr);
    if (this.canvas.width !== bw || this.canvas.height !== bh) {
      this.canvas.width = bw;
      this.canvas.height = bh;
      this.ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    }
    if (changed) this.placeParticles();
    if (!this.running) this.draw();
  }

  seek(t: number) {
    this.resize();
    this.time = Math.max(0, Math.min(T.end, t));
    this.resetParticles();
    const step = 1 / 60;
    const count = Math.floor(this.time / step);
    for (let i = 1; i <= count; i++) this.advance(step, i * step);
    const remainder = this.time - count * step;
    if (remainder > 0) this.advance(remainder, this.time);
    this.draw();
  }

  start() {
    if (this.running || this.disposed || this.reduced) return;
    this.resize();
    this.running = true;
    const loop = (now: number) => {
      if (!this.running || this.disposed) return;
      if (!this.lastFrame) this.lastFrame = now;
      const dt = Math.min((now - this.lastFrame) / 1000, 0.05);
      this.lastFrame = now;
      this.time = Math.min(this.time + dt, T.end);
      const started = performance.now();
      this.advance(dt, this.time);
      this.draw();
      this.lastFrameMs = performance.now() - started;
      this.totalFrameMs += this.lastFrameMs;
      this.maxFrameMs = Math.max(this.maxFrameMs, this.lastFrameMs);
      this.measuredFrames++;
      if (this.time < T.end) this.raf = requestAnimationFrame(loop);
      else this.pause();
    };
    this.raf = requestAnimationFrame(loop);
  }

  pause() {
    this.running = false;
    if (this.raf) cancelAnimationFrame(this.raf);
    this.raf = 0;
    this.lastFrame = 0;
  }

  setPointer(nx: number, ny: number) {
    this.pointerTargetX = clamp01((nx + 1) / 2) * 2 - 1;
    this.pointerTargetY = clamp01((ny + 1) / 2) * 2 - 1;
  }

  get prefersReduced() {
    return this.reduced;
  }

  get frameMetrics() {
    return {
      lastDrawMs: this.lastDrawMs,
      lastFrameMs: this.lastFrameMs,
      averageFrameMs: this.measuredFrames ? this.totalFrameMs / this.measuredFrames : 0,
      maxFrameMs: this.maxFrameMs,
      measuredFrames: this.measuredFrames,
      particleCap: PARTICLE_COUNT,
      dpr: this.dpr,
    };
  }

  showSettled() {
    this.pause();
    this.reduced = true;
    this.seek(T.end);
  }

  dispose() {
    this.disposed = true;
    this.pause();
    this.particles = [];
  }
}
