---
schema_version: 2
freshness_tier: B
automation_tier: auto

upstream:
  type: pypi
  notes: |
    Wrapper around Microsoft Foundry Toolbox GA API, stable Python management SDK, Agent Framework hosted Toolbox consumer; preview Toolbox subfeatures separately labeled. Official CLI setup uses Beta microsoft.foundry 1.0.0-beta.1, which currently bundles Beta azure.ai.toolboxes 1.0.0-beta.2.

packages:
  - name: azure-ai-projects
    source: pypi
    version: "2.11.0"
    upstream_changelog: https://pypi.org/project/azure-ai-projects/#history
    notes: Stable Toolbox management and stable ToolSearchToolboxTool.
  - name: agent-framework
    source: pypi
    version: "1.26.0"
    upstream_changelog: https://pypi.org/project/agent-framework/#history
    notes: Current core agent and MCP tool composition surface.
  - name: agent-framework-foundry-hosting
    source: pypi
    version: "1.0.0b261112"
    upstream_changelog: https://pypi.org/project/agent-framework-foundry-hosting/#history
    notes: Exact prerelease containing FoundryToolbox; requires mcp>=2.2.0,<3.
  - name: mcp
    source: pypi
    version: "2.3.0"
    upstream_changelog: https://pypi.org/project/mcp/#history
    notes: MCP 2 line required by the hosting package; the KI-002 MCP 1.x hold is lifted.

docs_to_revalidate:
  - https://learn.microsoft.com/azure/foundry/agents/how-to/install-cli-foundry-extensions
  - https://learn.microsoft.com/azure/foundry/agents/how-to/cli-project-context
  - https://learn.microsoft.com/azure/foundry/agents/how-to/tools/toolbox
  - https://learn.microsoft.com/azure/foundry/agents/how-to/tools/tool-search
  - https://learn.microsoft.com/azure/foundry/agents/concepts/tool-catalog
  - https://learn.microsoft.com/azure/foundry/agents/concepts/hosted-agent-permissions
  - https://pypi.org/project/azure-ai-projects/
  - https://pypi.org/project/agent-framework/
  - https://pypi.org/project/mcp/

known_issues:
  - id: KI-001
    description: |
      Preview-era Toolbox requests required `Foundry-Features: Toolboxes=V1Preview`. The GA Toolbox API removed that feature gate; stable clients must not depend on the header.
    upstream_url: https://learn.microsoft.com/azure/foundry/agents/how-to/tools/toolbox
    status: closed_upstream_fixed
    workaround_location: removed in foundry-toolbox v2.0.0
  - id: KI-002
    description: agent-framework-foundry-hosting 1.0.0b260730 required mcp>=1.24,<2, so MCP 2 could not resolve with the canonical FoundryToolbox consumer. Fixed in 1.0.0b261112, which requires mcp>=2.2.0,<3.
    upstream_url: https://pypi.org/project/agent-framework-foundry-hosting/1.0.0b261112/
    status: closed_upstream_fixed
    workaround_location: removed in foundry-toolbox v2.5.0 (MCP 1.x hold lifted)
  - id: KI-003
    description: |
      With agent-framework 1.26.0, agent-framework-foundry-hosting 1.0.0b261112, mcp 2.3.0 and azure-ai-projects 2.11.0, FoundryToolbox negotiates MCP 2026-07-28 and fails to connect to a Toolbox version containing ToolSearchToolboxTool: ListToolsResult validation reports cacheScope, resultType and ttlMs missing. Versions without Tool Search return those fields and work. Observed live 2026-11-30 in an existing Foundry project in an internal test subscription with disposable Toolboxes, all deleted and read back as 404. Workaround: MCPStreamableHTTPTool over mcp.Client(..., mode="legacy"), which lists tool_search and call_tool but loses FoundryToolbox per-request call-id forwarding and identity rebinding. Re-check trigger: any drift signal on the pinned agent-framework-foundry-hosting or mcp packages means re-testing Tool Search through FoundryToolbox.
    upstream_url: https://pypi.org/project/agent-framework-foundry-hosting/
    status: open
    workaround_location: references/python/tool_search_legacy.py; SKILL.md § "Tool Search"

