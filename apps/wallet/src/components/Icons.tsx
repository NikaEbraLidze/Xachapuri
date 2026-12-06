import type { SVGProps } from "react";

type P = SVGProps<SVGSVGElement>;

const base = {
  width: 16,
  height: 16,
  viewBox: "0 0 24 24",
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.6,
  strokeLinecap: "round" as const,
  strokeLinejoin: "round" as const,
};

export const IconTimeline = (p: P) => (
  <svg {...base} {...p}>
    <circle cx="6" cy="6" r="1.8" />
    <circle cx="6" cy="18" r="1.8" />
    <path d="M6 7.8V16.2" />
    <path d="M9 6h11" />
    <path d="M9 12h8" />
    <path d="M9 18h11" />
  </svg>
);

export const IconReview = (p: P) => (
  <svg {...base} {...p}>
    <path d="M12 3l8 4v5c0 4.5-3.2 7.8-8 9-4.8-1.2-8-4.5-8-9V7l8-4z" />
    <path d="M9 12l2 2 4-4" />
  </svg>
);

export const IconMandate = (p: P) => (
  <svg {...base} {...p}>
    <rect x="4" y="5" width="16" height="14" rx="2" />
    <path d="M8 9h8" />
    <path d="M8 13h5" />
    <path d="M8 17h3" />
  </svg>
);

export const IconAudit = (p: P) => (
  <svg {...base} {...p}>
    <rect x="3" y="4" width="18" height="16" rx="2" />
    <path d="M3 9h18" />
    <path d="M8 13h8" />
    <path d="M8 16h5" />
  </svg>
);

export const IconRequest = (p: P) => (
  <svg {...base} {...p}>
    <path d="M4 5h16v10H8l-4 4V5z" />
  </svg>
);

export const IconRevoke = (p: P) => (
  <svg {...base} {...p}>
    <circle cx="12" cy="12" r="8" />
    <path d="M7.5 7.5l9 9" />
  </svg>
);

export const IconReceipt = (p: P) => (
  <svg {...base} {...p}>
    <path d="M6 3v18l2-1.5L10 21l2-1.5L14 21l2-1.5L18 21V3H6z" />
    <path d="M9 8h6" />
    <path d="M9 12h6" />
    <path d="M9 16h4" />
  </svg>
);

export const IconArrow = (p: P) => (
  <svg {...base} {...p}>
    <path d="M5 12h14" />
    <path d="M13 6l6 6-6 6" />
  </svg>
);

export const IconCheck = (p: P) => (
  <svg {...base} strokeWidth={2.4} {...p}>
    <path d="M5 12l5 5 9-11" />
  </svg>
);

export const IconX = (p: P) => (
  <svg {...base} strokeWidth={2.4} {...p}>
    <path d="M6 6l12 12" />
    <path d="M18 6L6 18" />
  </svg>
);

export const IconArrowLeft = (p: P) => (
  <svg {...base} {...p}>
    <path d="M19 12H5" />
    <path d="M11 18l-6-6 6-6" />
  </svg>
);

export const IconSearch = (p: P) => (
  <svg {...base} {...p}>
    <circle cx="11" cy="11" r="6.5" />
    <path d="M20 20l-4.3-4.3" />
  </svg>
);

export const IconChevronDown = (p: P) => (
  <svg {...base} {...p}>
    <path d="M6 9l6 6 6-6" />
  </svg>
);

export const IconList = (p: P) => (
  <svg {...base} {...p}>
    <path d="M4 6h16" />
    <path d="M4 12h16" />
    <path d="M4 18h10" />
  </svg>
);

export const IconDot = (p: P) => (
  <svg
    {...p}
    width={p.width ?? 8}
    height={p.height ?? 8}
    viewBox="0 0 8 8"
    fill="currentColor"
  >
    <circle cx="4" cy="4" r="4" />
  </svg>
);

export const IconFlask = (p: P) => (
  <svg {...base} {...p}>
    <path d="M9 3h6" />
    <path d="M10 3v6.2L5.6 18.2A2 2 0 0 0 7.4 21h9.2a2 2 0 0 0 1.8-2.8L14 9.2V3" />
    <path d="M8.2 14h7.6" />
  </svg>
);

export const IconShield = (p: P) => (
  <svg {...base} {...p}>
    <path d="M12 3l8 4v5c0 4.5-3.2 7.8-8 9-4.8-1.2-8-4.5-8-9V7l8-4z" />
  </svg>
);

export const IconCard = (p: P) => (
  <svg {...base} {...p}>
    <rect x="3" y="6" width="18" height="12" rx="2" />
    <path d="M3 10h18" />
    <path d="M7 15h4" />
  </svg>
);

export const IconLadder = (p: P) => (
  <svg {...base} {...p}>
    <path d="M7 4v16" />
    <path d="M17 4v16" />
    <path d="M7 8h10" />
    <path d="M7 12h10" />
    <path d="M7 16h10" />
  </svg>
);
