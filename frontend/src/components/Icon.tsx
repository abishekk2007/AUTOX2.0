import type { PageDefinition } from '../types/navigation'

type IconName = PageDefinition['icon'] | 'menu' | 'close' | 'arrow' | 'layers'

const paths: Record<IconName, string> = {
  dashboard: 'M3 3h8v8H3z M13 3h8v5h-8z M13 10h8v11h-8z M3 13h8v8H3z',
  pairing: 'M8 3h8v14H8z M10 21h4 M10 14h4',
  collection: 'M3 8h18v12H3z M3 8l4-5h10l4 5 M8 13h8',
  messages: 'M3 4h18v13H9l-5 4v-4H3z M7 9h10 M7 12h7',
  upload: 'M12 16V3 M7 8l5-5 5 5 M4 16v5h16v-5',
  analysis: 'M12 2l2.5 7.5L22 12l-7.5 2.5L12 22l-2.5-7.5L2 12l7.5-2.5z',
  review: 'M5 3h14v18H5z M8 12l3 3 5-6',
  reports: 'M6 3h9l4 4v14H6z M14 3v5h5 M9 12h7 M9 16h7',
  analytics: 'M3 20h18 M6 16v-5 M12 16V5 M18 16V8',
  login: 'M10 4h9v16h-9 M3 12h12 M10 7l5 5-5 5',
  menu: 'M3 6h18 M3 12h18 M3 18h18',
  close: 'M5 5l14 14 M19 5L5 19',
  arrow: 'M4 12h15 M13 6l6 6-6 6',
  layers: 'M12 2l10 6-10 6L2 8z M2 12l10 6 10-6 M2 16l10 6 10-6',
}

export function Icon({ name, size = 20 }: { name: IconName; size?: number }) {
  return (
    <svg
      aria-hidden="true"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d={paths[name]} />
    </svg>
  )
}
