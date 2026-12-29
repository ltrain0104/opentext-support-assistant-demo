# OpenText Support Assistant

This independent prototype demonstrates how an AI assistant can help a customer find product guidance and prepare a support request.

A customer wants to compare two StarTeam folders before merging them. The assistant finds the relevant manual, asks which release they use and shows the reviewed steps for that release. If the customer cannot confirm the version, it offers an editable summary for support. The customer decides what to share. The application never submits a ticket.

## Review the assessment

| Assignment | Where to start |
| --- | --- |
| Working support assistant | [Run the demo](#run-the-demo), inspect the [request flow](docs/service-management.md#what-runs-today) or open the [Python service](src/service.py). The [deployment script](deploy/local.py) and [CI workflow](.github/workflows/ci.yml) reproduce the local setup and automated checks. |
| OpenText Service Management | [Proposed architecture](docs/service-management.md#proposed-production-boundary) covers identity, data flows, authorization and approval. [Rollout and support](docs/service-management.md#rollout-and-support) identifies owners, monitoring and criteria for enabling case access. |
| AI use and review | [Disclosure and session register](docs/ai/README.md) explains the decisions, corrections and gaps in the record. Reviewed Claude Code material covers the [product registry](docs/ai/reviewed/session-01.md), [conversation policy](docs/ai/reviewed/01-conversation.txt) and [retrieval](docs/ai/reviewed/02-retrieval.txt). |

## Run the demo

From the repository root, use Python 3.12–3.14 with `pip` and `venv`. The launcher creates `.venv` if needed, installs the selected dependencies and starts a local server. Installation requires network access. Add `--skip-install` to reuse an environment with the same dependencies. Stop the server with **Ctrl+C**.

### Scripted demo without credentials

```sh
python deploy/local.py synthetic
```

Open [the demo on port 8003](http://127.0.0.1:8003/). Use the example buttons. This mode accepts scripted messages and simulates search without calling either provider. The StarTeam procedure comes from a reviewed public manual.

| Start a new conversation for each row | Expected result |
| --- | --- |
| **Compare StarTeam folders**, then **Provide StarTeam version** | The assistant asks for the release. The reply supplies 17.3 and reveals four steps with a citation. |
| **Compare StarTeam folders**, then **Unsure of version** | The assistant withholds the steps and prepares an editable support summary. |
| **Conflicting guidance** | Two simulated sources disagree. The assistant offers a draft and a product link. |
| **Importer downloads** | The link points to Content Server Importer. Access to downloads depends on the customer's account. |

### Live chat with My OpenText and Anthropic

Use a trusted workstation with Chrome, an authorized My OpenText account and a billable Anthropic API key. **Use fictional customer questions only.** Anthropic receives the message and limited context. My OpenText receives product and search terms. A second model call may include public manual passages.

```sh
python deploy/local.py live
```

1. Enter the API key at the hidden terminal prompt. Open [live chat on port 8004](http://127.0.0.1:8004/).
2. Ask “How do I compare two folders in StarTeam before merging them?” Sign in only in the separate Chrome window. Leave it open. If the search pauses at the homepage, select **Continue search** in chat.
3. If prompted, reply `17.3`. Check the source and release. Start a **New conversation** and ask “How do I create a checkpoint in UFT One?” Expand **Supporting passage** if a generated answer appears. Results vary by account, search ranking and model output.
4. Select **Disconnect OpenText** when finished. Refreshing the tab or starting a new conversation can reuse the temporary sign-in. The app ends reuse after 30 minutes without a lookup or earlier if access fails.

### Test a live StarTeam search

To check the search API independently of the model, use an interactive terminal with Chrome and My OpenText access. These PowerShell commands use the project environment created above.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-portal.txt
.\.venv\Scripts\python.exe -m src.app --mode portal --search live --once
```

Sign in through Chrome, then return to the terminal and press **Enter**. This check uses a scripted question and a real search. Look for `results` and the title and URL of the reviewed guide. The window closes after the lookup. No Anthropic key is needed.

## How the assistant decides what to show

The [FastAPI application](src/web.py) passes each turn to the [conversation service](src/service.py). In live mode Anthropic interprets the request. Python validates the extracted fields and controls which destinations, evidence and actions the customer sees.

- **Product resources.** A [four-product snapshot](fixtures/products.json) of the [OpenText directory](https://my.opentext.com/support/products/) keeps product links distinct. An explicitly named product outside the snapshot can still be searched.
- **Reviewed procedures.** The [My OpenText search API](https://my.opentext.com/api/web/support/search-results?start=1&maxResults=5&text=*) uses the operator's signed-in session. A result must match the [reviewed source and release](docs/product-sources.md#reviewed-guidance) before the assistant shows version-specific steps.
- **General questions.** The [public manual reader](src/public_docs.py) independently retrieves up to two eligible English HTML manuals from `admhelp.microfocus.com`. The [answer validator](src/answers.py) checks references, quotations and numbers. A quotation can be accurate even when the model misinterprets it.

I chose live retrieval for the pilot so the assistant can use current search results without maintaining a separate index. The [architecture decisions](docs/decisions.md) explain the trade-offs. The [production proposal](docs/service-management.md) describes when hybrid retrieval would justify the extra work to keep content and permissions current.

## Evaluation

Run these commands from a Git checkout after installing the application dependencies. On macOS or Linux, use `.venv/bin/python` in place of the Windows executable.

```powershell
.\.venv\Scripts\python.exe tools/check_setup.py
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

**Automated checks.** The full Python 3.14 run passed 568 tests with simulated providers. CI runs on pull requests to `main` and pushes to `main` across Python 3.12, 3.13 and 3.14. Each version runs with and without application dependencies.

**Live observations.** The [recorded trials](docs/acceptance.md#public-manual-answer-checks) produced four reviewed StarTeam steps and five cited UFT One points. A Notification Agent question returned a draft despite a relevant manual. A separate answer omitted a Windows version restriction. The subsequent safeguards have automated coverage only. These examples do not establish an accuracy rate.

## Operating limits and recovery

The prototype binds to `127.0.0.1` for one operator. The portal handles sign-in. The app keeps browser credentials and authenticated result excerpts out of model requests. Private case access, durable audit records and ticket submission remain [proposed capabilities](docs/service-management.md#rollout-and-support).

Check [local status](http://127.0.0.1:8004/api/status) and the search outcome separately. If sign-in expires, disconnect and retry the question. If generated answers appear unreliable, restart with `python deploy/local.py live --links-only` to skip public page retrieval and the second model call. Interpretation still uses Anthropic.

<details>
<summary>Additional run options for development and troubleshooting</summary>

The [VS Code workspace](OpenText.code-workspace) includes launch tasks. Run one server at a time. The following PowerShell examples assume the project environment is installed.

| Purpose | Command |
| --- | --- |
| Scripted chat without retrieval on port 8000 | `.\.venv\Scripts\python.exe -m src.app --mode offline` |
| Simulate a denied search on port 8003 | `.\.venv\Scripts\python.exe -m src.app --mode offline --search synthetic_denied --port 8003` |
| Check portal access once at startup, then use scripted chat on port 8001 | `.\.venv\Scripts\python.exe -m src.app --mode portal --port 8001` |
| Check portal access once at startup, then use Anthropic on port 8002 | `.\.venv\Scripts\python.exe -m src.app --mode live --check-portal --prompt-key --port 8002` |
| Choose a separate answer model on port 8004 | `.\.venv\Scripts\python.exe -m src.app --mode live --search live --prompt-key --synthesis-model MODEL_ID --port 8004` |

Use `synthetic_unavailable` or `synthetic_no_matches` for other failure cases. Portal commands require `requirements-portal.txt`. The startup checks use a wildcard search and require **Enter** in the terminal after sign-in. Use the live search profile for question-driven My OpenText lookups. See the [source review](docs/product-sources.md) and [retrieval limitations](docs/decisions.md#phase-1b-retrieval-design).

</details>
