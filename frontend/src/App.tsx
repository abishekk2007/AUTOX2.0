import { Link, Route, Routes } from 'react-router-dom'
import { AppLayout } from './layouts/AppLayout'
import { FoundationPage } from './pages/FoundationPage'
import { LoginPage } from './pages/LoginPage'
import { pages } from './utils/navigation'
import { WorkspaceUnavailable } from './pages/WorkspaceUnavailable'
import { ServiceStatusPage } from './pages/ServiceStatusPage'

export function App() {
  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route index element={<WorkspaceUnavailable />} />
        <Route path="/login" element={<LoginPage />} />
        <Route
          path="/service-unavailable"
          element={<ServiceStatusPage kind="unavailable" />}
        />
        <Route
          path="/connection-error"
          element={<ServiceStatusPage kind="connection" />}
        />
        {pages
          .filter((page) => page.path !== '/' && page.path !== '/login')
          .map((page) => (
            <Route
              key={page.path}
              path={page.path}
              element={<FoundationPage page={page} />}
            />
          ))}
        <Route
          path="*"
          element={
            <div className="panel">
              <h1>Page not found</h1>
              <Link to="/">Return to dashboard</Link>
            </div>
          }
        />
      </Route>
    </Routes>
  )
}
