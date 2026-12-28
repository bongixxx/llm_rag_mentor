import React from "react";

export function BrandLogo({ size = 28 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 40 40" fill="none" aria-hidden="true">
      <path
        d="M4 9.5C4 8.67 4.76 8.05 5.57 8.21C10.8 9.24 15.8 11.4 19 14.3V33.5C15.5 30.8 10.3 29.0 4.9 28.1C4.38 28.01 4 27.56 4 27.03V9.5Z"
        fill="#5845E9"
      />
      <path
        d="M36 9.5C36 8.67 35.24 8.05 34.43 8.21C29.2 9.24 24.2 11.4 21 14.3V33.5C24.5 30.8 29.7 29.0 35.1 28.1C35.62 28.01 36 27.56 36 27.03V9.5Z"
        fill="#5845E9"
      />
    </svg>
  );
}

const iconProps = (size = 18) => ({
  width: size,
  height: size,
  viewBox: "0 0 24 24",
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.8,
  strokeLinecap: "round",
  strokeLinejoin: "round",
  "aria-hidden": true,
});

export const IconPlus = ({ size = 18 }) => (
  <svg {...iconProps(size)}><path d="M12 5v14M5 12h14" /></svg>
);

export const IconSearch = ({ size = 18 }) => (
  <svg {...iconProps(size)}><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></svg>
);

export const IconStar = ({ size = 18, filled = false }) => (
  <svg {...iconProps(size)} fill={filled ? "currentColor" : "none"}>
    <path d="m12 3 2.7 5.6 6.2.9-4.5 4.3 1.1 6.2L12 17l-5.5 3 1.1-6.2-4.5-4.3 6.2-.9L12 3z" />
  </svg>
);

export const IconQuiz = ({ size = 18 }) => (
  <svg {...iconProps(size)}>
    <rect x="4" y="4" width="16" height="16" rx="4" />
    <path d="m8.5 12 2.4 2.4 4.8-4.8" />
  </svg>
);

export const IconChat = ({ size = 16 }) => (
  <svg {...iconProps(size)}>
    <path d="M21 12a8 8 0 0 1-8 8 7.8 7.8 0 0 1-3.5-.8L4 20l1.1-4.3A8 8 0 1 1 21 12Z" />
  </svg>
);

export const IconCap = ({ size = 22 }) => (
  <svg {...iconProps(size)}>
    <path d="M2 10 12 5l10 5-10 5-10-5Z" />
    <path d="M6 12.2v4.3c0 1.4 2.7 2.5 6 2.5s6-1.1 6-2.5v-4.3" />
    <path d="M22 10v5" />
  </svg>
);

export const IconArrowUp = ({ size = 18 }) => (
  <svg {...iconProps(size)} strokeWidth={2.2}>
    <path d="M12 19V5M6 11l6-6 6 6" />
  </svg>
);

export const IconArrowUpRight = ({ size = 15 }) => (
  <svg {...iconProps(size)}><path d="M7 17 17 7M9 7h8v8" /></svg>
);

export const IconBook = ({ size = 16 }) => (
  <svg {...iconProps(size)}>
    <path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H12v18H6.5A2.5 2.5 0 0 1 4 18.5v-13Z" />
    <path d="M20 5.5A2.5 2.5 0 0 0 17.5 3H12v18h5.5a2.5 2.5 0 0 0 2.5-2.5v-13Z" />
  </svg>
);

export const IconList = ({ size = 17 }) => (
  <svg {...iconProps(size)}>
    <path d="M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01" />
  </svg>
);

export const IconChart = ({ size = 17 }) => (
  <svg {...iconProps(size)}>
    <path d="M4 19V5M4 19h16M8 14l3-4 4 3 4-6" />
  </svg>
);

export const IconThumbUp = ({ size = 16, filled = false }) => (
  <svg {...iconProps(size)} fill={filled ? "currentColor" : "none"}>
    <path d="M7 11v9H4a1 1 0 0 1-1-1v-7a1 1 0 0 1 1-1h3Zm0 0 4-7a2 2 0 0 1 2 2v3h5.5a2 2 0 0 1 1.9 2.5l-1.5 5.5a2 2 0 0 1-1.9 1.5H7" />
  </svg>
);

export const IconThumbDown = ({ size = 16, filled = false }) => (
  <svg {...iconProps(size)} fill={filled ? "currentColor" : "none"}>
    <path d="M17 13V4h3a1 1 0 0 1 1 1v7a1 1 0 0 1-1 1h-3Zm0 0-4 7a2 2 0 0 1-2-2v-3H5.5a2 2 0 0 1-1.9-2.5l1.5-5.5A2 2 0 0 1 7 6h10" />
  </svg>
);

export const IconCopy = ({ size = 16 }) => (
  <svg {...iconProps(size)}>
    <rect x="9" y="9" width="11" height="11" rx="2" />
    <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" />
  </svg>
);

export const IconBookmark = ({ size = 16, filled = false }) => (
  <svg {...iconProps(size)} fill={filled ? "currentColor" : "none"}>
    <path d="M6 4a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v17l-6-4-6 4V4Z" />
  </svg>
);

export const IconClose = ({ size = 18 }) => (
  <svg {...iconProps(size)}><path d="M6 6l12 12M18 6 6 18" /></svg>
);

export const IconTrash = ({ size = 15 }) => (
  <svg {...iconProps(size)}>
    <path d="M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14" />
  </svg>
);

export const IconUpload = ({ size = 20 }) => (
  <svg {...iconProps(size)}>
    <path d="M12 16V4M7 9l5-5 5 5M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3" />
  </svg>
);

export const IconSettings = ({ size = 17 }) => (
  <svg {...iconProps(size)}>
    <circle cx="12" cy="12" r="3" />
    <path d="M19.4 15a1.6 1.6 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.6 1.6 0 0 0-1.8-.3 1.6 1.6 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.6 1.6 0 0 0-1-1.5 1.6 1.6 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.6 1.6 0 0 0 .3-1.8 1.6 1.6 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.6 1.6 0 0 0 1.5-1 1.6 1.6 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.6 1.6 0 0 0 1.8.3h.1a1.6 1.6 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.6 1.6 0 0 0 1 1.5 1.6 1.6 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.6 1.6 0 0 0-.3 1.8v.1a1.6 1.6 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.6 1.6 0 0 0-1.5 1Z" />
  </svg>
);

export const IconTeacher = ({ size = 18 }) => (
  <svg {...iconProps(size)}>
    <rect x="3" y="4" width="18" height="12" rx="2" />
    <path d="M8 20h8M12 16v4" />
  </svg>
);

export const IconExternal = ({ size = 16 }) => (
  <svg {...iconProps(size)}>
    <path d="M14 4h6v6M10 14 20 4M18 13v6a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h6" />
  </svg>
);

export const IconCheck = ({ size = 16 }) => (
  <svg {...iconProps(size)} strokeWidth={2.2}><path d="m5 12 4.5 4.5L19 7" /></svg>
);

export const IconLogout = ({ size = 16 }) => (
  <svg {...iconProps(size)}>
    <path d="M10 17l5-5-5-5M15 12H3M15 4h4a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1h-4" />
  </svg>
);

export const IconSync = ({ size = 15 }) => (
  <svg {...iconProps(size)}>
    <path d="M21 12a9 9 0 1 1-2.6-6.4L21 8M21 3v5h-5" />
  </svg>
);
