import { Link } from 'react-router-dom'
import { ConnectionState, StatusIndicator } from '../components/Primitives'
import type { PageDefinition } from '../types/navigation'

export function FoundationPage({ page }: { page: PageDefinition }) {
  return (
    <>
      <div className="eyebrow">
        <span className="eyebrow-line" />
        {page.group.toUpperCase()}
      </div>
      <h1>{page.title}</h1>
      <p className="page-intro">{page.description}</p>
      <section className="panel section-block">
        <div className="panel-heading">
          <h2>{page.title}</h2>
          <StatusIndicator>Service pending</StatusIndicator>
        </div>
        <ConnectionState kind="unavailable" />
        <div className="state-action">
          <Link className="text-link" to="/login">
            Go to administrator login
          </Link>
        </div>
      </section>
    </>
  )
}
