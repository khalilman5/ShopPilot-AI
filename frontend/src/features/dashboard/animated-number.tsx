import { animate, useReducedMotion } from "motion/react";
import { useEffect, useRef } from "react";

/** A counter that rises to its value once. The exact value is always in the accessible text;
 *  with reduced motion (or before the animation runs) the final value is shown at once. */
export function AnimatedNumber({ value, format }: { value: number; format: (value: number) => string }) {
  const reduce = useReducedMotion();
  const ref = useRef<HTMLSpanElement>(null);
  const formatted = format(value);

  useEffect(() => {
    const node = ref.current;
    if (!node || reduce) return;
    const controls = animate(0, value, {
      duration: 0.9,
      ease: [0.22, 1, 0.36, 1],
      onUpdate: (latest) => {
        node.textContent = format(latest);
      },
      onComplete: () => {
        node.textContent = format(value);
      },
    });
    return () => controls.stop();
  }, [value, reduce, format]);

  return (
    <>
      <span ref={ref} aria-hidden="true" className="tabular-nums">
        {formatted}
      </span>
      <span className="sr-only">{formatted}</span>
    </>
  );
}
