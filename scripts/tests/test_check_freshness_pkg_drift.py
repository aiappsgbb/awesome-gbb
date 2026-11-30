"""Unit tests for scripts/check-freshness.py :: detect_pkg_drift (#241).

Regression guard for the dead-code bug where the `body = ...` /
`out.append(Signal(...))` block was indented INSIDE the
`if not is_major and not is_critical_pkg: continue` skip branch, after
the `continue`. The net effect: the detector NEVER emitted a drift
signal for the packages it was supposed to flag (critical SDKs or
MAJOR bumps), so newly-drifted packages silently vanished from the
consolidated refresh issues (#241).

Written as `unittest.TestCase` (NOT pytest fixtures) because
`.github/workflows/skill-test.yml::unit-tests` invokes:

    python -m unittest discover -s scripts/tests -p 'test_*.py' -v

`unittest discover` cannot resolve pytest fixtures and silently emits
0 tests. Keep this file unittest-native so CI actually runs it.
"""
from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

_SCRIPT = Path(__file__).resolve().parents[1] / "check-freshness.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("check_freshness", _SCRIPT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    # Register in sys.modules before exec so @dataclasses.dataclass can
    # resolve cls.__module__ (required on Python 3.12+).
    import sys

    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


CF = _load_module()


class _FakeResp:
    def __init__(self, latest: str):
        self._latest = latest

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return {"info": {"version": self._latest}}


class _FakeRequests:
    """Stand-in for the `requests` module used inside check-freshness."""

    RequestException = Exception

    def __init__(self, latest: str):
        self._latest = latest
        self.calls: list[str] = []

    def get(self, url: str, **_kwargs) -> _FakeResp:
        self.calls.append(url)
        return _FakeResp(self._latest)


def _make_pin(name: str, pinned: str, *, automation_tier: str = "auto"):
    fm = {
        "automation_tier": automation_tier,
        "packages": [{"source": "pypi", "name": name, "version": pinned}],
    }
    return CF.PinFile(skill="demo-skill", path=Path("/dev/null"), fm=fm)


def _make_pin_with_hold(
    name: str,
    pinned: str,
    *,
    hold_below: str | None = None,
    hold_reason: str | None = None,
    ki_id: str | None = None,
    ki_status: str = "open",
    automation_tier: str = "auto",
):
    """Pin builder that supports the KI-backed package hold (#241 follow-up).

    A package may carry `hold_below` + `hold_reason`; the hold suppresses a
    MAJOR-bump drift signal ONLY while the referenced known_issue is
    `status: open`. Models the fastmcp<3.0.0 / KI-001 hold in foundry-mcp-aca.
    """
    pkg = {"source": "pypi", "name": name, "version": pinned}
    if hold_below is not None:
        pkg["hold_below"] = hold_below
    if hold_reason is not None:
        pkg["hold_reason"] = hold_reason
    fm: dict = {"automation_tier": automation_tier, "packages": [pkg]}
    if ki_id is not None:
        fm["known_issues"] = [
            {
                "id": ki_id,
                "status": ki_status,
                "description": "held below a known-breaking major",
                "upstream_url": "https://pypi.org/project/fastmcp/",
            }
        ]
    return CF.PinFile(skill="demo-skill", path=Path("/dev/null"), fm=fm)


