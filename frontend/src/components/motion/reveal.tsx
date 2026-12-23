import { motion, useReducedMotion } from "motion/react";
import * as React from "react";

import { EASE } from "./variants";


/** Fade-in and slide-up when the element enters the viewport (once).
 *  With reduced motion, MotionConfig drops the movement and keeps a short fade. */
export function Reveal({
  children,
  className,
  delay = 0,
  as = "div",
}: {
  children: React.ReactNode;
  className?: string;
  delay?: number;
  as?: "div" | "li" | "section";
}) {
  const Component = motion[as];
  const reduce = useReducedMotion();
  return (
    <Component
      className={className}
      initial={reduce ? false : { opacity: 0, y: 18 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, amount: 0.25 }}
      transition={{ duration: 0.6, ease: EASE, delay }}
    >
      {children}
    </Component>
  );
}
