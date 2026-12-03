"""Contract tests for the paygo-ptu-cost-analyzer dependency pin."""

from __future__ import annotations

import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
PIN = ROOT / "skills/paygo-ptu-cost-analyzer/references/upstream-pin.md"
SKILL = ROOT / "skills/paygo-ptu-cost-analyzer/SKILL.md"


class PaygoPtuPinContractTest(unittest.TestCase):
    def test_identity_pin_and_executable_mirror_match_current_release(self):
        pin_text = PIN.read_text(encoding="utf-8")
        _, frontmatter, prose = pin_text.split("---", 2)
        pin = yaml.safe_load(frontmatter)

        identity = next(
            package
            for package in pin["packages"]
            if package["name"] == "azure-identity"
        )
        self.assertEqual(identity["version"], "~=1.27.1")
        self.assertIn('"azure-identity~=1.27.1"', pin["validation"]["script"])
        package_table = prose.split("## 2. Pinned packages", 1)[1].split(
            "## 3. Verification checklist", 1
        )[0]
        self.assertIn("| `azure-identity` | PyPI | `~=1.27.1` |", package_table)
        validation_mirror = prose.split("## 3. Verification checklist", 1)[1].split(
            "**Expected output**", 1
        )[0]
        self.assertIn('"azure-identity~=1.27.1"', validation_mirror)

    def test_skill_version_is_patch_bumped(self):
        _, frontmatter, _ = SKILL.read_text(encoding="utf-8").split("---", 2)
        skill = yaml.safe_load(frontmatter)
        self.assertEqual(skill["metadata"]["version"], "1.2.1")


if __name__ == "__main__":
    unittest.main()
