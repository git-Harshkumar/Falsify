import * as THREE from "three";
import { CALLOUTS, HERO, type CalloutId } from "./data";
import { buildStudio, STUDIO } from "./studio";
import type { World } from "./studio";

/* ------------------------------------------------------------------ timing
   One timeline, in seconds. Everything below is a pure function of t, so a
   capture can seek to any frame and get the same picture every time. */
export const T = {
  probeIn: 5.5,     // the probe starts its descent
  touch: 7.5,       // it reaches the field; the pulse goes out
  fall: 7.55,       // fragments start dropping
  converge: 8.2,    // the survivors start moving to the slab
  slab: 9.3,        // the slab unfolds
  crack: 10.0,      // the hairline starts running
  callouts: 11.4,   // the first panel snaps in
  settle: 16.2,     // the film is over; idle drift from here
  end: 16.6,
};

export type Phase = "searching" | "narrowing" | "locked";

export interface CalloutFrame {
  id: CalloutId;
  p: number; // 0..1 how far the leader line is drawn
  x: number; // anchor, CSS px inside the hero box
  y: number;
}

export interface FrameState {
  t: number;
  phase: Phase;
  candidates: number;
  focus: number;   // metres, for the HUD readout
  callouts: CalloutFrame[];
  cue: number;     // 0..1 opacity of the scroll cue
  strike: number;  // 0..1 the flash, so the DOM panel can catch it
  settled: boolean;
}

const clamp01 = (v: number) => (v < 0 ? 0 : v > 1 ? 1 : v);
const smooth = (a: number, b: number, v: number) => {
  const x = clamp01((v - a) / (b - a));
  return x * x * (3 - 2 * x);
};
const easeOut = (x: number) => 1 - Math.pow(1 - clamp01(x), 3);
const easeInOut = (x: number) => {
  const v = clamp01(x);
  return v < 0.5 ? 2 * v * v : 1 - Math.pow(-2 * v + 2, 2) / 2;
};
const lerp = (a: number, b: number, t: number) => a + (b - a) * t;
const hash = (n: number) => {
  const s = Math.sin(n * 127.1 + 311.7) * 43758.5453;
  return s - Math.floor(s);
};

/* ------------------------------------------------------------------ camera
   Keyframed like a shot list: a slow push from the wide field to the slab. */
const CAM: { t: number; pos: [number, number, number]; tgt: [number, number, number]; fov: number }[] = [
  { t: 0.0,  pos: [2.9, 1.55, 8.2],  tgt: [0.1, 0.85, -0.2], fov: 36 },
  { t: 5.5,  pos: [2.5, 1.42, 7.1],  tgt: [0.1, 0.80, -0.2], fov: 35 },
  { t: 7.5,  pos: [2.1, 1.30, 6.2],  tgt: [0.28, 0.72, -0.2], fov: 34 },
  { t: 9.9,  pos: [1.7, 1.15, 5.3],  tgt: [0.80, 0.62, -0.2], fov: 34 },
  { t: 12.4, pos: [1.5, 1.06, 4.9],  tgt: [0.90, 0.58, -0.2], fov: 33 },
  { t: 16.6, pos: [1.44, 1.03, 4.75],tgt: [0.93, 0.57, -0.2], fov: 33 },
];

/* smudges and dust, drawn once: the imperfections that stop glass looking plastic */

/* a soft contact shadow: the slab has to sit in the ground, not hover */


const FRAGMENTS = 1700;
const SURVIVORS = 14;

/* ------------------------------------------------------------------ film */
interface Fragment {
  mesh: THREE.InstancedMesh;
  idx: number;
  x0: number; y0: number; z0: number;
  s0: number;
  rx: number; ry: number; rz: number;
  spin: number;
  phase: number;
  delay: number;
  dx: number; dz: number;
  survivor: boolean;
  tx: number; ty: number; tz: number;
}

export interface FilmHooks {
  onFrame?: (state: FrameState) => void;
}

export class Film {
  private canvas: HTMLCanvasElement;
  private renderer: THREE.WebGLRenderer;
  private scene = new THREE.Scene();
  private camera: THREE.PerspectiveCamera;
  private hooks: FilmHooks;

