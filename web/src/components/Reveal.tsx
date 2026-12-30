import { useEffect, useRef, type CSSProperties, type ReactNode } from "react";

// One shared observer for the whole page. Elements start a hair low and
// transparent, then settle when they first come into view - once, and only once,
// so scrolling back up never replays anything.
let observer: IntersectionObserver | null = null;
const seen = new WeakSet<Element>();

function shared(): IntersectionObserver | null {
  if (typeof IntersectionObserver === "undefined") return null;
  if (!observer) {
    observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (!entry.isIntersecting) continue;
          entry.target.classList.add("in");
          observer?.unobserve(entry.target);
        }
      },
      { rootMargin: "0px 0px -6% 0px", threshold: 0.12 },
    );
  }
  return observer;
}

export default function Reveal({
  children,
  delay = 0,
  className = "",
  id,
}: {
  children: ReactNode;
  /** milliseconds of stagger; keep under ~240 so the page does not crawl */
  delay?: number;
  className?: string;
  id?: string;
}) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el || seen.has(el)) return;
    seen.add(el);
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      el.classList.add("in");
      return;
    }
    const io = shared();
    if (!io) {
      el.classList.add("in");
      return;
    }
    io.observe(el);
    return () => io.unobserve(el);
  }, []);

  return (
    <div
      ref={ref}
      id={id}
      className={`reveal ${className}`}
      style={{ "--d": `${delay}ms` } as CSSProperties}
    >
      {children}
    </div>
  );
}
