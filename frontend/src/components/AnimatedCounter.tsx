import { useEffect, useRef, useState } from 'react';

interface Props {
  value: number;
  /** Animation length in ms (default 850 — fast and lively). */
  duration?: number;
  format?: (n: number) => string;
  className?: string;
}

function prefersReducedMotion(): boolean {
  if (typeof window === 'undefined') return true;
  if (document.documentElement.dataset.reducedMotion === 'true') return true;
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}

/**
 * Counts up to `value` with an ease-out-expo rAF loop whenever it changes.
 * Snaps instantly under reduced motion. Pair with `.tabular` so digits
 * don't jitter while counting.
 */
export default function AnimatedCounter({
  value,
  duration = 850,
  format = (n) => Math.round(n).toLocaleString(),
  className,
}: Props) {
  const [display, setDisplay] = useState(0);
  const fromRef = useRef(0);

  useEffect(() => {
    const from = fromRef.current;
    if (prefersReducedMotion() || duration <= 0 || from === value) {
      fromRef.current = value;
      setDisplay(value);
      return;
    }
    let raf = 0;
    const start = performance.now();
    const tick = (now: number) => {
      const t = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(2, -10 * t);
      const current = from + (value - from) * eased;
      setDisplay(current);
      if (t < 1) {
        raf = requestAnimationFrame(tick);
      } else {
        fromRef.current = value;
        setDisplay(value);
      }
    };
    raf = requestAnimationFrame(tick);
    return () => {
      cancelAnimationFrame(raf);
      fromRef.current = value;
    };
  }, [value, duration]);

  return <span className={`tabular${className ? ` ${className}` : ''}`}>{format(display)}</span>;
}