class DetectPkgDriftTest(unittest.TestCase):
    def setUp(self) -> None:
        self._orig_requests = CF.requests

    def tearDown(self) -> None:
        CF.requests = self._orig_requests

    def _run(self, name: str, pinned: str, latest: str):
        CF.requests = _FakeRequests(latest)
        pin = _make_pin(name, pinned)
        return CF.detect_pkg_drift(pin)

    def test_critical_sdk_minor_bump_emits_signal(self) -> None:
        """#241 regression: agent-framework 1.7.0 -> 1.8.0 MUST fire.

        Before the indentation fix this returned [] (the append was
        dead code after `continue`).
        """
        signals = self._run("agent-framework", "1.7.0", "1.8.0")
        self.assertEqual(len(signals), 1, "critical SDK minor drift must emit one signal")
        sig = signals[0]
        self.assertEqual(sig.signal_type, "pkg_drift")
        self.assertIn("1.7.0", sig.title)
        self.assertIn("1.8.0", sig.title)
        self.assertEqual(sig.automation_tier, "auto")

    def test_critical_sdk_patch_bump_emits_signal(self) -> None:
        signals = self._run("azure-ai-projects", "1.0.0", "1.0.1")
        self.assertEqual(len(signals), 1)
        self.assertEqual(signals[0].signal_type, "pkg_drift")

    def test_major_bump_on_noncritical_pkg_emits_signal(self) -> None:
        signals = self._run("gradio", "4.0.0", "5.0.0")
        self.assertEqual(len(signals), 1, "MAJOR bump on any pkg must emit a signal")
        self.assertIn("4.0.0", signals[0].title)
        self.assertIn("5.0.0", signals[0].title)

    def test_noncritical_minor_bump_is_skipped(self) -> None:
        signals = self._run("gradio", "4.0.0", "4.1.0")
        self.assertEqual(signals, [], "non-critical MINOR bump must be skipped")

    def test_in_sync_pkg_emits_nothing(self) -> None:
        signals = self._run("agent-framework", "1.8.0", "1.8.0")
        self.assertEqual(signals, [], "version in sync must emit nothing")

    def test_in_sync_prefixed_release_emits_nothing(self) -> None:
        for pinned, latest in (
            ("~=1.25.3", "1.25.3"),
            ("==1.25.3", "1.25.3"),
            ("==1.0.0b260903", "1.0.0b260903"),
            ("~=1.25", "1.25"),
            (" ~= 1.25.3 ", "1.25.3"),
        ):
            with self.subTest(pinned=pinned):
                self.assertEqual(self._run("azure-identity", pinned, latest), [])

    def test_prefixed_release_still_reports_real_critical_drift(self) -> None:
        for pinned, latest in (
            ("~=1.25.3", "1.25.4"),
            ("~=1.25.3", "1.26.0"),
            ("~=1.25.3", "2.0.0"),
            ("==1.0.0b260730", "1.0.0b260903"),
            ("==1.0.0b260903", "1.0.0"),
        ):
            with self.subTest(pinned=pinned, latest=latest):
                signals = self._run("azure-identity", pinned, latest)
                self.assertEqual(len(signals), 1)
                self.assertIn(f"— `azure-identity` {pinned} → {latest}", signals[0].title)

    def test_report_does_not_duplicate_existing_pin_operator(self) -> None:
        for pinned, expected in (
            ("1.25.3", "azure-identity~=1.25.3"),
            ("~=1.25.3", "azure-identity~=1.25.3"),
            ("==1.25.3", "azure-identity==1.25.3"),
        ):
            with self.subTest(pinned=pinned):
                signal = self._run("azure-identity", pinned, "1.26.0")[0]
                self.assertIn(f"- **Pinned**: `{expected}`", signal.body)
                self.assertNotIn("~=~=", signal.body)
                self.assertNotIn("~===", signal.body)

    def test_nonfixed_specifiers_do_not_suppress_critical_drift(self) -> None:
        for pinned in (
            ">=1.25.3",
            "==1.25.*",
            "~=1.25.3,!=1.25.4",
            "===1.25.3",
        ):
            with self.subTest(pinned=pinned):
                self.assertEqual(len(self._run("azure-identity", pinned, "1.25.3")), 1)


