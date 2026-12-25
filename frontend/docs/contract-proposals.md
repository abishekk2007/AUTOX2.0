# Contract proposals for team review

Status: pending backend and database team agreement. The checkout contained only the root README before Phase 1. No shared API contract was available. The interfaces in the frontend are local planning boundaries and do not specify HTTP endpoints.

| Area                         | Proposed information or behavior to agree                                     |
| ---------------------------- | ----------------------------------------------------------------------------- |
| Administrator authentication | Sign-in, session lifecycle, sign-out and current administrator response       |
| Workspace scope              | Workspace membership and server-selected scope for each operation             |
| Extension pairing            | Pairing initiation, pairing result, expiry and failure states                 |
| Device status                | Device identifier, connection state and last observed time                    |
| Group configuration          | Three group slots, labels and configuration state                             |
| Attendance extraction        | Collection identifier, group reference, progress and outcome                  |
| Captured messages            | Accumulated messages with stable identifiers and source group references      |
| Excel upload                 | Workbook format, validation results and upload reference                      |
| Gemini analysis              | Analysis request reference, processing state and structured decisions         |
| Employee mapping             | Workbook employee identifiers, candidate matches and unresolved matches       |
| HR verification              | Decision identifiers, status, required rejection reason and validation result |
| Report generation            | Finalized decision set, report reference and availability                     |
| Historical attendance        | Date range, pagination and finalized attendance records                       |
| Analytics                    | Aggregation period, metric definitions and actual finalized record counts     |

## Business behavior for review

Two administrators use independent workspaces. Each workspace has three manually configured WhatsApp groups. Extraction from later groups must preserve earlier messages, and workbook upload must preserve captured messages. Accepted statuses are X, L, CL and WO. Rejection uses A with a mandatory reason. Approve All applies only to eligible validated records. Missing messages and ambiguous employee matches require manual review. Reports and analytics use finalized decisions and actual database records.

## Team dependencies

The backend team should confirm operation names, payloads, error and processing states, and the AI module boundary. The database team should confirm stable identifiers, workspace relationships, message accumulation, decision history and report data definitions. Both teams should review the proposed response shape before implementation.
