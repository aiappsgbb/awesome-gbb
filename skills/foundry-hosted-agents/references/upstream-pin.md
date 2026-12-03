---
schema_version: 2
freshness_tier: B
automation_tier: auto

upstream:
  type: pypi
  notes: |
    Wrapper around the Microsoft Foundry hosted-agents container-deploy GA
    SDK stack — version-pinned, no git SHA tracking. Container deploy
    (Dockerfile + unified azure.yaml + azd) is GA; source-code
    (--deploy-mode code) deploy remains a separate preview surface,
    documented in isolation in SKILL.md's preview appendix.
    Direct-copy brownfield `azd deploy` requires the active azd environment
    to carry FOUNDRY_PROJECT_ENDPOINT, the full AZURE_AI_PROJECT_ID ARM ID,
    and bare AZURE_CONTAINER_REGISTRY_ENDPOINT. Azure/azure-dev PR #8981
    wires the registry during `azd ai agent init -m <azure.yaml>
    --deploy-mode container`; copying files and skipping init does not.

packages:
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
      Beta pre-release pinned EXACT per AGENTS.md § 9.5. PEP 440 treats
      ~=1.0.0bN as >=1.0.0bN, <1.1 — pip drifts to later betas. Keep the
      exact ==1.0.0b261112 pin for this 2026-11-30 validation. This beta
      requires agent-framework-core>=1.25,<2, mcp>=2.2,<3, agentserver
      core >=2.1.0,<3, Responses >=2.2.0b1,<3 and invocations >=1.1.0,<2;
      the GA Agent Server train (core 2.3.0, responses 2.4.0,
      invocations 1.3.0) satisfies those ranges. Because of the core and
      MCP floors, the hosting adapter, Agent Framework and MCP move
      together as one family. Do NOT change the specifier shape from
      ==1.0.0bN to ~= without a corresponding AGENTS.md § 9.5 amendment.
  - name: azure-ai-agentserver-core
    source: pypi
    version: "2.3.0"
    upstream_changelog: https://pypi.org/project/azure-ai-agentserver-core/#history
    notes: |
      GA, direct ~=2.3.0 pin (MAF container profile). Moved off 2.1.0b1 on
      2026-11-29; hosting b261112 accepts >=2.1.0,<3. The direct pin keeps the validated train explicit
      instead of floating transitively. The resilient Responses profile
      pins the same GA line exactly in
      references/python/resilience/requirements.txt (KI-011).
  - name: azure-ai-agentserver-responses
    source: pypi
    version: "2.4.0"
    upstream_changelog: https://pypi.org/project/azure-ai-agentserver-responses/#history
    notes: |
      GA, direct ~=2.4.0 pin paired with core ~=2.3.0 (2.4.0 requires
      core>=2.3.0,<3) and hosting b261112 (MAF container profile). The
      resilient Responses profile pins 2.4.0 exactly (KI-011).
  - name: azure-ai-agentserver-invocations
    source: pypi
    version: "1.3.0"
    upstream_changelog: https://pypi.org/project/azure-ai-agentserver-invocations/#history
    notes: GA, direct ~=1.3.0 pin (requires core>=2.3.0,<3); within hosting b261112's >=1.1.0,<2 range.
  - name: azure-ai-projects
    source: pypi
    version: "2.11.0"
    upstream_changelog: https://pypi.org/project/azure-ai-projects/#history
    notes: |
      Direct ~=2.11.0 pin. The former <2.4 hold (KI-009) is lifted:
      agent-framework-foundry 1.16.2 declares azure-ai-projects>=2.2,<3.
      Keep this as a direct pyproject dependency so the validated Projects
      line stays explicit instead of floating transitively.
      2.3.0 was the first stable SDK release that shipped `AgentEndpointConfig`,
      `ProtocolConfiguration`, `ResponsesProtocolConfiguration`,
      `ContainerConfiguration`, and the stable `project.agents.update_details`
      method used for traffic routing (replacing the preview
      `project.beta.agents.patch_agent_details`). In 2.11.0 `project.beta`
      no longer has an `agents` group at all and
      `azure.ai.projects.operations` no longer exports `BetaAgentsOperations`.
  - name: azure-identity
    source: pypi
    version: "1.27.1"
    upstream_changelog: https://pypi.org/project/azure-identity/#history
  - name: mcp
    source: pypi
    version: "2.3.0"
    upstream_changelog: https://pypi.org/project/mcp/#history
    notes: |
      MCP 2 line, required by hosting b261112 (mcp>=2.2,<3). The former
      <2.0 hold (KI-010) is lifted.
  - name: python-dotenv
    source: pypi
    version: "1.2.2"
    upstream_changelog: https://pypi.org/project/python-dotenv/#history