class DetectPkgDriftHoldTest(unittest.TestCase):
    """KI-backed package hold (#241 follow-up / fastmcp<3.0.0 regression).

    A MAJOR bump on a package that a skill deliberately holds below the new
    major (via `hold_below` + `hold_reason` referencing an OPEN known_issue)
    must NOT emit an auto-refresh signal — otherwise the weekly detector
    re-opens a @Copilot issue that a coding agent actions, re-bumping past
    the ceiling (exactly the fastmcp 2.14.7 -> 3.3.1 regression, PR #166).
    The hold releases automatically once the KI flips to status!=open.
    """

    def setUp(self) -> None:
        self._orig_requests = CF.requests

    def tearDown(self) -> None:
        CF.requests = self._orig_requests

    def _run(self, pin, latest: str):
        CF.requests = _FakeRequests(latest)
        return CF.detect_pkg_drift(pin)

    def test_major_bump_held_by_open_ki_is_skipped(self) -> None:
        """fastmcp 2.14.7 -> 3.4.2 with an OPEN KI-001 hold must emit nothing."""
        pin = _make_pin_with_hold(
            "fastmcp", "2.14.7",
            hold_below="3.0.0", hold_reason="KI-001",
            ki_id="KI-001", ki_status="open",
        )
        self.assertEqual(
            self._run(pin, "3.4.2"), [],
            "an open-KI hold below the new major must suppress the drift signal",
        )

    def test_major_bump_hold_released_when_ki_closed(self) -> None:
        """Once KI-001 is closed, the hold lifts and the MAJOR bump fires again."""
        pin = _make_pin_with_hold(
            "fastmcp", "2.14.7",
            hold_below="3.0.0", hold_reason="KI-001",
            ki_id="KI-001", ki_status="closed_upstream_needs_revalidation",
        )
        signals = self._run(pin, "3.4.2")
        self.assertEqual(len(signals), 1, "closed KI must NOT suppress the signal")
        self.assertEqual(signals[0].signal_type, "pkg_drift")

    def test_hold_ceiling_above_latest_major_still_fires(self) -> None:
        """Hold only suppresses bumps that CROSS the ceiling.

        hold_below 4.0.0 does not cover a 2 -> 3 major (3.0.0 < 4.0.0), so the
        MAJOR-bump signal still fires.
        """
        pin = _make_pin_with_hold(
            "somepkg", "2.0.0",
            hold_below="4.0.0", hold_reason="KI-009",
            ki_id="KI-009", ki_status="open",
        )
        signals = self._run(pin, "3.0.0")
        self.assertEqual(len(signals), 1, "bump below the ceiling must still fire")

    def test_hold_below_without_open_ki_is_ignored(self) -> None:
        """Fail-open: hold_below with no backing OPEN KI does not suppress.

        Guards against a typo'd/absent hold_reason silently freezing a
        package — better to over-flag than silently hold forever.
        """
        pin = _make_pin_with_hold(
            "fastmcp", "2.14.7", hold_below="3.0.0",  # no hold_reason, no KI
        )
        signals = self._run(pin, "3.4.2")
        self.assertEqual(len(signals), 1, "hold without an open KI must fire normally")


