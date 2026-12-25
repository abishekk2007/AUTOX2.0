import type {
  ButtonHTMLAttributes,
  InputHTMLAttributes,
  ReactNode,
} from 'react'
import { Icon } from './Icon'

export function Button({
  className = '',
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement>) {
  return <button className={`button ${className}`} {...props} />
}

export function FormInput({
  label,
  id,
  error,
  ...props
}: InputHTMLAttributes<HTMLInputElement> & {
  label: string
  id: string
  error?: string
}) {
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? `${id}-error` : undefined}
        {...props}
      />
      {error && (
        <span className="field-error" id={`${id}-error`}>
          {error}
        </span>
      )}
    </div>
  )
}

export function StatusIndicator({ children }: { children: ReactNode }) {
  return (
    <span className="status">
      <span className="status-dot" />
      {children}
    </span>
  )
}

export function EmptyState({
  title,
  description,
  icon = 'layers',
}: {
  title: string
  description: string
  icon?: Parameters<typeof Icon>[0]['name']
}) {
  return (
    <div className="empty-state">
      <div className="empty-icon">
        <Icon name={icon} size={25} />
      </div>
      <h2>{title}</h2>
      <p>{description}</p>
    </div>
  )
}

export function LoadingState() {
  return (
    <div className="notice" role="status">
      Loading workspace data…
    </div>
  )
}

export function ErrorState({ message }: { message: string }) {
  return (
    <div className="notice error" role="alert">
      {message}
    </div>
  )
}

export function ConnectionState({
  kind,
  onRetry,
}: {
  kind: 'unavailable' | 'connection'
  onRetry?: () => void
}) {
  const unavailable = kind === 'unavailable'
  return (
    <section className="connection-state" role="status">
      <div className="empty-icon">
        <Icon name="layers" size={24} />
      </div>
      <h2>{unavailable ? 'Service unavailable' : 'Connection interrupted'}</h2>
      <p>
        {unavailable
          ? 'This service is not connected yet. Please try again when it is available.'
          : 'Check your connection and try again.'}
      </p>
      {onRetry && (
        <Button type="button" onClick={onRetry}>
          Try again
        </Button>
      )}
    </section>
  )
}
