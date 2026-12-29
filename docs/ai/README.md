# AI disclosure and session register

## Coding sessions

I used Claude Code to implement and test the product registry, conversation policy and retrieval logic. I used ChatGPT and Codex for planning, independent checks, live search, cited answers, deployment configuration and the Service Management proposal. Codex also helped prepare the redacted exports and this public snapshot. I chose the scope of the pilot, tested the live experience and decided how the assistant should handle uncertainty and escalation.

| Evidence | What to look for |
| --- | --- |
| [Product registry](reviewed/session-01.md) | The candidate corrected an assumption about the shared portal URL and assigned final link selection to the application. This is a partial terminal capture. |
| [Conversation policy](reviewed/01-conversation.txt) | Lines 87–108 request regression tests and positive validation after eight additional failures. Lines 552–560 show a failing test. Lines 1362–1444 report the fixes and 187 passing tests at that point. |
| [Retrieval and access checks](reviewed/02-retrieval.txt) | Lines 4361–4393 describe a restricted listing with missing metadata. Lines 4847–4883 explain the failed cases, correction and remaining limitation. |

Both text exports show conversation compaction. Earlier turns and collapsed tool output are missing. The files preserve the visible order and line numbers. Bracketed edits mask local paths, account details, contact and credential examples, selected identifiers and promotional text. Whitespace and line endings were normalized. A substantially overlapping retrieval export and a short server status export were excluded. No missing dialogue was reconstructed.

## Decisions and corrections

- **Product links.** I challenged the assumption that each product would have a unique portal URL. The application selects the final destination from validated records. The model extracts the customer's intent.
- **Clarification.** A review showed that changing the requested resource could silently discard a question about version support. The correction preserves the lifecycle notice during confirmation. The service tests cover accepting and rejecting the change.
- **Access.** A search result could appear to match a guide even when the listing lacked the metadata needed to establish access. The retrieval checks now set that listing aside. The transcript records the failing cases and the limits of the fix.
- **Live answers.** I wanted customers to receive useful answers beyond the original scripted example. Testing a wider range of questions exposed an answer that omitted a Windows version restriction. Codex added context around citations and restricted generated registry guidance. The [evaluation record](../acceptance.md#public-manual-answer-checks) distinguishes live observations from subsequent automated checks.

## Capture routine

The session briefs at the repository root record the planned work. The three linked captures show the available exchanges. Keep raw exports outside version control, review them for sensitive material and preserve failed attempts and corrections. The [decision log](../decisions.md) documents the reasoning behind changes across iterations. Earlier review and commit references in the records describe development before this snapshot.
