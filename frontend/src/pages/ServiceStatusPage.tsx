import { Link } from 'react-router-dom'
import { ConnectionState } from '../components/Primitives'

export function ServiceStatusPage({
  kind,
}: {
  kind: 'unavailable' | 'connection'
}) {
  return (
    <>
      <div className="eyebrow">
        <span className="eyebrow-line" />
        SERVICE STATUS
      </div>
      <h1>
        {kind === 'unavailable' ? 'Service unavailable' : 'Connection error'}
      </h1>
      <section className="panel section-block">
        <ConnectionState kind={kind} />
        <div className="state-action">
          <Link className="text-link" to="/login">
            Go to administrator login
          </Link>
        </div>
      </section>
    </>
  )
}
