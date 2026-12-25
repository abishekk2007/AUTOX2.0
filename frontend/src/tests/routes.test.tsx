import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { App } from '../App'
import { pages } from '../utils/navigation'
import { ErrorState, LoadingState } from '../components/Primitives'
import { AttendanceChart } from '../analytics/AttendanceChart'

function renderRoute(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  )
}

describe('workspace routing', () => {
  it.each(pages.filter((page) => page.path !== '/'))(
    'renders $title without service data',
    (page) => {
      renderRoute(page.path)
      expect(
        screen.getByRole('heading', { name: page.title, level: 1 }),
      ).toBeInTheDocument()
      if (page.path === '/login') {
        expect(screen.getByRole('button', { name: 'Sign in' })).toBeDisabled()
      } else {
        expect(
          screen.getByRole('heading', { name: page.emptyTitle }),
        ).toBeInTheDocument()
      }
    },
  )

  it('navigates from the dashboard', async () => {
    const user = userEvent.setup()
    renderRoute('/')
    expect(
      screen.getByRole('heading', { name: 'Attendance dashboard' }),
    ).toBeInTheDocument()
    await user.click(
      within(screen.getByRole('main')).getByRole('link', {
        name: /Collection center/,
      }),
    )
    expect(
      screen.getByRole('heading', { name: 'Collection center', level: 1 }),
    ).toBeInTheDocument()
  })

  it('offers a return route for unknown pages', async () => {
    renderRoute('/unknown')
    expect(
      screen.getByRole('heading', { name: 'Page not found' }),
    ).toBeInTheDocument()
    await userEvent.click(
      screen.getByRole('link', { name: 'Return to dashboard' }),
    )
    expect(
      screen.getByRole('heading', { name: 'Attendance dashboard' }),
    ).toBeInTheDocument()
  })
})

it('renders loading and error states', () => {
  render(
    <>
      <LoadingState />
      <ErrorState message="Unable to load records." />
    </>,
  )
  expect(screen.getByRole('status')).toHaveTextContent('Loading')
  expect(screen.getByRole('alert')).toHaveTextContent('Unable to load records.')
})

it('shows an empty chart state without records', () => {
  render(<AttendanceChart records={[]} />)
  expect(
    screen.getByRole('heading', { name: 'No analytics available' }),
  ).toBeInTheDocument()
})