validation:
  requires: [pypi]
  runnable: true
  script: |
    #!/usr/bin/env bash
    set -euo pipefail
    python -m venv .venv
    . .venv/bin/activate
    pip install --quiet \
      "azure-ai-projects~=2.11.0" \
      "agent-framework~=1.26.0" \
      "agent-framework-foundry-hosting==1.0.0b261112" \
      "mcp~=2.3.0"
    python - <<'PY'
    from importlib.metadata import version
    import inspect
    from agent_framework import MCPStreamableHTTPTool
    from agent_framework_foundry_hosting import FoundryToolbox
    from azure.ai.projects import AIProjectClient
    from azure.ai.projects.models import (
        ToolSearchToolboxTool,
        ToolboxSearchPreviewToolboxTool,
    )
    from mcp import Client, ClientSession
    from mcp.client.streamable_http import streamable_http_client

    class OfflineCredential:
        def get_token(self, *scopes, **kwargs):
            raise RuntimeError("network is outside the import smoke")
        def close(self):
            return None

    client = AIProjectClient(
        endpoint="https://example.services.ai.azure.com/api/projects/example",
        credential=OfflineCredential(),
    )
    assert callable(client.toolboxes.create_version)
    assert callable(client.toolboxes.get_version)
    assert callable(client.toolboxes.delete)
    assert ToolSearchToolboxTool().as_dict() == {"type": "toolbox_search"}
    assert ToolboxSearchPreviewToolboxTool().as_dict()["type"] == "toolbox_search_preview"
    assert FoundryToolbox and MCPStreamableHTTPTool and ClientSession
    assert "mode" in inspect.signature(Client.__init__).parameters
    assert "mcp_client" in inspect.signature(MCPStreamableHTTPTool.__init__).parameters
    assert "http_client" in inspect.signature(streamable_http_client).parameters
    assert version("azure-ai-projects").startswith("2.11.")
    assert version("agent-framework").startswith("1.26.")
    assert version("agent-framework-foundry-hosting") == "1.0.0b261112"
    assert version("mcp").startswith("2.3.")
    client.close()
    print("ok stable toolbox search")
    print("ok foundry toolbox current stack")
    PY
  expected_output:
    - "ok stable toolbox search"
    - "ok foundry toolbox current stack"

last_validated: 2026-11-30
validated_by: ricchi
known_issues_count: 3
---

# Upstream pin — `foundry-toolbox` skill

This Tier-B pin captures the PyPI package stack and GA Toolbox API contract for the Foundry Toolbox wrapper.

The stable Python pins below are independent of the CLI distribution. For
standalone CLI workflows, install Beta `microsoft.foundry` `1.0.0-beta.1`;
its registry metadata currently bundles Beta `azure.ai.toolboxes`
`1.0.0-beta.2`, and existing-project commands require `azd ai project set`
before `azd ai toolbox create --from-file`.

## Pinned packages

| Package | Source | Pinned version | Notes |
|---------|--------|----------------|-------|
| `azure-ai-projects` | PyPI | **2.11.0** | Stable Toolbox management and stable `ToolSearchToolboxTool` |
| `agent-framework` | PyPI | **1.26.0** | Current core agent and MCP tool composition surface |
| `agent-framework-foundry-hosting` | PyPI | **1.0.0b261112** | Exact prerelease containing `FoundryToolbox`; requires `mcp>=2.2.0,<3` |
| `mcp` | PyPI | **2.3.0** | MCP 2 line required by the hosting package; the MCP 1.x hold is lifted |

## Verification checklist

Run the `validation.script` front-matter block. Expected output contains both `ok ...` lines.

### MAF 1.26 / MCP 2 refresh evidence — 2026-11-30

`validation.script` passed locally with the specifiers above (Python 3.13).
Live acceptance used an existing Foundry project in an internal subscription,
the developer's Azure CLI identity with existing data-plane access, and
disposable Toolboxes named `tbx-live-*` with UUID suffixes. No connection,
role assignment or ARM resource was created or changed.

