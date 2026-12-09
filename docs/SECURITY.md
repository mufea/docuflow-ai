# Security

## Untrusted documents

PDFs, Office files, and images are treated as hostile input.

- File type is determined from magic bytes / package contents, not the filename.
- Embedded scripts and macros are never executed.
- LibreOffice is launched headless with a stripped environment when present. Otherwise Word→PDF uses the built-in renderer and never executes macros.
- Conversion and OCR run in temporary directories that are deleted afterwards.
- Original uploads are never overwritten.

## Access control

- Session cookie is HttpOnly.
- CSRF token required on POST/PATCH/DELETE.
- Documents and jobs are owned by the authenticated user. Admins are an explicit role.
- Download URLs for S3 are short-lived signed URLs. Filesystem mode streams through the API after an auth check.

## Passwords and tokens

- Argon2 password hashes.
- Session and email tokens stored hashed.
- Password reset and email verification tokens expire.

## Webhooks

Paid entitlements are granted only after signature verification and idempotent persistence of the provider event id. A browser redirect or client-provided `?status=paid` cannot change a plan.

## Logging

Logs must not include document text, passwords, or provider secrets. Request payloads redact `password`, `token`, `secret`, and similar keys.

## Headers

API responses set `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, and HSTS in production.

## Authentication rate limits

Login, register, forgot-password, reset-password, and verify-email are limited
per process using the TCP peer from `request.client.host`. Application code
does not trust `X-Forwarded-For`, `X-Real-IP`, or `Forwarded`.

Uvicorn may still rewrite that peer from forwarding headers when the
connector is in `FORWARDED_ALLOW_IPS` (default `127.0.0.1` if unset). Do not
set `FORWARDED_ALLOW_IPS=*`. See `docs/DEPLOYMENT.md` (Uvicorn proxy headers).
This does not enable proxy-aware rate limiting by itself. Production and
staging values are **NOT VERIFIED** here.

## Retention

Uploads and results expire. Cleanup marks rows deleted first, then removes storage objects through the `storage_deletions` outbox. Expired `in_progress` deletion leases are reclaimed; completion and failure require the claiming owner token. Already-missing objects count as success. Failed object deletes never undelete the document row. Account deletion deletes the user's stored files and revokes sessions.

## Admin user management

Admin user routes require `role=admin`. Mutations also require the CSRF token and, when an `Origin` header is present, an allowed origin. Responses omit password hashes, session tokens, and email tokens.

Blocking sets `is_active` false and revokes every active session. Unblocking does not restore those sessions. `AuthService.user_from_session` (used by `current_user`) returns no user when the account is inactive or `deleted_at` is set, so an old cookie cannot keep calling the API.

Admin delete is a soft delete: `deleted_at` is set, `is_active` becomes false, sessions are revoked, and remaining documents go through the existing `DocumentService.delete` path (row marked deleted, object queued on `storage_deletions`). The user row, credit ledger, top-ups, and subscriptions are not deleted. The email is kept, so it cannot be registered again while the row exists. Self-service deletion still rewrites the email to `deleted-{id}@invalid.local`.

An administrator cannot block or delete themselves. The last remaining active administrator cannot be blocked or deleted. Profile updates cannot change role, plan, or credits. Audit logs record the acting administrator, action, resource, and field changes. They do not record passwords, session cookies, or raw tokens.
