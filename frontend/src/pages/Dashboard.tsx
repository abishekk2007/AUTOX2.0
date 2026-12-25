import { Link } from 'react-router-dom'
import { Icon } from '../components/Icon'
import { EmptyState, StatusIndicator } from '../components/Primitives'
import { pages } from '../utils/navigation'
import { AdministratorProfile } from '../components/AdministratorProfile'

export function Dashboard() {
  const quickLinks = ['/collection', '/analysis', '/review'].map((path) =>
    pages.find((page) => page.path === path)!,
  )
  return (
    <>
      <div className="eyebrow">
        <span className="eyebrow-line" />
        WORKSPACE OVERVIEW
      </div>
      <div className="dashboard-heading">
        <h1>Attendance dashboard</h1>
        <AdministratorProfile />
      </div>
      <p className="page-intro">
        A central view of your attendance workspace and review tools.
      </p>
      <section className="overview-banner" aria-labelledby="workspace-heading">
        <div>
          <div className="banner-kicker">WORKSPACE STATUS</div>
          <h2 id="workspace-heading">Your workspace foundation</h2>
          <p>
            Connect the attendance services to begin collecting and reviewing
            records.
          </p>
          <StatusIndicator>Services pending</StatusIndicator>
        </div>
        <div className="banner-art" aria-hidden="true">
          <Icon name="layers" size={75} />
        </div>
      </section>
      <section className="section-block" aria-labelledby="quick-heading">
        <div className="section-heading">
          <div>
            <div className="eyebrow">NAVIGATION</div>
            <h2 id="quick-heading">Workspace tools</h2>
          </div>
        </div>
        <div className="tool-grid">
          {quickLinks.map((page) => (
            <Link className="tool-card" to={page.path} key={page.path}>
              <span className="tool-icon">
                <Icon name={page.icon} size={23} />
              </span>
              <h3>{page.title}</h3>
              <p>{page.description}</p>
              <span className="card-arrow">
                <Icon name="arrow" size={19} />
              </span>
            </Link>
          ))}
        </div>
      </section>
      <section className="section-block panel" aria-label="Recent activity">
        <div className="panel-heading">
          <h2>Recent activity</h2>
          <span className="subtle-label">Workspace records</span>
        </div>
        <EmptyState
          title="No workspace activity yet"
          description="Attendance activity will appear here when workspace services are connected."
          icon="dashboard"
        />
      </section>
    </>
  )
}
