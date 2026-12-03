---
schema_version: 2
freshness_tier: B
automation_tier: auto

upstream:
  type: pypi
  notes: |
    Tier-B package wrapper around the Microsoft Agent Framework Python
    packages. Package drift is detected through the PyPI versions below.
    The 1.26.0 contract was audited from the installed wheels on
    2026-11-30. Historical audit evidence only: Python tag python-1.14.0,
    commit ae7fa3389c8f70b3ed702b0e04b85a3ee62b1bd1, in
    github.com/microsoft/agent-framework, which returned 404 on 2026-11-29
    and 2026-11-30, so known issues are tracked through PyPI pages.

packages:
  - name: agent-framework
    source: pypi
    version: "1.26.0"
    upstream_changelog: https://pypi.org/project/agent-framework/#history
  - name: agent-framework-core
    source: pypi
    version: "1.26.0"
    upstream_changelog: https://pypi.org/project/agent-framework-core/#history
  - name: agent-framework-foundry
    source: pypi
    version: "1.16.2"
    upstream_changelog: https://pypi.org/project/agent-framework-foundry/#history
  - name: agent-framework-foundry-hosting
    source: pypi
    version: "1.0.0b261112"
    upstream_changelog: https://pypi.org/project/agent-framework-foundry-hosting/#history
    notes: |
      Exact prerelease pin for the Agent Server Responses 2.x storage model;
      do not replace with a compatible-release range. Requires
      agent-framework-core>=1.25,<2 and mcp>=2.2,<3, so core, Foundry and
      hosting move together.
  - name: azure-ai-agentserver-core
    source: pypi
    version: "2.3.0"
    upstream_changelog: https://pypi.org/project/azure-ai-agentserver-core/#history
    notes: GA, direct ~=2.3.0 pin inside hosting b261112's >=2.1.0,<3 range.
  - name: azure-ai-agentserver-responses
    source: pypi
    version: "2.4.0"
    upstream_changelog: https://pypi.org/project/azure-ai-agentserver-responses/#history
    notes: GA, direct ~=2.4.0 pin (requires core>=2.3.0,<3) inside hosting b261112's >=2.2.0b1,<3 range.
  - name: azure-ai-agentserver-invocations
    source: pypi
    version: "1.3.0"
    upstream_changelog: https://pypi.org/project/azure-ai-agentserver-invocations/#history
    notes: GA, direct ~=1.3.0 pin inside hosting b261112's >=1.1.0,<2 range.
  - name: agent-framework-tools
    source: pypi
    version: "1.0.0b261112"
    upstream_changelog: https://pypi.org/project/agent-framework-tools/#history
    notes: Exact prerelease pin for optional shell tooling.
  - name: azure-identity
    source: pypi
    version: "1.27.1"
    upstream_changelog: https://pypi.org/project/azure-identity/#history

docs_to_revalidate:
  - https://learn.microsoft.com/agent-framework/agents/harness
  - https://learn.microsoft.com/agent-framework/agents/skills
  - https://learn.microsoft.com/agent-framework/agents/conversations/storage#persisting-sessions-across-restarts
  - https://learn.microsoft.com/azure/foundry/how-to/develop/framework-hosted-agents
  - https://pypi.org/project/agent-framework-foundry-hosting/

