// Local planning types. The wire format requires team agreement.
export type AttendanceStatus = 'X' | 'L' | 'CL' | 'WO' | 'A'
export type AnalysisLanguage =
  'English' | 'Tamil' | 'Tanglish' | 'Mixed' | 'Unknown'

export interface ProposedAttendanceDecision {
  employeeReference: string | null
  attendanceDate: string | null
  status: AttendanceStatus | null
  reason: string | null
  language: AnalysisLanguage
  needsReview: boolean
  reviewReason: string | null
}
