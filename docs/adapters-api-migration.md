# Adapters API (CLI)

CLI vendors the OpenAPI client as **`testit_cli.adapters_api`** (under `src/testit_cli/adapters_api`).

It is **not** installed as top-level `adapters_api`, so it does not collide with `testit-python-commons` / adapters packages.

| Area | Endpoint |
|------|----------|
| Create test run | `POST /adapters/testRuns` |
| Get test run | `GET /adapters/testRuns/{id}` |
| Update test run | `PUT /adapters/testRuns` |
| Complete / rerun / send results | `/adapters/testRuns/...` |
| Autotests, attachments, results search, projects, workflows | `/adapters/...` |

Import style:

```python
from testit_cli.adapters_api.apis import TestRunsApi
from testit_cli.adapters_api.models import TestRunApiResult
```

Sync client code from the same cloud swagger / `gen-adapters-api-python` used by adapters-python, then rewrite imports to `testit_cli.adapters_api`.

`TestRunApiResult` must include `projectId`, `description`, `launchSource` (required by CLI for reuse-run flows and update round-trip).

## Exception: `testrun create launch`

`testit testrun create launch` uses the **public v2 API** (`/api/v2/...`) via a thin `urllib3` client (`v2_client.py`), because adapters API has no fill-by-autotests / test-plan launch equivalent:

| Step | Endpoint |
|------|----------|
| Search autotests by tags | `POST /api/v2/autoTests/search` |
| Search test points (test plan) | `POST /api/v2/testPoints/search` |
| Create run by autotests | `POST /api/v2/testRuns/byAutoTests` |
| Create run by work items | `POST /api/v2/testRuns/byWorkItems` |

All other CLI commands remain on `/adapters/...` only.

Optional remaining gaps (non-blocking):

- `failureCategories` on adapters manual-rerun filter — CLI flag is ignored with a warning
- `TestResultShortResponse.autotestGlobalId` — filter uses `autotestExternalId` workaround