docs_to_revalidate:
  - https://learn.microsoft.com/azure/foundry/agents/concepts/hosted-agents
  - https://learn.microsoft.com/azure/foundry/agents/how-to/deploy-hosted-agent
  - https://learn.microsoft.com/azure/foundry/agents/how-to/deploy-hosted-agent-code
  - https://learn.microsoft.com/azure/foundry/agents/how-to/author-azure-yaml
  - https://learn.microsoft.com/azure/foundry/agents/concepts/azure-yaml-reference
  - https://learn.microsoft.com/azure/foundry/agents/concepts/hosted-agent-permissions
  - https://learn.microsoft.com/azure/foundry/agents/how-to/install-cli-foundry-extensions
  - https://github.com/Azure/azure-dev/pull/8981
  - https://learn.microsoft.com/en-us/agent-framework/agents/skills?pivots=programming-language-python
  - https://pypi.org/project/agent-framework-core/
  - https://pypi.org/project/agent-framework-foundry/
  - https://pypi.org/project/agent-framework-foundry-hosting/
  - https://pypi.org/project/azure-ai-projects/
  - https://pypi.org/project/mcp/
  - https://learn.microsoft.com/azure/foundry/agents/concepts/long-running-agent-resilience
  - https://learn.microsoft.com/azure/foundry/agents/how-to/recover-long-running-work
  - https://learn.microsoft.com/azure/foundry/agents/how-to/stream-with-reconnect
  - https://learn.microsoft.com/azure/foundry/agents/concepts/long-running-agent-reference
  - https://github.com/Azure/azure-sdk-for-python/blob/main/sdk/agentserver/azure-ai-agentserver-responses/docs/resilient-responses-developer-guide.md
  - https://github.com/microsoft/copilot-sdk/blob/main/docs/integrations/microsoft-agent-framework.md

