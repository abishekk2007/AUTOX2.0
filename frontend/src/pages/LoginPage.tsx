import { Icon } from '../components/Icon'
import { LoginForm } from '../components/LoginForm'

export function LoginPage() {
  return (
    <>
      <div className="eyebrow">
        <span className="eyebrow-line" />
        ACCOUNT
      </div>
      <h1>Administrator login</h1>
      <p className="page-intro">Access your attendance workspace.</p>
      <section
        className="login-card section-block"
        aria-labelledby="login-heading"
      >
        <div className="login-intro">
          <div className="login-art" aria-hidden="true">
            <Icon name="layers" size={58} />
          </div>
          <div className="banner-kicker">AUTOX 2.0</div>
          <h2>Attendance workspace</h2>
          <p>
            Manage attendance collection, review and reporting from one
            workspace.
          </p>
        </div>
        <div className="login-content">
          <h2 id="login-heading">Sign in</h2>
          <p>Enter your administrator details to continue.</p>
          <LoginForm />
          <p className="login-note">Service connection pending.</p>
        </div>
      </section>
    </>
  )
}
