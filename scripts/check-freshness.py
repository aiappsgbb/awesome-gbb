#!/usr/bin/env python3
"""
check-freshness.py — weekly freshness detector for the awesome-gbb skill catalog.

Walks every `skills/<name>/references/upstream-pin.md`, parses the
YAML front-matter (schema_version 2), and emits a per-skill freshness
report. Five drift signals are detected:

  1. SHA drift              — `git ls-remote` vs front-matter `pinned_sha`
  2. Package version drift  — PyPI JSON API vs front-matter `packages[].version`
  3. Upstream issue closure — GitHub issue/PR API for `known_issues[].upstream_url`
  4. Link rot               — HEAD on each `docs_to_revalidate[]` URL
  5. Validation age         — `today - last_validated > 180 days`

For each drift event the script can:
  - Print a Markdown report (`--print-report`)
  - Upsert ONE consolidated GitHub issue per skill (`--upsert-issues`, default)
    or use legacy per-signal issues via `--legacy`
  - Control issue ownership with `--execution-mode {manual,copilot}`
    (default: manual). `--assign-copilot-on-auto-tier` remains as a
    compatibility alias for `--execution-mode copilot`.

Run locally with `--dry-run` to preview without API writes.

Required env vars when `--upsert-issues` is set:
  GH_TOKEN   — token with `issues:write` on the repo
  GH_REPO    — `owner/name` (defaults to aiappsgbb/awesome-gbb)
"""

from __future__ import annotations

import argparse
import io
import os
import sys

# Force UTF-8 stdout/stderr so the rendered report (which contains emoji
# like 🪴 ⚠️ ✅) works on Windows consoles that default to cp1252. The
# GitHub Actions runner is already UTF-8, but contributors who run the
# script locally on Windows would otherwise crash with `UnicodeEncodeError:
# 'charmap' codec can't encode character …` on the very first `print(report)`.
if sys.stdout.encoding and sys.stdout.encoding.lower() not in ("utf-8", "utf8"):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace", line_buffering=True)
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace", line_buffering=True)
import dataclasses
import datetime as dt
import json
import pathlib
import re
import subprocess
from typing import Any
from urllib.parse import urlparse

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from upstream_policy import sha_tracking_policy  # noqa: E402

try:
    import yaml
except ImportError:
    print("ERROR: pyyaml not installed — pip install pyyaml", file=sys.stderr)
    sys.exit(2)

try:
    import requests
except ImportError:
    print("ERROR: requests not installed — pip install requests", file=sys.stderr)
    sys.exit(2)


REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
SKILLS_DIR = REPO_ROOT / "skills"
DEFAULT_REPO = os.environ.get("GH_REPO", "aiappsgbb/awesome-gbb")
VALIDATION_AGE_DAYS = 180

# Copilot Coding Agent is a GitHub App bot (login slug: copilot-swe-agent,
# UI display name: Copilot). The REST /issues `assignees` field cannot
# accept Bot accounts — it returns HTTP 422 "invalid" — so assignment
# has to go through the GraphQL `replaceActorsForAssignable` mutation,
# which works on any Actor (User OR Bot).
#
# We discover the bot's node ID dynamically per-repo via
# `repository.suggestedActors(capabilities: [CAN_BE_ASSIGNED])` so the
# script works in any repo where the org has enabled the Coding Agent.
COPILOT_BOT_LOGIN = "copilot-swe-agent"

# GraphQL endpoint + the public-preview feature flag that unlocks the
# Copilot-assignment mutations. Both `suggestedActors` (read) and
# `replaceActorsForAssignable` (write) must be sent with this header or
# the request silently no-ops (the issue stays unassigned and the agent
# never starts). See GitHub Changelog 2025-12-03 "Assign issues to
# Copilot using the API".
GITHUB_GRAPHQL_URL = "https://api.github.com/graphql"
COPILOT_ASSIGN_FEATURE = "issues_copilot_assignment_api_support"

USER_AGENT = "awesome-gbb-freshness-bot/1.0"
HTTP_TIMEOUT = 10


def _graphql(query: str, variables: dict[str, Any], gh_token: str) -> dict[str, Any]:
    """POST a GraphQL query with the Copilot-assignment feature header.

    Raises RuntimeError on a non-2xx response or a GraphQL `errors` block
    so callers can fail loud instead of silently treating a no-op as
    success (the bug this function replaces).
    """
    r = requests.post(
        GITHUB_GRAPHQL_URL,
        json={"query": query, "variables": variables},
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {gh_token}",
            "User-Agent": USER_AGENT,
            "GraphQL-Features": COPILOT_ASSIGN_FEATURE,
        },
        timeout=HTTP_TIMEOUT,
    )
    if r.status_code >= 300:
        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:300]}")
    payload = r.json()
    if payload.get("errors"):
        raise RuntimeError(json.dumps(payload["errors"])[:300])
    return payload["data"]


def _resolve_copilot_bot_id(repo: str, token: str) -> str | None:
    """Resolve the Copilot Coding Agent's canonical Actor node ID for `repo`.

    Both assignment and removal must key off this exact node ID rather
    than a login string: GitHub's GraphQL API can surface the identical
    underlying bot actor as login `Copilot` / __typename `User` in
    `issue.assignees` even though this `suggestedActors` lookup reports
    the same actor as login `copilot-swe-agent` / __typename `Bot`.
    """
    owner, _, name = repo.partition("/")
    data = _graphql(
        """
        query($owner:String!, $name:String!) {
          repository(owner:$owner, name:$name) {
            suggestedActors(capabilities:[CAN_BE_ASSIGNED], first:100) {
              nodes { login __typename ... on Bot { id } ... on User { id } }
            }
          }
        }
        """,
        {"owner": owner, "name": name},
        token,
    )
    return next(
        (
            n.get("id")
            for n in data["repository"]["suggestedActors"]["nodes"]
            if n.get("login") == COPILOT_BOT_LOGIN
        ),
        None,
    )


def _is_copilot_actor(node: dict[str, Any], bot_id: str | None) -> bool:
    """Return True if the GraphQL actor `node` (with `id`/`login`) is the
    Copilot Coding Agent bot.

    Prefers canonical node-ID comparison against `bot_id` (resolved via
    `_resolve_copilot_bot_id`) because the same underlying actor can be
    reported under different logins in different GraphQL fields (e.g.
    `copilot-swe-agent` in `suggestedActors` vs. `Copilot` in
    `issue.assignees`).

    Falls back to login comparison when `bot_id` could not be resolved
    (e.g. the `suggestedActors` lookup returned no Copilot actor at all),
    accepting either known login alias so the bot is still recognized in
    this degraded mode instead of being silently missed.
    """
    if bot_id is not None:
        return node.get("id") == bot_id
    return node.get("login") in (COPILOT_BOT_LOGIN, "Copilot")


