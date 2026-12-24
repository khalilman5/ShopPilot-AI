// Marketing Copilot (Partie 2), auteur : roumaissaeeljzr-pixel
// Repris de feature/chatbot (b8861c0), chatbot/frontend/src/components/Icon.tsx
// Repris tel quel.
const paths = {
  book: <path d="M12 6C9 4 5 4 2 5v14c3-1 7-1 10 1 3-2 7-2 10-1V5c-3-1-7-1-10 1Zm0 0v14" />,
  trash: <path d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7" />,
  plus: <path d="M5 12h14M12 5v14" />,
  history: <path d="M3 5v5h5M3.6 9a9 9 0 1 1 0 6M12 7v5l3 2" />,
  refresh: <path d="M20 5v5h-5M4 19v-5h5M4 9a8.5 8.5 0 0 1 16 1M20 15a8.5 8.5 0 0 1-16-1" />,
  send: <path d="M12 20V4m-7 7 7-7 7 7" strokeWidth="2.25" />,
  suggest: <path d="M6 18 18 6M7 6h11v11" />,
  message: <path d="M7 18h11a3 3 0 0 0 3-3V6a3 3 0 0 0-3-3H6a3 3 0 0 0-3 3v15Z" />,
  wallet: <path d="M20 8H6a2 2 0 0 1-.5-4L17 2.5V8M4 6v12a2 2 0 0 0 2 2h14V8M21 12h-4a2 2 0 0 0 0 4h4Z" />,
  sparkle: <path d="m10 4 2.1 6.8L19 13l-6.9 2.2L10 22l-2.2-6.8L1 13l6.8-2.2ZM19 2v6m-3-3h6" />,
  dashboard: <><rect x="3" y="3" width="7" height="7" rx="1.4"/><rect x="14" y="3" width="7" height="7" rx="1.4"/><rect x="3" y="14" width="7" height="7" rx="1.4"/><rect x="14" y="14" width="7" height="7" rx="1.4"/></>,
  store: <><path d="M4 11v9a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-9M3.9 3h16.2L22 8.5a2.5 2.5 0 0 1-5 0 2.5 2.5 0 0 1-5 0 2.5 2.5 0 0 1-5 0 2.5 2.5 0 0 1-5 0zM9 21v-6h6v6"/></>,
  chat: <><path d="M12 3H7a4 4 0 0 0-4 4v14l4-3h10a4 4 0 0 0 4-4v-2M8 9h3M8 13h8"/><path d="m18 2 1.2 3.3L22.5 6.5l-3.3 1.2L18 11l-1.2-3.3-3.3-1.2 3.3-1.2Z"/></>,
  flask: <path d="M9 3h6m-5 0v6L3.8 18.3A1.8 1.8 0 0 0 5.4 21h13.2a1.8 1.8 0 0 0 1.6-2.7L14 9V3M7 14h10"/>,
  brain: <><path d="M12 5a3 3 0 0 0-6 .3 4 4 0 0 0-2 6.3 4 4 0 0 0 1.8 6.6A3.1 3.1 0 0 0 12 19Zm0 0a3 3 0 0 1 6 .3 4 4 0 0 1 2 6.3 4 4 0 0 1-1.8 6.6A3.1 3.1 0 0 1 12 19M6 5.3Q6 7 7.5 7.5M18 5.3Q18 7 16.5 7.5M12 10a4 4 0 0 1-3.5 4M12 10a4 4 0 0 0 3.5 4M4 11.6l1.5-1M20 11.6l-1.5-1"/></>,
  chart: <path d="M3 3v16a2 2 0 0 0 2 2h16M8 16v-5m5 5V5m5 11V8"/>,
  settings: <><path d="M9.5 3.8 10 2h4l.5 1.8 2.4 1.4 1.9-.5 2 3.5-1.4 1.4v4.8l1.4 1.4-2 3.5-1.9-.5-2.4 1.4L14 22h-4l-.5-1.8-2.4-1.4-1.9.5-2-3.5 1.4-1.4V9.6L3.2 8.2l2-3.5 1.9.5Z"/><circle cx="12" cy="12" r="3.5"/></>,
  panel: <><rect x="2.5" y="4" width="19" height="16" rx="2.5"/><path d="M9 4v16"/></>,
  menu: <path d="M3 6h18M3 12h18M3 18h18"/>,
  right: <path d="m9 6 6 6-6 6"/>,
  down: <path d="m6 9 6 6 6-6"/>,
  help: <><circle cx="12" cy="12" r="9.5"/><path d="M9.3 9a2.8 2.8 0 1 1 4.8 2c-1 1-2.1 1-2.1 3M12 17h.01" strokeWidth="2"/></>,
  target: <><circle cx="12" cy="12" r="9.5"/><circle cx="12" cy="12" r="5.5"/><circle cx="12" cy="12" r="1.5"/></>,
  pin: <><path d="M20 10c0 5.5-8 12-8 12S4 15.5 4 10a8 8 0 0 1 16 0Z"/><circle cx="12" cy="10" r="3"/></>,
  globe: <><circle cx="12" cy="12" r="9.5"/><ellipse cx="12" cy="12" rx="4" ry="9.5"/><path d="M2.5 12h19"/></>,
  users: <><circle cx="9" cy="8" r="4"/><path d="M2 20v-1a5 5 0 0 1 5-5h4a5 5 0 0 1 5 5v1M16 4.4a4 4 0 0 1 0 7.2M18.5 14.5Q22 16 22 20"/></>,
  eye: <><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/></>,
  edit: <path d="m16 4 4 4m-17 13 5-1L21 7a2.8 2.8 0 0 0-4-4L4 16Z"/>,
  check: <path d="m5 12 4.5 4.5L19 7"/>,
  close: <path d="m6 6 12 12M6 18 18 6"/>,
  save: <path d="M3 5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM8 3v6h8V3M7 21v-8h10v8"/>,
  bulb: <path d="M9 18c0-4-4-4-4-9a7 7 0 0 1 14 0c0 5-4 5-4 9zm1 3.5h4M9 9q0-2 2-2.7"/>,
  shield: <path d="M12 2q-4 3-8 3v6q0 7 8 11 8-4 8-11V5q-4 0-8-3Zm-3.5 10 2.5 2.5 5-5"/>,
  building: <><rect x="5" y="3" width="14" height="18" rx="2"/><path d="M9 7h1m4 0h1M9 11h1m4 0h1M9 15h1m4 0h1M11 21v-2h2v2M3 21h18"/></>,
  alert: <><circle cx="12" cy="12" r="9.5"/><path d="M12 7v6m0 4h.01"/></>,
}

export type IconName = keyof typeof paths

export function Icon({ name, size = 20 }: { name: IconName; size?: number }) {
  return (
    <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none"
      stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
      {paths[name]}
    </svg>
  )
}
