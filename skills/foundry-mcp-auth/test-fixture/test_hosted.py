"""Offline checks of the released wrapper, NOT trusted platform caller evidence."""

import importlib.metadata
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import httpx
from azure.core.credentials import AccessToken
from agent_framework_foundry_hosting import FoundryToolbox
from agent_framework_foundry_hosting._toolbox import _ToolboxAuth
from references.python import hosted_agent

TOOLBOX_URL = "https://example.services.ai.azure.com/api/projects/p/toolboxes/demo/versions/1/mcp?api-version=v1"


class Credential:
    def __init__(self):
        self.calls = []

    async def get_token(self, scope):
        self.calls.append(scope)
        return AccessToken("local-platform-placeholder", 9999999999)


class HostedTests(unittest.IsolatedAsyncioTestCase):
    async def test_released_auth_fetches_platform_token_per_request_without_user_headers(self):
        credential = Credential()
        auth = _ToolboxAuth(credential, "https://ai.azure.com/.default")
        for _ in range(2):
            request = httpx.Request("POST", "https://example.services.ai.azure.com/toolbox")
            async for outbound in auth.async_auth_flow(request):
                self.assertEqual(outbound.headers["authorization"], "Bearer local-platform-placeholder")
                self.assertNotIn("x-agent-user-id", outbound.headers)
        self.assertEqual(credential.calls, ["https://ai.azure.com/.default"] * 2)

    async def test_released_toolbox_resolves_call_context_per_operation(self):
        toolbox = FoundryToolbox(Credential(), url=TOOLBOX_URL)
        for call_id in ("call-a", "call-b"):
            context = SimpleNamespace(platform_headers=lambda call_id=call_id: {"x-agent-foundry-call-id": call_id})
            with patch("agent_framework_foundry_hosting._toolbox.get_request_context", return_value=context):
                headers = toolbox._header_provider({})
            self.assertEqual(headers, {"x-agent-foundry-call-id": call_id})

    async def test_runtime_import_and_dependency_boundary(self):
        from references.python.agent_instructions import INSTRUCTIONS
        self.assertTrue(callable(hosted_agent.main))
        self.assertEqual(hosted_agent.INSTRUCTIONS, INSTRUCTIONS)
        self.assertTrue(importlib.metadata.version("azure-ai-projects").startswith("2.11."))
        self.assertEqual(importlib.metadata.version("agent-framework-foundry-hosting"), "1.0.0b261112")
        self.assertTrue(importlib.metadata.version("azure-ai-agentserver-responses").startswith("2.4."))
        self.assertTrue(importlib.metadata.version("mcp").startswith("2.3."))


if __name__ == "__main__":
    unittest.main()