def assign_copilot_to_issue(repo: str, issue_number: int, gh_token: str) -> bool:
    """Assign the Copilot Coding Agent bot to an issue via GraphQL.

    The REST `/issues/{n}/assignees` field cannot accept Bot accounts —
    it returns HTTP 422 (or, worse, a 201 that silently drops the bot
    from the assignees array), so the issue lands unassigned and the
    autonomous loop never starts. The supported path is the GraphQL
    `replaceActorsForAssignable` mutation, which accepts any Actor
    (User OR Bot), guarded by the `issues_copilot_assignment_api_support`
    feature header.

    Token note: the default Actions `GITHUB_TOKEN` does NOT have
    permission to assign the Copilot bot. The workflow must supply a PAT
    (or GitHub App token) with `issues:write` via `GH_ASSIGN_TOKEN`;
    this falls back to `gh_token` only so local dry-runs with a
    user PAT still work.
    """
    token = os.environ.get("GH_ASSIGN_TOKEN") or gh_token
    owner, _, name = repo.partition("/")
    try:
        # 1. Resolve the Copilot bot's Actor node ID for THIS repo. The
        #    bot is only assignable where the org has enabled the agent.
        actor_id = _resolve_copilot_bot_id(repo, token)
        if not actor_id:
            print(
                f"WARN: @{COPILOT_BOT_LOGIN} is not assignable in {repo} "
                "(Copilot coding agent not enabled for this repo/org?)",
                file=sys.stderr,
            )
            return False

        # 2. Resolve the issue's node ID and preserve any non-Copilot assignees.
        data = _graphql(
            """
            query($owner:String!, $name:String!, $num:Int!) {
              repository(owner:$owner, name:$name) {
                issue(number:$num) {
                  id
                  assignees(first:100) { nodes { id login } }
                }
              }
            }
            """,
            {"owner": owner, "name": name, "num": issue_number},
            token,
        )
        issue = data["repository"]["issue"]
        issue_id = issue["id"]
        # Exclude the bot by canonical identity so a login-based filter
        # can't miss an aliased Copilot assignee already in the list.
        actor_ids = [
            node["id"]
            for node in issue["assignees"]["nodes"]
            if not _is_copilot_actor(node, actor_id) and node.get("id")
        ]
        actor_ids.append(actor_id)

        # 3. Assign Copilot while preserving any existing human assignees.
        data = _graphql(
            """
            mutation($assignable:ID!, $actors:[ID!]!) {
              replaceActorsForAssignable(input:{assignableId:$assignable, actorIds:$actors}) {
                assignable { ... on Issue { number assignees(first:10) { nodes { login } } } }
              }
            }
            """,
            {"assignable": issue_id, "actors": actor_ids},
            token,
        )
        assigned = [
            n["login"]
            for n in data["replaceActorsForAssignable"]["assignable"]["assignees"]["nodes"]
        ]
        if COPILOT_BOT_LOGIN in assigned or "Copilot" in assigned:
            return True
        print(
            f"WARN: mutation for issue #{issue_number} returned but "
            f"@{COPILOT_BOT_LOGIN} not in assignees {assigned} — token may "
            "lack permission to assign Copilot (default GITHUB_TOKEN cannot).",
            file=sys.stderr,
        )
        return False
    except Exception as e:  # noqa: BLE001 — best-effort assignment
        print(
            f"WARN: assign @{COPILOT_BOT_LOGIN} to issue #{issue_number} failed: {e}",
            file=sys.stderr,
        )
        return False


def remove_copilot_from_issue(repo: str, issue_number: int, gh_token: str) -> bool:
    """Remove the Copilot Coding Agent bot while preserving human assignees."""
    token = os.environ.get("GH_ASSIGN_TOKEN") or gh_token
    owner, _, name = repo.partition("/")
    try:
        # Resolve the bot's canonical node ID the same way assignment
        # does — matching issue assignees by login alone can miss the
        # bot when `issue.assignees` reports it under a different login
        # alias than `suggestedActors` does.
        bot_id = _resolve_copilot_bot_id(repo, token)

        data = _graphql(
            """
            query($owner:String!, $name:String!, $num:Int!) {
              repository(owner:$owner, name:$name) {
                issue(number:$num) {
                  id
                  assignees(first:100) { nodes { id login } }
                }
              }
            }
            """,
            {"owner": owner, "name": name, "num": issue_number},
            token,
        )
        issue = data["repository"]["issue"]
        assignees = issue["assignees"]["nodes"]
        if not any(_is_copilot_actor(node, bot_id) for node in assignees):
            return True

        actor_ids = [
            node["id"]
            for node in assignees
            if not _is_copilot_actor(node, bot_id) and node.get("id")
        ]
        data = _graphql(
            """
            mutation($assignable:ID!, $actors:[ID!]!) {
              replaceActorsForAssignable(input:{assignableId:$assignable, actorIds:$actors}) {
                assignable {
                  ... on Issue {
                    assignees(first:100) { nodes { login } }
                  }
                }
              }
            }
            """,
            {"assignable": issue["id"], "actors": actor_ids},
            token,
        )
        assigned = [
            node["login"]
            for node in data["replaceActorsForAssignable"]["assignable"]["assignees"]["nodes"]
        ]
        if COPILOT_BOT_LOGIN not in assigned and "Copilot" not in assigned:
            return True
        print(
            f"WARN: removal mutation for issue #{issue_number} returned but "
            f"@{COPILOT_BOT_LOGIN} remains assigned: {assigned}",
            file=sys.stderr,
        )
        return False
    except Exception as e:  # noqa: BLE001 — best-effort assignment reconciliation
        print(
            f"WARN: remove @{COPILOT_BOT_LOGIN} from issue #{issue_number} failed: {e}",
            file=sys.stderr,
        )
        return False


# ──────────────────────────── data model ────────────────────────────


@dataclasses.dataclass
class Signal:
    skill: str
    signal_type: str      # drift types | check_error | manual_check | consolidated
    severity: str         # info | warn | error | critical | high | medium | low
    title: str            # used as issue title
    body: str             # Markdown body
    automation_tier: str  # auto | issue_only — copied from the pin file
    impact: str = "medium"
    incomplete: bool = False


IMPACT_ORDER = {"unknown": -1, "critical": 0, "high": 1, "medium": 2, "low": 3}
IMPACT_HEADINGS = {
    "unknown": "## ⚠️ UNKNOWN — detection incomplete",
    "critical": "## 🔴 CRITICAL",
    "high": "## 🟠 HIGH",
    "medium": "## 🟡 MEDIUM",
    "low": "## 🟢 LOW",
}
EXECUTION_MODES = ("manual", "copilot")
MANUAL_REVIEW_LABEL = "manual-review"


def labels_for_execution_mode(base_labels: list[str], signal: Signal, execution_mode: str) -> list[str]:
    if execution_mode not in EXECUTION_MODES:
        raise ValueError(f"unsupported execution mode: {execution_mode}")

    labels = [
        label
        for label in base_labels
        if label != MANUAL_REVIEW_LABEL and not label.startswith("impact:")
    ]
    if execution_mode == "manual" or signal.incomplete:
        labels.append(MANUAL_REVIEW_LABEL)
    if signal.signal_type == "consolidated" and signal.impact != "unknown":
        labels.append(f"impact:{signal.impact}")
    return list(dict.fromkeys(labels))


def ownership_note_for_execution_mode(signal: Signal, execution_mode: str) -> str:
    if execution_mode not in EXECUTION_MODES:
        raise ValueError(f"unsupported execution mode: {execution_mode}")
    if signal.incomplete or signal.automation_tier != "auto":
        return "human action required"
    if execution_mode == "copilot":
        return "Copilot assignment requested (not confirmation of assignment)"
    return "manual review required"


def parse_semver(v: str) -> tuple[int, int, int] | None:
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", v)
    if not m:
        return None
    major, minor, patch = m.groups()
    return int(major), int(minor), int(patch)


def classify_impact(signal: Signal) -> str:
    if signal.signal_type == "check_error":
        return "unknown"
    if signal.signal_type == "pkg_drift":
        m = re.search(r"([^\s`]+)\s*→\s*([^\s`]+)", signal.title)
        if m:
            old_v = parse_semver(m.group(1))
            new_v = parse_semver(m.group(2))
            if old_v and new_v:
                if old_v[0] != new_v[0]:
                    return "critical"  # MAJOR — breaking changes expected
                if old_v[1] != new_v[1]:
                    return "high"      # MINOR on critical SDK — may break
                return "medium"        # PATCH on critical SDK — likely fine but verify
        return "medium"
    if signal.signal_type == "issue_closed":
        return "high"  # Upstream fix may allow removing a workaround
    if signal.signal_type in ("sha_drift", "stale_validation"):
        return "medium"
    if signal.signal_type == "link_rot":
        return "low"
    return "medium"


