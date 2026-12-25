export interface LoginFields {
  email: string
  password: string
}

export type FieldErrors = Partial<Record<keyof LoginFields, string>>

export function validateLoginFields(values: LoginFields): FieldErrors {
  const errors: FieldErrors = {}
  if (!values.email.trim()) errors.email = 'Enter your email address.'
  else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(values.email.trim())) {
    errors.email = 'Enter a valid email address.'
  }
  if (!values.password) errors.password = 'Enter your password.'
  return errors
}
