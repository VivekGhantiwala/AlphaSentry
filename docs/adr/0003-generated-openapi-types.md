# 0003 · Generate client types from OpenAPI

FastAPI response models and hand-written TypeScript interfaces could disagree about fields such as nullable projections. Keep the OpenAPI snapshot in the repository and generate client types from it with `npm run generate:api --prefix frontend`. Review snapshot and generated-type changes together.

A typecheck catches incompatible client use; it cannot tell whether the server snapshot is current or whether upstream observations are correct. Route tests check the API behavior separately.

[OpenAPI snapshot](../../backend/openapi.json) · [Generated client types](../../frontend/src/api/schema.ts) · [Route tests](../../backend/tests/test_api_intelligence.py)
