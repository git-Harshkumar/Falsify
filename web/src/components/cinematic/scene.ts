import * as THREE from "three";
import { CALLOUTS, HERO, type CalloutId } from "./data";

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
  { t: 0.0,  pos: [0.0, 1.7, 16.5],  tgt: [0, 0.5, -3.0], fov: 31 },
  { t: 5.5,  pos: [1.1, 0.85, 13.4], tgt: [0, 0.45, -1.6], fov: 31 },
  { t: 7.5,  pos: [0.5, 1.15, 10.6], tgt: [0, 0.75, -0.4], fov: 31 },
  { t: 9.9,  pos: [0.12, 0.32, 8.9], tgt: [0, -0.34, 0],  fov: 30.5 },
  { t: 12.4, pos: [-0.2, 0.24, 8.9], tgt: [0, -0.52, 0],  fov: 30 },
  { t: 16.6, pos: [-0.44, 0.36, 8.75], tgt: [0, -0.6, 0], fov: 30 },
];

const FRAGMENTS = 1700;
const SURVIVORS = 14;

/* ------------------------------------------------------------------ shards */
function shardGeometry(seed: number): THREE.BufferGeometry {
  let s = seed;
  const rnd = () => {
    s = (s * 16807) % 2147483647;
    return s / 2147483647;
  };
  const n = 5 + Math.floor(rnd() * 3);
  const shape = new THREE.Shape();
  for (let i = 0; i < n; i++) {
    const a = (i / n) * Math.PI * 2 + (rnd() - 0.5) * 0.55;
    const r = 0.55 + rnd() * 0.55;
    const x = Math.cos(a) * r;
    const y = Math.sin(a) * r * 0.9;
    if (i === 0) shape.moveTo(x, y);
    else shape.lineTo(x, y);
  }
  shape.closePath();
  const g = new THREE.ExtrudeGeometry(shape, {
    depth: 0.085,
    bevelEnabled: true,
    bevelThickness: 0.028,
    bevelSize: 0.028,
    bevelSegments: 1,
    curveSegments: 1,
  });
  g.center();
  return g;
}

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
  private slabMesh!: THREE.Mesh;
  private slabMat!: THREE.MeshPhysicalMaterial;
  private crackMat!: THREE.ShaderMaterial;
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
    });
    this.renderer.setClearColor(0x0a0b0d, 1);
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.22;

    this.camera = new THREE.PerspectiveCamera(32, 1, 0.1, 120);
    this.camera.position.set(0, 1.15, 12.8);

    this.scene.environment = this.buildEnvironment();
    this.scene.fog = new THREE.FogExp2(0x0a0b0d, 0.007);

    this.buildLights();
    this.buildFloor();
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

  /* ---------------------------------------------------------------- setup */
  private buildEnvironment(): THREE.Texture {
    const env = new THREE.Scene();
    const add = (
      w: number, h: number,
      pos: [number, number, number], rot: [number, number, number],
      rgb: [number, number, number],
    ) => {
      const m = new THREE.Mesh(
        new THREE.PlaneGeometry(w, h),
        new THREE.MeshBasicMaterial({ side: THREE.DoubleSide }),
      );
      m.material.color.setRGB(rgb[0], rgb[1], rgb[2], THREE.LinearSRGBColorSpace);
      m.position.set(pos[0], pos[1], pos[2]);
      m.rotation.set(rot[0], rot[1], rot[2]);
      env.add(m);
    };
    const room = new THREE.Mesh(
      new THREE.BoxGeometry(46, 30, 46),
      new THREE.MeshBasicMaterial({ color: 0x05060700 as unknown as number, side: THREE.BackSide }),
    );
    (room.material as THREE.MeshBasicMaterial).color.setRGB(0.012, 0.014, 0.016, THREE.LinearSRGBColorSpace);
    env.add(room);

    // a long cool key strip, upper left: this is what puts a bright edge on
    // every shard and tells you the parts are machined, not plastic
    add(0.55, 18, [-9, 2.5, -5], [0, Math.PI / 2.2, 0], [13, 13.8, 14.6]);
    // the single mint accent, right side and behind: the teal you see in the glass
    add(0.3, 13, [8.5, -0.5, -4], [0, -Math.PI / 2.4, 0], [0.7, 3.4, 2.5]);
    // soft top bounce so the upper bevels are not black
    add(12, 12, [0, 13, 0], [Math.PI / 2, 0, 0], [0.42, 0.46, 0.52]);
    // a dim back panel: something for the slab to refract
    add(22, 12, [0, 0.5, -22], [0, 0, 0], [0.16, 0.19, 0.2]);
    // low fill from camera left, barely there
    add(0.8, 10, [-7, -3, 7], [0, Math.PI / 3, 0], [0.5, 0.55, 0.6]);

    const pmrem = new THREE.PMREMGenerator(this.renderer);
    const tex = pmrem.fromScene(env, 0.015).texture;
    pmrem.dispose();
    env.traverse((o) => {
      const m = o as THREE.Mesh;
      if (m.geometry) m.geometry.dispose();
      const mat = m.material as THREE.Material | undefined;
      if (mat) mat.dispose();
    });
    return tex;
  }

  private buildLights() {
    const key = new THREE.DirectionalLight(0xdce6f5, 2.3);
    key.position.set(-6, 9, 7);
    this.scene.add(key);

    const mint = new THREE.DirectionalLight(0x74f2c4, 0.5);
    mint.position.set(8, 1.5, -7);
    this.scene.add(mint);

    const rim = new THREE.DirectionalLight(0xffffff, 0.85);
    rim.position.set(2, -4, -10);
    this.scene.add(rim);
  }

  private buildFloor() {
    const floor = new THREE.Mesh(
      new THREE.PlaneGeometry(220, 220),
      new THREE.MeshStandardMaterial({ color: 0x070809, roughness: 0.42, metalness: 0.0, envMapIntensity: 0.55 }),
    );
    floor.rotation.x = -Math.PI / 2;
    floor.position.y = -5.2;
    this.scene.add(floor);

    const wall = new THREE.Mesh(
      new THREE.PlaneGeometry(160, 90),
      new THREE.MeshStandardMaterial({ color: 0x0c0e11, roughness: 0.92, metalness: 0, envMapIntensity: 0.5 }),
    );
    wall.position.set(0, 6, -30);
    this.scene.add(wall);
  }

  private glassRim(mat: THREE.MeshPhysicalMaterial, strength: number, tint: THREE.Color) {
    mat.onBeforeCompile = (shader) => {
      shader.uniforms.uRim = { value: strength };
      shader.uniforms.uRimTint = { value: tint };
      shader.fragmentShader = shader.fragmentShader
        .replace("void main() {", "uniform float uRim;\nuniform vec3 uRimTint;\nvoid main() {")
        .replace(
          "#include <opaque_fragment>",
          `float fres = pow(1.0 - clamp(abs(dot(normalize(normal), normalize(vViewPosition))), 0.0, 1.0), 2.4);
           totalEmissiveRadiance += uRimTint * fres * uRim;
           #include <opaque_fragment>`,
        );
    };
    mat.customProgramCacheKey = () => "glassrim" + strength.toFixed(3);
  }

  private buildFragments() {
    const geos = [shardGeometry(7), shardGeometry(23), shardGeometry(91)];
    const tints = [new THREE.Color(0x9ff2d4), new THREE.Color(0x7fe8d8), new THREE.Color(0xbdf7e6)];
    const mats = geos.map((_, i) => {
      const m = new THREE.MeshPhysicalMaterial({
        color: new THREE.Color(0x24352f),
        emissive: new THREE.Color(0x07100e),
        emissiveIntensity: 0.8,
        roughness: 0.075,
        metalness: 0.15,
        clearcoat: 1,
        clearcoatRoughness: 0.05,
        envMapIntensity: 3.1,
        flatShading: false,
      });
      this.glassRim(m, 1.35, tints[i]);
      return m;
    });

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
      if (survivor) {
        const a = hash(i * 3.1) * Math.PI * 2;
        const r = 1.1 + hash(i * 7.7) * 2.6;
        x0 = Math.cos(a) * r * 1.25;
        y0 = Math.sin(a) * r * 0.75;
        z0 = -1.6 + hash(i * 11.3) * 3.4;
      } else {
        x0 = (hash(i * 1.7) * 2 - 1) * 17;
        y0 = (hash(i * 2.9) * 2 - 1) * 10.5;
        z0 = -26 + hash(i * 4.3) * 31;
        // keep the stage clear: the field thins out where the slab lands
        const r = Math.hypot(x0 * 0.62, y0, z0 * 0.34);
        if (r < 4.6) {
          const k = 4.6 / Math.max(r, 0.001);
          x0 *= k;
          y0 *= k;
          z0 *= k;
        }
      }
      const g = i % 3;
      const idx = counts[g]++;
      const f: Fragment = {
        mesh: this.meshes[g],
        idx,
        x0, y0, z0,
        s0: survivor ? 0.30 + hash(i * 5.5) * 0.16 : 0.075 + Math.pow(hash(i * 5.5), 2.5) * 0.62,
        rx: hash(i * 6.1) * Math.PI,
        ry: hash(i * 8.3) * Math.PI,
        rz: hash(i * 9.7) * Math.PI,
        spin: (hash(i * 12.1) - 0.5) * 0.5,
        phase: hash(i * 13.9) * Math.PI * 2,
        delay: 0.25 + hash(i * 15.1) * 1.15,
        dx: (hash(i * 17.3) - 0.5) * 3.2,
        dz: (hash(i * 19.1) - 0.5) * 2.2,
        survivor,
        tx: survivor ? (hash(i * 21.7) * 2 - 1) * 1.45 : 0,
        ty: survivor ? (hash(i * 23.3) * 2 - 1) * 0.85 : 0,
        tz: 0.14,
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
    this.slab.rotation.set(0.045, -0.16, 0);
    this.slab.position.set(0, 0, 0);
    this.scene.add(this.slab);

    const shape = new THREE.Shape();
    const w = 3.3, h = 1.95, r = 0.055;
    shape.moveTo(-w / 2 + r, -h / 2);
    shape.lineTo(w / 2 - r, -h / 2);
    shape.quadraticCurveTo(w / 2, -h / 2, w / 2, -h / 2 + r);
    shape.lineTo(w / 2, h / 2 - r);
    shape.quadraticCurveTo(w / 2, h / 2, w / 2 - r, h / 2);
    shape.lineTo(-w / 2 + r, h / 2);
    shape.quadraticCurveTo(-w / 2, h / 2, -w / 2, h / 2 - r);
    shape.lineTo(-w / 2, -h / 2 + r);
    shape.quadraticCurveTo(-w / 2, -h / 2, -w / 2 + r, -h / 2);
    const geo = new THREE.ExtrudeGeometry(shape, {
      depth: 0.14,
      bevelEnabled: true,
      bevelThickness: 0.01,
      bevelSize: 0.01,
      bevelSegments: 1,
      curveSegments: 4,
    });
    geo.center();

    this.slabMat = new THREE.MeshPhysicalMaterial({
      color: new THREE.Color(0xffffff),
      roughness: 0.03,
      metalness: 0,
      transmission: 1,
      thickness: 0.18,
      ior: 1.52,
      attenuationColor: new THREE.Color(0xbfeee0),
      attenuationDistance: 9,
      clearcoat: 1,
      clearcoatRoughness: 0.02,
      specularIntensity: 1,
      envMapIntensity: 2.0,
      transparent: true,
      opacity: 0,
    });
    this.slabMesh = new THREE.Mesh(geo, this.slabMat);
    this.slab.add(this.slabMesh);

    // a machined edge: the form has to read even where the glass is clear
    const edge = new THREE.LineSegments(
      new THREE.EdgesGeometry(geo, 24),
      new THREE.LineBasicMaterial({ color: 0xa9f2dc, transparent: true, opacity: 0.0 }),
    );
    edge.name = "edge";
    this.slab.add(edge);

    // the code, etched into the slab as a faint glowing layer
    const tex = this.codeTexture();
    const etch = new THREE.Mesh(
      new THREE.PlaneGeometry(3.34, 1.92),
      new THREE.MeshBasicMaterial({
        map: tex,
        transparent: true,
        depthWrite: false,
        depthTest: false,
        opacity: 0,
      }),
    );
    etch.position.z = 0.076;
    etch.renderOrder = 6;
    etch.name = "etch";
    this.slab.add(etch);

    // the hairline
    const { geo: crackGeo, length } = this.crackGeometry();
    this.crackMat = new THREE.ShaderMaterial({
      uniforms: {
        uProgress: { value: 0 },
        uLength: { value: length },
        uColor: { value: new THREE.Color(0xffffff) },
        uHot: { value: new THREE.Color(0xc9f75d) },
      },
      vertexShader: `
        attribute float arc;
        attribute float across;
        varying float vArc; varying float vAcross;
        void main(){
          vArc = arc; vAcross = across;
          gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        }`,
      fragmentShader: `
        uniform float uProgress; uniform float uLength;
        uniform vec3 uColor; uniform vec3 uHot;
        varying float vArc; varying float vAcross;
        void main(){
          float head = uProgress * uLength;
          float d = head - vArc;
          float drawn = smoothstep(-0.015, 0.05, d);
          if (drawn <= 0.001) discard;
          float edge = 1.0 - smoothstep(0.2, 0.62, abs(vAcross - 0.5) * 2.0);
          float hot = exp(-max(d, 0.0) * 9.0);
          vec3 col = mix(uColor, uHot, hot);
          float a = drawn * edge * (0.85 + hot * 0.15);
          gl_FragColor = vec4(col, a);
        }`,
      transparent: true,
      depthWrite: false,
      side: THREE.DoubleSide,
    });
    const crack = new THREE.Mesh(crackGeo, this.crackMat);
    crack.position.z = 0.08;
    this.slab.add(crack);

    // anchors, in slab space
    const mk = (id: CalloutId, x: number, y: number, z = 0.09) => {
      const o = new THREE.Object3D();
      o.position.set(x, y, z);
      this.slab.add(o);
      this.anchors.set(id, o);
    };
    mk("input", -1.62, 0.86);
    mk("diff", 0.5, 0.12, 0.1);
    mk("expected", 1.72, 0.7);
    mk("verdict", -1.2, -0.86);
    const probeAnchor = new THREE.Object3D();
    this.probeTip.add(probeAnchor);
    this.anchors.set("minimised", probeAnchor);

    this.slab.visible = false;
    (this.slab.children.find((c) => c.name === "etch") as THREE.Mesh).visible = false;
  }

  private crackGeometry(): { geo: THREE.BufferGeometry; length: number } {
    const pts: THREE.Vector2[] = [];
    const n = 11;
    let x = -1.55, y = 0.92;
    const ex = 1.32, ey = -0.88;
    for (let i = 0; i <= n; i++) {
      const u = i / n;
      const px = lerp(x, ex, u);
      const py = lerp(y, ey, u);
      const jitter = i === 0 || i === n ? 0 : (hash(i * 3.7) - 0.5) * 0.16;
      const nx = -(ey - y), ny = ex - x;
      const len = Math.hypot(nx, ny);
      pts.push(new THREE.Vector2(px + (nx / len) * jitter, py + (ny / len) * jitter));
    }
    const positions: number[] = [];
    const arcs: number[] = [];
    const across: number[] = [];
    let arc = 0;
    const width = 0.0075;
    for (let i = 0; i < pts.length; i++) {
      const p = pts[i];
      const prev = pts[Math.max(0, i - 1)];
      const next = pts[Math.min(pts.length - 1, i + 1)];
      const tx = next.x - prev.x, ty = next.y - prev.y;
      const tl = Math.hypot(tx, ty) || 1;
      const nx = -ty / tl, ny = tx / tl;
      if (i > 0) arc += p.distanceTo(pts[i - 1]);
      const w = width * (1 - 0.45 * (i / pts.length));
      positions.push(p.x + nx * w, p.y + ny * w, 0);
      positions.push(p.x - nx * w, p.y - ny * w, 0);
      arcs.push(arc, arc);
      across.push(0, 1);
    }
    const idx: number[] = [];
    for (let i = 0; i < pts.length - 1; i++) {
      const a = i * 2;
      idx.push(a, a + 1, a + 2, a + 1, a + 3, a + 2);
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
    geo.setAttribute("arc", new THREE.Float32BufferAttribute(arcs, 1));
    geo.setAttribute("across", new THREE.Float32BufferAttribute(across, 1));
    geo.setIndex(idx);
    return { geo, length: arc };
  }

  private codeTexture(): THREE.Texture {
    const c = document.createElement("canvas");
    c.width = 1024;
    c.height = 588;
    const g = c.getContext("2d")!;
    g.clearRect(0, 0, c.width, c.height);
    const lines = [
      "class Solution {",
      "  string kthDistinct(vector<string>& a, int k) {",
      "    map<string,int> c;",
      "    for (auto& s : a) c[s]++;",
      "    for (auto& s : a)",
      "      if (c[s] == 1 && --k == 0) return s;",
      '    return "";',
      "  }",
      "};",
    ];
    g.font = "500 34px ui-monospace, Menlo, Consolas, monospace";
    g.textBaseline = "top";
    const pad = 44;
    lines.forEach((line, i) => {
      const y = pad + i * 58;
      g.fillStyle = i === 5 ? "rgba(201,247,93,0.95)" : "rgba(214,250,240,0.66)";
      g.fillText(line, pad, y);
    });
    g.fillStyle = "rgba(140,200,180,0.35)";
    g.font = "500 22px ui-monospace, Menlo, Consolas, monospace";
    g.fillText("// no main() in the file - wrapper generated", pad, c.height - 62);
    const tex = new THREE.CanvasTexture(c);
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.anisotropy = 4;
    tex.needsUpdate = true;
    return tex;
  }

  private buildProbe() {
    const metal = new THREE.MeshStandardMaterial({
      color: 0x161a1e,
      roughness: 0.28,
      metalness: 0.92,
      envMapIntensity: 1.1,
    });
    const shaft = new THREE.Mesh(new THREE.CylinderGeometry(0.035, 0.035, 13, 24), metal);
    shaft.position.y = 6.5;
    this.probe.add(shaft);

    const collar = new THREE.Mesh(new THREE.CylinderGeometry(0.085, 0.085, 0.34, 28), metal);
    collar.position.y = 0.22;
    this.probe.add(collar);

    const tip = new THREE.Mesh(new THREE.ConeGeometry(0.055, 0.3, 24), metal);
    tip.position.y = -0.05;
    tip.rotation.x = Math.PI;
    this.probe.add(tip);

    this.probeGlow = new THREE.Mesh(
      new THREE.SphereGeometry(0.032, 16, 12),
      new THREE.MeshBasicMaterial({ color: 0xc9f75d }),
    );
    this.probeGlow.position.y = -0.19;
    this.probe.add(this.probeGlow);

    const band = new THREE.Mesh(
      new THREE.CylinderGeometry(0.038, 0.038, 0.03, 20),
      new THREE.MeshBasicMaterial({ color: 0x8ef2cc }),
    );
    band.position.y = 1.1;
    this.probe.add(band);

    this.probeTip.position.y = -0.2;
    this.probe.add(this.probeTip);

    this.probe.position.set(0, 13, 0.1);
    this.scene.add(this.probe);

    for (let i = 0; i < 2; i++) {
      const ring = new THREE.Mesh(
        new THREE.RingGeometry(0.4, 0.404, 96),
        new THREE.MeshBasicMaterial({
          color: 0x9ff2d4,
          transparent: true,
          opacity: 0,
          side: THREE.DoubleSide,
          depthWrite: false,
        }),
      );
      ring.rotation.x = -Math.PI / 2;
      ring.position.set(0, 0.1, 0);
      this.rings.push(ring);
      this.scene.add(ring);
    }
  }

  /* ---------------------------------------------------------------- post */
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
        uAperture: { value: 1.05 },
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
        uGrain: { value: 0.016 },
        uFocus: { value: 10 },
        uAperture: { value: 1.05 },
        uNear: { value: 0.1 },
        uFar: { value: 120 },
        tDepth: { value: null },
        uExposure: { value: 1.0 },
      },
      vertexShader: this.quadVertex,
      fragmentShader: `
        precision highp float;
        uniform sampler2D tScene; uniform sampler2D tDof; uniform sampler2D tBloom; uniform sampler2D tDepth;
        uniform vec2 uTexel; uniform float uTime; uniform float uGrain;
        uniform float uNear; uniform float uFar; uniform float uFocus; uniform float uAperture;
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
          col += texture2D(tBloom, vUv).rgb * 0.4;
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
    const tgt = new THREE.Vector3(lerp(a.tgt[0], b.tgt[0], u), lerp(a.tgt[1], b.tgt[1], u), lerp(a.tgt[2], b.tgt[2], u));
    const fov = lerp(a.fov, b.fov, u);

    // narrow screens: pull back along the view axis so the slab still fits
    const aspect = this.w / Math.max(this.h, 1);
    const push = aspect < 1.15 ? Math.min(2.05, 1.15 / Math.max(aspect, 0.4)) : 1;
    pos.sub(tgt).multiplyScalar(push).add(tgt);
    // a phone is tall and narrow: lift the subject clear of the headline band
    if (aspect < 0.9) tgt.y -= 1.7;

    // a breath of handheld, plus mouse parallax after the film ends
    const drift = 0.012 * Math.sin(t * 0.7) + 0.008 * Math.sin(t * 1.31 + 1.7);
    pos.x += drift + this.mouseSmooth.x * 0.5;
    pos.y += drift * 0.7 + this.mouseSmooth.y * 0.32;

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
    this.probe.position.y = lerp(13.2, 1.62, inU);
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

    // slab
    const slabU = smooth(T.slab, T.slab + 0.85, t);
    this.slab.visible = slabU > 0.001;
    if (this.slab.visible) {
      const sy = 0.06 + easeOut(slabU) * 0.94;
      this.slab.scale.set(0.92 + 0.08 * easeOut(slabU), sy, 1);
      this.slabMat.opacity = Math.min(1, slabU * 1.6);
      const flash = Math.exp(-Math.pow((t - T.slab - 0.5) * 3.2, 2));
      this.slabMat.emissive = new THREE.Color(0x1d8f74);
      this.slabMat.emissiveIntensity = 0.02 + flash * 0.22;
      const etch = this.slab.children.find((c) => c.name === "etch") as THREE.Mesh | undefined;
      if (etch) {
        etch.visible = slabU > 0.3;
        (etch.material as THREE.MeshBasicMaterial).opacity = smooth(0.3, 1, slabU) * 0.92;
      }
      const edge = this.slab.children.find((c) => c.name === "edge") as THREE.LineSegments | undefined;
      if (edge) {
        (edge.material as THREE.LineBasicMaterial).opacity = smooth(0.15, 0.9, slabU) * 0.5;
      }
    }

    // crack
    const crackU = clamp01((t - T.crack) / 0.95);
    this.crackMat.uniforms.uProgress.value = easeOut(crackU) * 1.02;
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
    this.matDof.uniforms.uMaxBlur.value = 9 * this.dpr;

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
    const focusPoint = new THREE.Vector3(0, lerp(0.4, 0.18, smooth(2, T.slab, t)), lerp(-2.0, 0, smooth(2, T.slab, t)));
    const focusDist = pos.distanceTo(focusPoint);
    const near = 0.1, far = 120;
    this.matDof.uniforms.uFocus.value = focusDist;
    this.matDof.uniforms.uNear.value = near;
    this.matDof.uniforms.uFar.value = far;
    this.matFinal.uniforms.uFocus.value = focusDist;
    this.matFinal.uniforms.uNear.value = near;
    this.matFinal.uniforms.uFar.value = far;
    this.matFinal.uniforms.uTime.value = t;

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
