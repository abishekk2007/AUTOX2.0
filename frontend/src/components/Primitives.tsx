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
  ...props
}: InputHTMLAttributes<HTMLInputElement> & { label: string; id: string }) {
  return (
    <label className="field" htmlFor={id}>
      <span>{label}</span>
      <input id={id} {...props} />
    </label>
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
