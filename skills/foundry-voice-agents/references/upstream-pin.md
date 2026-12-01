---
schema_version: 2
freshness_tier: B
automation_tier: issue_only
upstream:
  type: pypi_package
  notes: >
    UNRELEASED candidate. Stable SDK package; Voice Agents are generally available
    from Projects 2.11.0 (some voice features remain preview, not used here).
    This pin validates local contracts only. Manual live functional and trace
    evidence, the metadata-only failure and retention exception are scoped
    separately in the candidate validation record.
packages:
  - name: azure-ai-projects
    source: pypi
    version: "2.11.0"
    upstream_changelog: https://github.com/Azure/azure-sdk-for-python/blob/azure-ai-projects_2.11.0/sdk/ai/azure-ai-projects/CHANGELOG.md
    notes: Voice extra required. Dedicated environment; existing runtimes stay pinned.
  - name: azure-identity
    source: pypi
    version: "1.27.0"
    upstream_changelog: https://pypi.org/project/azure-identity/1.27.0/
docs_to_revalidate:
  - https://learn.microsoft.com/azure/foundry/agents/quickstarts/prompt-voice-agent
  - https://learn.microsoft.com/azure/foundry/agents/how-to/configure-voice-agent
  - https://learn.microsoft.com/azure/foundry/agents/concepts/voice-agent-observability
  - https://learn.microsoft.com/azure/foundry/agents/concepts/azure-yaml-reference
known_issues: []
validation:
  requires: [pypi]
  runnable: true
  script: |
    #!/usr/bin/env bash
    set -euo pipefail
    SKILL="skills/foundry-voice-agents"
    ENV="$(mktemp -d)"
    trap 'rm -rf -- "$ENV"' EXIT
    python3 -m venv "$ENV"
    "$ENV/bin/python" -m pip install --quiet -r "$SKILL/requirements-dev.txt" -c "$SKILL/constraints.txt"
    "$ENV/bin/python" -m unittest discover -s "$SKILL/tests" -v
    "$ENV/bin/python" -m pip check
    echo "voice offline contracts passed; live evidence is scope-specific"
  expected_output:
    - "voice offline contracts passed; live evidence is scope-specific"
last_validated: 2026-12-01
validated_by: copilot-bot
---

# Candidate dependency evidence

`last_validated` refers **only to offline contracts**, not a live test or release.
Projects 2.11.0 was released on 2026-11-13 and promoted the realtime and
conversation operations from `.beta.voice_agents` to `.voice_agents`, renaming the
async connection classes to `AsyncRealtimeConnection(Manager)`. The SDK says GA voice
sessions need no `allow_preview` opt-in; the 2026-12-01 live refresh observed an
HTTP 403 handshake without it, so the client keeps the opt-in. Its metadata requires Python 3.10+, OpenAI >=3 and
optional websockets/aiohttp for voice. The earlier 2.7.0 cohort is historical. This client uses
Python 3.12 in the supported candidate cohort. Exact resolved package versions are in
`../constraints.txt`; the public PyPI artifacts were installed only into a private
candidate environment. The requirements file retains the `voice` extra when
installing under those constraints.

The local script is deliberately non-Azure. Do not reinterpret it as T3 or change
the release gates. A refresh must update requirements/constraints and rerun the
offline suite; Azure acceptance still needs the designed consumer fixture after
registration and explicit authorization. The initial offline run used macOS Python 3.14.5; the subsequent local/live
candidate uses Python 3.12.13. The 2026-12-01 refresh relock and offline run
used macOS Python 3.13. Linux coverage must come from targeted CI.
