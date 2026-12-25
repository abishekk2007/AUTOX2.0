import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { EmptyState } from '../components/Primitives'

export interface AttendanceSeriesPoint {
  period: string
  present: number
  absent: number
}

export function AttendanceChart({
  records,
}: {
  records: AttendanceSeriesPoint[]
}) {
  if (!records.length)
    return (
      <EmptyState
        title="No analytics available"
        description="Charts require finalized attendance records."
        icon="analytics"
      />
    )
  return (
    <div className="chart-container" aria-label="Attendance by period">
      <ResponsiveContainer width="100%" height={280}>
        <BarChart data={records}>
          <CartesianGrid strokeDasharray="3 3" />
          <XAxis dataKey="period" />
          <YAxis allowDecimals={false} />
          <Tooltip />
          <Bar dataKey="present" fill="#6366f1" />
          <Bar dataKey="absent" fill="#94a3b8" />
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}