known_issues:
  - id: KI-001
    description: |
      GA migration (container deploy): the two-file `agent.yaml` +
      `agent.manifest.yaml` contract is retired — a single unified
      `azure.yaml` (`azure.ai.project` + `azure.ai.agent` services) is now
      the source of truth. The Responses protocol version bumped from the
      historical "v1" / "1.0.0" preview values to the current GA "2.0.0".
      Traffic-routing moved from the preview
      `project.beta.agents.patch_agent_details(agent_endpoint=AgentEndpoint(...))`
      call (which required the `Foundry-Features: AgentEndpoints=V1Preview`
      header) to the stable `project.agents.update_details(agent_endpoint=
      AgentEndpointConfig(...))` — no preview header. The agent identity now
      has implicit access to model inferencing + session storage by default;
      no postdeploy RBAC-grant step or `Foundry User` account-scope grant is
      required for the standard case (see hosted-agent-permissions doc).
    upstream_url: https://learn.microsoft.com/azure/foundry/agents/concepts/azure-yaml-reference
    status: open
    workaround_location: SKILL.md § "azure.yaml (unified hosted-agent configuration)" + § "Identity & RBAC" + § "Version rollout patterns (blue-green / canary / rollback)"
  - id: KI-002
    description: |
      MAF 1.4.0 cutover (May 2026): SDK requests ai.azure.com token audience instead of cognitiveservices.azure.com; pinned-by-sha256 orchestrator images on 1.3.x get 401 on every Responses call after Foundry data-plane rename completes. Re-build with 1.4.0 and re-import every agent version.
    upstream_url: https://pypi.org/project/agent-framework-core/1.4.0/
    status: open
    workaround_location: SKILL.md § "MAF 1.4.0 breaking changes (May 2026)"
  - id: KI-003
    description: |
      MAF 1.4.0: AzureOpenAIChatClient removed from agent_framework.azure; companion services (eval judges, sidecars, direct-AOAI code paths) must migrate to OpenAIChatClient(azure_endpoint=..., model=..., credential=...) from agent_framework.openai.
    upstream_url: https://pypi.org/project/agent-framework-core/1.4.0/
    status: open
    workaround_location: SKILL.md § "MAF 1.4.0 breaking changes (May 2026)" → AzureOpenAIChatClient → OpenAIChatClient migration
  - id: KI-005
    description: |
      MAF 1.4.0: SkillsProvider(skill_paths=...) keyword constructor removed. Causes TypeError at container startup → sticky session_not_ready on every invocation (container never becomes ready). Use SkillsProvider.from_paths(...) classmethod instead.
    upstream_url: https://pypi.org/project/agent-framework-core/1.4.0/
    status: open
    workaround_location: SKILL.md § "Skill Loading — SkillsProvider" → Constructor variants
  - id: KI-006
    description: |
      ACR layer caching produces identical per-job image digests when only the base image changed (domain files same). Foundry deduplicates create_version → new base image code never reaches the container. Fix: no_cache=True on DockerBuildRequest + ARG BUILD_TS with RUN echo $BUILD_TS.
    upstream_url: https://learn.microsoft.com/azure/container-registry/container-registry-tasks-reference-yaml
    status: open
    workaround_location: SKILL.md § "ACR layer cache trap"
  - id: KI-007
    description: |
      Foundry create_version deduplication: even with a different image tag/digest, create_version returns the existing version when env vars + metadata are identical. New base image code never reaches the container. SEPARATE from KI-006 (image-level vs version-level). Fix: add a changing env var (_BUILD_TS=timestamp) to environment_variables in create_version().
    upstream_url: https://learn.microsoft.com/azure/foundry/agents/concepts/azure-yaml-reference
    status: open
    workaround_location: SKILL.md § "MAF 1.6.0 update" → create_version deduplication trap
  - id: KI-008
    description: |
      MAF 1.8.0 (June 2026) ships two [BREAKING] markers AND triggers two
      sibling correctness improvements landing in the same MAF 1.8 refresh
      PR (beta-pin discipline fix + FoundryAgent stale-warning correction):

      (1) MAF 1.8 breaking markers — non-impact analysis:
        - agent-framework-github-copilot sub-package internal rename — not
          pinned/imported by this skill. N/A.
        - Experimental Skill abstract-class refactor in agent-framework-core —
          this skill uses the high-level SkillsProvider.from_paths(...) facade,
          not the experimental Skill ABC directly. No direct imports of
          agent_framework._skills.Skill or SkillResource from this skill's
          reference code. Hosted-agent containers don't import either symbol
          directly. Callers who want clean production logs can filter via
          warnings.filterwarnings("ignore", category=ExperimentalWarning).

      (2) Beta-pin discipline fix (bonus, refreshed alongside this
          coherent runtime pin): agent-framework-foundry-hosting is a beta
          pre-release. PEP 440 treats ~=1.0.0b261112 as >=1.0.0b261112, <1.1,
          allowing pip to drift to later betas. Keep the current exact pin
          ==1.0.0b261112 per AGENTS.md § 9.5 and the package note above; do
          NOT change the specifier shape from ==1.0.0bN to ~= without
          amending AGENTS.md § 9.5.

      (3) FoundryAgent stale-warning correction (bonus, landed alongside
          MAF 1.8 bump): SKILL.md previously carried two v1.1.1-era warnings
          marking FoundryAgent as broken (hardcoded extra_body={"agent_reference":
          ...}). FoundryAgent has been rehabilitated as of MAF 1.8.0:
          __init__ takes project_endpoint + agent_name + agent_version
          directly; extra_body is opt-in via default_options only. Exact
          version of rehabilitation between 1.1.1 and 1.8.0 not determined.
          Both stale warnings reframed as "Historical (MAF 1.1.1)" notes
          with current-version guidance.
    upstream_url: https://pypi.org/project/agent-framework-core/1.8.1/
    status: open
    workaround_location: SKILL.md § "MAF 1.8.0 update (June 2026)" → breaking markers non-impact analysis
  - id: KI-009
    description: agent-framework-foundry 1.11.0 required azure-ai-projects>=2.2,<2.4, so the hosted stack was held on azure-ai-projects 2.3. Fixed by agent-framework-foundry 1.16.2 (azure-ai-projects>=2.2,<3); the stack moved to azure-ai-projects 2.11.0 on 2026-11-30.
    upstream_url: https://pypi.org/project/agent-framework-foundry/1.16.2/
    status: closed_upstream_fixed
    workaround_location: SKILL.md § "Dependencies (pyproject.toml)"
  - id: KI-010
    description: agent-framework-foundry-hosting 1.0.0b260813 required mcp>=1.24,<2, holding hosted agents on MCP 1.29. Fixed by hosting 1.0.0b261112, which requires mcp>=2.2,<3 and agent-framework-core>=1.25; the stack moved to MCP 2.3.0 and core 1.26.0 on 2026-11-30 and keeps the GA Agent Server train (core ~=2.3.0, Responses ~=2.4.0, invocations ~=1.3.0) as direct pins.
    upstream_url: https://pypi.org/project/agent-framework-foundry-hosting/1.0.0b261112/
    status: closed_upstream_fixed
  - id: KI-011
    description: |
      Crash-resilient Responses (resilient_background, checkpoints,
      starting_after reconnect) is documented against GA
      azure-ai-agentserver-core==2.3.0 + azure-ai-agentserver-responses==2.4.0,
      used directly without the MAF hosting adapter (the MAF profile now
      pins the same GA Agent Server line).
      Learn Python snippets use ResponseEventStream.from_snapshot,
      context.conversation_chain_metadata, context.is_shutting_down and
      TaskContext.metadata, which these wheels do not expose. Without the
      opt-in, a crashed stored background response stays in_progress (Learn
      says it is marked failed).
    upstream_url: https://learn.microsoft.com/azure/foundry/agents/how-to/recover-long-running-work
    status: open
    workaround_location: references/long-running-resilience.md
  - id: KI-012
    description: |
      agent-framework-github-copilot requires github-copilot-sdk<2.0; both
      github-copilot-sdk and microsoft-copilot-sdk install the `copilot`
      import package. pip installs both without a resolver error, so the
      last wheel silently wins. Keep MAF Copilot-provider apps on SDK 1.x.
    upstream_url: https://github.com/microsoft/copilot-sdk/blob/main/docs/integrations/microsoft-agent-framework.md
    status: open
    workaround_location: SKILL.md § "Do not mix MAF Copilot adapters with Copilot SDK 2.0"
    workaround_location: SKILL.md § "Dependencies (pyproject.toml)"

