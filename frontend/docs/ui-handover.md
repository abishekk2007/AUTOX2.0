# Phase 2F-A UI handover

## Status

The frontend presents the login and workspace UI foundations. Authentication and service integration remain pending authorized engineering review. No live sign-in or workspace access is connected.

## Components and interfaces

| File                                          | Role                                                                                                                                                    |
| --------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `src/pages/LoginPage.tsx`                     | Responsive login page and service-pending notice.                                                                                                       |
| `src/components/LoginForm.tsx`                | Form presentation, field errors, pending and failure states. Accepts an optional asynchronous `onSubmit` callback. No callback is supplied by the page. |
| `src/utils/loginValidation.ts`                | Local input types and required-field/email-format checks.                                                                                               |
| `src/components/Primitives.tsx`               | Shared inputs, buttons, status and connection messages.                                                                                                 |
| `src/components/AdministratorProfile.tsx`     | Optional display name and logout callback. The button is disabled when no callback is supplied.                                                         |
| `src/pages/Dashboard.tsx`                     | Standalone dashboard layout with navigation cards and an empty activity panel.                                                                          |
| `src/pages/WorkspaceUnavailable.tsx`          | Current public workspace placeholder.                                                                                                                   |
| `src/pages/ServiceStatusPage.tsx`             | Service unavailable and connection error screens.                                                                                                       |
| `src/App.tsx` and `src/layouts/AppLayout.tsx` | Route composition and responsive navigation.                                                                                                            |
| `src/styles/app.css`                          | Shared desktop and mobile styles.                                                                                                                       |

## Handover boundaries

The backend engineer and authorized integration owner need to confirm the published contracts and integration requirements. The UI callback and display props are presentation interfaces, not API schemas. The workspace routes currently render unavailable placeholders. The dashboard screenshot is an isolated layout preview and does not represent a signed-in session.

## Validation

TypeScript, ESLint and the production build passed. Vitest passed 20 tests and Playwright passed 2 desktop/mobile navigation tests. Local screenshot checks at 1440 and 390 pixels found no horizontal page overflow in the login page or standalone dashboard preview.

Screenshots are in `docs/screenshots/`. They contain no employee records or live workspace data.

## Installation and versions

From the repository root in PowerShell

```powershell
Set-Location frontend
npm ci
npm run dev
```

Other commands are `npm run build`, `npm run lint`, `npm test` and `npm run test:e2e`. Browser tests require `npx playwright install chromium` first. If npm is absent from PATH on Windows, use the installed npm.cmd by full path.

The latest validation ran with Node.js 26.15.1 and npm 11.21.3. The README recommends Node.js 24. The lockfile records the following resolved top-level versions.

| Packages                                    | Versions                |
| ------------------------------------------- | ----------------------- |
| React, React DOM                            | 19.3.1                  |
| React Router DOM                            | 7.18.8                  |
| Recharts                                    | 3.11.3                  |
| Vite, React plugin                          | 7.3.8, 5.2.0            |
| TypeScript                                  | 5.9.3                   |
| Tailwind CSS, Vite plugin                   | 4.3.5                   |
| ESLint, @eslint/js                          | 9.39.5                  |
| typescript-eslint                           | 8.77.0                  |
| eslint-plugin-react-hooks, react-refresh    | 5.2.0, 0.4.26           |
| globals, Prettier                           | 16.5.0, 3.10.3          |
| Vitest, jsdom                               | 4.1.12, 26.1.0          |
| React Testing Library, jest-dom, user-event | 16.3.3, 6.9.1, 14.6.1   |
| Playwright test                             | 1.66.1                  |
| @types/node, @types/react, @types/react-dom | 24.19.5, 19.3.4, 19.3.0 |

## Project structure

```text
frontend/
  .gitignore
  .prettierignore
  .prettierrc.json
  README.md
  docs/
    ai-design.md
    contract-proposals.md
    ui-handover.md
    screenshots/
      dashboard-layout-preview.png
      dashboard-layout-preview-mobile.png
      login-desktop.png
      login-mobile.png
  e2e/navigation.spec.ts
  eslint.config.js
  index.html
  package.json
  package-lock.json
  playwright.config.ts
  src/
    App.tsx
    main.tsx
    analytics/AttendanceChart.tsx
    api/contracts.ts
    assets/mark.svg
    components/
      AdministratorProfile.tsx
      Icon.tsx
      LoginForm.tsx
      Primitives.tsx
      ResponsiveTable.tsx
    hooks/usePageTitle.ts
    layouts/AppLayout.tsx
    pages/
      Dashboard.tsx
      FoundationPage.tsx
      LoginPage.tsx
      ServiceStatusPage.tsx
      WorkspaceUnavailable.tsx
    styles/app.css
    tests/
      login.test.tsx
      routes.test.tsx
      setup.ts
    types/
      attendance.ts
      navigation.ts
    utils/
      loginValidation.ts
      navigation.ts
  tsconfig.app.json
  tsconfig.json
  tsconfig.node.json
  vite.config.ts
```

Generated dependencies, build output and test output are excluded from this tree and from Git.

## Routes and integration boundaries

React Router composes routes in `src/App.tsx` under `AppLayout`. Navigation labels and paths are defined in `src/utils/navigation.ts`. The login page is at `/login`. The root and workspace routes show unavailable placeholders. The standalone `Dashboard` component is used in isolated previews and tests, and is not mounted by the application router. Service screens are at `/service-unavailable` and `/connection-error`.

`LoginForm` accepts an optional `onSubmit` function returning a promise. The current page supplies no handler and reports the service as unavailable on valid submission. `AdministratorProfile` accepts optional `displayName` and `onLogout` props. Logout is a disabled button without a callback.

`src/api/contracts.ts` contains local planning interfaces only. There is no connected API client, application authentication state, mock API server or simulated sign-in. Unit tests supply isolated callback fixtures and synthetic form values to exercise presentation states.

No application environment variables are currently required. Vite has no development proxy configured in `vite.config.ts`. Playwright optionally reads `PLAYWRIGHT_PORT` and otherwise uses port 4287. The browser installation may also use the standard Playwright browser-cache setting. Deployment configuration and service connection details remain pending team agreement.

## Publication scope

The published Phase 1 commit is `d5a402c7a372fa5ed4f21e7c2affbc50b6e9f864` on `frontend-ai`. The UI changes are local and uncommitted.

Modified files are `README.md`, `e2e/navigation.spec.ts`, `src/App.tsx`, `src/components/Primitives.tsx`, `src/layouts/AppLayout.tsx`, `src/pages/Dashboard.tsx`, `src/pages/FoundationPage.tsx`, `src/styles/app.css` and `src/tests/routes.test.tsx`.

New files are this document, the four screenshots listed above, `src/components/AdministratorProfile.tsx`, `src/components/LoginForm.tsx`, `src/pages/LoginPage.tsx`, `src/pages/ServiceStatusPage.tsx`, `src/pages/WorkspaceUnavailable.tsx`, `src/tests/login.test.tsx` and `src/utils/loginValidation.ts`.

The authorized engineering team still needs to complete authentication and service integration. Preserve the existing visual design, responsive layout and branding during that work. Credential leakage scanning was not performed as part of this handover.
