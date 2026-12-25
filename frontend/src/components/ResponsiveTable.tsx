import type { ReactNode } from 'react'
import { EmptyState } from './Primitives'

export interface TableColumn<T> {
  key: string
  title: string
  render: (record: T) => ReactNode
}

export function ResponsiveTable<T>({
  caption,
  columns,
  records,
  recordKey,
  emptyTitle,
}: {
  caption: string
  columns: TableColumn<T>[]
  records: T[]
  recordKey: (record: T) => string
  emptyTitle: string
}) {
  if (!records.length) {
    return (
      <EmptyState
        title={emptyTitle}
        description="Records will appear here when available."
      />
    )
  }
  return (
    <div
      className="table-container"
      role="region"
      aria-label={caption}
      tabIndex={0}
    >
      <table>
        <caption>{caption}</caption>
        <thead>
          <tr>
            {columns.map((column) => (
              <th scope="col" key={column.key}>
                {column.title}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {records.map((record) => (
            <tr key={recordKey(record)}>
              {columns.map((column) => (
                <td key={column.key}>{column.render(record)}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
