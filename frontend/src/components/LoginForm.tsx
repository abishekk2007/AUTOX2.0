import { useState, type FormEvent } from 'react'
import { Button, ErrorState, FormInput } from './Primitives'
import {
  validateLoginFields,
  type FieldErrors,
  type LoginFields,
} from '../utils/loginValidation'

// Presentation only. The host may supply a submission handler after integration.
export function LoginForm({
  onSubmit,
}: {
  onSubmit?: (values: LoginFields) => Promise<void>
}) {
  const [errors, setErrors] = useState<FieldErrors>({})
  const [message, setMessage] = useState('')
  const [submitting, setSubmitting] = useState(false)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (submitting) return
    const form = event.currentTarget
    const data = new FormData(form)
    const values = {
      email: String(data.get('email') ?? '').trim(),
      password: String(data.get('password') ?? ''),
    }
    const nextErrors = validateLoginFields(values)
    setErrors(nextErrors)
    setMessage('')
    const firstError = nextErrors.email
      ? 'email'
      : nextErrors.password
        ? 'password'
        : null
    if (firstError) {
      ;(form.elements.namedItem(firstError) as HTMLInputElement | null)?.focus()
      return
    }
    setSubmitting(true)
    try {
      if (onSubmit) await onSubmit(values)
      else setMessage('Sign-in is unavailable until the service is connected.')
    } catch {
      setMessage('Unable to submit the form. Please try again.')
    } finally {
      const password = form.elements.namedItem(
        'password',
      ) as HTMLInputElement | null
      if (password) password.value = ''
      setSubmitting(false)
    }
  }

  return (
    <form
      className="login-form"
      noValidate
      onSubmit={handleSubmit}
      aria-busy={submitting}
    >
      {message && <ErrorState message={message} />}
      <FormInput
        id="email"
        name="email"
        label="Administrator email"
        type="email"
        autoComplete="username"
        placeholder="Enter your email"
        error={errors.email}
        disabled={submitting}
      />
      <FormInput
        id="password"
        name="password"
        label="Password"
        type="password"
        autoComplete="current-password"
        placeholder="Enter your password"
        error={errors.password}
        disabled={submitting}
      />
      <Button type="submit" disabled={submitting}>
        {submitting ? 'Signing in…' : 'Sign in'}
      </Button>
    </form>
  )
}
