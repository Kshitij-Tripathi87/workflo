# C6 | Pilot configuration and limits

No production credentials, host provisioning or deployment are included. The existing A/B/C API roles, login form and five attempts per IP in 300 seconds remain unchanged.

## Trusted path

Use `npm run start:ingress` in apps/dashboard after the optimized build. Set WORKFLO_DASHBOARD_ORIGIN and WORKFLO_CONTROL_ORIGIN to exact HTTPS origins, WORKFLO_TLS_KEY_FILE and WORKFLO_TLS_CERT_FILE to operator-controlled files, and WORKFLO_BIND to the dedicated listen address. Terminate TLS at this listener. A source-preserving transport is required. A conventional HTTP reverse proxy or shared NAT still aggregates users at its address. Never enable forwarded-header trust to work around this.

The listener removes externally supplied forwarding fields. Request-local socket state is the only source for login attribution. Next sends a single HMAC-SHA256 assertion for the method, login path, timestamp, IP and parsed login fields. Never log these fields, the assertion, request bodies or cookies. Require encrypted transport to the control plane, exact LOGIN_PROXY_PEERS separated by commas, isolated dashboard egress addresses, restricted network access, clock synchronization and a shared high-entropy LOGIN_PROXY_KEY_HEX (32 bytes in lowercase hexadecimal). Do not place ordinary clients behind a listed egress address. Keep Uvicorn proxy processing disabled, including external launch commands. The packaged entrypoints disable it explicitly.

Missing or invalid proof from a configured dashboard peer fails closed. Signed attribution from another peer is rejected. Direct callers use their actual peer. IPv4-mapped IPv6 canonicalizes to IPv4. A proof is valid within 30 seconds and binds the credentials. It cannot grant authentication on its own. Reuse of an identical valid request within that interval consumes the same allowance. Multiple control-plane processes require shared rate-limit infrastructure and independent qualification. The capacity rehearsal uses one control-plane process.

## Session store

Apply apps/dashboard/session-store.sql once in an isolated PostgreSQL database as its schema owner. Precreate wf_dashboard as a non-owner LOGIN role without elevated privileges, schema creation rights or access to control-plane data. Supply WORKFLO_SESSION_DATABASE as a PostgreSQL URL for that role without query parameters. Non-loopback connections require certificate validation. Supply a distinct WORKFLO_SESSION_KEY_HEX (32 random bytes in lowercase hexadecimal) to every dashboard replica. Use managed configuration and never expose these values in NEXT_PUBLIC settings. Changing either key requires coordinated rotation. Drain and invalidate sessions before rotation or restoring storage.

The dashboard persists hashed opaque handles and AES-256-GCM ciphertext with the hash as associated data. The lifetime is at most 15 minutes. Slot numbers and uniqueness enforce 500 entries per database. Admission prunes expired sessions. Database failures never trigger fallback to process memory. Memory mode is restricted to unconfigured loopback HTTP development. Plain next start cannot issue signed attribution. Login failures and uncertain sign-out require investigation. On unconfirmed logout, assume the upstream credential may remain valid and invalidate affected sessions before restoring access.

The generic dashboard /v1 forwarding rule was removed to avoid forwarding session cookies. The separate Voice client continues using its configured NEXT_PUBLIC_API_URL directly. Existing installations relying on the undocumented catch-all must migrate before rollout.

## No-go

Require a human security review of identity, trusted peers, key custody, RLS, rate limits and session isolation. Verify real TLS, load balancing, backups, key recovery, rollback and alerting under the actual production topology. Stop on missing socket attribution, unexpected aggregate throttling, quota bypass, failed revocation or any storage integrity failure. Real guest, teardown and receipt gates remain separate.