validation:
  requires: [pypi]
  runnable: true
  script: |
    #!/usr/bin/env bash
    set -euo pipefail
    python3 -m venv .venv
    . .venv/bin/activate
    pip install --quiet \
      "agent-framework-core~=1.26.0" \
      "agent-framework-foundry~=1.16.2" \
      "agent-framework-foundry-hosting==1.0.0b261112" \
      "azure-ai-agentserver-core~=2.3.0" \
      "azure-ai-agentserver-responses~=2.4.0" \
      "azure-ai-agentserver-invocations~=1.3.0" \
      "azure-ai-projects~=2.11.0" \
      "azure-identity~=1.27.1" \
      "mcp~=2.3.0" \
      "python-dotenv~=1.2.2" \
      "pyyaml~=6.0"
    python - <<'PY'
    import importlib.util
    import os
    import sys
    from pathlib import Path
    import tomllib
    import yaml
    from importlib.metadata import version
    from agent_framework import Agent
    from agent_framework.foundry import FoundryChatClient
    from agent_framework_foundry_hosting import ResponsesHostServer
    from azure.ai.projects import AIProjectClient
    from azure.ai.projects.models import (
        ContainerConfiguration,
        HostedAgentDefinition,
        ProtocolVersionRecord,
    )
    from microsoft.opentelemetry import use_microsoft_opentelemetry
    from mcp import MCPError
    from opentelemetry.instrumentation.openai_v2 import OpenAIInstrumentor

    canonical_dependencies = [
        "agent-framework-core~=1.26.0",
        "agent-framework-foundry~=1.16.2",
        "agent-framework-foundry-hosting==1.0.0b261112",
        "azure-ai-agentserver-core~=2.3.0",
        "azure-ai-agentserver-responses~=2.4.0",
        "azure-ai-agentserver-invocations~=1.3.0",
        "azure-ai-projects~=2.11.0",
        "azure-identity~=1.27.0",
        "mcp~=2.3.0",
        "python-dotenv~=1.2.2",
    ]
    canonical_versions = {
        "agent-framework-core": "1.26.0",
        "agent-framework-foundry": "1.16.2",
        "agent-framework-foundry-hosting": "1.0.0b261112",
        "azure-ai-agentserver-core": "2.3.0",
        "azure-ai-agentserver-responses": "2.4.0",
        "azure-ai-agentserver-invocations": "1.3.0",
        "azure-ai-projects": "2.11.0",
        "azure-identity": "1.27.1",
        "mcp": "2.3.0",
        "python-dotenv": "1.2.2",
    }
    relative_pyproject = Path(
        "skills/foundry-hosted-agents/references/python/pyproject.toml"
    )
    relative_container = Path(
        "skills/foundry-hosted-agents/references/python/container.py"
    )
    relative_pin = Path("skills/foundry-hosted-agents/references/upstream-pin.md")

    repo_root = Path(
        os.environ.get("PIN_VALIDATION_REPO_ROOT", Path.cwd())
    ).resolve()
    pyproject_path = repo_root / relative_pyproject
    container_path = repo_root / relative_container
    pin_path = repo_root / relative_pin
    assert pyproject_path.exists(), f"missing canonical pyproject: {pyproject_path}"
    assert container_path.exists(), f"missing canonical container: {container_path}"
    assert pin_path.exists(), f"missing canonical pin: {pin_path}"
    sys.path.insert(0, str(container_path.parent))
    from hosted_contract import load_contract, validate_service, provenance
    contract = load_contract()
    profile = contract["profiles"]["maf-container-beta14"]
    manifest = yaml.safe_load((container_path.parent.parent / profile["manifest"]["path"]).read_text())
    validate_service(manifest["services"]["my-agent"], profile)
    assert provenance()["contract_version"] == contract["contract_version"]
    print("ok hosted profile and artifact provenance")

    pyproject = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
    dependencies = pyproject["project"]["dependencies"]
    assert len(dependencies) == len(canonical_dependencies)
    for dependency in canonical_dependencies:
        assert dependency in dependencies, f"canonical dependency missing: {dependency}"

    pin_text = pin_path.read_text(encoding="utf-8")
    delimiter = "-" * 3
    frontmatter_lines = []
    for line in pin_text.splitlines():
        if not frontmatter_lines and line == delimiter:
            continue
        if line == delimiter:
            break
        frontmatter_lines.append(line)
    pin = yaml.safe_load("\n".join(frontmatter_lines))
    packages = {package["name"]: package for package in pin["packages"]}
    for package_name, expected_version in canonical_versions.items():
        assert packages[package_name]["version"] == expected_version, (
            f"{package_name} version drift: {packages[package_name]['version']}"
        )

    assert "hold_below" not in packages["azure-ai-projects"]
    assert "hold_below" not in packages["mcp"]

    issues = {issue["id"]: issue for issue in pin["known_issues"]}
    assert issues["KI-009"]["status"] == "closed_upstream_fixed"
    assert issues["KI-010"]["status"] == "closed_upstream_fixed"
    assert pin["known_issues_count"] == 11
    assert len(pin["known_issues"]) == pin["known_issues_count"]

    container_spec = importlib.util.spec_from_file_location(
        "foundry_hosted_agents_container", container_path
    )
    assert container_spec and container_spec.loader, (
        f"unable to load canonical container spec: {container_path}"
    )
    container_module = importlib.util.module_from_spec(container_spec)
    sys.modules[container_spec.name] = container_module
    container_spec.loader.exec_module(container_module)
    assert container_module.Agent
    assert container_module.SkillsProvider
    assert container_module.MCPStreamableHTTPTool
    assert container_module.FoundryChatClient
    assert container_module.ResponsesHostServer
    assert callable(container_module.main)
    assert hasattr(container_module, "my_tool")
    print("ok canonical container import")

    class OfflineCredential:
        def get_token(self, *scopes, **kwargs):
            raise RuntimeError("network is outside the import smoke")
        def close(self):
            return None

    client = AIProjectClient(
        endpoint="https://example.services.ai.azure.com/api/projects/example",
        credential=OfflineCredential(),
    )
    assert callable(client.agents.update_details)
    assert not hasattr(client.beta, "agents")
    try:
        from agent_framework.azure import AzureOpenAIChatClient  # noqa: F401
        raise AssertionError("FAIL: AzureOpenAIChatClient unexpectedly still importable")
    except ImportError:
        pass
    assert ContainerConfiguration and HostedAgentDefinition and ProtocolVersionRecord
    assert Agent and FoundryChatClient and ResponsesHostServer and MCPError
    assert version("agent-framework-core").startswith("1.26.")
    assert version("agent-framework-foundry").startswith("1.16.")
    assert version("agent-framework-foundry-hosting") == "1.0.0b261112"
    assert version("azure-ai-agentserver-core").startswith("2.3.")
    assert version("azure-ai-agentserver-responses").startswith("2.4.")
    assert version("azure-ai-agentserver-invocations").startswith("1.3.")
    assert version("azure-ai-projects").startswith("2.11.")
    assert version("azure-identity").startswith("1.27.")
    assert version("mcp").startswith("2.3.")
    assert version("python-dotenv").startswith("1.2.")
    client.close()
    assert callable(use_microsoft_opentelemetry)
    assert OpenAIInstrumentor
    print("ok hosted coherent stack")
    print("ok update_details")
    print("ok otel bundle")
    PY
    deactivate

    # KI-011: resilient Responses profile + local SIGKILL recovery test (no Azure).
    REPO_ROOT="${PIN_VALIDATION_REPO_ROOT:-$PWD}"
    python3 -m venv .venv-resilience
    .venv-resilience/bin/pip install --quiet \
      -r "$REPO_ROOT/skills/foundry-hosted-agents/references/python/resilience/requirements.txt"
    .venv-resilience/bin/python -c "from importlib.metadata import version as v; assert v('azure-ai-agentserver-core') == '2.3.0' and v('azure-ai-agentserver-responses') == '2.4.0'; print('ok resilience pins')"
    .venv-resilience/bin/python -m unittest discover \
      -s "$REPO_ROOT/skills/foundry-hosted-agents/tests" -p 'test_resilient_recovery.py' -v
    echo "ok resilient recovery test"

    # KI-012: MAF Copilot adapter + Copilot SDK 2.0 overlap check.
    python3 -m venv .venv-mix
    .venv-mix/bin/pip install --quiet \
      "agent-framework-github-copilot~=2.2.0" "microsoft-copilot-sdk~=2.0.1"
    .venv-mix/bin/pip check
    .venv-mix/bin/python - <<'PY'
    from importlib.metadata import distribution, version
    owners = [
        name for name in ("github-copilot-sdk", "microsoft-copilot-sdk")
        if any(str(f) == "copilot/__init__.py" for f in distribution(name).files or [])
    ]
    print("installed", version("github-copilot-sdk"), version("microsoft-copilot-sdk"))
    assert version("github-copilot-sdk").startswith("1."), version("github-copilot-sdk")
    assert owners == ["github-copilot-sdk", "microsoft-copilot-sdk"], owners
    print("ok copilot import overlap detected")
    PY
  expected_output:
    - "ok hosted profile and artifact provenance"
    - "ok canonical container import"
    - "ok hosted coherent stack"
    - "ok update_details"
    - "ok otel bundle"
    - "ok resilience pins"
    - "ok resilient recovery test"
    - "ok copilot import overlap detected"