known_issues:
  - id: KI-001
    description: FileAccessProvider remains experimental in 1.26.0 (formerly tracked as microsoft/agent-framework#6770); treat its controls, including the 1.26 session-scoped and approval knobs, as access UX, not sandboxing.
    upstream_url: https://pypi.org/project/agent-framework-core/
    status: open
    workaround_location: SKILL.md § "Default, opt-in, and experimental feature matrix"
  - id: KI-002
    description: BackgroundAgentsProvider needed a bounded API to cancel tasks and release per-session runtime state (formerly microsoft/agent-framework#7385); Python 1.14.0 added release_session(session, cancel_running=True, timeout=30.0), unchanged in 1.26.0.
    upstream_url: https://pypi.org/project/agent-framework-core/1.14.0/
    status: closed_upstream_fixed
    workaround_location: SKILL.md § "Default, opt-in, and experimental feature matrix"
  - id: KI-003
    description: Python 1.14.0 ran after-call compaction per AgentLoopMiddleware iteration (formerly microsoft/agent-framework#7236). Revalidated in 1.26.0, where CompactionProvider.after_run_once_per_turn is True and after-run providers run once per user turn.
    upstream_url: https://pypi.org/project/agent-framework-core/1.26.0/
    status: closed_upstream_fixed
    workaround_location: SKILL.md § "Safe plan-to-execute pattern"
  - id: KI-004
    description: Upstream added Harness file-memory, shell, and code-execution samples (formerly microsoft/agent-framework#6448); agent-framework-tools remains prerelease and workdir or deny lists are not sandboxing.
    upstream_url: https://pypi.org/project/agent-framework-tools/
    status: closed_upstream_fixed
    workaround_location: SKILL.md § "Failure modes and security callouts"

validation:
  runnable: true
  requires:
    - github_only
    - pypi
  script: |
    set -euo pipefail
    : "${PIN_VALIDATION_REPO_ROOT:?PIN_VALIDATION_REPO_ROOT must point to the canonical checkout}"
    VENV="$PWD/agent-framework-harness-pin-venv"
    rm -rf -- "$VENV"
    python -m venv "$VENV"
    VENV_PYTHON="$VENV/bin/python"
    VENV_PIP="$VENV/bin/pip"
    "$VENV_PIP" install --quiet \
      "agent-framework-core~=1.26.0" \
      "agent-framework-foundry~=1.16.2" \
      "agent-framework-foundry-hosting==1.0.0b261112" \
      "azure-ai-agentserver-core~=2.3.0" \
      "azure-ai-agentserver-responses~=2.4.0" \
      "azure-ai-agentserver-invocations~=1.3.0" \
      "agent-framework-tools==1.0.0b261112" \
      "azure-identity~=1.27.1"
    "$VENV_PYTHON" \
      "$PIN_VALIDATION_REPO_ROOT/skills/agent-framework-harness/references/python/test_harness_contract.py"
  expected_output:
    - "HARNESS_SIGNATURE_OK"
    - "HARNESS_RELEASE_OK"
    - "HARNESS_DEFAULTS_OK"
    - "HARNESS_COMPACTION_OK"
    - "HARNESS_CONSTRUCTION_OK"
    - "HARNESS_RECOVERY_OK"
    - "HOSTING_IMPORT_OK"
  failure_signatures:
    - "AssertionError"
    - "ImportError"
    - "ModuleNotFoundError"
    - "FileNotFoundError"

last_validated: 2026-12-03
validated_by: copilot-bot
known_issues_count: 4
---

# Upstream pin — `agent-framework-harness`

This Tier-B pin is the machine-readable runtime contract for the canonical
offline harness smoke.

## Stable 1.26.0 factory baseline

The factory contract was re-audited from the installed 1.26.0 wheels on
2026-11-30 and validated with `agent-framework-core` 1.26.0 plus
`agent-framework-foundry` 1.16.2. The broad `agent-framework` meta-package
remains release context only and is not part of the canonical hosted
dependency set. PyPI versions drive drift detection. The earlier audit used
Python tag `python-1.14.0` (`ae7fa3389c8f70b3ed702b0e04b85a3ee62b1bd1`);
that GitHub repository now returns 404, so known issues point at PyPI pages
and keep the former issue numbers as text only.

## Exact beta hosting and tools pins

`agent-framework-foundry-hosting==1.0.0b261112` and the optional shell-tooling
package `agent-framework-tools==1.0.0b261112` are exact prerelease pins.
Prerelease refreshes require an explicit revalidation rather than cap drift.
Hosting b261112 requires `agent-framework-core>=1.25,<2` and `mcp>=2.2,<3`,
so the hosting adapter and core move together. The Agent Server packages use
the GA train (core 2.3.0, Responses 2.4.0, Invocations 1.3.0) as direct `~=`
pins instead of the former 2.1.0b1/1.1.0b1 betas.

## Verified signature defaults and ordering

The audited factory defaults set the six disable flags (`compaction`, `todo`,
`mode`, `file_memory`, `web_search`, and `tool_auto_approval`) to `False`.
`file_access_store`, `skills_provider`, `skills_paths`, `background_agents`,
`shell_executor`, and `loop_should_continue` default to `None`;
`loop_max_iterations` defaults to `10`.

Provider order is history, conditional compaction, todo, mode, file memory,
optional file access, optional skills, optional background agents, optional
shell, then caller providers. Middleware order is optional loop, tool approval,
message injection, then caller middleware.

Python 1.26.0 accepts caller middleware only as a sequence: a single
middleware object raises `TypeError: middleware must be a non-string sequence
of middleware.` (Python 1.14.0 accepted either form). The contract smoke
asserts both behaviours. `BackgroundAgentsProvider.release_session(...)`
still defaults to task cancellation with a bounded 30-second timeout, and
`CompactionProvider.after_run_once_per_turn` is `True` (KI-003 revalidated).
1.26.0 also exposes `file_access_session_scoped`,
`file_access_disable_write_tools`, `file_access_disable_readonly_tool_approval`,
`file_access_disable_write_tool_approval`,
`background_agents_wait_timeout_seconds` (default 300),
`loop_next_message`, `loop_return_final_only` and `otel_provider_name`.

## MINOR-refresh rechecks

Every MINOR refresh must re-check web-search capability detection and empty
approval-rule behavior in addition to the signature and ordering assertions.

## Hosted Agents lifecycle tracking

Track the Hosted Agents service lifecycle independently from the Python
hosting adapter's semver; a green adapter import does not establish service
lifecycle compatibility.

## Latest offline smoke

Validated on 2026-11-30 with the canonical reference smoke (Python 3.13,
agent-framework-core 1.26.0, Foundry 1.16.2, hosting 1.0.0b261112,
agent-framework-tools 1.0.0b261112, Agent Server 2.3.0/2.4.0/1.3.0):

```text
HARNESS_SIGNATURE_OK
HARNESS_RELEASE_OK
HARNESS_DEFAULTS_OK
HARNESS_COMPACTION_OK
HARNESS_CONSTRUCTION_OK
HARNESS_RECOVERY_OK
HOSTING_IMPORT_OK
```
