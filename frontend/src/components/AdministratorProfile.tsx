import { Icon } from './Icon'
import { Button } from './Primitives'

export function AdministratorProfile({
  displayName,
  onLogout,
}: {
  displayName?: string
  onLogout?: () => void
}) {
  return (
    <div className="administrator-profile">
      <span className="profile-icon" aria-hidden="true">
        <Icon name="login" size={20} />
      </span>
      <div className="profile-details">
        <strong>{displayName ?? 'Administrator'}</strong>
        <small>
          {displayName ? 'Workspace profile' : 'Profile unavailable'}
        </small>
      </div>
      <Button
        type="button"
        className="secondary-button"
        disabled={!onLogout}
        onClick={onLogout}
      >
        Log out
      </Button>
    </div>
  )
}
