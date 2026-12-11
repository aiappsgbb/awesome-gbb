---
schema_version: 2
freshness_tier: B
automation_tier: auto
upstream:
  type: pypi
  notes: |
    Unreleased delegated-auth candidate; detailed evidence is in the validation notes.
    Resource-server, management and Hosted environments
    are separate. Import validation never certifies real delegated OAuth.
    Connection definitions target azure.ai.connections 1.0.0-beta.6 (azd >=1.27.1).
packages:
  - name: fastmcp
    source: pypi
    version: "2.14.7"
    upstream_changelog: https://pypi.org/project/fastmcp/#history
    hold_below: "3.0.0"
    hold_reason: KI-001
  - name: mcp
    source: pypi
    version: "1.29.0"
    upstream_changelog: https://pypi.org/project/mcp/#history
    hold_below: "2.0.0"
    hold_reason: KI-001
    notes: Resource-server environment only. The Hosted environment separately uses mcp ~=2.3.0 (hosting requires >=2.2,<3).
  - name: PyJWT
    source: pypi
    version: "2.10.1"
    upstream_changelog: https://pypi.org/project/PyJWT/#history
  - name: azure-ai-projects
    source: pypi
    version: "2.11.0"
    upstream_changelog: https://pypi.org/project/azure-ai-projects/#history
    notes: Management and Hosted both use ~=2.11.0 in separate environments; Foundry provider 1.16.2 allows <3.
  - name: azure-mgmt-resource
    source: pypi
    version: "26.0.0"
    upstream_changelog: https://pypi.org/project/azure-mgmt-resource/#history
    notes: ARM client for the 2026-05-01 OAuth connection contract. 26.x exposes it only as azure.mgmt.resource.resources.ResourceManagementClient with keyword-only api_version.
  - name: agent-framework-core
    source: pypi
    version: "1.26.0"
    upstream_changelog: https://pypi.org/project/agent-framework-core/#history
  - name: agent-framework-openai
    source: pypi
    version: "1.18.2"
    upstream_changelog: https://pypi.org/project/agent-framework-openai/#history
    notes: Provider 1.18.2 requires agent-framework-core >=1.26.
  - name: agent-framework-foundry
    source: pypi
    version: "1.16.2"
    upstream_changelog: https://pypi.org/project/agent-framework-foundry/#history
  - name: agent-framework-foundry-hosting
    source: pypi
    version: "1.0.0b261112"
    upstream_changelog: https://pypi.org/project/agent-framework-foundry-hosting/#history
  - name: azure-ai-agentserver-core
    source: pypi
    version: "2.3.0"
    upstream_changelog: https://pypi.org/project/azure-ai-agentserver-core/#history
  - name: azure-ai-agentserver-responses
    source: pypi
    version: "2.4.0"
    upstream_changelog: https://pypi.org/project/azure-ai-agentserver-responses/#history
  - name: azure-ai-agentserver-invocations
    source: pypi
    version: "1.3.0"
    upstream_changelog: https://pypi.org/project/azure-ai-agentserver-invocations/#history
docs_to_revalidate:
  - https://learn.microsoft.com/azure/foundry/agents/how-to/mcp-authentication
  - https://learn.microsoft.com/azure/foundry/agents/how-to/tools/tool-authentication
  - https://learn.microsoft.com/agent-framework/integrations/by-component/tools/foundry-toolbox
  - https://learn.microsoft.com/azure/foundry/agents/how-to/virtual-networks
  - https://learn.microsoft.com/entra/identity-platform/v2-oauth2-on-behalf-of-flow
  - https://learn.microsoft.com/azure/foundry/agents/how-to/tools/fabric-iq
  - https://learn.microsoft.com/graph/permissions-selected-overview
  - https://learn.microsoft.com/entra/identity-platform/claims-challenge
  - https://learn.microsoft.com/office365/servicedescriptions/microsoft-agent-365/microsoft-agent-365
  - https://learn.microsoft.com/azure/foundry/agents/concepts/user-delegation
  - https://learn.microsoft.com/azure/foundry/agents/how-to/configure-user-delegation
  - https://learn.microsoft.com/azure/foundry/agents/how-to/configure-agent-endpoint-authorization
  - https://learn.microsoft.com/microsoft-agent-365/admin/sharepoint-integration
