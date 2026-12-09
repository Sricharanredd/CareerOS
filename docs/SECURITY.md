# Security configuration

CareerOS is a private, single-owner application. The defaults in `.env.example` are for local
development over HTTP. Do not reuse them for a deployed instance.

## Local development (HTTP)

- `CAREEROS_ENV=development`
- `COOKIE_SECURE=false`
- `CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173`
- `TRUSTED_PROXIES=` (empty: `X-Forwarded-For` is ignored)
- OpenAPI/docs are enabled only because the environment is not `production`.

## Production (HTTPS)

Terminate TLS at the reverse proxy or load balancer. The application must not be exposed
over plain HTTP.

| Setting | Production value |
| --- | --- |
| `CAREEROS_ENV` | `production` (disables `/docs` and `/openapi.json`) |
| `COOKIE_SECURE` | `true` (startup rejects `false` in production) |
| `COOKIE_SAMESITE` | `lax` for a same-site frontend; `none` only with `COOKIE_SECURE=true` and HTTPS |
| `CORS_ORIGINS` | Exact HTTPS frontend origin(s); wildcard `*` is rejected |
| `TRUSTED_PROXIES` | The proxy's source IP(s) only, for example `127.0.0.1` |
| `SECRET_KEY` | At least 32 random characters (startup enforces this in production) |
| `STORAGE_DIR` | Private directory outside any public web root; include it in backups |

Set HSTS at the proxy, not in the application, so HTTP development is unaffected:

```
Strict-Transport-Security: max-age=31536000
```

The application sends `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
`Referrer-Policy: no-referrer`, `Permissions-Policy`, and a restrictive
`Content-Security-Policy` on API responses. A frontend host must serve its own CSP.

### Proxy headers

`X-Forwarded-For` is trusted only when the direct peer is listed in `TRUSTED_PROXIES`. The
rightmost untrusted hop is used, so a spoofed client-supplied prefix is ignored. Leave
`TRUSTED_PROXIES` empty for direct access.

Set a request body limit at the proxy (for example nginx `client_max_body_size 6m`) just above
`MAX_UPLOAD_BYTES`. The application enforces its own upload limit while reading the file, but
the multipart body is parsed before that check runs.

### Session and rate-limit limits

Login rate limiting is in-process. Run one application process, or replace the limiter with
a shared store before running multiple workers. Rate-limit state resets on restart. Refresh
tokens are 384-bit random values and are hashed at rest; reuse revokes the token family.
Refresh rotation locks the session row so simultaneous refreshes cannot both succeed.

Access JWTs use HS256 with an expiry, owner (`sub`) and session (`sid`) claim. Issuer and
audience claims are not used because there is a single application and no federated
consumer; add them before exposing the API to another service.

### Secrets and backups

- `.env`, `backend/storage/`, and `backend/backups/` are Git-ignored.
- Never commit `.env`, database dumps, uploaded files, or provider keys.
- Back up MySQL and `STORAGE_DIR` together; a database-only backup leaves file rows pointing
  at missing files.
- `alembic downgrade` is not a supported recovery path for the current initial revision; use
  a verified backup and restore instead.