def consolidate_signals(signals: list[Signal]) -> list[Signal]:
    by_skill: dict[str, list[Signal]] = {}
    for signal in signals:
        if signal.signal_type == "manual_check":
            continue
        by_skill.setdefault(signal.skill, []).append(signal)

    consolidated: list[Signal] = []
    for skill in sorted(by_skill):
        bucket = by_skill[skill]
        enriched = [dataclasses.replace(signal, impact=classify_impact(signal)) for signal in bucket]
        ordered = sorted(
            enumerate(enriched),
            key=lambda item: (IMPACT_ORDER[item[1].impact], item[0]),
        )
        ordered_signals = [signal for _, signal in ordered]
        drift = [signal for signal in ordered_signals if not signal.incomplete]
        incomplete = any(signal.incomplete for signal in ordered_signals)
        highest_impact = min(
            (signal.impact for signal in drift),
            key=lambda impact: IMPACT_ORDER[impact],
            default="unknown",
        )
        automation_tier = "issue_only" if incomplete else bucket[0].automation_tier
        summary = "\n".join(
            [
                f"## 🔄 Refresh `{skill}` — consolidated freshness report",
                "",
                f"- **Signals**: {len(ordered_signals)}",
                f"- **Highest impact**: `{highest_impact}`",
                f"- **Failed checks**: {sum(signal.incomplete for signal in ordered_signals)}",
                f"- **Automation tier**: `{automation_tier}`",
                "- **Detection**: incomplete; do not infer resolution or update pins from failed checks."
                if incomplete else "- **Detection**: enabled checks completed.",
            ]
        )
        sections = [summary]
        for signal in ordered_signals:
            sections.append(
                "\n".join(
                    [
                        f"### {signal.impact.upper()} — {signal.title}",
                        "",
                        signal.body,
                    ]
                )
            )
        consolidated.append(
            Signal(
                skill=skill,
                signal_type="consolidated",
                severity=highest_impact,
                title=f"🔄 Refresh `{skill}`",
                body=f"**{len(ordered_signals)} signal(s), impact: {highest_impact}**\n\n"
                     + "\n\n---\n\n".join(sections),
                automation_tier=automation_tier,
                impact=highest_impact,
                incomplete=incomplete,
            )
        )
    return consolidated


@dataclasses.dataclass
class PinFile:
    skill: str
    path: pathlib.Path
    fm: dict[str, Any]

    @property
    def tier(self) -> str:
        return self.fm.get("freshness_tier", "?")

    @property
    def automation_tier(self) -> str:
        return self.fm.get("automation_tier", "issue_only")

    @property
    def upstream(self) -> dict[str, Any]:
        return self.fm.get("upstream") or {}

    @property
    def packages(self) -> list[dict[str, Any]]:
        return self.fm.get("packages") or []

    @property
    def docs(self) -> list[str]:
        return self.fm.get("docs_to_revalidate") or []

    @property
    def known_issues(self) -> list[dict[str, Any]]:
        return self.fm.get("known_issues") or []

    @property
    def last_validated(self) -> dt.date | None:
        v = self.fm.get("last_validated")
        if not v:
            return None
        if isinstance(v, dt.date):
            return v
        try:
            return dt.date.fromisoformat(str(v))
        except ValueError:
            return None


# ──────────────────────────── parsing ───────────────────────────────


def parse_pin_file(path: pathlib.Path) -> PinFile | None:
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---"):
        return None
    parts = text.split("---", 2)
    if len(parts) < 3:
        return None
    try:
        fm = yaml.safe_load(parts[1]) or {}
    except yaml.YAMLError:
        return None
    if not isinstance(fm, dict):
        return None
    skill = path.parent.parent.name
    return PinFile(skill=skill, path=path, fm=fm)


def discover_pin_files() -> list[PinFile]:
    pins: list[PinFile] = []
    invalid: list[str] = []
    for p in sorted(SKILLS_DIR.glob("*/references/upstream-pin.md")):
        try:
            pf = parse_pin_file(p)
        except (OSError, UnicodeError) as exc:
            raise ValueError(f"could not read {p}: {exc}") from exc
        if pf is None:
            invalid.append(str(p))
            continue
        pins.append(pf)
    if invalid:
        raise ValueError("could not parse pin files: " + ", ".join(invalid))
    return pins


# ──────────────────────────── detectors ─────────────────────────────


def check_error(pin: PinFile, check: str, detail: str) -> Signal:
    return Signal(
        skill=pin.skill,
        signal_type="check_error",
        severity="error",
        title=f"🔄 Refresh `{pin.skill}` — {check} check failed",
        body=f"**Detection incomplete ({check}).** {detail}\n\n"
             "This is not verified drift. Restore the check before changing a pin "
             "or declaring its existing issue resolved.",
        automation_tier="issue_only",
        impact="unknown",
        incomplete=True,
    )


def detect_sha_drift(pin: PinFile, gh_token: str | None) -> Signal | None:
    try:
        tracking, reason = sha_tracking_policy(pin.fm)
    except ValueError as exc:
        return check_error(pin, "SHA policy", str(exc))
    if tracking == "manual":
        return Signal(
            skill=pin.skill,
            signal_type="manual_check",
            severity="info",
            title=f"`{pin.skill}` — SHA tracking is manual",
            body=f"SHA not queried: {reason}",
            automation_tier="issue_only",
        )
    upstream = pin.upstream
    if upstream.get("type") != "github_repo":
        return None
    repo = upstream.get("repo")
    ref = upstream.get("ref")
    pinned = upstream.get("pinned_sha")
    if not all(isinstance(value, str) and value.strip() for value in (repo, ref, pinned)):
        return check_error(pin, "SHA", "github_repo requires repo, ref and pinned_sha.")

    try:
        out = subprocess.run(
            ["git", "ls-remote", f"https://github.com/{repo}", ref],
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        ).stdout
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as e:
        return check_error(pin, "SHA", f"Could not query `{repo}@{ref}`: {e}")

    if not out.strip():
        return check_error(pin, "SHA", f"`{repo}@{ref}` returned no rows.")

    current_sha = out.split()[0]
    if not re.fullmatch(r"[0-9a-fA-F]{40}", current_sha):
        return check_error(pin, "SHA", f"`{repo}@{ref}` returned an invalid SHA.")
    if current_sha == pinned:
        return None

    body_lines = [
        f"## 🔄 Refresh `{pin.skill}` — upstream SHA drift",
        "",
        f"**Skill**: `skills/{pin.skill}/`",
        f"**Pin file**: `skills/{pin.skill}/references/upstream-pin.md`",
        f"**Automation tier**: `{pin.automation_tier}`",
        "",
        "### Drift detected",
        "",
        f"- **Upstream**: `{repo}@{ref}`",
        f"- **Pinned SHA**: `{pinned}`",
        f"- **Current SHA**: `{current_sha}`",
        "",
        "### Required action",
        "",
        "1. Update `upstream.pinned_sha` in the pin file front-matter to "
        f"`{current_sha}`.",
        "2. Run the Verification Checklist (§ 3 of the pin file). The "
        "machine-runnable script is in `validation.script`.",
        "3. If pass → update `last_validated` to today, bump SKILL.md "
        "`metadata.version` PATCH, open PR.",
        "4. If fail → comment on this issue with the failure mode; do NOT "
        "open a PR.",
        "",
        "### ⚠️ Surgical edits only — no search-and-replace",
        "",
        "Edit ONLY these fields, in these files:",
        "- `references/upstream-pin.md`: `upstream.pinned_sha`, "
        "`last_validated`, `validated_by` (set to `copilot-bot`)",
        "- `SKILL.md`: `metadata.version` (PATCH bump)",
        "",
        "Do **NOT** run a global search-and-replace on the SHA or any "
        "version strings. SKILL.md body and pin-file prose contain "
        "historical proof-of-validation text (e.g. `verified against "
        "<short-sha>`); those are records, not refresh targets. The gate "
        "will reject any SKILL.md body change without `[skill-rewrite]`.",
        "",
        "### Acceptance criteria",
        "",
        "- [ ] PR touches ONLY `references/upstream-pin.md` and "
        "`SKILL.md` (frontmatter only)",
        "- [ ] `metadata.version` bumped PATCH only",
        "- [ ] CI gate `automation-pr-gate.yml` passes",
        "- [ ] CI gate `skill-validation.yml` passes",
        "- [ ] CI gate `pin-validation.yml` passes "
        "(re-runs `validation.script` on the runner — proof, not claim)",
    ]

    return Signal(
        skill=pin.skill,
        signal_type="sha_drift",
        severity="warn",
        title=f"🔄 Refresh `{pin.skill}` — upstream SHA drift",
        body="\n".join(body_lines),
        automation_tier=pin.automation_tier,
    )


