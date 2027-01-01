const paths = {
  play: "M8 5.5v13l11-6.5z",
  pause: "M7 5h3.5v14H7zM13.5 5H17v14h-3.5z",
  next: "M6 5.5v13l9-6.5zM16 5.5h2.5v13H16z",
  previous: "M18 5.5v13L9 12zM5.5 5.5H8v13H5.5z",
  close: "M6 6l12 12M18 6L6 18",
  heart: "M12 20s-7.5-4.6-7.5-10A4.3 4.3 0 0 1 12 7.2 4.3 4.3 0 0 1 19.5 10c0 5.4-7.5 10-7.5 10z",
  tag: "M4 4h7.5l8.5 8.5-7.5 7.5L4 11.5zM8 8h.01",
  hide: "M4 4l16 16M9.5 5.6A9.7 9.7 0 0 1 12 5.3c5 0 8.5 4.2 9.5 6.7a12 12 0 0 1-2.9 4M6.4 7.4A12 12 0 0 0 2.5 12c1 2.5 4.5 6.7 9.5 6.7a9.6 9.6 0 0 0 4-.9M10 10.2a2.7 2.7 0 0 0 3.8 3.8",
  cut: "M12 3v18M4 8h4v8H4M20 8h-4v8h4",
  join: "M3 8h7v8H3zM14 8h7v8h-7zM10 12h4",
  share: "M12 15V3.5M8 7l4-3.5L16 7M5 12v8h14v-8",
  shuffle: "M3 7h4l10 10h4M18 14l3 3-3 3M3 17h4l3-3M14 10l3-3h4M18 4l3 3-3 3",
  search: "M10.5 17a6.5 6.5 0 1 0 0-13 6.5 6.5 0 0 0 0 13zM15.5 15.5L21 21",
  back: "M15 5l-7 7 7 7",
  home: "M4 11l8-7 8 7v9h-5.5v-6h-5v6H4z",
  years: "M4 20V10M9 20V4M14 20v-8M19 20V7",
  tapes:
    "M3 6h18v12H3zM8.5 14a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM15.5 14a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM8.5 14h7",
  people:
    "M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM2.5 20c0-3.8 2.7-6 6.5-6s6.5 2.2 6.5 6M15.5 4.3a3.5 3.5 0 0 1 0 6.4M18 14.6c2.2.8 3.5 2.700 3.500 5.400",
  edit: "M4 20l1-4.5L16.5 4l3.5 3.5L8.5 19z",
  full: "M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5",
  words: "M4 6h16M4 11h16M4 16h9",
  captions: "M3 5h18v14H3zM7 15h6M16 15h1",
  star: "M12 3.5l2.6 5.6 6 .7-4.5 4.1 1.2 6-5.3-3-5.3 3 1.2-6L3.4 9.8l6-.7z",
  alike: "M4 4h9v9H4zM16.5 11H20v9h-9v-3.5",
  check: "M5 12.5l4.5 4.5L19 7",
} as const
export type IconName = keyof typeof paths

export function Icon({ name, filled }: { name: IconName; filled?: boolean }) {
  const solid = filled || name === "play" || name === "pause"
  return (
    <svg viewBox="0 0 24 24" className="icon" aria-hidden="true">
      <path
        d={paths[name]}
        fill={solid ? "currentColor" : "none"}
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}
