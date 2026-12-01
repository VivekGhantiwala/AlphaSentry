# Contributing to AlphaSentry

The intelligence branch presents a **curated logical history**, not a chronological record of development. Its commits group existing work by behavior so a reviewer can check the providers, indicator calculations, API, tests, and UI separately. Commit order is not evidence of when work was performed.

Run backend tests with fixtures and keep external market services off. For a per-commit type check, run `npx --offline --no-install tsc -b --pretty false` from `frontend/` with the locked development tools already installed. Do not regenerate tracked API types during a history replay. A green test run verifies behavior against fixtures, not permission to access a provider, the accuracy of live data, or an investment outcome.
