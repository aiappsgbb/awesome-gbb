"""Regression tests for the foundry-toolbox canonical MCP text extractor."""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "toolbox_mcp_text_extractor",
    ROOT / "skills/foundry-toolbox/references/python/mcp_text_extractor.py",
)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)
extract_mcp_text = MODULE.extract_mcp_text


class _ResultObject:
    """Stand-in for `mcp.types.CallToolResult` (MAF 1.26 parser input)."""

    def __init__(self, payload: dict) -> None:
        self.payload = payload
        self.calls: list[dict] = []

    def model_dump(self, **kwargs):
        self.calls.append(kwargs)
        return self.payload

    def __repr__(self) -> str:
        return "meta=None content=[TextContent(...)]"


class ExtractMcpTextTests(unittest.TestCase):
    def test_result_object_is_dumped_by_alias_in_json_mode(self) -> None:
        result = _ResultObject(
            {
                "content": [
                    {"type": "text", "text": "first"},
                    {"type": "image", "data": "ignored"},
                    {"type": "text", "text": "second"},
                ],
                "isError": False,
            }
        )
        self.assertEqual(extract_mcp_text(result), "first\n\nsecond")
        self.assertEqual(result.calls, [{"by_alias": True, "mode": "json"}])

    def test_result_object_without_text_falls_back_to_dumped_envelope(self) -> None:
        result = _ResultObject({"content": [{"type": "image", "data": "x"}]})
        text = extract_mcp_text(result)
        self.assertNotIn("TextContent", text)
        self.assertIn("'type': 'image'", text)

    def test_dict_envelope_and_string_fallback_are_preserved(self) -> None:
        envelope = {"content": [{"type": "text", "text": "hello"}]}
        self.assertEqual(extract_mcp_text(envelope), "hello")
        self.assertEqual(extract_mcp_text("plain"), "plain")

    def test_real_mcp_call_tool_result_when_installed(self) -> None:
        try:
            from mcp.types import CallToolResult, TextContent
        except ImportError:
            self.skipTest("mcp is not installed in the catalog test environment")
        result = CallToolResult(content=[TextContent(type="text", text="docs")])
        self.assertEqual(extract_mcp_text(result), "docs")


if __name__ == "__main__":
    unittest.main()
