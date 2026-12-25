import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, it, vi } from 'vitest'
import { LoginForm } from '../components/LoginForm'
import { ConnectionState } from '../components/Primitives'

it('validates required fields and email format', async () => {
  const user = userEvent.setup()
  render(<LoginForm />)
  await user.click(screen.getByRole('button', { name: 'Sign in' }))
  expect(screen.getByText('Enter your email address.')).toBeInTheDocument()
  expect(screen.getByText('Enter your password.')).toBeInTheDocument()
  await user.type(screen.getByLabelText('Administrator email'), 'invalid')
  await user.click(screen.getByRole('button', { name: 'Sign in' }))
  expect(screen.getByText('Enter a valid email address.')).toBeInTheDocument()
})

it('reports unavailable submission without connecting a service', async () => {
  const user = userEvent.setup()
  render(<LoginForm />)
  await user.type(
    screen.getByLabelText('Administrator email'),
    'test@example.com',
  )
  await user.type(screen.getByLabelText('Password'), 'test-password')
  await user.click(screen.getByRole('button', { name: 'Sign in' }))
  expect(screen.getByRole('alert')).toHaveTextContent('Sign-in is unavailable')
  expect(screen.getByLabelText('Password')).toHaveValue('')
})

it('shows a pending submission and handles a rejected callback', async () => {
  const user = userEvent.setup()
  let rejectSubmission: (reason: Error) => void = () => {}
  const submit = vi.fn(
    () =>
      new Promise<void>((_, reject) => {
        rejectSubmission = reject
      }),
  )
  render(<LoginForm onSubmit={submit} />)
  await user.type(
    screen.getByLabelText('Administrator email'),
    'test@example.com',
  )
  await user.type(screen.getByLabelText('Password'), 'test-password')
  await user.click(screen.getByRole('button', { name: 'Sign in' }))
  expect(screen.getByRole('button', { name: 'Signing in…' })).toBeDisabled()
  rejectSubmission(new Error('Unavailable'))
  expect(await screen.findByRole('alert')).toHaveTextContent('Unable to submit')
  expect(submit).toHaveBeenCalledOnce()
})

it('renders connection failure with a retry action', async () => {
  const retry = vi.fn()
  render(<ConnectionState kind="connection" onRetry={retry} />)
  expect(
    screen.getByRole('heading', { name: 'Connection interrupted' }),
  ).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
  expect(retry).toHaveBeenCalledOnce()
})