  private rtScene!: THREE.WebGLRenderTarget;
  private rtDof!: THREE.WebGLRenderTarget;
  private rtBloomA!: THREE.WebGLRenderTarget;
  private rtBloomB!: THREE.WebGLRenderTarget;
  private fsScene = new THREE.Scene();
  private fsCam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
  private fsQuad: THREE.Mesh;
  private matDof: THREE.ShaderMaterial;
  private matBright: THREE.ShaderMaterial;
  private matBlur: THREE.ShaderMaterial;
  private matFinal: THREE.ShaderMaterial;

  private fragments: Fragment[] = [];
  private meshes: THREE.InstancedMesh[] = [];
  private slab = new THREE.Group();
  private strike!: THREE.Mesh;
  private probe = new THREE.Group();
  private probeTip = new THREE.Object3D();
  private probeGlow!: THREE.Mesh;
  private rings: THREE.Mesh[] = [];
  private anchors = new Map<CalloutId, THREE.Object3D>();

  private w = 1;
  private h = 1;
  private dpr = 1;
  private time = 0;
  private raf = 0;
  private running = false;
  private reduced = false;
  private mouse = new THREE.Vector2();
  private mouseSmooth = new THREE.Vector2();
  private disposed = false;
  private lastFrame = 0;
  private world: World | null = null;
  private studio = false;
  private originY = 0;

