// Adapter boundaries only. No HTTP routes are agreed yet.
import type { ProposedAttendanceDecision } from '../types/attendance'

export interface AnalysisResult {
  decisions: ProposedAttendanceDecision[]
}

export interface AttendanceAnalysisService {
  getAnalysis(reference: string): Promise<AnalysisResult>
}

export type ServiceAvailability = 'unavailable' | 'available'

export interface WorkspaceServices {
  analysis?: AttendanceAnalysisService
}