class PinnedVersionSuggestionTest(unittest.TestCase):
    """The issue body must only suggest PINNED_VERSION for the package the
    validation script actually binds to it (ghcp-hosted-agents regression)."""

    SCRIPT = (
        'pip install --quiet \\\n'
        '  "microsoft-copilot-sdk~=2.0.3" \\\n'
        '  "azure-ai-agentserver-invocations~=${PINNED_VERSION:-1.3.0}" \\\n'
        '  "azure-identity~=1.27.0"\n'
    )

    def setUp(self) -> None:
        self._orig_requests = CF.requests

    def tearDown(self) -> None:
        CF.requests = self._orig_requests

    def _body(self, name: str, pinned: str, latest: str, script: str) -> str:
        CF.requests = _FakeRequests(latest)
        pin = _make_pin(name, pinned)
        pin.fm["validation"] = {"script": script}
        signals = CF.detect_pkg_drift(pin)
        self.assertEqual(len(signals), 1)
        return signals[0].body

    def test_bound_package_gets_pinned_version(self) -> None:
        body = self._body("azure-ai-agentserver-invocations", "1.3.0", "1.4.0", self.SCRIPT)
        self.assertIn("`PINNED_VERSION=1.4.0`", body)

    def test_other_package_gets_literal_specifier_and_warning(self) -> None:
        body = self._body("microsoft-copilot-sdk", "2.0.3", "2.0.4", self.SCRIPT)
        self.assertNotIn("PINNED_VERSION=2.0.4", body)
        self.assertIn("literal `microsoft-copilot-sdk` specifier", body)
        self.assertIn("`~=2.0.4`", body)
        self.assertIn("caps `azure-ai-agentserver-invocations`", body)

    def test_package_absent_from_script(self) -> None:
        body = self._body("azure-ai-projects", "2.10.0", "2.11.0", self.SCRIPT)
        self.assertNotIn("PINNED_VERSION=2.11.0", body)
        self.assertIn("does not install `azure-ai-projects`", body)

    def test_assignment_style_binding_and_name_normalization(self) -> None:
        script = (
            'PINNED_VERSION="${PINNED_VERSION:-6.0.3}"\n'
            'python -m pip install --quiet "PyYAML~=${PINNED_VERSION}"\n'
        )
        self.assertEqual(CF.pinned_version_package(script), "pyyaml")

    def test_ambiguous_binding_is_not_suggested(self) -> None:
        script = '"a-pkg~=${PINNED_VERSION}" "azure-b~=${PINNED_VERSION}"'
        self.assertIsNone(CF.pinned_version_package(script))
        body = self._body("azure-b", "1.0.0", "1.1.0", script)
        self.assertNotIn("PINNED_VERSION=1.1.0", body)


class RefreshCompanionsTest(unittest.TestCase):
    """Package-drift issues must name the fixture floors and contract tests the
    refresh has to update, or the coding agent's PR fails CI / proves nothing."""

    def setUp(self) -> None:
        import tempfile

        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        fixture = root / "skills" / "demo-skill" / "test-fixture" / "consumer_prompt.md"
        fixture.parent.mkdir(parents=True)
        fixture.write_text('pip install "azure-ai-projects~=2.6.0" "azure-identity~=1.27.0"\n', encoding="utf-8")
        tests = root / "scripts" / "tests"
        tests.mkdir(parents=True)
        (tests / "test_demo_skill_contract.py").write_text(
            'SKILL = "demo-skill"\nassert "azure-ai-projects~=2.6.0"\n', encoding="utf-8"
        )
        (tests / "test_other_contract.py").write_text('assert "azure-ai-projects 2.6.0"\n', encoding="utf-8")
        (tests / "test_check_freshness_sample.py").write_text(
            '"demo-skill" "azure-ai-projects" "2.6.0"\n', encoding="utf-8"
        )
        self._orig = (CF.SKILLS_DIR, CF.REPO_ROOT, CF.requests)
        CF.SKILLS_DIR, CF.REPO_ROOT = root / "skills", root

    def tearDown(self) -> None:
        CF.SKILLS_DIR, CF.REPO_ROOT, CF.requests = self._orig
        self._tmp.cleanup()

    def test_body_lists_fixture_floor_and_contract_test(self) -> None:
        CF.requests = _FakeRequests("2.11.0")
        body = CF.detect_pkg_drift(_make_pin("azure-ai-projects", "2.6.0"))[0].body
        self.assertIn("skills/demo-skill/test-fixture/consumer_prompt.md", body)
        self.assertIn("`~=2.6.0`", body)
        self.assertIn("scripts/tests/test_demo_skill_contract.py", body)
        self.assertNotIn("test_other_contract.py", body)  # does not mention the skill
        self.assertNotIn("test_check_freshness_sample.py", body)  # tooling sample data
        self.assertIn("No `test-fixture/` floor for `azure-ai-projects`", body)

    def test_unrelated_package_has_no_companions(self) -> None:
        self.assertEqual(CF.refresh_companions("demo-skill", "httpx", "0.28.1", "0.29.0"), ([], []))


if __name__ == "__main__":
    unittest.main()
