# ADR-0027: Landlock ABI policy — mask to the running kernel, never silent

| Field | Value |
|---|---|
| Status | Accepted (records existing behavior; DESIGN §14 ADR-008, made explicit on plan Day 4) |
| Covers | PRD SEC-003, F-1/F-2; audit host ABI 2 (kernel 6.1) |

## Context

Landlock access rights have minimum kernel ABIs: base filesystem rights
need ABI 1 (Linux 5.13), `REFER` ABI 2 (5.19), `TRUNCATE` ABI 3 (6.2).
Ubuntu 22.04 (5.15) exposes ABI 1; Ubuntu 24.04 (6.8) exposes ABI 3.
Passing unsupported handled bits makes `landlock_create_ruleset` fail
with EINVAL — an all-or-nothing crash of enforcement. DESIGN asked for
an explicit policy (its ADR-008): abort vs. recorded reduced
enforcement.

## Decision (as implemented; recorded here per DESIGN §14)

1. **Mask, never EINVAL:** both the host module
   (`sandbox_runtime.landlock.mask_for_abi`) and the in-sandbox wrapper
   (`landlock_exec.mask_for_abi`, deliberately duplicated and
   cross-tested) mask requested access bits to the running kernel's ABI
   before creating the ruleset. Enforcement is what the kernel can
   actually do — no unsupported bits, no silent total failure.
2. **Host probe decides posture, per mode:**
   - `security_mode=hardened`: ABI 0 (unsupported kernel) ⇒ the run
     **refuses before spawning any workload** (fail closed).
   - `security_mode=compatible` (pilot default): ABI 0 ⇒ run proceeds,
     the receipt records `landlock.requested=false` /
     `LANDLOCK_UNAVAILABLE` event — reduced isolation is stated, never
     silent.
3. **Status channel** for per-workload apply results: ADR-0026.
4. The pilot's supported-environment statement stays Ubuntu 22.04/24.04
   x86_64 (ABI ≥ 1); the Security Limitations page must say that
   compatible mode on an ABI-0 kernel runs without Landlock and says so
   in the receipt.

## Consequences

- No run ever claims Landlock enforcement it does not have: masking
  keeps real enforcement on old kernels; ABI 0 is either abort
  (hardened) or a recorded downgrade (compatible).
- Cross-test `test_mask_matches_host_module` keeps the duplicated
  tables honest.
- Not covered here: whether the pilot should ship `workflo run` with a
  hardened flag (see `docs/backlog.md` BL-01).

## Alternatives considered

- Abort on any ABI < newest — rejected: would refuse every currently
  supported Ubuntu for rights the workload doesn't need.
- Upgrade handled rights at runtime — impossible: ABI is a kernel
  property, not a config.