def _package_hold(pin: PinFile, pkg: dict[str, Any], latest: str) -> str | None:
    """Return the hold_reason iff an OPEN known_issue holds this package below
    a ceiling that the latest release crosses; else None.

    A skill can freeze a package below a known-breaking major by declaring
    `hold_below: "<major>.0.0"` + `hold_reason: <KI id>` on the package. The
    hold is honored ONLY while the referenced known_issue is `status: open`,
    so it releases automatically when a human closes/revalidates the KI and
    normal drift detection resumes.

    Fail-open by design — a missing/unparseable ceiling, an unparseable latest
    version, an absent `hold_reason`, or no matching OPEN known_issue all mean
    "not held" (the drift signal fires normally). Over-flagging is recoverable;
    a silent freeze on a typo'd hold is not.

    Motivating regression: freshness auto-refresh PR #166 bumped
    foundry-mcp-aca's fastmcp pin 2.14.7 → 3.3.1, ignoring KI-001's prose-only
    `<3.0.0` ceiling. This makes that ceiling machine-enforced.
    """
    ceiling_raw = pkg.get("hold_below")
    if not ceiling_raw:
        return None
    ceiling = parse_semver(str(ceiling_raw))
    latest_v = parse_semver(str(latest))
    if not ceiling or not latest_v:
        return None
    if latest_v < ceiling:
        return None  # latest has not crossed the ceiling — normal drift applies
    reason = pkg.get("hold_reason")
    if not reason:
        return None  # ceiling with no backing KI reference → fail-open
    for ki in pin.known_issues:
        if ki.get("id") == reason and ki.get("status", "open") == "open":
            return str(reason)
    return None  # referenced KI missing or not open → fail-open


