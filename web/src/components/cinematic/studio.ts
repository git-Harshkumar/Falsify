import * as THREE from "three";
export interface World {
  terrain: THREE.Mesh;
  group: THREE.Group;
  sun: THREE.DirectionalLight;
  sky: THREE.Mesh;
  heightAt: (x: number, z: number) => number;
  update: (t: number) => void;
  dispose: () => void;
  reflectRoot?: THREE.Group;
}

/* Variant B: the same slab, the same film, on a dark studio stage. A macro
   product film rather than a landscape: one warm key, a falloff floor, dust in
   the beam, a shallow lens. Everything world-agnostic is shared with the
   valley build (materials, imperfections, post chain, callouts). */

export const STUDIO = {
  slabY: 0.60,
  keyDir: new THREE.Vector3(-0.55, 0.78, 0.34).normalize(),
  floorY: 0,
  motes: 420,
  // where the light lands, and where the beam comes from: one axis, shared by
  // the cone, the dust and the strike
  strike: new THREE.Vector3(0.78, 0, -0.35),
  apex: new THREE.Vector3(1.32, 4.85, 1.05),
  topR: 0.028,
  botR: 0.115,
};

const smoothstep01 = (x: number) => {
  const v = Math.max(0, Math.min(1, x));
  return v * v * (3 - 2 * v);
};

function moteTexture(): THREE.Texture {
  const c = document.createElement("canvas");
  c.width = c.height = 64;
  const g = c.getContext("2d")!;
  const grd = g.createRadialGradient(32, 32, 0, 32, 32, 32);
  grd.addColorStop(0, "rgba(255,246,232,1)");
  grd.addColorStop(0.34, "rgba(255,238,214,0.85)");
  grd.addColorStop(0.5, "rgba(255,232,200,0)");
  grd.addColorStop(1, "rgba(255,232,200,0)");
  g.fillStyle = grd;
  g.fillRect(0, 0, 64, 64);
  return new THREE.CanvasTexture(c);
}

