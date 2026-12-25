# HTTP retries for TMS client calls

## Why

In CI, calls to the Test IT API sometimes fail during TLS or the TCP connection (`Connection reset by peer`, `urllib3.exceptions.ProtocolError`). Client-side retries reduce flakiness from short-lived network issues.

## What changed

| Piece | Description |
|-------|-------------|
| `src/testit_cli/http_retry.py` | `is_transient`, `with_http_retries`, `RetryingApiClientMixin`. |
| `src/testit_cli/apiclient.py` | Adapters OpenAPI client is `RetryingApiClient`; every `call_api` retries. |
| `src/testit_cli/v2_client.py` | Public v2 POSTs use the same `with_http_retries` policy. |

## Behaviour

- Up to **15** attempts.
- Backoff **1s, 2s, then 4s**.
- Transient errors: connection/timeout/SSL/`urllib3` transport failures (including wrapped causes).
- **HTTP responses** (`ApiException`, v2 4xx/5xx) are **not** retried.
- Attachment uploads rewind file streams before each attempt.
- After the last failure the exception is **re-raised**; CLI exits with an error as before.

## Where it applies

Any CLI path that talks to TMS through `ApiClient` or `V2Client`:

- import / upload / complete / rerun
- `project create`
- `testrun create` and `testrun create launch`
- `autotests_filter`