def _normalize_pkg(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


_PINNED_VERSION_BINDING_RE = re.compile(
    r"([A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[^\]]*\])?\s*(?:~=|==|>=)\s*\$\{?PINNED_VERSION\b"
)


def pinned_version_package(script: str) -> str | None:
    """Return the normalized package whose specifier `PINNED_VERSION` drives.

    None when the script has no such binding or binds it to several packages
    (ambiguous: a suggestion would be wrong for at least one of them).
    """
    names = {_normalize_pkg(m.group(1)) for m in _PINNED_VERSION_BINDING_RE.finditer(script)}
    return names.pop() if len(names) == 1 else None


def script_installs_package(script: str, name: str) -> bool:
    pattern = re.compile(
        r"(?<![A-Za-z0-9._-])([A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[^\]]*\])?\s*(?:~=|==|>=|<=|<|>|!=)"
    )
    target = _normalize_pkg(name)
    return any(_normalize_pkg(m.group(1)) == target for m in pattern.finditer(script))


def validation_instruction(pin: PinFile, name: str, latest: str) -> str:
    """Tell the refresher how to re-validate `name` without mis-targeting
    PINNED_VERSION when that variable caps a different package."""
    validation = pin.fm.get("validation")
    script = validation.get("script") if isinstance(validation, dict) else None
    script = script if isinstance(script, str) else ""
    bound = pinned_version_package(script)
    if bound == _normalize_pkg(name):
        return (
            "Run the pin file's `validation.script` with "
            f"`PINNED_VERSION={latest}` to verify the skill still "
            "works against the new release."
        )
    caveat = (
        f" Do NOT set `PINNED_VERSION` for this refresh: in this script it caps "
        f"`{bound}`, not `{name}`."
        if bound
        else ""
    )
    if script_installs_package(script, name):
        return (
            f"Update the literal `{name}` specifier in `validation.script` to "
            f"`~={latest}`, then run the script to verify the skill still works "
            f"against the new release.{caveat}"
        )
    return (
        f"`validation.script` does not install `{name}`; bump the pin, run the "
        "script unchanged, and rely on the live fixture leg (if any) for "
        f"runtime proof.{caveat}"
    )


def refresh_companions(
    skill: str, name: str, pinned: str, latest: str
) -> tuple[list[str], list[str]]:
    """List the fixture floors and contract tests a package refresh must touch.

    Fixture floors make the live CI leg prove the new release (the
    automation gate rejects a stale one). Contract tests under
    `scripts/tests/` often mirror pin values; they must be updated in the same
    PR or the unit-test job fails.
    """
    name_re = re.compile(
        r"(?<![A-Za-z0-9._-])"
        + "[-_.]+".join(re.escape(part) for part in re.split(r"[-_.]+", name))
        + r"(?:\[[^\]]*\])?\s*((?:~=|==|>=|<=|!=|<|>)\s*\d[0-9A-Za-z.*+!,<>=~ ]*)",
        re.IGNORECASE,
    )
    fixture_lines: list[str] = []
    fixture_dir = SKILLS_DIR / skill / "test-fixture"
    if fixture_dir.is_dir():
        for path in sorted(p for p in fixture_dir.rglob("*") if p.is_file()):
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            specs = sorted({re.sub(r"\s+", "", m.group(1)).rstrip(",") for m in name_re.finditer(text)})
            if specs:
                rel = path.relative_to(REPO_ROOT).as_posix()
                fixture_lines.append(
                    f"- `{rel}`: raise the `{name}` floor ({', '.join(f'`{x}`' for x in specs)}) "
                    f"to at least `{latest}` (e.g. `~={latest}`) so the live leg proves the new release"
                )
    test_lines: list[str] = []
    tests_dir = REPO_ROOT / "scripts" / "tests"
    needles = {skill, skill.replace("-", "_")}
    if tests_dir.is_dir() and pinned:
        for path in sorted(tests_dir.glob("test_*.py")):
            if path.name.startswith(("test_check_freshness_", "test_automation_pr_gate")):
                continue  # freshness tooling tests use skills only as sample data
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            if any(n in text for n in needles) and name in text and pinned in text:
                rel = path.relative_to(REPO_ROOT).as_posix()
                test_lines.append(
                    f"- `{rel}`: update expectations that mirror the `{name}` pin "
                    f"(`{pinned}` → `{latest}`), `last_validated` or the skill version"
                )
    return fixture_lines, test_lines


def detect_pkg_drift(pin: PinFile) -> list[Signal]:
    """Detect meaningful PyPI package drift.

    Only flags drifts that actually need action:
    - MAJOR bumps on ANY package (breaking change by definition)
    - ANY bump on Azure/Microsoft SDKs (azure-*, agent-framework*,
      microsoft-*, mcp) — these can break in patch versions

    Skips everything else — gradio, pandas, python-dotenv, PyYAML, etc.
    are utility deps where ~= cap handles upgrades automatically.
    """
    # Packages where even MINOR/PATCH bumps can break skill recipes
    CRITICAL_PREFIXES = (
        "azure-", "agent-framework", "agent-governance",
        "microsoft-", "mcp", "openai",
    )

    out: list[Signal] = []
    for pkg in pin.packages:
        if pkg.get("source") != "pypi":
            continue
        name = pkg.get("name")
        pinned = pkg.get("version")
        if not (name and pinned):
            continue
        try:
            r = requests.get(
                f"https://pypi.org/pypi/{name}/json",
                headers={"User-Agent": USER_AGENT},
                timeout=HTTP_TIMEOUT,
            )
            r.raise_for_status()
            data = r.json()
        except (requests.RequestException, ValueError) as e:
            out.append(check_error(pin, "PyPI", f"Lookup for `{name}` failed: {e}"))
            continue

        pinned_specifier = pinned.strip()
        pinned_release = re.sub(r"^(?:~=|==)\s*", "", pinned_specifier)
        info = data.get("info") if isinstance(data, dict) else None
        latest = info.get("version") if isinstance(info, dict) else None
        if not isinstance(latest, str) or not latest.strip():
            out.append(check_error(pin, "PyPI", f"Lookup for `{name}` returned no valid version."))
            continue
        if latest == pinned_release:
            continue

        old_v = parse_semver(pinned)
        new_v = parse_semver(latest)
        is_major = old_v and new_v and old_v[0] != new_v[0]
        is_critical_pkg = any(name.lower().startswith(p) for p in CRITICAL_PREFIXES)

        # A skill-declared, KI-backed version hold keeps this package below a
        # known-breaking major (e.g. fastmcp<3.0.0 / KI-001). Suppress the drift
        # signal so the weekly auto-refresh can't re-bump past the ceiling while
        # the KI is open — the hold releases automatically when the KI closes.
        if _package_hold(pin, pkg, latest):
            continue

        # Skip non-critical packages unless it's a MAJOR bump
        if not is_major and not is_critical_pkg:
            continue

        install_specifier = (
            pinned_specifier
            if pinned_specifier.startswith(("~=", "=="))
            else f"~={pinned_specifier}"
        )
        fixture_lines, test_lines = refresh_companions(pin.skill, name, pinned_release, latest)
        body = "\n".join(
            [
                f"## 🔄 Refresh `{pin.skill}` — PyPI package `{name}` drift",
                "",
                f"- **Pinned**: `{name}{install_specifier}`",
                f"- **Latest**: `{name}=={latest}`",
                f"- **Changelog**: {pkg.get('upstream_changelog', '(none)')}",
                "",
                validation_instruction(pin, name, latest),
                "",
                "### ⚠️ Surgical edits only — no search-and-replace",
                "",
                "Edit ONLY these fields:",
                f"- `references/upstream-pin.md`: `packages[name={name}].version` → `{latest}`",
                "- `references/upstream-pin.md`: the matching cap in "
                "`validation.script` (e.g. bump `~=X.Y.Z` floor — keep "
                "the `~=` operator, never switch to bare `==`)",
                "- `references/upstream-pin.md`: `last_validated`, "
                "`validated_by: copilot-bot`",
                "- `SKILL.md`: `metadata.version` (PATCH bump)",
                *fixture_lines,
                *test_lines,
                "",
                "Do **NOT** run a global search-and-replace on the "
                "version number. SKILL.md body and pin-file prose "
                f"contain historical proof-of-validation text (e.g. "
                f"`verified against {name} {pinned}`); those are "
                "records, not refresh targets. The gate will reject "
                "any SKILL.md body change without `[skill-rewrite]`.",
                "",
                "### Acceptance criteria",
                "",
                "- [ ] PR touches ONLY `references/upstream-pin.md`, "
                "`SKILL.md` (frontmatter only), the skill's `test-fixture/` "
                "floors for this package and the contract-test expectations "
                "listed above",
                "- [ ] `metadata.version` bumped PATCH only",
                "- [ ] All pip specifiers stay `~=X.Y.Z` (compatible release)",
                f"- [ ] No `test-fixture/` floor for `{name}` stays below `{latest}` "
                "(enforced by `automation-pr-gate.yml`)",
                "- [ ] `python -m unittest discover -s scripts/tests -p 'test_*.py'` "
                "passes; contract tests are updated, never weakened or skipped",
                "- [ ] CI gate `automation-pr-gate.yml` passes",
                "- [ ] CI gate `skill-validation.yml` passes",
                "- [ ] CI gate `pin-validation.yml` passes "
                "(re-runs `validation.script` on the runner — proof, not claim)",
            ]
        )
        out.append(
            Signal(
                skill=pin.skill,
                signal_type="pkg_drift",
                severity="warn",
                title=f"🔄 Refresh `{pin.skill}` — `{name}` {pinned} → {latest}",
                body=body,
                automation_tier=pin.automation_tier,
            )
        )
    return out


def detect_issue_closure(pin: PinFile, gh_token: str | None) -> list[Signal]:
    out: list[Signal] = []
    for ki in pin.known_issues:
        url = ki.get("upstream_url")
        status = ki.get("status", "open")
        if not url or status != "open":
            continue

        # Parse https://github.com/<owner>/<repo>/(issues|pull|discussions)/<n>
        m = re.match(
            r"^https://github\.com/([^/]+)/([^/]+)/(issues|pull)/(\d+)/?",
            url,
        )
        if not m:
            continue

        owner, repo, kind, num = m.groups()
        api_kind = "issues" if kind == "issues" else "pulls"
        headers = {"User-Agent": USER_AGENT}
        if gh_token:
            headers["Authorization"] = f"Bearer {gh_token}"
        try:
            r = requests.get(
                f"https://api.github.com/repos/{owner}/{repo}/{api_kind}/{num}",
                headers=headers,
                timeout=HTTP_TIMEOUT,
            )
            r.raise_for_status()
            data = r.json()
        except (requests.RequestException, ValueError) as e:
            out.append(check_error(pin, "upstream issue", f"Lookup for `{url}` failed: {e}"))
            continue

        state = data.get("state") if isinstance(data, dict) else None
        if state not in ("open", "closed"):
            out.append(check_error(pin, "upstream issue", f"Lookup for `{url}` returned no valid state."))
            continue
        if state == "closed":
            body = "\n".join(
                [
                    f"## 🔄 Refresh `{pin.skill}` — upstream issue {ki['id']} CLOSED",
                    "",
                    f"- **Workaround**: {ki.get('description')}",
                    f"- **Upstream**: {url}",
                    f"- **Closed at**: {data.get('closed_at')}",
                    "",
                    "Re-run the pin file's `validation.script` **without** "
                    "the workaround and confirm the skill still passes. "
                    "If green:",
                    "",
                    "1. Update the pin file's `known_issues[].status` to "
                    "`closed_upstream_fixed`",
                    "2. Open a PR removing the workaround prose from SKILL.md",
                    "   (include `[skill-rewrite]` in the commit message — "
                    "required by `automation-pr-gate.yml`)",
                    "",
                    "If validation fails without the workaround → upstream "
                    "marked the issue closed but the symptom persists. "
                    "Comment here and leave `status: open`.",
                ]
            )
            out.append(
                Signal(
                    skill=pin.skill,
                    signal_type="issue_closed",
                    severity="info",
                    title=f"🔄 Refresh `{pin.skill}` — upstream {ki['id']} closed",
                    body=body,
                    automation_tier=pin.automation_tier,
                )
            )
    return out


def detect_link_rot(pin: PinFile) -> list[Signal]:
    broken: list[tuple[str, str]] = []
    errors: list[Signal] = []
    for url in pin.docs:
        try:
            r = requests.head(
                url,
                headers={"User-Agent": USER_AGENT},
                timeout=HTTP_TIMEOUT,
                allow_redirects=True,
            )
            if r.status_code in (404, 410):
                broken.append((url, f"HTTP {r.status_code}"))
            elif r.status_code >= 400:
                errors.append(check_error(pin, "documentation", f"`{url}` returned HTTP {r.status_code}."))
        except requests.RequestException as e:
            errors.append(check_error(pin, "documentation", f"Lookup for `{url}` failed: {e}"))

    if not broken:
        return errors

    body = ["## 🔄 Refresh `{}` — link rot detected".format(pin.skill), ""]
    for url, reason in broken:
        body.append(f"- `{url}` — {reason}")
    body.extend(
        [
            "",
            "Audit each URL: if upstream moved the doc, update the pin "
            "file's `docs_to_revalidate[]` AND the corresponding link in "
            "SKILL.md. Removing the URL altogether requires `[skill-rewrite]` "
            "commit-message opt-in.",
        ]
    )
    return errors + [
        Signal(
            skill=pin.skill,
            signal_type="link_rot",
            severity="warn",
            title=f"🔄 Refresh `{pin.skill}` — link rot ({len(broken)} URL(s))",
            body="\n".join(body),
            automation_tier="issue_only",
        )
    ]


def detect_stale_validation(pin: PinFile, today: dt.date) -> Signal | None:
    lv = pin.last_validated
    if lv is None:
        return check_error(pin, "validation age", "last_validated is missing or invalid.")
    age = (today - lv).days
    if age <= VALIDATION_AGE_DAYS:
        return None
    body = "\n".join(
        [
            f"## 🔄 Refresh `{pin.skill}` — validation age {age} days",
            "",
            f"- **Last validated**: {lv.isoformat()} ({age} days ago)",
            f"- **Cutoff**: {VALIDATION_AGE_DAYS} days",
            "",
            "Re-run the pin file's `validation.script` to confirm the "
            "skill still works against the currently pinned upstream. "
            "If green, update `last_validated` to today and bump SKILL.md "
            "`metadata.version` PATCH.",
        ]
    )
    return Signal(
        skill=pin.skill,
        signal_type="stale_validation",
        severity="info",
        title=f"🔄 Refresh `{pin.skill}` — validation age {age} days",
        body=body,
        automation_tier=pin.automation_tier,
    )


# ──────────────────────────── reporting ─────────────────────────────


def collect_signals(pins: list[PinFile], gh_token: str | None) -> list[Signal]:
    today = dt.date.today()
    signals: list[Signal] = []
    for pin in pins:
        s = detect_sha_drift(pin, gh_token)
        if s:
            signals.append(s)
        signals.extend(detect_pkg_drift(pin))
        signals.extend(detect_issue_closure(pin, gh_token))
        signals.extend(detect_link_rot(pin))
        s = detect_stale_validation(pin, today)
        if s:
            signals.append(s)
    return signals


def render_report(
    signals: list[Signal],
    pin_count: int,
    consolidated: bool = True,
    execution_mode: str = "manual",
    manual_checks: list[Signal] | None = None,
) -> str:
    if execution_mode not in EXECUTION_MODES:
        raise ValueError(f"unsupported execution mode: {execution_mode}")
    today = dt.date.today().isoformat()
    manual_section = ""
    if manual_checks:
        manual_section = "\n\n## Manual checks — not verified automatically\n\n" + "\n".join(
            f"- **{signal.skill}**: {signal.body}" for signal in manual_checks
        )
    if not signals:
        return (
            f"# 🪴 Skill freshness — {today}\n\n"
            f"No actionable drift detected in the enabled checks across {pin_count} pin files. "
            "This is not live skill validation."
            + manual_section
        )

    lines = [f"# 🪴 Skill freshness — {today}", ""]
    lines.append(
        f"Reported {len(signals)} finding(s) across {pin_count} pinned skills. "
        "Failed checks are not verified drift.\n"
    )

    if not consolidated:
        by_signal: dict[str, list[Signal]] = {}
        for s in signals:
            by_signal.setdefault(s.signal_type, []).append(s)

        for sig_type in (
            "check_error",
            "sha_drift",
            "pkg_drift",
            "issue_closed",
            "link_rot",
            "stale_validation",
        ):
            bucket = by_signal.get(sig_type) or []
            if not bucket:
                continue
            lines.append(f"## {sig_type} ({len(bucket)})")
            lines.append("")
            for s in bucket:
                assignee_note = f" — {ownership_note_for_execution_mode(s, execution_mode)}"
                lines.append(f"- **{s.skill}** — {s.title}{assignee_note}")
            lines.append("")

        return "\n".join(lines) + manual_section

    by_impact: dict[str, list[Signal]] = {}
    for s in signals:
        by_impact.setdefault(s.impact, []).append(s)

    for impact in ("unknown", "critical", "high", "medium", "low"):
        bucket = by_impact.get(impact) or []
        if not bucket:
            continue
        lines.append(f"{IMPACT_HEADINGS[impact]} ({len(bucket)})")
        lines.append("")
        for s in bucket:
            assignee_note = f" — {ownership_note_for_execution_mode(s, execution_mode)}"
            lines.append(f"- **{s.skill}** — {s.title}{assignee_note}")
        lines.append("")

    return "\n".join(lines) + manual_section


# ──────────────────────────── issue upsert ──────────────────────────


def search_issues(query: str, headers: dict[str, str]) -> list[dict[str, Any]] | None:
    try:
        response = requests.get(
            "https://api.github.com/search/issues",
            params={"q": query, "per_page": 100},
            headers=headers,
            timeout=HTTP_TIMEOUT,
        )
        if response.status_code != 200:
            raise ValueError(f"HTTP {response.status_code}")
        data = response.json()
        if not isinstance(data, dict) or data.get("incomplete_results", False) is not False:
            raise ValueError("malformed or incomplete search response")
        items = data.get("items")
        if not isinstance(items, list) or any(
            not isinstance(item, dict) or not isinstance(item.get("title"), str)
            for item in items
        ):
            raise ValueError("missing or malformed issue search items")
    except (requests.RequestException, ValueError) as exc:
        print(f"ERROR: issue search failed: {exc}; skipping this issue operation", file=sys.stderr)
        return None
    return items


def upsert_issue(
    signal: Signal,
    repo: str,
    gh_token: str,
    execution_mode: str,
    labels: list[str],
    dry_run: bool,
) -> bool:
    body = (
        signal.body + "\n\n---\n\n**Ownership policy:** "
        + ownership_note_for_execution_mode(signal, execution_mode)
        + ". Assignment/removal failures are reported separately by the workflow."
    )
    title = signal.title
    issue_labels = labels_for_execution_mode(labels, signal, execution_mode)

    # Find an existing open issue for this skill (idempotent upsert).
    # Key by skill-name prefix so signal count/impact changes don't create
    # duplicates (AGENTS.md § 9.3 consolidated issue contract).
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {gh_token}",
        "User-Agent": USER_AGENT,
    }
    # Extract skill name for prefix matching: "🔄 Refresh `<skill>`"
    skill_prefix = title.split("—")[0].rstrip(" ").rstrip("—").rstrip() if "—" in title else title
    items = search_issues(
        f'repo:{repo} is:issue is:open in:title "{skill_prefix}"',
        headers,
    )
    if items is None:
        return False
    matched = next(
        (it for it in items if it["title"].startswith(skill_prefix)),
        None,
    )

    payload: dict[str, Any] = {"body": body}
    if issue_labels:
        payload["labels"] = issue_labels

    want_copilot_assign = (
        execution_mode == "copilot" and signal.automation_tier == "auto" and not signal.incomplete
    )
    want_copilot_remove = matched is not None and (execution_mode == "manual" or signal.incomplete)

    if matched:
        url = matched["url"]
        action = "edit"
        method = requests.patch
    else:
        url = f"https://api.github.com/repos/{repo}/issues"
        payload["title"] = title
        action = "create"
        method = requests.post

    if dry_run:
        print(f"[DRY-RUN] would {action} issue: {title}")
        if want_copilot_assign:
            print(f"[DRY-RUN] would assign @{COPILOT_BOT_LOGIN}")
        elif want_copilot_remove:
            print(f"[DRY-RUN] would remove @{COPILOT_BOT_LOGIN} if present")
        else:
            print("[DRY-RUN] would leave issue ownership unchanged")
        return True

    r = method(url, json=payload, headers=headers, timeout=HTTP_TIMEOUT)

    if r.status_code >= 300:
        print(
            f"ERROR: issue {action} for {signal.skill} returned "
            f"{r.status_code}: {r.text[:300]}",
            file=sys.stderr,
        )
        return False

    print(f"✓ {action} issue: {title}", file=sys.stderr)

    issue_number = r.json().get("number") or (matched or {}).get("number")

    # Assign the Coding Agent bot via GraphQL (REST cannot assign Bots)
    if want_copilot_assign:
        if not issue_number:
            print(
                f"ERROR: could not determine issue number for Copilot assignment: {title}",
                file=sys.stderr,
            )
            return False
        ok = assign_copilot_to_issue(repo, issue_number, gh_token)
        if not ok:
            return False
        print(f"  ↳ assigned @{COPILOT_BOT_LOGIN}", file=sys.stderr)
    elif want_copilot_remove:
        if not issue_number:
            print(
                f"ERROR: could not determine issue number for Copilot removal: {title}",
                file=sys.stderr,
            )
            return False
        ok = remove_copilot_from_issue(repo, issue_number, gh_token)
        if not ok:
            return False
        print(f"  ↳ removed @{COPILOT_BOT_LOGIN} if present", file=sys.stderr)

    return True