export async function buildStudio(renderer: THREE.WebGLRenderer, scene: THREE.Scene): Promise<World> {
  const group = new THREE.Group();
  scene.add(group);

  /* ---- the stage: a dark floor that falls off into nothing */
  const floorGeo = new THREE.CircleGeometry(60, 96);
  floorGeo.rotateX(-Math.PI / 2);
  {
    const p = floorGeo.attributes.position as THREE.BufferAttribute;
    const col = new Float32Array(p.count * 3);
    for (let i = 0; i < p.count; i++) {
      const d = Math.hypot(p.getX(i), p.getZ(i)) / 60;
      const k = Math.max(0, 1 - d * 1.15);
      const v = 0.15 * k * k + 0.005;
      col[i * 3] = v * 1.06;
      col[i * 3 + 1] = v;
      col[i * 3 + 2] = v * 0.94;
    }
    floorGeo.setAttribute("color", new THREE.BufferAttribute(col, 3));
  }
  const floor = new THREE.Mesh(
    floorGeo,
    new THREE.MeshBasicMaterial({
      color: 0x010102,
      transparent: true,
      opacity: 1.0,
    }),
  );
  floor.receiveShadow = false;
  floor.name = "stage";
  group.add(floor);

  // a curved backdrop, so there is no visible edge or horizon line
  const backdrop = new THREE.Mesh(
    new THREE.CylinderGeometry(58, 58, 60, 64, 1, true),
    new THREE.MeshBasicMaterial({ color: 0x07080b, side: THREE.BackSide }),
  );
  backdrop.position.y = 24;
  group.add(backdrop);

  /* ---- environment: a dark room with one bright soft panel and a cool edge */
  const envScene = new THREE.Scene();
  const room = new THREE.Mesh(
    new THREE.BoxGeometry(40, 26, 40),
    new THREE.MeshBasicMaterial({ color: 0x05060a, side: THREE.BackSide }),
  );
  (room.material as THREE.MeshBasicMaterial).color.setRGB(0.01, 0.012, 0.015, THREE.LinearSRGBColorSpace);
  envScene.add(room);
  const panel = (w: number, h: number, pos: [number, number, number], rot: [number, number, number], rgb: [number, number, number]) => {
    const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ side: THREE.DoubleSide }));
    m.material.color.setRGB(rgb[0], rgb[1], rgb[2], THREE.LinearSRGBColorSpace);
    m.position.set(pos[0], pos[1], pos[2]);
    m.rotation.set(rot[0], rot[1], rot[2]);
    envScene.add(m);
  };
  panel(9, 6, [-7, 5, 6], [0, Math.PI / 2.6, 0], [7.0, 6.1, 4.6]); // warm key panel
  panel(0.9, 14, [-11, 3, -1], [0, Math.PI / 2, 0], [16.0, 17.0, 17.5]); // hard strip, left
  panel(0.7, 12, [9, 4, 3], [0, -Math.PI / 2.1, 0], [9.0, 10.0, 11.0]); // hard strip, right
  panel(12, 1.1, [0, 12, 2], [Math.PI / 2.4, 0, 0], [11.0, 11.4, 11.8]); // white overhead
  panel(7, 5, [1, 3, 13], [0, Math.PI, 0], [3.2, 2.9, 2.4]); // bounce card behind the camera
  panel(1.2, 12, [8, 1, -4], [0, -Math.PI / 2.2, 0], [0.5, 0.9, 1.4]); // cool rim strip
  panel(14, 4, [0, 10, 0], [Math.PI / 2, 0, 0], [0.10, 0.11, 0.13]); // faint top
  const pmrem = new THREE.PMREMGenerator(renderer);
  const envTex = pmrem.fromScene(envScene, 0.03).texture;
  pmrem.dispose();
  envScene.traverse((o) => {
    const m = o as THREE.Mesh;
    m.geometry?.dispose();
    (m.material as THREE.Material | undefined)?.dispose();
  });
  scene.environment = envTex;

  const poolTex = (() => {
    const c = document.createElement("canvas");
    c.width = c.height = 256;
    const g = c.getContext("2d")!;
    const r = g.createRadialGradient(128, 128, 0, 128, 128, 128);
    r.addColorStop(0, "rgba(255,216,172,0.92)");
    r.addColorStop(0.10, "rgba(255,206,158,0.46)");
    r.addColorStop(0.24, "rgba(255,198,148,0.13)");
    r.addColorStop(0.42, "rgba(255,190,140,0)");
    r.addColorStop(1, "rgba(255,190,140,0)");
    g.fillStyle = r;
    g.fillRect(0, 0, 256, 256);
    return new THREE.CanvasTexture(c);
  })();
  const floorPool = new THREE.Mesh(
    new THREE.PlaneGeometry(3.2, 3.2),
    new THREE.MeshBasicMaterial({ map: poolTex, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, opacity: 0.75 }),
  );
  floorPool.rotation.x = -Math.PI / 2;
  floorPool.position.set(STUDIO.strike.x, 0.004, STUDIO.strike.z);
  group.add(floorPool);

  /* ---- light: one warm key with a long shadow, one cool rim, a whisper of fill */
  const key = new THREE.DirectionalLight(0xffcf9c, 3.6);
  key.position.copy(STUDIO.keyDir).multiplyScalar(30);
  key.castShadow = true;
  key.shadow.mapSize.set(2048, 2048);
  key.shadow.camera.near = 1;
  key.shadow.camera.far = 90;
  key.shadow.camera.left = -9;
  key.shadow.camera.right = 9;
  key.shadow.camera.top = 9;
  key.shadow.camera.bottom = -9;
  key.shadow.bias = -0.0006;
  key.shadow.normalBias = 0.02;
  scene.add(key, key.target);

  const rim = new THREE.DirectionalLight(0x9dc6ff, 1.1);
  rim.position.set(0.7, 0.35, -0.9).multiplyScalar(26);
  scene.add(rim);
  scene.add(new THREE.HemisphereLight(0x33405a, 0x120e0a, 0.22));

  /* ---- dust motes drifting in the key (the beam itself is drawn by the
     light pool on the floor, not by a big additive cone over the lens) */
  const moteCount = STUDIO.motes;
  const motePos = new Float32Array(moteCount * 3);
  const moteSeed = new Float32Array(moteCount);
  for (let i = 0; i < moteCount; i++) {
    // the dust only exists inside the beam, so the shaft is the only thing
    // that carries particles: that is what makes it read as air
    const u = Math.pow(Math.random(), 0.9);
    const a = Math.random() * Math.PI * 2;
    const rad = (STUDIO.topR + (STUDIO.botR - STUDIO.topR) * u) * Math.sqrt(Math.random()) * 0.92;
    const p = new THREE.Vector3().lerpVectors(STUDIO.apex, STUDIO.strike, u);
    motePos[i * 3] = p.x + Math.cos(a) * rad;
    motePos[i * 3 + 1] = p.y;
    motePos[i * 3 + 2] = p.z + Math.sin(a) * rad;
    moteSeed[i] = Math.random();
  }
  const moteGeo = new THREE.BufferGeometry();
  moteGeo.setAttribute("position", new THREE.BufferAttribute(motePos, 3));
  moteGeo.setAttribute("aSeed", new THREE.BufferAttribute(moteSeed, 1));
  const motes = new THREE.Points(
    moteGeo,
    new THREE.ShaderMaterial({
      uniforms: {
        uTime: { value: 0 },
        uTex: { value: moteTexture() },
        uPixelRatio: { value: Math.min(window.devicePixelRatio || 1, 2) },
      },
      vertexShader: `
        attribute float aSeed;
        uniform float uTime; uniform float uPixelRatio;
        varying float vFade;
        void main(){
          vec3 p = position;
          p.y += sin(uTime * 0.22 + aSeed * 6.283) * 0.55 + mod(uTime * 0.06 + aSeed, 1.0) * 0.4;
          p.x += sin(uTime * 0.13 + aSeed * 12.0) * 0.45;
          p.z += cos(uTime * 0.11 + aSeed * 9.0) * 0.45;
          vec4 mv = modelViewMatrix * vec4(p, 1.0);
          float d = -mv.z;
          vFade = smoothstep(0.8, 2.4, d) * smoothstep(20.0, 7.0, d) * (0.30 + 0.70 * aSeed);
          gl_PointSize = clamp((0.7 + aSeed * 0.9) * uPixelRatio * (2.2 / max(d, 1.0)), 1.0, 1.7 * uPixelRatio);
          gl_Position = projectionMatrix * mv;
        }`,
      fragmentShader: `
        uniform sampler2D uTex; varying float vFade;
        void main(){
          vec4 t = texture2D(uTex, gl_PointCoord);
          gl_FragColor = vec4(t.rgb, t.a * vFade * 0.55);
        }`,
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    }),
  );
  motes.frustumCulled = false;
  group.add(motes);

  /* ---- the beam. One frustum along the key axis, with a soft edge that
     still has an edge: the silhouette fades over a few degrees rather than
     vanishing, which is what a shaft of light in a hazy room looks like. */
  const axis = new THREE.Vector3().subVectors(STUDIO.strike, STUDIO.apex);
  const beamLen = axis.length();
  const beamMat = new THREE.ShaderMaterial({
    uniforms: {
      uColor: { value: new THREE.Color(0xfff3e4) },
      uRim: { value: new THREE.Color(0xffab63) },
      uIntensity: { value: 0.34 },
      uTime: { value: 0 },
    },
    vertexShader: `
      varying vec3 vN; varying vec3 vV; varying float vY;
      void main(){
        vec4 mv = modelViewMatrix * vec4(position, 1.0);
        vN = normalize(normalMatrix * normal);
        vV = normalize(-mv.xyz);
        vY = uv.y;
        gl_Position = projectionMatrix * mv;
      }`,
    fragmentShader: `
      uniform vec3 uColor; uniform vec3 uRim; uniform float uIntensity; uniform float uTime;
      varying vec3 vN; varying vec3 vV; varying float vY;
      void main(){
        float t = abs(dot(normalize(vN), normalize(vV)));
        // the edges of the shaft are where the light reads; the middle carries
        // just enough haze to hold the volume together
        // the shaft is brightest through the middle of its cross-section and
        // dissolves at the silhouette, which is what haze in a beam does
        float body = smoothstep(0.16, 0.34, t);
        // a slow vertical drift in the haze so it is never dead still
        float wob = 0.94 + 0.06 * sin(vY * 9.0 + uTime * 0.7);
        float fall = smoothstep(0.0, 0.05, vY) * smoothstep(1.0, 0.80, vY);
        vec3 col = mix(uRim, uColor, smoothstep(0.30, 0.95, t));
        gl_FragColor = vec4(col * uIntensity * body * fall * wob, 1.0);
      }`,
    transparent: true,
    depthWrite: false,
    side: THREE.DoubleSide,
    blending: THREE.AdditiveBlending,
  });
  const beam = new THREE.Mesh(new THREE.CylinderGeometry(STUDIO.topR, STUDIO.botR, beamLen, 64, 1, true), beamMat);
  beam.position.copy(new THREE.Vector3().lerpVectors(STUDIO.apex, STUDIO.strike, 0.5));
  beam.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), axis.clone().normalize().negate());
  group.add(beam);


  // a wider, fainter sheath so the beam has a halo in the air around it
  const sheathMat = beamMat.clone();
  sheathMat.uniforms.uIntensity.value = 0.0035;
  sheathMat.uniforms.uColor.value = new THREE.Color(0xffc891);
  sheathMat.uniforms.uRim.value = new THREE.Color(0xff9a52);
  const sheath = new THREE.Mesh(new THREE.CylinderGeometry(STUDIO.topR * 1.8, STUDIO.botR * 1.28, beamLen * 1.02, 48, 1, true), sheathMat);
  sheath.position.copy(beam.position);
  sheath.quaternion.copy(beam.quaternion);
  group.add(sheath);


  /* ---- the sky is a dark room here: no horizon, nothing to fog toward */
  const sky = new THREE.Mesh(
    new THREE.SphereGeometry(120, 24, 16),
    new THREE.MeshBasicMaterial({ color: 0x07080a, side: THREE.BackSide }),
  );
  scene.add(sky);

  const update = (t: number) => {
    (motes.material as THREE.ShaderMaterial).uniforms.uTime.value = t;
    beamMat.uniforms.uTime.value = t;
    sheathMat.uniforms.uTime.value = t;
    // the room settles: once the light has landed, the shaft recedes so the
    // information layer sits on black instead of on top of a lit column
    const settle = 1 - 0.72 * smoothstep01((t - 10.4) / 2.6);
    // one flash when the light lands, then the room settles
    const flash = Math.exp(-Math.pow((t - 10.0) * 2.2, 2));
    beamMat.uniforms.uIntensity.value = 0.34 * settle * (1 + flash * 1.9);
    sheathMat.uniforms.uIntensity.value = 0.016 * settle * (1 + flash * 0.8);
    (floorPool.material as THREE.MeshBasicMaterial).opacity = Math.min(1, 0.75 * (0.62 + 0.38 * settle) + flash * 0.65);
  };

  const dispose = () => {
    group.traverse((o) => {
      const m = o as THREE.Mesh;
      m.geometry?.dispose();
      const mat = m.material as THREE.Material | THREE.Material[] | undefined;
      if (Array.isArray(mat)) mat.forEach((x) => x.dispose());
      else mat?.dispose();
    });
    sky.geometry.dispose();
    (sky.material as THREE.Material).dispose();
    envTex.dispose();
  };

  /* ---- the floor takes a reflection: the object's bright parts, mirrored,
     which is what actually reads on a polished black stage */
  const reflectRoot = new THREE.Group();
  reflectRoot.name = "reflection";
  group.add(reflectRoot);

  return {
    terrain: floor,
    group,
    sun: key,
    sky,
    heightAt: () => STUDIO.floorY,
    update,
    dispose,
    reflectRoot,
  } as World & { reflectRoot: THREE.Group };
}
