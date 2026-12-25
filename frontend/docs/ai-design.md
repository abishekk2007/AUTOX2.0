# Attendance analysis design proposal

Status: design only. Gemini execution belongs in the backend AI module. No live Gemini integration is enabled in the frontend.

## Inputs and outputs

The backend should assemble the captured messages, relevant attendance dates and the workbook employee roster for a collection. The analysis should classify English, Tamil, Tanglish and mixed-language messages into Present, Absent, Late, Casual Leave or Weekly Off. Preserve contextual dates and extract reasons when explicitly stated. Resolve relative dates only when the collection context supports them.

The proposed local response contains an employee reference or null, attendance date or null, status or null, reason or null, language, a review flag and a review reason or null. The frontend planning type is `ProposedAttendanceDecision`. The backend and database teams must agree the final JSON schema, date format and identifier fields.

## Draft classification instruction

Classify the attendance information supplied in the collection using only the provided employee roster and date context. Return one structured decision per supported observation. Use null for unknown information. Mark ambiguous matches, conflicting statements and missing dates for human review. Never invent employee identities. Include a reason only when supported by the message.

## Review and recovery

The backend should validate the structured response against the agreed schema. Invalid responses and service failures should leave the collection available for review and a controlled retry. Missing employee messages require manual review. HR verifies decisions before reports are finalized. Approve All covers eligible validated records only.

## Pending decisions

The backend team owns execution, response validation and failure handling. The teams must agree on privacy requirements, retention, permitted data sent to the AI service, and review of untrusted message content before enabling live analysis. This proposal does not implement those controls.