  constructor(canvas: HTMLCanvasElement, hooks: FilmHooks = {}) {
    this.canvas = canvas;
    this.hooks = hooks;

    this.renderer = new THREE.WebGLRenderer({
      canvas,
      antialias: false,
      alpha: false,
      powerPreference: "high-performance",
      stencil: false,
      depth: true,
      // the capture harness asks for this: without it the compositor has to
      // re-render the scene for every screenshot
      preserveDrawingBuffer: new URLSearchParams(window.location.search).has("capture"),
    });
    this.renderer.setClearColor(0x0a0b0d, 1);
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.28;

    this.camera = new THREE.PerspectiveCamera(32, 1, 0.08, 2000);
    this.camera.position.set(3.4, 3.1, 17);

    this.buildFragments();
    this.buildSlab();
    this.buildProbe();

    this.fsQuad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2));
    this.fsQuad.frustumCulled = false;
    this.fsScene.add(this.fsQuad);

    this.matDof = this.makeDofMaterial();
    this.matBright = this.makeBrightMaterial();
    this.matBlur = this.makeBlurMaterial();
    this.matFinal = this.makeFinalMaterial();
  }

  /* ---------------------------------------------------------------- world */
  async load() {
    this.studio = true;
    this.world = await buildStudio(this.renderer, this.scene);
    this.originY = this.world.heightAt(0, 0);
  }

  private buildFragments() {
    // the candidates are points of light drifting in the beam, not objects:
    // 1,700 specks that the search narrows to one
    const geos = [0, 1, 2].map(() => new THREE.SphereGeometry(0.015, 8, 6));
    const tints = [new THREE.Color(0xfff2dc), new THREE.Color(0xffe8c4), new THREE.Color(0xfff8ec)];
    const mats = geos.map((_, i) =>
      new THREE.MeshBasicMaterial({
        color: tints[i],
        transparent: true,
        opacity: 0.75,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      }),
    );

    const per = Math.ceil(FRAGMENTS / 3);
    this.meshes = geos.map((g, i) => {
      const mesh = new THREE.InstancedMesh(g, mats[i], per);
      mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
      mesh.frustumCulled = false;
      this.scene.add(mesh);
      return mesh;
    });
    const counts = [0, 0, 0];

    for (let i = 0; i < FRAGMENTS; i++) {
      const survivor = i < SURVIVORS;
      let x0: number, y0: number, z0: number;
      // every candidate sits inside the beam: the light is what reveals them
      {
        const u = survivor ? 0.55 + hash(i * 3.1) * 0.42 : 0.04 + hash(i * 3.1) * 0.94;
        const a = hash(i * 7.7) * Math.PI * 2;
        const beamR = (STUDIO.topR + (STUDIO.botR - STUDIO.topR) * u) * 0.95;
        const r = beamR * Math.sqrt(hash(i * 11.3)) * (survivor ? 0.55 : 0.95);
        const p = new THREE.Vector3().lerpVectors(STUDIO.apex, STUDIO.strike, u);
        x0 = p.x + Math.cos(a) * r;
        y0 = p.y + (survivor ? 0 : (hash(i * 2.9) - 0.5) * 0.5);
        z0 = p.z + Math.sin(a) * r;
      }
      const g = i % 3;
      const idx = counts[g]++;
      const f: Fragment = {
        mesh: this.meshes[g],
        idx,
        x0, y0, z0,
        s0: survivor ? 0.16 + hash(i * 5.5) * 0.10 : 0.016 + Math.pow(hash(i * 5.5), 2.5) * 0.085,
        rx: hash(i * 6.1) * Math.PI,
        ry: hash(i * 8.3) * Math.PI,
        rz: hash(i * 9.7) * Math.PI,
        spin: (hash(i * 12.1) - 0.5) * 0.5,
        phase: hash(i * 13.9) * Math.PI * 2,
        delay: 0.25 + hash(i * 15.1) * 1.15,
        dx: (hash(i * 17.3) - 0.5) * 3.2,
        dz: (hash(i * 19.1) - 0.5) * 2.2,
        survivor,
        tx: survivor ? STUDIO.strike.x + (hash(i * 21.7) * 2 - 1) * 0.16 : 0,
        ty: survivor ? STUDIO.strike.y + 0.03 + hash(i * 23.3) * 0.10 : 0,
        tz: survivor ? STUDIO.strike.z + (hash(i * 25.1) * 2 - 1) * 0.16 : 0,
      };
      this.fragments.push(f);
    }
    // hide unused instance slots far away
    for (let g = 0; g < 3; g++) {
      for (let i = counts[g]; i < per; i++) {
        this.meshes[g].setMatrixAt(i, new THREE.Matrix4().makeScale(0, 0, 0));
      }
    }
  }

  private buildSlab() {
    // There is no object. The room, the beam and the strike are the subject;
    // this group carries the flash and the fracture of light, and the anchors
    // the DOM leader lines are projected from.
    this.slab.position.set(STUDIO.strike.x, 0, STUDIO.strike.z);
    this.scene.add(this.slab);



    // the strike itself
    this.strike = new THREE.Mesh(
      new THREE.SphereGeometry(0.075, 24, 18),
      new THREE.MeshBasicMaterial({ color: 0xfff4e2, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, opacity: 0 }),
    );
    this.strike.position.y = 0.03;
    this.strike.name = "strike";
    this.slab.add(this.strike);


    // anchors: points in the room for the DOM callouts to hang from
    const mk = (id: CalloutId, x: number, y: number, z: number) => {
      const o = new THREE.Object3D();
      o.position.set(x, y, z);
      this.scene.add(o);
      this.anchors.set(id, o);
    };
    mk("input", -1.05, 0.30, 0.15);
    mk("diff", -0.15, 0.10, 0.55);
    mk("expected", 1.15, 0.42, -0.10);
    mk("minimised", 0.55, 1.25, -0.55);
    mk("verdict", -0.85, 1.05, -0.45);
  }

  private buildProbe() {
    // no hardware in frame. The striker is the last candidate: a point of
    // light that arrives, touches the glass and goes out.
    const glow = new THREE.Mesh(
      new THREE.SphereGeometry(0.022, 20, 14),
      new THREE.MeshBasicMaterial({ color: 0xc9f75d }),
    );
    glow.position.y = -0.0;
    this.probeGlow = glow;
    this.probe.add(glow);

    const halo = new THREE.Mesh(
      new THREE.SphereGeometry(0.07, 20, 14),
      new THREE.MeshBasicMaterial({ color: 0xc9f75d, transparent: true, opacity: 0.18, blending: THREE.AdditiveBlending, depthWrite: false }),
    );
    halo.position.y = -0.0;
    this.probe.add(halo);
    (this.probe as THREE.Group & { halo?: THREE.Mesh }).halo = halo;

    this.probeTip.position.y = -0.02;
    this.probe.add(this.probeTip);
    this.probe.position.copy(STUDIO.apex);
    this.scene.add(this.probe);
  }

  private quadVertex = `varying vec2 vUv; void main(){ vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }`;

  private makeDofMaterial() {
    return new THREE.ShaderMaterial({
      uniforms: {
        tColor: { value: null },
        tDepth: { value: null },
        uTexel: { value: new THREE.Vector2(1 / 512, 1 / 512) },
        uNear: { value: 0.1 },
        uFar: { value: 120 },
        uFocus: { value: 10 },
        uAperture: { value: 0.55 },
        uMaxBlur: { value: 9 },
      },
      vertexShader: this.quadVertex,
      fragmentShader: `
        precision highp float;
        uniform sampler2D tColor; uniform sampler2D tDepth;
        uniform vec2 uTexel; uniform float uNear; uniform float uFar;
        uniform float uFocus; uniform float uAperture; uniform float uMaxBlur;
        varying vec2 vUv;
        float viewZ(vec2 uv){
          float d = texture2D(tDepth, uv).x;
          float z = d * 2.0 - 1.0;
          return (2.0 * uNear * uFar) / (uFar + uNear - z * (uFar - uNear));
        }
        float coc(vec2 uv){
          float z = viewZ(uv);
          return clamp(abs(z - uFocus) / max(uFocus, 0.001) * uAperture, 0.0, 1.0);
        }
        void main(){
          float r = coc(vUv) * uMaxBlur;
          vec3 sum = texture2D(tColor, vUv).rgb;
          float wsum = 1.0;
          const int N = 16;
          for (int i = 0; i < N; i++){
            float fi = float(i);
            float a = fi * 2.39996323;
            float rr = sqrt((fi + 0.5) / float(N)) * r;
            vec2 off = vec2(cos(a), sin(a)) * rr * uTexel;
            vec2 uv = vUv + off;
            float r2 = coc(uv) * uMaxBlur;
            float w = 1.0 + smoothstep(r * 0.6, r + 0.001, r2);
            sum += texture2D(tColor, uv).rgb * w;
            wsum += w;
          }
          gl_FragColor = vec4(sum / wsum, 1.0);
        }`,
      depthTest: false,
      depthWrite: false,
    });
  }

  private makeBrightMaterial() {
    return new THREE.ShaderMaterial({
      uniforms: { tColor: { value: null }, uThreshold: { value: 0.74 } },
      vertexShader: this.quadVertex,
      fragmentShader: `
        uniform sampler2D tColor; uniform float uThreshold; varying vec2 vUv;
        void main(){
          vec3 c = texture2D(tColor, vUv).rgb;
          float l = max(c.r, max(c.g, c.b));
          float k = smoothstep(uThreshold, uThreshold + 0.35, l);
          gl_FragColor = vec4(c * k, 1.0);
        }`,
      depthTest: false,
      depthWrite: false,
    });
  }

  private makeBlurMaterial() {
    return new THREE.ShaderMaterial({
      uniforms: { tColor: { value: null }, uDir: { value: new THREE.Vector2(1, 0) }, uTexel: { value: new THREE.Vector2() } },
      vertexShader: this.quadVertex,
      fragmentShader: `
        uniform sampler2D tColor; uniform vec2 uDir; uniform vec2 uTexel; varying vec2 vUv;
        void main(){
          vec2 d = uDir * uTexel;
          vec3 c = texture2D(tColor, vUv).rgb * 0.227027;
          c += texture2D(tColor, vUv + d * 1.3846).rgb * 0.316216;
          c += texture2D(tColor, vUv - d * 1.3846).rgb * 0.316216;
          c += texture2D(tColor, vUv + d * 3.2308).rgb * 0.070270;
          c += texture2D(tColor, vUv - d * 3.2308).rgb * 0.070270;
          gl_FragColor = vec4(c, 1.0);
        }`,
      depthTest: false,
      depthWrite: false,
    });
  }

  private makeFinalMaterial() {
    return new THREE.ShaderMaterial({
      uniforms: {
        tScene: { value: null },
        tDof: { value: null },
        tBloom: { value: null },
        uTexel: { value: new THREE.Vector2() },
        uTime: { value: 0 },
        uGrain: { value: 0.009 },
        uFocus: { value: 10 },
        uAperture: { value: 0.55 },
        uNear: { value: 0.1 },
        uFar: { value: 120 },
        tDepth: { value: null },
        uExposure: { value: 1.0 },
        uInvViewProj: { value: new THREE.Matrix4() },
        uCamPos: { value: new THREE.Vector3() },
        uSunDir: { value: STUDIO.keyDir.clone() },
        uHorizon: { value: new THREE.Color(0xe9a267) },
        uZenith: { value: new THREE.Color(0x35507a) },
        uFogDensity: { value: 0.0055 },
        uFogHeight: { value: 6.5 },
        uFogMix: { value: 0.0 },
      },
      vertexShader: this.quadVertex,
      fragmentShader: `
        precision highp float;
        uniform sampler2D tScene; uniform sampler2D tDof; uniform sampler2D tBloom; uniform sampler2D tDepth;
        uniform vec2 uTexel; uniform float uTime; uniform float uGrain;
        uniform float uNear; uniform float uFar; uniform float uFocus; uniform float uAperture;
        uniform mat4 uInvViewProj; uniform vec3 uCamPos; uniform vec3 uSunDir;
        uniform vec3 uHorizon; uniform vec3 uZenith; uniform float uFogDensity; uniform float uFogHeight; uniform float uFogMix;
        varying vec2 vUv;
        float viewZ(vec2 uv){
          float d = texture2D(tDepth, uv).x;
          float z = d * 2.0 - 1.0;
          return (2.0 * uNear * uFar) / (uFar + uNear - z * (uFar - uNear));
        }
        void main(){
          vec3 sharp = texture2D(tScene, vUv).rgb;
          vec3 soft = texture2D(tDof, vUv).rgb;
          float z = viewZ(vUv);
          float c = clamp(abs(z - uFocus) / max(uFocus, 0.001) * uAperture, 0.0, 1.0);
          vec3 col = mix(sharp, soft, smoothstep(0.12, 0.62, c));
          col += texture2D(tBloom, vUv).rgb * 0.42;

          // aerial perspective: height fog plus a tint that pulls the far
          // ridges toward the sky, so distance reads as distance
          float rawDepth = texture2D(tDepth, vUv).x;
          if (rawDepth < 0.9995) {
            vec4 clip = vec4(vUv * 2.0 - 1.0, rawDepth * 2.0 - 1.0, 1.0);
            vec4 wp = uInvViewProj * clip;
            wp /= wp.w;
            float dist = length(wp.xyz - uCamPos);
            float hf = exp(-max(wp.y - 1.0, 0.0) / uFogHeight);
            float f = (1.0 - exp(-max(dist - 9.0, 0.0) * uFogDensity * (0.30 + 0.70 * hf))) * uFogMix;
            vec3 vdir = normalize(wp.xyz - uCamPos);
            vec3 fc = mix(uHorizon, uZenith, 0.42);
            fc += vec3(1.0, 0.66, 0.34) * pow(max(dot(vdir, normalize(uSunDir)), 0.0), 7.0) * 0.55;
            col = mix(col, fc, clamp(f, 0.0, 0.82));
          }
          float n = fract(sin(dot(vUv * 1024.0 + uTime * 60.0, vec2(12.9898, 78.233))) * 43758.5453);
          col += (n - 0.5) * uGrain;
          gl_FragColor = vec4(col, 1.0);
          #include <colorspace_fragment>
        }`,
      depthTest: false,
      depthWrite: false,
    });
  }

  private renderPass(mat: THREE.ShaderMaterial, target: THREE.WebGLRenderTarget | null) {
    this.fsQuad.material = mat;
    this.renderer.setRenderTarget(target);
    this.renderer.render(this.fsScene, this.fsCam);
  }

  /* -------------------------------------------------------------- timeline */
  private stateAt(t: number): FrameState {
    // the counter: 1700 down to 14 across act one, then 14 to 1
    const c1 = Math.round(lerp(HERO.candidates, HERO.survivors, easeInOut(smooth(0.35, T.touch, t))));
    const c2 = Math.round(lerp(HERO.survivors, 1, easeInOut(smooth(T.converge, T.slab + 0.5, t))));
    const candidates = t < T.converge ? c1 : c2;

    const phase: Phase = t < T.touch ? "searching" : t < T.slab + 0.6 ? "narrowing" : "locked";

    const callouts: CalloutFrame[] = [];
    if (t >= T.callouts) {
      for (const c of CALLOUTS) {
        const p = easeOut(smooth(c.at, c.at + 0.42, t));
        if (p <= 0) continue;
        callouts.push({ id: c.id, p, x: 0, y: 0 });
      }
    }

    return {
      t,
      phase,
      candidates: Math.max(candidates, 1) * (t < 0.2 ? 0 : 1),
      focus: 0,
      callouts,
      cue: smooth(T.settle + 0.2, T.settle + 0.8, t),
      strike: Math.exp(-Math.pow((t - T.crack) * 1.9, 2)),
      settled: t >= T.settle,
    };
  }

  private applyCamera(t: number) {
    let a = CAM[0], b = CAM[CAM.length - 1];
    for (let i = 0; i < CAM.length - 1; i++) {
      if (t >= CAM[i].t && t <= CAM[i + 1].t) { a = CAM[i]; b = CAM[i + 1]; break; }
    }
    if (t <= CAM[0].t) { a = b = CAM[0]; }
    if (t >= CAM[CAM.length - 1].t) { a = b = CAM[CAM.length - 1]; }
    const u = a === b ? 0 : easeInOut((t - a.t) / (b.t - a.t));

    const pos = new THREE.Vector3(lerp(a.pos[0], b.pos[0], u), lerp(a.pos[1], b.pos[1], u), lerp(a.pos[2], b.pos[2], u));
    const tgt = new THREE.Vector3(lerp(a.tgt[0], b.tgt[0], u), lerp(a.tgt[1], b.tgt[1], u) + this.originY, lerp(a.tgt[2], b.tgt[2], u));
    const fov = lerp(a.fov, b.fov, u);

    if (this.studio) {
      // macro: a longer lens, closer, and the set falls away behind the slab
      pos.sub(tgt).multiplyScalar(0.58).add(tgt);
      this.camera.fov = fov * 0.66;
    }

    // narrow screens: pull back along the view axis so the slab still fits
    const aspect = this.w / Math.max(this.h, 1);
    const push = aspect < 1.15 ? Math.min(2.05, 1.15 / Math.max(aspect, 0.4)) : 1;
    pos.sub(tgt).multiplyScalar(push).add(tgt);
    // a phone is tall and narrow: lift the subject clear of the headline band
    if (aspect < 0.9) tgt.y -= 1.7;

    // a breath of handheld, plus mouse parallax after the film ends
    const drift = 0.012 * Math.sin(t * 0.7) + 0.008 * Math.sin(t * 1.31 + 1.7);
    pos.x += drift + this.mouseSmooth.x * 0.6;
    pos.y += drift * 0.7 + this.mouseSmooth.y * 0.36 + this.originY;

    this.camera.fov = fov;
    this.camera.position.copy(pos);
    this.camera.lookAt(tgt);
    this.camera.updateProjectionMatrix();
    this.camera.updateMatrixWorld();

    return { pos, tgt };
  }

  /* ---------------------------------------------------------------- update */
  private updateFragments(t: number) {
    const m = new THREE.Matrix4();
    const q = new THREE.Quaternion();
    const e = new THREE.Euler();
    const v = new THREE.Vector3();
    const s = new THREE.Vector3();
    const touched = [false, false, false];

    for (const f of this.fragments) {
      const drift = 0.16;
      let x = f.x0 + Math.sin(t * 0.41 + f.phase) * drift * 1.6;
      let y = f.y0 + Math.sin(t * 0.33 + f.phase * 1.7) * drift;
      let z = f.z0 + Math.sin(t * 0.27 + f.phase * 0.6) * drift;
      let rotX = f.rx + t * f.spin * 0.6;
      let rotY = f.ry + t * f.spin * 0.9;
      let rotZ = f.rz + t * f.spin * 0.4;
      let scale = f.s0;

      if (f.survivor) {
        const cv = clamp01((t - (T.converge + f.idx * 0.045)) / 1.3);
        if (cv > 0) {
          const e2 = easeInOut(cv);
          x = lerp(x, f.tx, e2);
          y = lerp(y, f.ty, e2);
          z = lerp(z, f.tz, e2);
          rotX = lerp(rotX, 0, e2);
          rotY = lerp(rotY, 0, e2);
          rotZ = lerp(rotZ, 0, e2);
          scale = f.s0 * (1 - smooth(0.72, 1, cv));
        }
      } else {
        const ft = clamp01((t - (T.fall + f.delay * 0.55)) / 1.25);
        if (ft > 0) {
          const g = ft * ft;
          y -= g * 7.5;
          x += f.dx * g;
          z += f.dz * g;
          rotX += g * 2.4;
          rotZ += g * 1.6;
          scale = f.s0 * (1 - smooth(0.62, 1, ft));
        }
      }

      e.set(rotX, rotY, rotZ);
      q.setFromEuler(e);
      v.set(x, y, z);
      s.setScalar(Math.max(scale, 0.0001));
      m.compose(v, q, s);
      f.mesh.setMatrixAt(f.idx, m);
      touched[f.mesh === this.meshes[0] ? 0 : f.mesh === this.meshes[1] ? 1 : 2] = true;
    }
    for (let i = 0; i < 3; i++) if (touched[i]) this.meshes[i].instanceMatrix.needsUpdate = true;
  }

  private updateStage(t: number) {
    // probe
    const inU = easeInOut(smooth(T.probeIn, T.touch, t));
    this.probe.position.lerpVectors(STUDIO.apex, STUDIO.strike, inU);
    const glowI = smooth(T.probeIn, T.touch - 0.4, t) * (1 - 0.45 * smooth(T.settle, T.end, t));
    (this.probeGlow.material as THREE.MeshBasicMaterial).color.setRGB(0.79 * glowI, 0.97 * glowI, 0.36 * glowI);

    // pulse rings
    this.rings.forEach((ring, i) => {
      const start = T.touch + i * 0.22;
      const u = clamp01((t - start) / 1.5);
      const mat = ring.material as THREE.MeshBasicMaterial;
      ring.visible = u > 0 && u < 1;
      if (ring.visible) {
        const k = 1 + easeOut(u) * 2.6;
        ring.scale.setScalar(k);
        ring.position.y = this.probe.position.y - 0.2 + 0.02;
        mat.opacity = (1 - u) * (1 - u) * 0.32;
      }
    });

    // the strike: the room flashes once, then the fracture carries the light
    const hit = Math.exp(-Math.pow((t - T.crack) * 1.9, 2));
    const after = smooth(T.crack, T.crack + 0.35, t);
    const m = this.strike.material as THREE.MeshBasicMaterial;
    m.opacity = clamp01(hit * 1.0 + after * 0.12);
    this.strike.scale.setScalar(0.45 + hit * 2.6);
    const halo = this.anchors.get("minimised");
    void halo;

    // crack

  }

  private projectAnchors(state: FrameState) {
    const rect = { w: this.w, h: this.h };
    const v = new THREE.Vector3();
    for (const c of state.callouts) {
      const anchor = this.anchors.get(c.id);
      if (!anchor) continue;
      anchor.getWorldPosition(v);
      v.project(this.camera);
      c.x = (v.x * 0.5 + 0.5) * rect.w;
      c.y = (-v.y * 0.5 + 0.5) * rect.h;
    }
  }

  /* ---------------------------------------------------------------- public */
  resize() {
    const w = Math.max(1, this.canvas.clientWidth || this.canvas.parentElement?.clientWidth || 1);
    const h = Math.max(1, this.canvas.clientHeight || this.canvas.parentElement?.clientHeight || 1);
    this.dpr = Math.min(window.devicePixelRatio || 1, 2);
    if (w === this.w && h === this.h && this.rtScene) return;
    this.w = w;
    this.h = h;

    this.renderer.setPixelRatio(this.dpr);
    this.renderer.setSize(w, h, false);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();

    const bw = Math.floor(w * this.dpr), bh = Math.floor(h * this.dpr);
    this.disposeTargets();
    this.rtScene = new THREE.WebGLRenderTarget(bw, bh, {
      type: THREE.HalfFloatType,
      depthBuffer: true,
      samples: 4,
    });
    this.rtScene.depthTexture = new THREE.DepthTexture(bw, bh);
    this.rtScene.depthTexture.format = THREE.DepthFormat;
    this.rtScene.depthTexture.type = THREE.UnsignedIntType;
    this.rtDof = new THREE.WebGLRenderTarget(Math.floor(bw / 2), Math.floor(bh / 2), { type: THREE.HalfFloatType, depthBuffer: false });
    this.rtBloomA = new THREE.WebGLRenderTarget(Math.floor(bw / 4), Math.floor(bh / 4), { type: THREE.HalfFloatType, depthBuffer: false });
    this.rtBloomB = new THREE.WebGLRenderTarget(Math.floor(bw / 4), Math.floor(bh / 4), { type: THREE.HalfFloatType, depthBuffer: false });

    this.matDof.uniforms.tColor.value = this.rtScene.texture;
    this.matDof.uniforms.tDepth.value = this.rtScene.depthTexture;
    this.matDof.uniforms.uTexel.value.set(2 / bw, 2 / bh);
    this.matDof.uniforms.uMaxBlur.value = 4.5 * this.dpr;
    if (this.studio) this.matDof.uniforms.uAperture.value = 2.4;

    this.matBright.uniforms.tColor.value = this.rtScene.texture;
    this.matBlur.uniforms.uTexel.value.set(1 / (bw / 4), 1 / (bh / 4));

    this.matFinal.uniforms.tScene.value = this.rtScene.texture;
    this.matFinal.uniforms.tDof.value = this.rtDof.texture;
    this.matFinal.uniforms.tBloom.value = this.rtBloomA.texture;
    this.matFinal.uniforms.tDepth.value = this.rtScene.depthTexture;
    this.matFinal.uniforms.uTexel.value.set(1 / bw, 1 / bh);
  }

  private disposeTargets() {
    for (const rt of [this.rtScene, this.rtDof, this.rtBloomA, this.rtBloomB]) {
      if (!rt) continue;
      rt.depthTexture?.dispose();
      rt.dispose();
    }
  }

  private draw() {
    const t = this.time;
    this.updateStage(t);
    this.updateFragments(t);
    const { pos, tgt } = this.applyCamera(t);

    // focus: the slab at the end, the middle of the field at the start
    const rack = smooth(T.callouts, T.callouts + 1.4, t);
    const focusPoint = this.studio
      ? new THREE.Vector3(lerp(0.35, STUDIO.strike.x, rack), this.originY + lerp(0.95, 0.12, rack), lerp(0.35, STUDIO.strike.z, rack))
      : new THREE.Vector3(0, this.originY + lerp(2.2, 1.35, smooth(2, T.slab, t)), lerp(-3.0, 0, smooth(2, T.slab, t)));
    const focusDist = pos.distanceTo(focusPoint);
    const near = 0.1, far = 120;
    this.matDof.uniforms.uFocus.value = focusDist;
    this.matDof.uniforms.uNear.value = near;
    this.matDof.uniforms.uFar.value = far;
    this.matFinal.uniforms.uFocus.value = focusDist;
    this.matFinal.uniforms.uNear.value = near;
    this.matFinal.uniforms.uFar.value = far;
    this.matFinal.uniforms.uTime.value = t;

    const vp = new THREE.Matrix4().multiplyMatrices(this.camera.projectionMatrix, this.camera.matrixWorldInverse);
    this.matFinal.uniforms.uInvViewProj.value.copy(vp).invert();
    this.matFinal.uniforms.uCamPos.value.copy(this.camera.position);
    this.world?.update(t);

    this.renderer.setRenderTarget(this.rtScene);
    this.renderer.clear();
    this.renderer.render(this.scene, this.camera);

    this.renderPass(this.matDof, this.rtDof);
    this.renderPass(this.matBright, this.rtBloomA);
    this.matBlur.uniforms.tColor.value = this.rtBloomA.texture;
    this.matBlur.uniforms.uDir.value.set(1, 0);
    this.renderPass(this.matBlur, this.rtBloomB);
    this.matBlur.uniforms.tColor.value = this.rtBloomB.texture;
    this.matBlur.uniforms.uDir.value.set(0, 1);
    this.renderPass(this.matBlur, this.rtBloomA);

    this.renderPass(this.matFinal, null);

    const state = this.stateAt(t);
    state.focus = focusDist * 0.1;
    this.projectAnchors(state);
    this.hooks.onFrame?.(state);
    void tgt;
  }

  seek(t: number) {
    this.resize();
    this.time = t;
    this.draw();
  }

  start() {
    if (this.running || this.disposed) return;
    this.resize();
    this.running = true;
    const loop = (now: number) => {
      if (!this.running || this.disposed) return;
      if (!this.lastFrame) this.lastFrame = now;
      const dt = Math.min((now - this.lastFrame) / 1000, 0.1);
      this.lastFrame = now;
      if (this.time < T.end) this.time = Math.min(this.time + dt, T.end);
      this.mouseSmooth.lerp(this.mouse, 0.06);
      this.draw();
      this.raf = requestAnimationFrame(loop);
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
    this.mouse.set(nx, ny);
  }

  get prefersReduced() {
    return this.reduced;
  }

  showSettled() {
    this.reduced = true;
    this.seek(T.end);
  }

  dispose() {
    this.disposed = true;
    this.pause();
    this.disposeTargets();
    this.world?.dispose();
    this.scene.traverse((o) => {
      const m = o as THREE.Mesh;
      if (m.geometry) m.geometry.dispose();
      const mat = m.material as THREE.Material | THREE.Material[] | undefined;
      if (Array.isArray(mat)) mat.forEach((x) => x.dispose());
      else if (mat) mat.dispose();
    });
    this.scene.environment?.dispose();
    this.renderer.dispose();
  }
}