def _run_reference() -> str:
    server = os.environ.get("GITHUB_SERVER_URL")
    repo = os.environ.get("GITHUB_REPOSITORY")
    run_id = os.environ.get("GITHUB_RUN_ID")
    sha = os.environ.get("GITHUB_SHA")
    run = f"{server}/{repo}/actions/runs/{run_id}" if server and repo and run_id else "a local run"
    return f"{run} at commit `{sha}`" if sha else run


def closure_evidence(skill: str, retired: bool) -> str:
    if retired:
        finding = (
            f"`skills/{skill}/SKILL.md` no longer exists in the catalog checkout: "
            "the skill was retired or renamed. A renamed skill is tracked by its "
            "own freshness issue under the new name."
        )
    else:
        finding = (
            f"`skills/{skill}/references/upstream-pin.md` was discovered and every "
            "enabled check (upstream SHA, PyPI packages, upstream known issues, "
            "documentation links, validation age) completed with zero findings."
        )
    return (
        "Closed automatically by the skill freshness detector "
        f"({_run_reference()}).\n\n**Evidence:** {finding}\n\n"
        "This is not live skill validation. Reopen if the closure is wrong."
    )


def post_issue_comment(issue_url: str, text: str, headers: dict[str, str]) -> bool:
    try:
        r = requests.post(f"{issue_url}/comments", json={"body": text}, headers=headers, timeout=HTTP_TIMEOUT)
    except requests.RequestException as exc:
        print(f"ERROR: comment on {issue_url} failed: {exc}", file=sys.stderr)
        return False
    if r.status_code >= 300:
        print(f"ERROR: comment on {issue_url} returned {r.status_code}", file=sys.stderr)
        return False
    return True


