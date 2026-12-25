import { Link } from 'react-router-dom'
import { ConnectionState } from '../components/Primitives'

// Public placeholder until an authorized integration supplies workspace routes.
export function WorkspaceUnavailable() {
  return (
    <>
      <div className="eyebrow">
        <span className="eyebrow-line" />
        WORKSPACE
      </div>
      <h1>Attendance dashboard</h1>
      <div className="panel section-block">
        <ConnectionState kind="unavailable" />
        <div className="state-action">
          <Link className="button" to="/login">
            Go to administrator login
          </Link>
        </div>
      </div>
    </>
  )
}
