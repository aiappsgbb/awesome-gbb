"""Regression tests for the Foundry IQ GA-versus-preview contract."""

from __future__ import annotations

import importlib.util
import inspect
import io
import json
import os
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

import yaml


ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / "skills" / "foundry-iq-agent-integration" / "SKILL.md"
PRD = ROOT / "skills" / "foundry-iq-agent-integration" / "PRD.md"
ENV_SAMPLE = ROOT / "skills" / "foundry-iq-agent-integration" / ".env.sample"
CI_ENV_SAMPLE = ROOT / ".env.ci.example"
PLUGIN = ROOT / "plugin.json"
MARKETPLACE = ROOT / ".github" / "plugin" / "marketplace.json"
REQUIREMENTS = ROOT / "skills" / "foundry-iq-agent-integration" / "requirements.txt"
PIN = ROOT / "skills" / "foundry-iq-agent-integration" / "references" / "upstream-pin.md"
KNOWLEDGE_AGENT_MANAGER = (
    ROOT / "skills" / "foundry-iq-agent-integration" / "scripts" / "knowledge_agent_manager.py"
)
KNOWLEDGE_BASE_MANAGER = (
    ROOT / "skills" / "foundry-iq-agent-integration" / "scripts" / "knowledge_base_manager.py"
)
MODEL_ACCESS_MODULE = (
    ROOT / "skills" / "foundry-iq-agent-integration" / "test-fixture" / "infra" / "foundry-model-access.bicep"
)
AZURE_OPENAI_CLIENT = (
    ROOT / "skills" / "foundry-iq-agent-integration" / "scripts" / "azure_openai_client.py"
)
FIXTURE = ROOT / "skills" / "foundry-iq-agent-integration" / "test-fixture" / "consumer_prompt.md"
LIVE_SMOKE = ROOT / "skills" / "foundry-iq-agent-integration" / "test-fixture" / "live_smoke.py"
AZURE_YAML = ROOT / "skills" / "foundry-iq-agent-integration" / "test-fixture" / "azure.yaml"
INFRA = ROOT / "skills" / "foundry-iq-agent-integration" / "test-fixture" / "infra" / "main.bicep"
INFRA_PARAMETERS = (
    ROOT
    / "skills"
    / "foundry-iq-agent-integration"
    / "test-fixture"
    / "infra"
    / "main.parameters.json"
)
SEARCH_MODULE = (
    ROOT / "skills" / "foundry-iq-agent-integration" / "test-fixture" / "infra" / "search.bicep"
)
DEPS = ROOT / ".github" / "skill-deps.yml"

GA_KINDS = {"searchIndex", "azureBlob", "indexedOneLake", "web"}
GA_KINDS_2026_10 = GA_KINDS | {"indexedSql", "file", "indexedSharePoint"}
PREVIEW_KINDS_2026_10 = {
    "remoteSharePoint",
    "fabricDataAgent",
    "fabricOntology",
    "mcpServer",
    "workIQ",
}
PREVIEW_KINDS = {
    "indexedSql",
    "file",
    "indexedSharePoint",
    "remoteSharePoint",
    "fabricDataAgent",
    "fabricOntology",
    "mcpServer",
    "workIQ",
}


def _frontmatter(text: str) -> dict:
    return yaml.safe_load(text.split("---", 2)[1])


def _availability_rows(skill: str, column: int = 1) -> dict[str, str]:
    match = re.search(
        r"<!-- GA_KNOWLEDGE_SOURCE_MATRIX_START -->"
        r"(.*?)"
        r"<!-- GA_KNOWLEDGE_SOURCE_MATRIX_END -->",
        skill,
        re.DOTALL,
    )
    if not match:
        raise AssertionError("Foundry IQ availability matrix markers are missing")

    rows: dict[str, str] = {}
    for line in match.group(1).splitlines():
        cells = [cell.strip().strip("`") for cell in line.strip().strip("|").split("|")]
        if len(cells) >= 3 and cells[0] not in {"Wire kind"} and not cells[0].startswith("---"):
            rows[cells[0]] = cells[column]
    return rows


