import { useEffect, useRef } from "react";
import type { CSSProperties } from "react";

type SceneProps = {
  /** Desktop still for the scene. */
  src: string;
  /** Portrait still for phones. */
  mobileSrc?: string;
  /** What the scene shows, for screen readers. */
  alt: string;
  className?: string;
  /** object-position for the plate. */
  focus?: string;
  /** Where the moving subject sits inside the frame. */
  subject?: string;
  /** Colour of the light bloom that breathes over the scene. */
  glow?: string;
  motes?: boolean;
};

/**
 * A still plate brought to life: three copies of the frame at different depths
 * (far plate, near plate, subject) each drifting at its own rate, a breathing
 * light bloom, and a slow field of dust. Pointer movement pushes the layers
 * apart a few pixels so the scene reads as depth rather than a flat image.
 */
function Motes() {
  const ref = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const canvas = ref.current;
    if (!canvas) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    let w = 0;
    let h = 0;
    let raf = 0;

    const dots = Array.from({ length: 36 }, () => ({
      x: Math.random(),
      y: Math.random(),
      r: 0.5 + Math.random() * 1.7,
      vy: 0.00016 + Math.random() * 0.00052,
      vx: (Math.random() - 0.5) * 0.00014,
      a: 0.05 + Math.random() * 0.2,
      ph: Math.random() * Math.PI * 2,
    }));

    const resize = () => {
      const rect = canvas.getBoundingClientRect();
      w = rect.width;
      h = rect.height;
      canvas.width = Math.max(1, Math.round(w * dpr));
      canvas.height = Math.max(1, Math.round(h * dpr));
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    resize();
    const ro = new ResizeObserver(resize);
    ro.observe(canvas);

    const start = performance.now();
    const tick = (now: number) => {
      const t = (now - start) / 1000;
      ctx.clearRect(0, 0, w, h);
      ctx.fillStyle = "#eef3ff";
      for (const d of dots) {
        const y = (((d.y - t * d.vy) % 1) + 1) % 1;
        const x = (((d.x + Math.sin(t * 0.16 + d.ph) * 0.014 + t * d.vx) % 1) + 1) % 1;
        ctx.globalAlpha = d.a * (0.55 + 0.45 * Math.sin(t * 0.6 + d.ph));
        ctx.beginPath();
        ctx.arc(x * w, y * h, d.r, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.globalAlpha = 1;
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);

    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
    };
  }, []);

  return <canvas ref={ref} className="scene-motes" aria-hidden="true" />;
}

export default function Scene({
  src,
  mobileSrc,
  alt,
  className = "",
  focus = "center",
  subject = "50% 55%",
  glow = "rgba(255,110,170,.26)",
  motes = true,
}: SceneProps) {
  const ref = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;

    let queued = false;
    let tx = 0;
    let ty = 0;
    const apply = () => {
      queued = false;
      el.style.setProperty("--px", tx.toFixed(2));
      el.style.setProperty("--py", ty.toFixed(2));
    };
    const onMove = (e: PointerEvent) => {
      const r = el.getBoundingClientRect();
      if (r.bottom < -200 || r.top > window.innerHeight + 200) return;
      tx = ((e.clientX - r.left) / r.width - 0.5) * -26;
      ty = ((e.clientY - r.top) / r.height - 0.5) * -18;
      if (!queued) {
        queued = true;
        requestAnimationFrame(apply);
      }
    };
    const rest = () => {
      tx = 0;
      ty = 0;
      if (!queued) {
        queued = true;
        requestAnimationFrame(apply);
      }
    };

    window.addEventListener("pointermove", onMove, { passive: true });
    window.addEventListener("pointerleave", rest);
    return () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerleave", rest);
    };
  }, []);

  const plate = (cls: string, extra?: CSSProperties) => (
    <div className={`scene-layer ${cls}`} style={extra}>
      <picture>
        {mobileSrc ? <source media="(max-width: 639px)" srcSet={mobileSrc} /> : null}
        <img src={src} alt="" aria-hidden="true" decoding="async" style={{ objectPosition: focus }} />
      </picture>
    </div>
  );

  return (
    <div ref={ref} className={`scene ${className}`} role="img" aria-label={alt}>
      {plate("scene-far")}
      {plate("scene-near")}
      {plate("scene-subject", { "--subject": subject } as CSSProperties)}
      <div className="scene-glow" style={{ "--glow": glow } as CSSProperties} aria-hidden="true" />
      {motes ? <Motes /> : null}
    </div>
  );
}
