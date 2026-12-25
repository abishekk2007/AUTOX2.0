# AUTOX 2.0 frontend

Phase 1 provides the React application shell and local planning interfaces. No backend services or live AI calls are connected. Page shells do not implement attendance workflows.

## Local development

Use Node.js 24 and npm. From this directory run:

```sh
npm ci
npm run dev
npm run build
npm run lint
npm test
```

For browser tests, install the Playwright Chromium browser with `npx playwright install chromium`, then run `npm run test:e2e`. The test configuration starts its own local Vite server on port 4287.

On Windows, if npm is missing from PATH, use the installed npm.cmd by full path or configure your shell PATH for the Node.js installation.

## Structure

- `src/pages` contains dashboard and foundation page shells.
- `src/layouts` and `src/components` contain shared navigation and UI primitives.
- `src/api` contains proposed service boundaries, with no production URLs.
- `src/analytics` contains a chart that accepts supplied attendance records.
- `src/hooks`, `src/types`, `src/utils`, and `src/styles` contain shared frontend utilities.
- `src/tests` and `e2e` contain component and browser tests.
- `docs` records contract questions and the AI design proposal.

The contract proposals require backend and database team review. The shared architecture and API documents were absent from the local checkout during this phase. AUTOX 1.0 source was also unavailable for audit.

Remaining security validation is pending separate review. This checkpoint covers the functional frontend foundation only.

The Phase 2 UI work includes a standalone dashboard layout preview and login form presentation. Workspace routes currently show an unavailable placeholder. Authentication and service integration remain pending authorized engineering review.
