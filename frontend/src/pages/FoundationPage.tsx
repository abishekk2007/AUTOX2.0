import {
  Button,
  EmptyState,
  FormInput,
  StatusIndicator,
} from '../components/Primitives'
import type { PageDefinition } from '../types/navigation'

export function FoundationPage({ page }: { page: PageDefinition }) {
  return (
    <>
      <div className="eyebrow">
        <span className="eyebrow-line" />
        {page.group.toUpperCase()}
      </div>
      <h1>{page.title}</h1>
      <p className="page-intro">{page.description}</p>
      <section className="panel section-block">
        <div className="panel-heading">
          <h2>{page.title}</h2>
          <StatusIndicator>Service pending</StatusIndicator>
        </div>
        {page.path === '/login' ? (
          <div className="login-form">
            <p>
              Sign-in is unavailable until the authentication service is
              connected.
            </p>
            <FormInput
              id="email"
              label="Administrator email"
              type="email"
              disabled
              placeholder="Email address"
            />
            <FormInput
              id="password"
              label="Password"
              type="password"
              disabled
              placeholder="Password"
            />
            <Button disabled>Sign in</Button>
          </div>
        ) : (
          <EmptyState
            title={page.emptyTitle}
            description={page.emptyDescription}
            icon={page.icon}
          />
        )}
      </section>
    </>
  )
}