last_validated: 2026-12-03
validated_by: copilot-bot
known_issues_count: 11
---

# Upstream pin — `foundry-hosted-agents` skill

This Tier-B pin captures the PyPI package stack for the Microsoft Foundry hosted-agent GA container-deploy wrapper.

## 2026-11-30 family refresh (MAF 1.26 + MCP 2)

`agent-framework-foundry-hosting==1.0.0b261112` requires
`agent-framework-core>=1.25,<2` and `mcp>=2.2,<3`, so the hosting adapter,
Agent Framework and MCP move together. `agent-framework-foundry` 1.16.2
requires `azure-ai-projects>=2.2,<3`, which closes KI-009; hosting b261112
closes KI-010. Canonical stack: core 1.26.0, Foundry 1.16.2, hosting
1.0.0b261112, Agent Server core 2.3.0 / Responses 2.4.0 / Invocations 1.3.0,
`azure-ai-projects` 2.11.0, `azure-identity` 1.27.0, `mcp` 2.3.0.

Tested locally (Python 3.13, existing Foundry project, `gpt-6-luna`, no
resources created): the canonical `container.py` started on this stack;
`POST /responses` completed with a `my_tool` function call; the streaming
variant emitted `response.created` through `response.completed`; MAF
`MCPStreamableHTTPTool` on MCP 2.3.0 listed and called Microsoft Learn MCP
tools. MAF logs an `MCPDeprecationWarning` for `send_ping` under MCP 2; it is
informational. In `azure-ai-projects` 2.11.0, `project.beta` has no `agents`
group and `azure.ai.projects.operations` no longer exports
`BetaAgentsOperations`; the stable `project.agents.update_details` path is
unchanged.
