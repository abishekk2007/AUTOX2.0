import { useState } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router-dom'
import { Icon } from '../components/Icon'
import { Button, StatusIndicator } from '../components/Primitives'
import { pages } from '../utils/navigation'
import { usePageTitle } from '../hooks/usePageTitle'
import brandMark from '../assets/mark.svg'

export function AppLayout() {
  const [menuOpen, setMenuOpen] = useState(false)
  const location = useLocation()
  const current =
    pages.find((page) => page.path === location.pathname) ??
    (location.pathname === '/service-unavailable'
      ? { title: 'Service unavailable' }
      : location.pathname === '/connection-error'
        ? { title: 'Connection error' }
        : undefined)
  usePageTitle(current?.title ?? 'Page not found')
  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content">
        Skip to content
      </a>
      <aside
        className={`sidebar ${menuOpen ? 'sidebar-open' : ''}`}
        id="sidebar"
      >
        <div className="brand">
          <span className="brand-mark">
            <img src={brandMark} width={25} height={25} alt="" />
          </span>
          <div>
            <strong>
              AUTOX <span>2.0</span>
            </strong>
            <small>Attendance workspace</small>
          </div>
          <Button
            className="mobile-close"
            aria-label="Close navigation"
            onClick={() => setMenuOpen(false)}
          >
            <Icon name="close" />
          </Button>
        </div>
        <nav aria-label="Main navigation">
          {(['Workspace', 'Attendance', 'Insights', 'Account'] as const).map(
            (group) => (
              <div className="nav-group" key={group}>
                <div className="nav-label">{group}</div>
                {pages
                  .filter((page) => page.group === group)
                  .map((page) => (
                    <NavLink
                      key={page.path}
                      to={page.path}
                      end={page.path === '/'}
                      onClick={() => setMenuOpen(false)}
                      className={({ isActive }) =>
                        `nav-link ${isActive ? 'active' : ''}`
                      }
                    >
                      <Icon name={page.icon} />
                      <span>{page.title}</span>
                    </NavLink>
                  ))}
              </div>
            ),
          )}
        </nav>
        <div className="sidebar-footer">
          <span className="footer-mark">AX</span>
          <div>
            <strong>AUTOX platform</strong>
            <small>Frontend foundation</small>
          </div>
        </div>
      </aside>
      {menuOpen && (
        <button
          className="backdrop"
          aria-label="Close navigation"
          onClick={() => setMenuOpen(false)}
        />
      )}
      <div className="main-column">
        <header className="topbar">
          <Button
            className="menu-toggle"
            aria-label="Open navigation"
            aria-expanded={menuOpen}
            aria-controls="sidebar"
            onClick={() => setMenuOpen(true)}
          >
            <Icon name="menu" />
          </Button>
          <div className="breadcrumb">
            <span>Workspace</span>
            <span aria-hidden="true">/</span>
            <strong>{current?.title ?? 'Page not found'}</strong>
          </div>
          <StatusIndicator>Services pending</StatusIndicator>
        </header>
        <main id="main-content" className="main-content">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