def close_resolved_issues(
    skills_with_signals: set[str],
    verified_skills: set[str],
    repo: str,
    gh_token: str,
    labels: list[str],
    dry_run: bool,
    execution_mode: str,
    catalog_skills: set[str] | None = None,
) -> bool:
    """Close issues for fully checked skills with zero remaining signals, and
    for skills that no longer exist in the catalog (retired or renamed).

    `catalog_skills` is the set of skill directories that still contain a
    SKILL.md. When it is None or empty (e.g. a broken checkout) no issue is
    closed as retired. A skill that still exists but lost its pin file is NOT
    retired and stays open. Every closure first posts an evidence comment; if
    the comment cannot be posted the issue stays open and the run fails.

    Searches for open issues with the freshness label and the 🔄 Refresh
    title pattern. Missing pins, manual SHA tracking and failed checks never
    qualify as verified; absence of a signal alone is not evidence of resolution.

    In manual execution mode, Copilot must be unassigned from an issue
    BEFORE it closes: a closed-but-still-assigned issue leaves the coding
    agent holding a decision that is no longer a human's to own. If
    removal cannot be performed, the issue is left open, an ERROR is
    printed, and this function returns False so `main()` treats the
    freshness run as failed — while still checking the remaining
    resolved issues.
    """
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {gh_token}",
        "User-Agent": USER_AGENT,
    }
    # Find all open freshness issues
    label_filter = labels[0] if labels else "freshness"
    items = search_issues(
        f'repo:{repo} is:issue is:open label:{label_filter} "🔄 Refresh"',
        headers,
    )
    if items is None:
        return False

    all_ok = True
    for issue in items:
        title = issue.get("title", "")
        # Extract skill name from "🔄 Refresh `<skill>`"
        m = re.search(r"Refresh `([^`]+)`", title)
        if not m:
            continue
        skill = m.group(1)
        retired = bool(catalog_skills) and skill not in catalog_skills
        if skill in skills_with_signals:
            continue
        if not retired and skill not in verified_skills:
            print(f"INFO: leaving {skill} open — not fully checked automatically", file=sys.stderr)
            continue

        # This skill has zero signals — close the issue. Search API issue
        # items always include a `labels` array of `{"name": ...}` objects;
        # access both keys directly so a response that doesn't match this
        # expected shape fails loudly instead of quietly dropping labels.
        # A single malformed item (missing "labels"/"name" keys, or a
        # non-iterable/non-dict shape) must not abort the whole loop —
        # log it, mark the run failed, skip mutation for just this item,
        # and keep reconciling the remaining valid resolved issues.
        try:
            current_labels = [label["name"] for label in issue["labels"]]
        except (KeyError, TypeError) as exc:
            print(
                f"ERROR: malformed labels on issue {title!r} — {exc} — skipping close for this item",
                file=sys.stderr,
            )
            all_ok = False
            continue
        close_labels = [label for label in current_labels if label != MANUAL_REVIEW_LABEL]
        issue_url = issue["url"]
        issue_number = issue.get("number")
        close_payload = {
            "state": "closed",
            "state_reason": "not_planned" if retired else "completed",
            "labels": close_labels,
        }
        evidence = closure_evidence(skill, retired)

        if execution_mode == "manual":
            if dry_run:
                print(f"[DRY-RUN] would remove @{COPILOT_BOT_LOGIN} if present from issue: {title}")
                print(f"[DRY-RUN] would comment and close {'retired' if retired else 'resolved'} issue: {title}")
                continue
            if not issue_number:
                print(
                    f"ERROR: could not determine issue number for Copilot removal before "
                    f"close: {title} — leaving issue open",
                    file=sys.stderr,
                )
                all_ok = False
                continue
            if not remove_copilot_from_issue(repo, issue_number, gh_token):
                print(
                    f"ERROR: could not remove @{COPILOT_BOT_LOGIN} from issue #{issue_number} "
                    f"({title}) — leaving issue open",
                    file=sys.stderr,
                )
                all_ok = False
                continue
        elif dry_run:
            print(f"[DRY-RUN] would comment and close {'retired' if retired else 'resolved'} issue: {title}")
            continue

        if not post_issue_comment(issue_url, evidence, headers):
            print(f"ERROR: evidence comment failed for {title} — leaving issue open", file=sys.stderr)
            all_ok = False
            continue

        r = requests.patch(issue_url, json=close_payload, headers=headers, timeout=HTTP_TIMEOUT)
        if r.status_code < 300:
            print(f"✓ closed {'retired' if retired else 'resolved'} issue: {title}", file=sys.stderr)
        else:
            print(f"WARN: close for {title} returned {r.status_code}", file=sys.stderr)
            all_ok = False

    return all_ok