known_issues:
  - id: KI-001
    description: Hosting 1.0.0b261112 requires MCP >=2.2,<3, so the Hosted environment uses MCP 2.3. The resource-server environment stays independently on FastMCP 2.14.7 / MCP 1.29 because FastMCP 2.14 and 3.0 require MCP <2; the hold applies only to that server environment. Keep the independent jobs cohort unchanged.
    upstream_url: https://pypi.org/project/fastmcp/2.14.7/
    status: open
    workaround_location: SKILL.md Local recipe
  - id: KI-002
    description: Native Hosted/direct caller propagation and late Toolbox consent/revocation are not certified by this pinned cohort. Hosting 1.0.0b261112 still converts Toolbox consent only during agent initialization (source-reviewed).
    upstream_url: https://learn.microsoft.com/agent-framework/integrations/by-component/tools/foundry-toolbox
    status: open
    workaround_location: SKILL.md Released support and remaining acceptance
  - id: KI-003
    description: Custom OAuth creation can fail when the generated connector definition does not meet DirectInvoke OpenAPI 3 requirements; recovery evidence is recorded separately.
    upstream_url: https://learn.microsoft.com/azure/foundry/agents/how-to/mcp-authentication
    status: closed_upstream_fixed
    workaround_location: SKILL.md Connection setup
validation:
  requires: [pypi]
  runnable: true
  script: |
    #!/usr/bin/env bash
    set -euo pipefail
    python -m venv server
    server/bin/pip install --quiet "fastmcp~=2.14.7" "mcp~=1.29.0" "PyJWT[crypto]~=2.10.1"
    server/bin/python -c "from fastmcp.server.auth import RemoteAuthProvider, TokenVerifier; from jwt import PyJWKClient; print('ok auth server imports LOCAL ONLY')"
    python -m venv management
    management/bin/pip install --quiet "azure-ai-projects~=2.11.0" "azure-identity~=1.27.0" "azure-mgmt-resource~=26.0.0"
    management/bin/python -c "from azure.mgmt.resource.resources import ResourceManagementClient; from azure.ai.projects.models import MCPTool, MCPToolboxTool; assert MCPTool(server_label='demo', server_url='https://mcp.example.com/mcp', project_connection_id='demo').as_dict()['project_connection_id'] == 'demo'; print('ok auth management imports LOCAL ONLY')"
    python -m venv hosted
    hosted/bin/pip install --quiet "agent-framework-core~=1.26.0" "agent-framework-openai~=1.18.2" "agent-framework-foundry~=1.16.2" "agent-framework-foundry-hosting==1.0.0b261112" "azure-ai-agentserver-core~=2.3.0" "azure-ai-agentserver-responses~=2.4.0" "azure-ai-agentserver-invocations~=1.3.0" "azure-ai-projects~=2.11.0" "azure-identity~=1.27.0" "mcp~=2.3.0"
    hosted/bin/python -c "from agent_framework.foundry import FoundryChatClient; from agent_framework_foundry_hosting import FoundryToolbox, ResponsesHostServer; print('ok auth hosted imports LOCAL ONLY')"
    server/bin/pip check
    management/bin/pip check
    hosted/bin/pip check
  expected_output:
    - "ok auth server imports LOCAL ONLY"
    - "ok auth management imports LOCAL ONLY"
    - "ok auth hosted imports LOCAL ONLY"
last_validated: 2026-11-30
validated_by: copilot-bot
known_issues_count: 2
---

# Dependency contract and separate live evidence

The manifests are independently resolved. Local policy/HTTP tests use locally
generated signing keys; the pin script itself uses no Entra tokens, resource
access or OAuth grants. See the
[validation notes](../../../docs/maintenance/foundry-mcp-auth-validation.md)
for live results, source binding and remaining gates. Machine-readable
validation dates and issue states above are freshness metadata, not release approval.
The Microsoft-resource links also track documentation-only readiness
profiles. Their presence does not make the import script a licensed-service
test or add a downstream token-exchange implementation.

The 2026-11-30 refresh moved Hosted to the core 1.26 / hosting 1.0.0b261112 /
Agent Server Responses 2.4 / Projects 2.11 / MCP 2.3 family and management to
Projects 2.11 / azure-mgmt-resource 26. The source-reviewed hosting release
still converts Toolbox consent only during initialization and does not close
all four user-context/consent paths; it now resolves platform caller headers
per Toolbox operation and rebinds the MCP session when they change. That is
not delegated-flow certification. The resource-server cohort is unchanged.
Earlier inspected release (core 1.17 / hosting 1.0.0b260903 / Projects 2.6)
is retained as history.

Release evidence:
[Toolbox transport](https://github.com/microsoft/agent-framework/blob/python-1.13.0/python/packages/foundry_hosting/agent_framework_foundry_hosting/_toolbox.py),
[newer initialization-only consent handler](https://github.com/microsoft/agent-framework/blob/python-1.17.0/python/packages/foundry_hosting/agent_framework_foundry_hosting/_responses.py#L557-L615),
[SDK bridge retaining static authorization](https://github.com/Azure/azure-sdk-for-python/blob/azure-ai-projects_2.6.0/sdk/ai/azure-ai-projects/samples/agents/tools/sample_toolboxes_with_search.py#L68-L103).
