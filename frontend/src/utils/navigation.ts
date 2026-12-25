import type { PageDefinition } from '../types/navigation'

export const pages: PageDefinition[] = [
  {
    path: '/',
    title: 'Dashboard',
    description: 'Your attendance workspace overview.',
    icon: 'dashboard',
    group: 'Workspace',
    emptyTitle: 'No workspace activity yet',
    emptyDescription:
      'Attendance activity will appear here when workspace services are connected.',
  },
  {
    path: '/extension',
    title: 'Extension setup',
    description: 'Pair a device and configure attendance groups.',
    icon: 'pairing',
    group: 'Workspace',
    emptyTitle: 'No devices connected',
    emptyDescription:
      'Device pairing will be available when the extension service is connected.',
  },
  {
    path: '/collection',
    title: 'Collection center',
    description: 'Manage attendance collection across configured groups.',
    icon: 'collection',
    group: 'Attendance',
    emptyTitle: 'No collections available',
    emptyDescription:
      'Collected attendance will appear here once the collection service is connected.',
  },
  {
    path: '/messages',
    title: 'Captured messages',
    description: 'Review accumulated messages from attendance groups.',
    icon: 'messages',
    group: 'Attendance',
    emptyTitle: 'No captured messages',
    emptyDescription:
      'Messages from configured groups will appear here after collection.',
  },
  {
    path: '/upload',
    title: 'Excel workbook',
    description: 'Prepare the employee workbook for attendance review.',
    icon: 'upload',
    group: 'Attendance',
    emptyTitle: 'No workbook uploaded',
    emptyDescription:
      'Workbook upload will be available when the upload service is connected.',
  },
  {
    path: '/analysis',
    title: 'Gemini analysis',
    description: 'Review attendance analysis and employee mappings.',
    icon: 'analysis',
    group: 'Attendance',
    emptyTitle: 'No analysis available',
    emptyDescription:
      'Analysis results will appear after the backend processes attendance records.',
  },
  {
    path: '/review',
    title: 'HR review',
    description: 'Verify attendance decisions before finalization.',
    icon: 'review',
    group: 'Attendance',
    emptyTitle: 'No records awaiting review',
    emptyDescription: 'Records requiring HR verification will appear here.',
  },
  {
    path: '/reports',
    title: 'Historical reports',
    description: 'Access finalized attendance reports.',
    icon: 'reports',
    group: 'Insights',
    emptyTitle: 'No reports available',
    emptyDescription:
      'Finalized reports will appear here when reporting is connected.',
  },
  {
    path: '/analytics',
    title: 'Workforce analytics',
    description: 'Explore attendance trends from recorded decisions.',
    icon: 'analytics',
    group: 'Insights',
    emptyTitle: 'No analytics available',
    emptyDescription:
      'Charts will use actual attendance records when analytics is connected.',
  },
  {
    path: '/login',
    title: 'Administrator login',
    description: 'Access your administrator workspace.',
    icon: 'login',
    group: 'Account',
    emptyTitle: 'Login unavailable',
    emptyDescription:
      'Administrator sign-in will be available when the authentication service is connected.',
  },
]
