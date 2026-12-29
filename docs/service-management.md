# From product help to Service Management

**Decision**  Keep product guidance available independently of case access. Introduce authenticated case reads before enabling any write. A customer asking “Is my incident resolved?” needs a current, authorized status from the system of record. A plausible answer based on similar incidents would be a failure.

## What runs today

```mermaid
flowchart TB
  subgraph device["Single operator on a trusted workstation"]
    UI["Local tab and editable draft"] -->|Synthetic question| API["FastAPI and session policy"]
    API -->|Product and resource| D["Reviewed directory snapshot"]
    API -->|Product and keywords| B["Temporary Chrome session"]
    API -->|Candidate manual URL| R["Anonymous HTML reader"]
    V["Evidence and release checks"] -->|Answer, question, links or draft| UI
    API --> V
    D --> V
  end
  B <-->|Interactive sign-in and search| P["My OpenText"]
  B -->|Filtered results| API
  R <-->|Allowlisted HTTPS| H["Public help site"]
  R -->|Bounded text| API
  API <-->|Intent, then optional public passages| M["Anthropic"]
```

The application binds to loopback. A tab identifier supports temporary session continuity. It does not establish a customer identity. Chrome handles My OpenText credentials. The model receives user messages and limited context, so use synthetic examples only. The app does not forward browser credentials or authenticated result excerpts to the model. The portal can still see search terms.

For a StarTeam comparison, [the service](../src/service.py) checks the result against [reviewed guidance](../config/guidance.json) and requests the release when necessary. For general searches, [manual filtering](../src/manuals.py) precedes [anonymous retrieval](../src/public_docs.py). The model may propose a point with a source number and quotation. [Validation](../src/answers.py) checks the text, reference and numbers and constructs the link from the source. A valid quote can still be misinterpreted. Show evidence and offer an editable draft when the answer fails validation. No case is submitted.

## Proposed production boundary

First confirm the actual identity provider, tenant mapping, supported APIs, delegated permissions, quotas, data residency and audit obligations with OpenText. The following operations are logical contracts. No Service Management endpoint, cloud platform or unattended sign-in is assumed.

```mermaid
sequenceDiagram
    actor User
    participant App as Support service
    participant Policy as Identity and policy
    participant SM as Service Management
    participant Log as Protected audit
    User->>App: Ask for an incident status
    App->>Policy: Validate session, tenant, record and operation
    alt Denied or policy unavailable
        App->>Log: Correlation ID and decision
        App-->>User: Access unavailable, offer support without confirming existence
    else Authorized
        App->>SM: Read with user scope and field limits
        SM-->>App: Enforce record access and return permitted fields or deny
        App->>Log: Record outcome and actor
        App-->>User: Show allowed status and timestamp or generic denial
    end
    opt Separately authorized service request
        App-->>User: Preview exact fields, target and consequences
        User->>App: Confirm this revision
        App->>Policy: Recheck rights, payload digest and approval expiry
        alt Approval invalid or rights changed
            App-->>User: Stop and request a new review
        else Approved
            App->>Log: Persist operation ID and approved intent
            App->>SM: Execute once with stable request key
            alt Confirmed
                SM-->>App: Request ID
                App-->>User: Receipt with request ID
            else Timeout or ambiguous result
                App->>SM: Reconcile by operation ID before any retry
                App-->>User: Pending verification, route unresolved outcome to support
            end
            App->>Log: Record confirmed or pending state
        end
    end
```

**Identity and privacy.** Use the organization's sign-in policy and server-validated subject and tenant claims. Prefer delegated access. Require independent record authorization at the source, including attachments and related records. Use a narrowly scoped broker only if equivalent enforcement is demonstrable. Deny access when the entitlement check fails. Render status with a template and keep private case text out of model prompts and the public index. Encrypt transport and storage, separate tenants and set approved retention periods for session, audit and backup data.

**Writes.** Start with one reversible, low-impact request type. The model has no write credentials. Bind confirmation to the actor, tenant, exact payload, expiry and one-time operation ID. Apply existing service approvals. Block execution if the durable intent cannot be recorded. If duplicate prevention or reconciliation cannot be guaranteed, keep human submission. Never report success from a timeout.

## Rollout and support

| Stage and owner | Change | Evidence required to advance |
| --- | --- | --- |
| Local proof of concept · application lead | Run the [local profiles](../deploy/local.py) and inspect the [live trials](acceptance.md#public-manual-answer-checks). | Reproduce a cited result, clarification, denial and draft. Agree on a supported integration before hosting. |
| Read pilot · identity and service owners | Replace interactive Chrome with the supported user-scoped connector. Put a stateless API behind an authenticated gateway with tenant-isolated expiring state. | Test two tenants, same-tenant users with different rights, revocation mid-chat, provider outage and restricted attachments. Any unauthorized disclosure stops rollout. |
| Controlled actions · service owner | Use an approved request schema, confirmation, operation ledger and human exception queue. | Replay a duplicate click, altered fields, expired approval and a timeout after a successful write. Verify exactly one request or a pending investigation. |
| Production · platform operations | Promote a tested immutable build through separate environments using managed secrets, restricted egress, rate limits and a canary release. | Agree on service and recovery targets. Rehearse rollback, restore, on-call response and privacy incident handling. |

**Retrieval choice.** Start with live queries for freshness. Measure misses on paraphrases and exact error codes. Add hybrid keyword and vector retrieval for approved content only if it improves correct resolutions enough to justify indexing, deletion and access synchronization. Recheck access before returning content. Keep live case state authoritative.

**Operating guide.** Today, verify the mode at [local status](http://127.0.0.1:8004/api/status) and check the visible search outcome. A healthy process alone cannot prove portal access. Disconnect a stale window and retry once. For unreliable synthesis restart with `--links-only`. If the portal is unavailable, disclose the limitation and use the directory or handoff. Stop with Ctrl+C and relaunch the previous tested checkout with its own environment to roll back.

In production, the service desk owns user reports and records a correlation ID. Operations tracks latency by dependency, denial rates, empty results, citation failures, token spend and pending writes. Exclude prompts, case bodies and credentials from routine logs. Route access anomalies to security immediately, suspend affected reads and writes and preserve protected audit evidence. The knowledge owner reviews incorrect answers and can withdraw a guide. Disable writes first during rollback and reconcile outstanding operations before restoring them.

**Value test.** Compare matched tasks with portal-only users. Track time to a correct result, independently verified answers, escalations, repeat contact within seven days, satisfaction and staff minutes per 100 issues. Include model and review costs. Count abandonment separately. Reduced ticket volume is useful only if customers still resolve the issue and support effort actually falls.