def _load_knowledge_agent_manager():
    spec = importlib.util.spec_from_file_location(
        "foundry_iq_knowledge_agent_manager",
        KNOWLEDGE_AGENT_MANAGER,
    )
    if spec is None or spec.loader is None:
        raise AssertionError("could not load knowledge_agent_manager.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_knowledge_base_manager():
    spec = importlib.util.spec_from_file_location(
        "foundry_iq_knowledge_base_manager",
        KNOWLEDGE_BASE_MANAGER,
    )
    if spec is None or spec.loader is None:
        raise AssertionError("could not load knowledge_base_manager.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_azure_openai_client():
    spec = importlib.util.spec_from_file_location(
        "foundry_iq_azure_openai_client",
        AZURE_OPENAI_CLIENT,
    )
    if spec is None or spec.loader is None:
        raise AssertionError("could not load azure_openai_client.py")
    module = importlib.util.module_from_spec(spec)
    openai_stub = ModuleType("openai")
    openai_stub.AzureOpenAI = object
    with patch.dict(sys.modules, {"openai": openai_stub}):
        spec.loader.exec_module(module)
    return module


def _load_live_smoke():
    spec = importlib.util.spec_from_file_location(
        "foundry_iq_live_smoke",
        LIVE_SMOKE,
    )
    if spec is None or spec.loader is None:
        raise AssertionError("could not load live_smoke.py")
    module = importlib.util.module_from_spec(spec)
    azure_stub = ModuleType("azure")
    azure_stub.__path__ = []
    identity_stub = ModuleType("azure.identity")
    identity_stub.DefaultAzureCredential = object
    requests_stub = ModuleType("requests")
    with patch.dict(
        sys.modules,
        {
            "azure": azure_stub,
            "azure.identity": identity_stub,
            "requests": requests_stub,
        },
    ):
        spec.loader.exec_module(module)
    return module


class FoundryIqGaContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.skill = SKILL.read_text(encoding="utf-8")
        cls.prd = PRD.read_text(encoding="utf-8")
        cls.env_sample = ENV_SAMPLE.read_text(encoding="utf-8")
        cls.requirements = REQUIREMENTS.read_text(encoding="utf-8")
        cls.pin = PIN.read_text(encoding="utf-8")
        cls.live_smoke = LIVE_SMOKE.read_text(encoding="utf-8") if LIVE_SMOKE.exists() else ""

    def test_skill_declares_stable_api_and_exact_ga_kinds(self) -> None:
        rows_2026_10 = _availability_rows(self.skill, column=1)
        rows_2026_04 = _availability_rows(self.skill, column=2)
        for rows, ga_kinds, preview_kinds in (
            (rows_2026_10, GA_KINDS_2026_10, PREVIEW_KINDS_2026_10),
            (rows_2026_04, GA_KINDS, PREVIEW_KINDS),
        ):
            ga = {kind for kind, status in rows.items() if status == "GA"}
            preview = {kind for kind, status in rows.items() if status == "Preview"}
            self.assertEqual(ga, ga_kinds)
            self.assertEqual(preview, preview_kinds)
        self.assertIn("`2026-04-01`", self.skill)
        self.assertIn("**GA (default)**", self.skill)
        self.assertNotRegex(
            self.skill,
            r"general availability on the \*\*`2026-05-01-preview`\*\*",
        )

    def test_skill_preserves_portal_and_iq_preview_boundaries(self) -> None:
        self.assertIn(
            "portal access to all agentic retrieval features remains preview",
            self.skill,
        )
        self.assertIn(
            "Foundry IQ, Work IQ, Fabric IQ, and Web IQ are standalone",
            self.skill,
        )

    def test_supporting_artifacts_pin_the_ga_surface(self) -> None:
        self.assertIn("2026-10-01", self.prd)
        self.assertIn(
            "AI_SEARCH_KNOWLEDGE_SOURCE_API_VERSION=2026-10-01",
            self.env_sample,
        )
        self.assertIn("azure-search-documents~=12.1.0", self.requirements)
        self.assertIn(
            "https://learn.microsoft.com/azure/search/agentic-retrieval-how-to-migrate",
            self.pin,
        )
        for url in (
            "https://learn.microsoft.com/azure/search/agentic-retrieval-how-to-create-knowledge-base",
            "https://learn.microsoft.com/azure/foundry/agents/how-to/foundry-iq-connect",
            "https://learn.microsoft.com/azure/search/agentic-retrieval-how-to-enable-disable",
        ):
            self.assertIn(url, self.pin)
        self.assertNotIn(
            "2025-11-01-preview",
            KNOWLEDGE_AGENT_MANAGER.read_text(encoding="utf-8"),
        )
        self.assertIn("Bearer {search_token}", self.live_smoke)
        self.assertIn(
            "Bearer {token}",
            KNOWLEDGE_AGENT_MANAGER.read_text(encoding="utf-8"),
        )

        # The former microsoft/agent-framework SHA pin returns 404, so
        # freshness is tracked as a Tier-B PyPI pin; the SHA is audit only.
        pin_frontmatter = _frontmatter(self.pin)
        self.assertEqual(pin_frontmatter["freshness_tier"], "B")
        self.assertEqual(pin_frontmatter["upstream"]["type"], "pypi")
        self.assertNotIn("pinned_sha", pin_frontmatter["upstream"])
        script = pin_frontmatter["validation"]["script"]
        self.assertNotIn("git ls-remote", script)
        self.assertNotIn("PINNED_SHA", script)
        package_version = pin_frontmatter["packages"][0]["version"]
        self.assertIn(
            f'PINNED_VERSION="${{PINNED_VERSION:-{package_version}}}"',
            script,
        )
        former_sha = "b3f2e5392350d32835a40455d5069c18cac47a97"
        self.assertIn(former_sha, pin_frontmatter["upstream"]["notes"])
        self.assertIn(
            f"| **Former pinned SHA (audit only)** | `{former_sha}` |", self.pin
        )

    def test_published_2025_05_agent_version_path_and_body_stay_together(self) -> None:
        module = _load_knowledge_agent_manager()
        with patch.object(
            module,
            "_get_search_headers",
            return_value={"Content-Type": "application/json"},
        ):
            manager = module.KnowledgeAgentManager(
                endpoint="https://example.search.windows.net"
            )
        self.assertTrue(
            {
                "model_resource_uri",
                "model_deployment_id",
                "model_name",
            }.issubset(inspect.signature(manager.create_agent).parameters)
        )

        expected_body = {
            "name": "policy-agent",
            "description": "Knowledge Agent for policy-documents",
            "models": [
                {
                    "kind": "azureOpenAI",
                    "azureOpenAIParameters": {
                        "resourceUri": "https://example.openai.azure.com/",
                        "deploymentId": "agent-planner",
                        "modelName": "gpt-4.1-mini",
                    },
                }
            ],
            "targetIndexes": [{"indexName": "policy-documents"}],
        }

        with patch.object(manager, "_make_request", return_value={}) as request:
            manager.create_agent(
                agent_name="policy-agent",
                index_name="policy-documents",
                model_resource_uri="https://example.openai.azure.com/",
                model_deployment_id="agent-planner",
                model_name="gpt-4.1-mini",
            )

        self.assertEqual(manager.api_version, "2025-05-01-preview")
        self.assertIn("`Prefer: return=representation`", self.skill)
        self.assertIn("`Prefer: return=representation`", self.prd)
        request.assert_called_once_with(
            "PUT",
            "/agents('policy-agent')",
            expected_body,
            headers={"Prefer": "return=representation"},
        )

    def test_legacy_agent_put_merges_required_prefer_header(self) -> None:
        module = _load_knowledge_agent_manager()
        with patch.object(
            module,
            "_get_search_headers",
            return_value={"Content-Type": "application/json"},
        ):
            manager = module.KnowledgeAgentManager(
                endpoint="https://example.search.windows.net"
            )
        response = SimpleNamespace(
            status_code=200,
            text="",
            json=lambda: {"name": "policy-agent"},
        )

        with patch.object(
            module.requests,
            "request",
            return_value=response,
        ) as send:
            manager._make_request(
                "PUT",
                "/agents('policy-agent')",
                {"name": "policy-agent"},
                headers={"Prefer": "return=representation"},
            )

        send.assert_called_once_with(
            method="PUT",
            url=(
                "https://example.search.windows.net/"
                "agents('policy-agent')?api-version=2025-05-01-preview"
            ),
            headers={
                "Content-Type": "application/json",
                "Prefer": "return=representation",
            },
            json={"name": "policy-agent"},
        )

    def test_published_2025_05_agent_lifecycle_and_retrieve_tuple(self) -> None:
        module = _load_knowledge_agent_manager()
        with patch.object(
            module,
            "_get_search_headers",
            return_value={"Content-Type": "application/json"},
        ):
            manager = module.KnowledgeAgentManager(
                endpoint="https://example.search.windows.net"
            )
            retriever = module.KnowledgeAgentRetriever(
                endpoint="https://example.search.windows.net",
                agent_name="policy-agent",
            )

        with patch.object(manager, "_make_request", return_value={}) as request:
            manager.get_agent("policy-agent")
            manager.delete_agent("policy-agent")

        self.assertEqual(
            [call.args[:2] for call in request.call_args_list],
            [
                ("GET", "/agents('policy-agent')"),
                ("DELETE", "/agents('policy-agent')"),
            ],
        )

        response = unittest.mock.Mock()
        response.status_code = 200
        response.json.return_value = {
            "response": [
                {
                    "role": "assistant",
                    "content": [{"type": "text", "text": "Grounded answer"}],
                }
            ],
            "activity": [],
            "references": [],
        }
        with patch.object(module.requests, "post", return_value=response) as post:
            result = retriever.retrieve(
                "What is the PTO policy?",
                target_index_name="policy-documents",
                include_history=False,
            )

        self.assertEqual(retriever.api_version, "2025-05-01-preview")
        post.assert_called_once_with(
            url=(
                "https://example.search.windows.net/"
                "agents('policy-agent')/retrieve?api-version=2025-05-01-preview"
            ),
            headers={"Content-Type": "application/json"},
            json={
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": "What is the PTO policy?"}
                        ],
                    }
                ],
                "targetIndexParams": [{"indexName": "policy-documents"}],
            },
        )
        self.assertEqual(result["response"][0]["content"][0]["text"], "Grounded answer")
        self.assertEqual(
            retriever.messages[-1],
            {"role": "assistant", "content": "Grounded answer"},
        )

    def test_2025_05_agent_requires_supported_explicit_model_configuration(self) -> None:
        module = _load_knowledge_agent_manager()
        with patch.object(
            module,
            "_get_search_headers",
            return_value={"Content-Type": "application/json"},
        ):
            manager = module.KnowledgeAgentManager(
                endpoint="https://example.search.windows.net"
            )
        self.assertTrue(
            {
                "model_resource_uri",
                "model_deployment_id",
                "model_name",
            }.issubset(inspect.signature(manager.create_agent).parameters)
        )

        with self.assertRaisesRegex(ValueError, "Unsupported knowledge agent model"):
            manager.create_agent(
                agent_name="policy-agent",
                index_name="policy-documents",
                model_resource_uri="https://example.openai.azure.com/",
                model_deployment_id="agent-planner",
                model_name="gpt-5.4-mini",
            )

    def test_skill_and_supporting_docs_use_only_published_2025_05_agent_contract(
        self,
    ) -> None:
        manager = KNOWLEDGE_AGENT_MANAGER.read_text(encoding="utf-8")
        for artifact in (self.skill, self.prd, self.env_sample, manager):
            self.assertNotIn("2025-01-01-preview", artifact)
        self.assertIn("`2025-05-01-preview`", self.skill)
        self.assertIn("AI_SEARCH_API_VERSION=2025-05-01-preview", self.env_sample)
        self.assertIn(
            "KNOWLEDGE_AGENT_MODEL_RESOURCE_URI=https://<resource>.openai.azure.com/",
            self.env_sample,
        )
        self.assertIn(
            "KNOWLEDGE_AGENT_MODEL_DEPLOYMENT_ID=<deployment-name>",
            self.env_sample,
        )
        self.assertIn("KNOWLEDGE_AGENT_MODEL_NAME=gpt-4.1-mini", self.env_sample)
        self.assertNotIn("KNOWLEDGE_AGENT_REASONING_EFFORT=", self.env_sample)
        self.assertNotIn("OUTPUT_MODE=", self.env_sample)
        self.assertIn(
            '"content": [{"type": "text", "text": msg["content"]}]',
            manager,
        )
        self.assertIn('request_body["targetIndexParams"] = [', manager)
        self.assertIn("LEGACY, 2025-05-01-preview", manager)
        self.assertNotIn(
            '"content": [{"text": msg["content"]}]',
            self.skill,
        )
        self.assertNotIn("reasoning effort per § 7 spec", self.skill)
        self.assertNotIn("with configurable reasoning effort", self.skill)
        self.assertNotIn("### 3. Reasoning Effort Levels", self.skill)
        self.assertNotIn("### 3. Reasoning Effort Selection", self.skill)
        self.assertIn(
            "Reasoning and answer-synthesis controls are API-generation-specific",
            self.skill,
        )

    def test_live_fixture_exercises_ga_kb_and_agent_mcp_tool(self) -> None:
        fixture = FIXTURE.read_text(encoding="utf-8")
        self.assertIn("api-version=2026-10-01", fixture)
        self.assertIn('SEARCH_API = "2026-10-01"', self.live_smoke)
        self.assertIn('MCP_API = "2026-11-01-preview"', self.live_smoke)
        self.assertIn('"kind": "searchIndex"', self.live_smoke)
        self.assertIn('"retrievalReasoningEffort": {"kind": "low"}', self.live_smoke)
        self.assertIn('"modelQueryPlanning" in activity_types', self.live_smoke)
        self.assertIn('"category": "RemoteTool"', self.live_smoke)
        self.assertIn('"authType": "ProjectManagedIdentity"', self.live_smoke)
        self.assertIn('"allowed_tools": ["knowledge_base_retrieve"]', self.live_smoke)
        self.assertIn('f"{project_endpoint}/openai/v1/responses"', self.live_smoke)
        self.assertNotIn("openai/v1/responses?api-version", self.live_smoke)
        self.assertNotIn("2025-05-01-preview", self.live_smoke)
        self.assertNotIn("preview_kinds_treated_as_ga", fixture)
        self.assertNotIn("preview_kinds_treated_as_ga", self.live_smoke)
        self.assertIn("preview-only", fixture)
        self.assertIn("/tmp/foundry-iq-agent-integration-smoke-result", fixture)
        self.assertIn("foundry-iq-ga-kb-agent-ok", fixture)
        self.assertIn(
            "python3 skills/foundry-iq-agent-integration/test-fixture/live_smoke.py",
            fixture,
        )
        self.assertIn("## Step -1", fixture)
        step_minus_one = fixture.split("## Step -1", 1)[1].split("---", 1)[0]
        self.assertIn(
            'echo "skills/foundry-iq-agent-integration/SKILL.md"',
            step_minus_one,
        )
        self.assertNotIn("AZURE_CLIENT_ID", step_minus_one)
        step_zero = fixture.split("## Step 0", 1)[1].split("---", 1)[0]
        self.assertNotIn("skills/foundry-iq-agent-integration/SKILL.md", step_zero)
        self.assertIn('echo "AZURE_CLIENT_ID=', step_zero)
        self.assertIn('echo "FOUNDRY_PROJECT_ENDPOINT=', step_zero)
        self.assertNotRegex(
            fixture,
            r"(?:cat|head|tail|sed|view)\s+.*skills/foundry-iq-agent-integration/SKILL\.md",
        )

        deps = yaml.safe_load(DEPS.read_text(encoding="utf-8"))
        self.assertIn("foundry-iq-agent-integration", deps["skills"])
        self.assertNotIn("foundry-iq", deps["skills"])

    def test_standing_search_is_provisioned_through_azd(self) -> None:
        fixture = FIXTURE.read_text(encoding="utf-8")
        azure_yaml = yaml.safe_load(AZURE_YAML.read_text(encoding="utf-8"))
        infra = (
            INFRA.read_text(encoding="utf-8")
            + SEARCH_MODULE.read_text(encoding="utf-8")
        )
        workflow = (ROOT / ".github" / "workflows" / "skill-test.yml").read_text(
            encoding="utf-8"
        )

        self.assertEqual(azure_yaml["infra"]["provider"], "bicep")
        self.assertNotIn("azd provision", fixture)
        self.assertNotIn("azd down", fixture)
        self.assertNotIn("az search service create", fixture)
        self.assertIn("Microsoft.ResourceGraph/resources", self.live_smoke)
        self.assertIn("tags.workload =~ 'foundry-iq'", self.live_smoke)
        self.assertNotIn("AZURE_SEARCH_ENDPOINT:", workflow)
        ci_env = CI_ENV_SAMPLE.read_text(encoding="utf-8")
        self.assertIn("AZURE_PRINCIPAL_ID=<provisioner-object-id>", ci_env)
        self.assertIn("CI_PRINCIPAL_ID=<ci-uami-object-id>", ci_env)
        self.assertIn("targetScope = 'subscription'", infra)
        self.assertIn("Microsoft.Search/searchServices", infra)
        self.assertIn("disableLocalAuth: true", infra)
        self.assertIn("Search Service Contributor", infra)
        self.assertIn("Reader permits tag-based Resource Graph discovery", infra)
        self.assertIn("Microsoft.Search/searchServices@2026-03-01-preview", infra)
        self.assertIn("knowledgeRetrieval: 'standard'", infra)
        self.assertIn("type: 'SystemAssigned'", infra)
        self.assertIn("ciSearchIndexDataContributor", infra)
        self.assertIn("projectSearchIndexDataReader", infra)
        model_access = MODEL_ACCESS_MODULE.read_text(encoding="utf-8")
        self.assertIn("5e0bd9bd-7b93-4f28-af87-19fc36ad61bd", model_access)
        self.assertIn("scope: resourceGroup(foundryResourceGroupName)", infra)

    def test_subscription_deploy_uses_dedicated_foundry_iq_resource_group(self) -> None:
        parameters_text = INFRA_PARAMETERS.read_text(encoding="utf-8")
        parameters = json.loads(parameters_text)["parameters"]
        ci_env = CI_ENV_SAMPLE.read_text(encoding="utf-8")

        self.assertEqual(
            parameters["resourceGroupName"]["value"],
            "${FOUNDRY_IQ_RESOURCE_GROUP}",
        )
        self.assertEqual(
            parameters["expectedTenantId"]["value"],
            "${FOUNDRY_IQ_EXPECTED_TENANT_ID}",
        )
        self.assertEqual(
            parameters["expectedSubscriptionId"]["value"],
            "${FOUNDRY_IQ_EXPECTED_SUBSCRIPTION_ID}",
        )
        self.assertNotIn("${AZURE_RESOURCE_GROUP}", parameters_text)
        self.assertNotIn('"value": "${AZURE_TENANT_ID}"', parameters_text)
        self.assertNotIn('"value": "${AZURE_SUBSCRIPTION_ID}"', parameters_text)
        self.assertIn(
            "FOUNDRY_IQ_RESOURCE_GROUP=rg-foundry-iq-<suffix>",
            ci_env,
        )
        self.assertIn(
            "FOUNDRY_IQ_EXPECTED_TENANT_ID=<approved-entra-tenant-guid>",
            ci_env,
        )
        self.assertIn(
            "FOUNDRY_IQ_EXPECTED_SUBSCRIPTION_ID=<approved-subscription-guid>",
            ci_env,
        )

    def test_subscription_deploy_rejects_shared_rg_and_context_drift(self) -> None:
        infra = INFRA.read_text(encoding="utf-8")

        self.assertIn("var deploymentContextIsSafe =", infra)
        self.assertIn("resourceGroupName != 'rg-awesome-gbb-ci'", infra)
        self.assertIn("startsWith(resourceGroupName, 'rg-foundry-iq-')", infra)
        self.assertIn(
            "length(resourceGroupName) > length('rg-foundry-iq-')",
            infra,
        )
        self.assertIn("tenant().tenantId == expectedTenantId", infra)
        self.assertIn(
            "subscription().subscriptionId == expectedSubscriptionId",
            infra,
        )
        self.assertIn("module deploymentSafetyGuard", infra)
        self.assertIn(
            "name: deploymentContextIsSafe ? 'foundry-iq-deployment-safety' : ''",
            infra,
        )
        self.assertRegex(
            infra,
            r"resource smokeResourceGroup[\s\S]+?dependsOn:\s*\[\s*"
            r"deploymentSafetyGuard\s*\]",
        )

    def test_live_fixture_enforces_rest_response_contract(self) -> None:
        fixture = self.live_smoke
        self.assertIn('return f"{endpoint}/{path}?api-version={api}"', fixture)
        self.assertIn('"Prefer": "return=representation"', fixture)
        self.assertGreaterEqual(
            fixture.count("assert response.status_code == 201"),
            3,
        )
        self.assertIn('SEARCH_DELETE_OK = (204, 404)', fixture)
        for key in ("agent", "connection", "knowledge_base", "knowledge_source", "index"):
            self.assertIn(f'"{key}":', fixture)
        prompt = FIXTURE.read_text(encoding="utf-8")
        self.assertIn("`index_delete_status` are `204` or `404`", prompt)
        self.assertIn("`agent_mcp_tool` is exactly `knowledge_base_retrieve`", prompt)

    def test_live_fixture_fails_when_delete_evidence_is_incomplete(self) -> None:
        live_smoke = _load_live_smoke()

        class Response:
            def __init__(self, status_code: int, body: object = None, text: str = "") -> None:
                self.status_code = status_code
                self._body = body if body is not None else {}
                self.text = text or json.dumps(self._body)

            def json(self) -> object:
                return self._body

            def raise_for_status(self) -> None:
                if self.status_code >= 400:
                    raise RuntimeError(f"HTTP {self.status_code}")

        class Credential:
            def __init__(self, **_kwargs) -> None:
                pass

            def get_token(self, _scope: str) -> SimpleNamespace:
                return SimpleNamespace(token="test-token")

            def close(self) -> None:
                return None

        class Requests:
            def __init__(self, delete_results: list[object]) -> None:
                self.delete_results = delete_results
                self.answer = ""
                self.deleted: list[str] = []

            def post(self, url: str, **kwargs) -> Response:
                body = kwargs.get("json") or {}
                if "ResourceGraph" in url:
                    if "searchservices" in body["query"]:
                        return Response(200, {"data": [{"name": "search-ci"}]})
                    return Response(200, {"data": [{"id": "/subscriptions/s/resourceGroups/r/providers/Microsoft.CognitiveServices/accounts/acct"}]})
                if "/docs/index" in url:
                    self.answer = re.search(r"HERON-[0-9A-F]+", json.dumps(body)).group(0)
                    return Response(200)
                if "/retrieve" in url:
                    return Response(200, {"activity": [{"type": "modelQueryPlanning"}], "response": [self.answer]})
                if "/agents?" in url:
                    return Response(200)
                if "/openai/v1/responses" in url:
                    output = [{"type": "mcp_call", "name": "knowledge_base_retrieve", "output": self.answer}]
                    return Response(200, {"output": output, "output_text": self.answer})
                raise AssertionError(url)

            def get(self, url: str, **_kwargs) -> Response:
                if "/deployments/" in url:
                    return Response(200, {"properties": {"model": {"name": "gpt-5.4-mini"}}})
                if "$count" in url:
                    return Response(200, text="2")
                return Response(200)

            def put(self, url: str, **_kwargs) -> Response:
                return Response(200 if "management.azure.com" in url else 201)

            def delete(self, url: str, **_kwargs) -> Response:
                self.deleted.append(url)
                result = self.delete_results.pop(0)
                if isinstance(result, Exception):
                    raise result
                return Response(result)

        # Order: agent, connection, knowledge base, knowledge source, index.
        cases = (
            ([200, 200, 204, 204, 404], 0, {"agent_delete_status": 200, "index_delete_status": 404}),
            ([200, 200, 204, 204, 500], 1, {"index_delete_status": 500}),
            ([200, 200, 200, 204, 204], 1, {"knowledge_base_delete_status": 200}),
            ([RuntimeError("delete failed"), 200, 204, 204, 204], 1, {"agent_delete_status": None}),
        )
        for delete_results, expected_exit, expected_evidence in cases:
            with self.subTest(delete_results=delete_results):
                requests = Requests(list(delete_results))
                live_smoke.requests = requests
                live_smoke.DefaultAzureCredential = Credential
                with tempfile.TemporaryDirectory() as temp_dir:
                    evidence_path = Path(temp_dir) / "evidence.json"
                    live_smoke.EVIDENCE_PATH = str(evidence_path)
                    with patch.dict(
                        os.environ,
                        {
                            "AZURE_SUBSCRIPTION_ID": "00000000-0000-0000-0000-000000000000",
                            "FOUNDRY_PROJECT_ENDPOINT": "https://acct.services.ai.azure.com/api/projects/proj",
                        },
                    ):
                        with redirect_stdout(io.StringIO()):
                            self.assertEqual(live_smoke.main(), expected_exit)
                    evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
                    for key, expected in expected_evidence.items():
                        self.assertEqual(evidence[key], expected)
                    self.assertEqual(len(requests.deleted), 5)
                    self.assertTrue(evidence["agent_answer_has_code"])

    def test_stable_sdk_and_mcp_examples_match_current_surfaces(self) -> None:
        self.assertIn(
            "from azure.search.documents.knowledgebases import "
            "KnowledgeBaseRetrievalClient",
            self.skill,
        )
        self.assertIn("KnowledgeBaseRetrievalRequest(", self.skill)
        self.assertIn("_kb_client.retrieve(request)", self.skill)
        self.assertNotIn(
            "from azure.search.documents.indexes import KnowledgeBaseRetrievalClient",
            self.skill,
        )
        self.assertNotIn("retrieve(query=query)", self.skill)
        self.assertIn("**C. Toolbox MCP wrapping the KB (preview)**", self.skill)
        self.assertIn(
            "Foundry Agent Service integration uses `2026-11-01-preview`",
            self.skill,
        )
        self.assertIn(
            'pip install "azure-search-documents~=12.1.0"',
            self.skill,
        )
        self.assertNotIn(
            "pip install azure-search-documents>=11.7.0b1",
            self.skill,
        )

    def test_pin_smokes_stable_knowledgebases_sdk_symbols(self) -> None:
        self.assertIn(
            "from azure.search.documents.knowledgebases import "
            "KnowledgeBaseRetrievalClient",
            self.pin,
        )
        self.assertIn(
            "from azure.search.documents.knowledgebases.models import (",
            self.pin,
        )
        for symbol in (
            "KnowledgeBaseRetrievalRequest",
            "KnowledgeRetrievalSemanticIntent",
            "SearchIndexKnowledgeSourceParams",
        ):
            self.assertIn(symbol, self.pin)
        self.assertIn(
            'echo "knowledgebases import smoke ok: ${PINNED_VERSION}"',
            self.pin,
        )
        self.assertIn('- "knowledgebases import smoke ok"', self.pin)

    def test_legacy_api_reference_uses_the_published_rest_helper(self) -> None:
        api_reference = self.skill.split("## API Reference", 1)[1]
        legacy_reference = api_reference.split(
            "### Direct REST API (Alternative)", 1
        )[0]

        self.assertNotIn("from azure.search.documents.agent", legacy_reference)
        self.assertNotIn("KnowledgeAgentRetrievalClient", legacy_reference)
        self.assertNotIn("knowledge_source_params=[", legacy_reference)
        self.assertIn(
            "[`scripts/knowledge_agent_manager.py`](scripts/knowledge_agent_manager.py)",
            legacy_reference,
        )
        self.assertIn("no first-party Python SDK client", legacy_reference)

        direct_rest = api_reference.split(
            "### Direct REST API (Alternative)", 1
        )[1]
        self.assertIn("2025-05-01-preview", direct_rest)
        self.assertIn('"targetIndexParams": [{"indexName":', direct_rest)

        manager_source = KNOWLEDGE_AGENT_MANAGER.read_text(encoding="utf-8")
        self.assertNotIn("KnowledgeAgentRetrievalClient pattern", manager_source)
        self.assertRegex(manager_source, r"REST endpoint via\s+direct HTTP")

    def test_policy_bot_returns_sources_from_published_references(self) -> None:
        module = _load_azure_openai_client()

        class FakeRetriever:
            def retrieve(self, _query: str) -> dict:
                return {
                    "response": [],
                    "references": [
                        {"docKey": "pto-policy"},
                        {"docKey": "pto-policy"},
                        {"docKey": "benefits-guide"},
                    ],
                }

            def format_citations(self, _result: dict) -> str:
                return "Grounded policy context"

        class FakeOpenAIClient:
            def chat_with_context(self, **_kwargs) -> str:
                return "Employees receive paid time off."

        bot = module.PolicyBot.__new__(module.PolicyBot)
        bot.openai = FakeOpenAIClient()
        bot.retriever = FakeRetriever()
        bot.system_prompt = "Answer from retrieved policy documents."
        bot.conversation_history = []

        result = bot.ask("What is the PTO policy?")

        self.assertEqual(result["sources"], ["pto-policy", "benefits-guide"])

    def test_reference_source_data_is_stable_retrieve_time_control(self) -> None:
        self.assertRegex(
            self.skill,
            r"stable\s+`2026-04-01` retrieve-time "
            r"`knowledgeSourceParams` control",
        )
        self.assertIn("include_reference_source_data=True", self.skill)
        self.assertNotIn("This option is preview-only", self.skill)
        self.assertNotIn(
            'set `"includeReferenceSourceData": true` when provisioning',
            self.skill,
        )

    def test_major_version_records_rename(self) -> None:
        self.assertEqual(_frontmatter(self.skill)["metadata"]["version"], "3.0.1")
        marketplace = json.loads(MARKETPLACE.read_text())
        plugin_version = json.loads(PLUGIN.read_text())["version"]
        self.assertEqual(plugin_version, marketplace["metadata"]["version"])
        self.assertEqual(plugin_version, marketplace["plugins"][0]["version"])

    def test_knowledge_base_manager_builds_ga_requests(self) -> None:
        module = _load_knowledge_base_manager()
        with patch.object(module, "_get_search_headers", return_value={}):
            low = module.KnowledgeBaseRetriever(
                endpoint="https://s.search.windows.net",
                knowledge_base_name="kb",
                reasoning_effort="low",
            )
            minimal = module.KnowledgeBaseRetriever(
                endpoint="https://s.search.windows.net",
                knowledge_base_name="kb",
                reasoning_effort="minimal",
            )
            with self.assertRaises(ValueError):
                module.KnowledgeBaseRetriever(
                    endpoint="https://s.search.windows.net", reasoning_effort="auto"
                )
            manager = module.KnowledgeBaseManager(endpoint="https://s.search.windows.net")
        self.assertEqual(module.GA_API_VERSION, "2026-10-01")
        low_body = low.build_request("q")
        self.assertIn("messages", low_body)
        self.assertNotIn("intents", low_body)
        minimal_body = minimal.build_request("q")
        self.assertEqual(minimal_body["intents"], [{"type": "semantic", "search": "q"}])
        self.assertNotIn("messages", minimal_body)
        with self.assertRaises(ValueError):
            manager.create_knowledge_base("kb", ["ks"], reasoning_effort="low")
        with self.assertRaises(ValueError):
            manager.create_knowledge_base("kb", ["ks"], reasoning_effort="auto")
        self.assertEqual(
            module.kb_mcp_endpoint("https://s.search.windows.net/", "kb"),
            "https://s.search.windows.net/knowledgebases/kb/mcp?api-version=2026-11-01-preview",
        )

    def test_skill_documents_agent_wiring_billing_and_trimming(self) -> None:
        for needle in (
            "## Foundry Agent Service: prompt agent with the KB MCP tool",
            '"authType": "ProjectManagedIdentity"',
            '"allowed_tools": ["knowledge_base_retrieve"]',
            "api-version query parameter is not allowed when using /v1 path",
            "## Billing: `knowledgeRetrieval` and HTTP 402",
            "## Permission trimming",
            "x-ms-query-work-iq-source-authorization",
            "**Documentation conflict.**",
            "`Foundry User` (formerly Azure AI User)",
        ):
            self.assertIn(needle, self.skill)
        self.assertNotIn("| `Azure AI User` |", self.skill)
        self.assertNotIn("PERMISSION_TRIM_PROPAGATION_NOTE", self.skill)

if __name__ == "__main__":
    unittest.main()
