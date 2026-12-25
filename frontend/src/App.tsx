import { Link, Route, Routes } from 'react-router-dom'
import { AppLayout } from './layouts/AppLayout'
import { Dashboard } from './pages/Dashboard'
import { FoundationPage } from './pages/FoundationPage'
import { pages } from './utils/navigation'

export function App() {
  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route index element={<Dashboard />} />
        {pages
          .filter((page) => page.path !== '/')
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
