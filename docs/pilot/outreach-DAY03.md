# Partner outreach — Day 3 draft (2026-12-23)

Owner of sending: **the founder** (the agent has no mail access and must
not invent real people's addresses). This file is the draft required by
plan Day 3: invite list structure (12 slots ≥ 10 candidates) + message +
follow-up. Acceptance "outreach sent to ≥10 candidates" flips to met once
the founder sends.

## Who we want (from PRD §4)

- **P1 Security / DevSecOps engineers** (primary): care about proving
  containment of untrusted code — PRs, dependencies, AI output.
- **P2 Platform engineers** (primary): want a drop-in runner with stable
  exit codes and honest failure states.
- Not recruiting: enterprise buyers, generic "AI tool" users, P3 agent
  teams (later).

## Candidate list — fill names, then send (12 slots)

| # | Channel / where to look | Candidate (fill) | Sent | Replied |
|---|---|---|---|---|
| 1 | Your direct network — ex-coworkers in AppSec/DevSecOps | | | |
| 2 | Your direct network — platform/SRE leads | | | |
| 3 | Security Slack/Discord you're in (e.g. AppSec, DevSecOps communities) — active members who answer "how do you prove a sandbox worked?" | | | |
| 4 | InfoSec Twitter/Mastodon/Bluesky — people posting about sandbox escapes, CI supply chain | | | |
| 5 | Local Bengaluru security meetups / OWASP chapter | | | |
| 6 | Hacker News "Who is hiring"/Show HN regulars in DevSecOps | | | |
| 7 | GitHub — maintainers of hostile-repro / security-test repos who'd enjoy attacking Workflo | | | |
| 8 | LinkedIn — DevSecOps group, 2nd-degree contacts | | | |
| 9 | Prior users of similar tools (gVisor/Firecracker/E2B users asking for attestations) | | | |
| 10 | Design-partner pipelines from the pilot plan doc (if any listed) | | | |
| 11 | University/industry contacts in systems security | | | |
| 12 | Warm intro via any advisor/investor network | | | |

Target: ≥10 sent on Day 3, ≥15 candidates in pipeline by Day 5, 4-10
confirmed by Gate 2 (Day 14). Track replies in this table.

## Message template (email or DM — keep it short)

Subject: **Early access: verify a sandbox run's receipt on your own machine**

> Hi [name] —
>
> I'm building **Workflo**: run code you don't fully trust in an isolated
> environment, get a **signed receipt** you can verify offline — what ran,
> under what isolation, whether cleanup was proven. A signature proves
> integrity and authenticity only; we never merge that into one "secure"
> badge. Tamper-evident, with published limitations.
>
> I'm running a 7-day design-partner pilot (Jan 6-12) with 4-10 people
> from security and platform teams. What you'd do:
>
> 1. Install the CLI (`npm i -g`) on a clean Ubuntu box, run it against a
>    repo — first receipt in ≤15 min from the docs;
> 2. Try to break it — hostile repos are welcome (we run a 15+ case
>    adversarial suite ourselves);
> 3. Verify one of our receipts **on your machine, offline**, and tell us
>    where the trust story is weak.
>
> In return: direct access to the builder, your findings shaped the
> roadmap, free during the pilot.
>
> Interested? Reply with one line about what you'd attack first.
>
> — [founder], Workflo — "Software execution. Independently verified."
> [repo/docs link] · [limitations page link]

Rules (CONTEXT §14 / PRD §9): no "secure"/"tamper-proof"/"production"
words; link the Security Limitations page (DI-004 — must exist before
pilot start, Day 13); don't promise dates we haven't frozen.

## Follow-up

- No reply in 3 days → one short bump with the demo-format line: "live
  CLI walkthrough + receipt inspector,15 minutes, your call."
- Interested → book a 30-min slot during Days 15-20 (feedback round 1
  needs 3 sessions; round 2 brings total ≥6).
- Log every send/reply in the table above; STATUS + day-log reference
  this file for the Day-3 acceptance item.