| Scenario | Observed result |
|---|---|
| `toolboxes.create_version` / `get_version` / `get` / `delete` on SDK 2.11.0 | Succeeded; every Toolbox read back as 404 after delete |
| Microsoft Learn MCP version, raw MCP 2 `ClientSession` | initialize (2025-11-25) and tools/list returned three `learn___` tools with `require_approval` metadata |
| Same version through `FoundryToolbox` | Connected; three `learn___` functions |
| `ToolSearchToolboxTool` + Code Interpreter version, raw MCP 2 session | tools/list returned `tool_search`, `call_tool` |
| Same version through `FoundryToolbox` | Failed: `ListToolsResult` missing `cacheScope`, `resultType`, `ttlMs` (KI-003) |
| Same version through `MCPStreamableHTTPTool` + `mcp.Client(..., mode="legacy")` | Connected; `call_tool`, `tool_search` |
| MAF 1.26 `parse_tool_results` input | `mcp.types.CallToolResult` object; extractor fixed to dump it by alias |
| Leftovers | Final project listing showed no `tbx-live*` Toolbox |

### Additional upstream-alignment evidence — 2026-09-13

Manual acceptance used disposable Toolbox versions in the existing CI project,
an isolated Azure CLI user identity, `azure-ai-projects` 2.4.0 and MCP 1.29.x.
No standing connection, role assignment or shared resource was modified.

| Scenario | Observed result |
|---|---|
| GA Toolbox version with Microsoft Learn MCP | Authenticated initialize and tools/list succeeded without a preview feature header |
| Remote tool names | Three tools discovered with the `learn___` prefix, not a dotted label |
| Canonical `fetch_approval_map` sample | Initialized MCP discovery returned all three `always` approval policies using the Streamable HTTP client |
| Copilot bridge registration/dispatch fragment | The documented handler preserved `learn___microsoft_docs_search` through discovery and a real `tools/call`; non-error content returned and cleanup readback was 404 |
| Stable `ToolSearchToolboxTool` | Discovery exposed exactly `tool_search` and `call_tool` |
| MCP source with missing downstream authentication | Service returned an actual JSON-RPC `-32006` source error |
| Canonical `toolbox_consent.py` on that live error | Raised `ToolboxConsentError`; did not misclassify it as consent or return an empty successful list |
| Disposable resources | Toolbox and all its versions deleted |

Direct and nested **positive** consent envelopes are covered by local parser
regressions using the official documented shapes. This run did not complete a
new OAuth grant, test revocation, or certify multi-user consent. The prior
hosting-stack validation date remains separate from this narrower protocol
acceptance; retain the existing GA/prerelease boundaries.

## Known issues

### KI-001 - preview Toolbox feature header

Closed upstream. The GA Toolbox API no longer requires `Foundry-Features: Toolboxes=V1Preview`; v2.0.0 removes the workaround from canonical requests.

### KI-002 - MCP 2 blocked by Agent Framework hosting

Closed upstream. `agent-framework-foundry-hosting==1.0.0b260730` required
`mcp>=1.24,<2`; the released
[1.0.0b261112](https://pypi.org/project/agent-framework-foundry-hosting/1.0.0b261112/)
requires `mcp>=2.2.0,<3`, and the 2026-11-30 live acceptance above ran on
MCP 2.3.0. The MCP 1.x hold is lifted. Audit: originally tracked as
microsoft/agent-framework issue 7446, a repository that no longer resolves.

### KI-003 - Tool Search versions fail through `FoundryToolbox` on MCP 2

Open. On `agent-framework` 1.26.0, `agent-framework-foundry-hosting`
1.0.0b261112, `mcp` 2.3.0 and `azure-ai-projects` 2.11.0, `FoundryToolbox`
negotiates MCP 2026-07-28. The Tool Search `tools/list` result omits
`cacheScope`, `resultType` and `ttlMs`, so `ListToolsResult` validation fails
and the Toolbox cannot connect. Observed live on 2026-11-30 (see evidence
above). Use `references/python/tool_search_legacy.py`
(`MCPStreamableHTTPTool` over `mcp.Client(..., mode="legacy")`) for Tool Search
versions; it loses `FoundryToolbox` per-request call-id forwarding and
identity rebinding. The freshness detector tracks both pinned packages: any
drift signal on `agent-framework-foundry-hosting` or `mcp` is the trigger to
re-test Tool Search through `FoundryToolbox` and close KI-003 when it passes.