def verify_assign_token(repo: str) -> int:
    """Prove GH_ASSIGN_TOKEN can see this repo and the Copilot coding agent
    as an assignable actor, without any write. Prints only non-secret facts
    (HTTP status, token expiry header, bot visibility)."""
    token = os.environ.get("GH_ASSIGN_TOKEN")
    if not token:
        print("ERROR: GH_ASSIGN_TOKEN (secret COPILOT_ASSIGN_PAT) is not set", file=sys.stderr)
        return 1
    try:
        r = requests.get(
            f"https://api.github.com/repos/{repo}",
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {token}",
                "User-Agent": USER_AGENT,
            },
            timeout=HTTP_TIMEOUT,
        )
    except requests.RequestException as exc:
        print(f"ERROR: assignment token probe failed: {exc}", file=sys.stderr)
        return 1
    expiry = r.headers.get("github-authentication-token-expiration", "no expiry reported")
    print(f"assign token: GET /repos/{repo} -> HTTP {r.status_code}; expires: {expiry}")
    if r.status_code != 200:
        print("ERROR: COPILOT_ASSIGN_PAT is invalid, expired or lacks access to this repo", file=sys.stderr)
        return 1
    try:
        bot_id = _resolve_copilot_bot_id(repo, token)
    except (RuntimeError, requests.RequestException, KeyError, TypeError) as exc:
        print(f"ERROR: assignable-actor lookup failed: {exc}", file=sys.stderr)
        return 1
    if not bot_id:
        print(f"ERROR: @{COPILOT_BOT_LOGIN} is not an assignable actor for {repo}", file=sys.stderr)
        return 1
    print(f"assign token: @{COPILOT_BOT_LOGIN} is assignable")
    return 0


# ──────────────────────────── main ──────────────────────────────────


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--print-report", action="store_true", help="emit Markdown to stdout")
    ap.add_argument("--output", type=pathlib.Path, help="write report to FILE")
    ap.add_argument("--upsert-issues", action="store_true", help="upsert GitHub issues")
    ap.add_argument(
        "--consolidated",
        dest="consolidated",
        action="store_true",
        help="open one consolidated issue per skill (default)",
    )
    ap.add_argument(
        "--legacy",
        dest="consolidated",
        action="store_false",
        help="use legacy per-signal issue mode",
    )
    ap.set_defaults(consolidated=True)
    ap.add_argument(
        "--execution-mode",
        choices=EXECUTION_MODES,
        default=None,
        help="issue ownership mode (default: manual)",
    )
    ap.add_argument(
        "--assign-copilot-on-auto-tier",
        action="store_true",
        help="auto-assign issues to @Copilot for skills with automation_tier=auto",
    )
    ap.add_argument(
        "--labels",
        default="freshness,automation",
        help="comma-separated labels to apply",
    )
    ap.add_argument("--dry-run", action="store_true", help="no API writes")
    ap.add_argument(
        "--only-skills",
        default="",
        help="comma-separated skills to check and reconcile (trial runs); "
        "issues of other skills are left untouched",
    )
    ap.add_argument(
        "--verify-assign-token",
        action="store_true",
        help="only check that GH_ASSIGN_TOKEN can assign @Copilot (no writes)",
    )
    ap.add_argument(
        "--repo",
        default=DEFAULT_REPO,
        help=f"GitHub repo (default: {DEFAULT_REPO})",
    )
    args = ap.parse_args()

    if args.verify_assign_token:
        return verify_assign_token(args.repo)

    if not SKILLS_DIR.is_dir():
        print(f"ERROR: {SKILLS_DIR} does not exist", file=sys.stderr)
        return 2

    gh_token = os.environ.get("GH_TOKEN")
    if args.upsert_issues and not gh_token and not args.dry_run:
        print("ERROR: GH_TOKEN required for --upsert-issues", file=sys.stderr)
        return 2

    if args.execution_mode is not None and args.assign_copilot_on_auto_tier:
        ap.error("--execution-mode cannot be combined with --assign-copilot-on-auto-tier")
    execution_mode = args.execution_mode or ("copilot" if args.assign_copilot_on_auto_tier else "manual")

    try:
        pins = discover_pin_files()
    except ValueError as exc:
        print(f"ERROR: incomplete pin discovery — {exc}; no issues were changed", file=sys.stderr)
        return 2
    only_skills = {x.strip() for x in args.only_skills.split(",") if x.strip()}
    if only_skills:
        unknown = only_skills - {p.skill for p in pins}
        if unknown:
            print(f"ERROR: --only-skills names skills without a pin: {sorted(unknown)}", file=sys.stderr)
            return 2
        pins = [p for p in pins if p.skill in only_skills]
    print(f"Discovered {len(pins)} pin files", file=sys.stderr)

    # Warn about skills without pin files (Tier C / internal IP)
    pinned_skills = {p.skill for p in pins}
    catalog_skills = {
        d.name for d in SKILLS_DIR.iterdir() if d.is_dir() and (d / "SKILL.md").exists()
    }
    for skill_dir in sorted(SKILLS_DIR.iterdir()):
        if skill_dir.is_dir() and (skill_dir / "SKILL.md").exists() and not only_skills:
            if skill_dir.name not in pinned_skills:
                print(
                    f"INFO: skill '{skill_dir.name}' has no upstream-pin.md "
                    f"(internal IP / Tier C — no automated freshness tracking)",
                    file=sys.stderr,
                )

    signals = collect_signals(pins, gh_token)
    manual_checks = [signal for signal in signals if signal.signal_type == "manual_check"]
    actionable = [signal for signal in signals if signal.signal_type != "manual_check"]
    issue_signals = consolidate_signals(actionable) if args.consolidated else actionable
    incomplete = any(signal.incomplete for signal in signals)
    verified_skills = pinned_skills - {signal.skill for signal in signals}

    iso_week = dt.date.today().isocalendar()
    iso_week_str = f"{iso_week.year}-W{iso_week.week:02d}"
    gh_output = os.environ.get("GITHUB_OUTPUT")
    if gh_output:
        with open(gh_output, "a", encoding="utf-8") as f:
            f.write(f"iso_week={iso_week_str}\n")
    print(f"iso_week={iso_week_str}")

    report = render_report(
        issue_signals,
        len(pins),
        consolidated=args.consolidated,
        execution_mode=execution_mode,
        manual_checks=manual_checks,
    )

    if args.print_report:
        print(report)
    if args.output:
        args.output.write_text(report + "\n", encoding="utf-8")
        print(f"Wrote report to {args.output}", file=sys.stderr)

    if args.upsert_issues:
        labels = [l.strip() for l in args.labels.split(",") if l.strip()]
        upsert_ok = True
        for signal in issue_signals:
            ok = upsert_issue(
                signal,
                repo=args.repo,
                gh_token=gh_token or "",
                execution_mode=execution_mode,
                labels=labels,
                dry_run=args.dry_run,
            )
            upsert_ok = ok and upsert_ok
        # Auto-close issues for skills with zero remaining signals
        skills_with_signals = {s.skill for s in issue_signals}
        close_ok = close_resolved_issues(
            skills_with_signals,
            verified_skills,
            repo=args.repo,
            gh_token=gh_token or "",
            labels=labels,
            dry_run=args.dry_run,
            execution_mode=execution_mode,
            # A filtered trial must never retire skills outside its scope.
            catalog_skills=set() if only_skills else catalog_skills,
        )
        if not upsert_ok or not close_ok:
            print("ERROR: one or more issue updates/closures failed", file=sys.stderr)
            return 1

    print(
        f"Done — {len(actionable)} finding(s), {len(manual_checks)} manual check(s), "
        f"{len(issue_signals)} issue candidate(s) across {len(pins)} pins",
        file=sys.stderr,
    )
    if incomplete:
        print("ERROR: freshness detection incomplete; failed checks are not resolved", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
