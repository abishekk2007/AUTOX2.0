export type PageDefinition = {
  path: string
  title: string
  description: string
  icon:
    | 'dashboard'
    | 'pairing'
    | 'collection'
    | 'messages'
    | 'upload'
    | 'analysis'
    | 'review'
    | 'reports'
    | 'analytics'
    | 'login'
  group: 'Workspace' | 'Attendance' | 'Insights' | 'Account'
  emptyTitle: string
  emptyDescription: string
}
