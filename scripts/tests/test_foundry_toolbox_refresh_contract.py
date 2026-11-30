#!/usr/bin/env python3
"""Regression tests for the foundry-toolbox post-merge correction contract.

These tests pin down three review findings against the tree merged for PR
#436 (squash commit b8ebc554):

1. Fixture cleanup on failure — the Python smoke's toolbox deletion must be
   attempted from a `finally` block so a raised assertion/get/verification
   failure after a successful `create_version` still triggers best-effort
   cleanup instead of leaking the CI toolbox resource.
2. Dangling troubleshooting text — the "Only `tool_search` and `call_tool`
   are listed" row must not promise "pin critical tools" guidance that was
   deliberately removed from the rest of the skill body.
3. Validation date drift — `SKILL.md` frontmatter `metadata.validated` must
   match the upstream pin's `last_validated` date.

Assertions target structure/behavior (AST shape, substring absence/presence,
parsed frontmatter values), not arbitrary line numbers.
"""

from __future__ import annotations

import ast
import re
import textwrap
import unittest
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / "skills" / "foundry-toolbox" / "SKILL.md"
PIN = ROOT / "skills" / "foundry-toolbox" / "references" / "upstream-pin.md"
FIXTURE = ROOT / "skills" / "foundry-toolbox" / "test-fixture" / "consumer_prompt.md"

PYTHON_FENCE_RE = re.compile(r"```python\n(.*?)```", re.DOTALL)

# PR #437 fixture correction — the Copilot CLI shell-tool permission gate
# rejects file creation OUTSIDE `$GITHUB_WORKSPACE`, even with
# `--allow-all-tools` (see the canonical azd-patterns fixture guidance). The two
# programs the fixture authors through OUTER Bash heredocs — the azd smoke shell
# script and the Python smoke program — must therefore be written to and executed
# from a workspace-local scratch directory, not `/tmp`. Marker/evidence workflow
# contracts and the inner script's own runtime work dirs (venv, azd env, delete
# logs) legitimately stay in `/tmp` and are NOT policed by these constants.
SCRATCH_DIR = "${GITHUB_WORKSPACE}/.scratch/foundry-toolbox"
AZD_SMOKE_SCRIPT = f"{SCRATCH_DIR}/foundry-toolbox-azd-smoke.sh"
PY_SMOKE_PROGRAM = f"{SCRATCH_DIR}/foundry-toolbox-smoke.py"
TMP_AZD_SMOKE_SCRIPT = "/tmp/foundry-toolbox-azd-smoke.sh"
TMP_PY_SMOKE_PROGRAM = "/tmp/foundry-toolbox-smoke.py"


def _frontmatter(text: str) -> dict:
    """Parse the YAML frontmatter block delimited by the first two `---` lines."""
    return yaml.safe_load(text.split("---", 2)[1])


def _call_dotted_name(node: ast.Call) -> str | None:
    """Return the dotted callee name of a Call node, or None if unresolvable.

    Walks the Attribute/Name chain of `node.func` -- e.g. `print(...)` ->
    `"print"`, `project.toolboxes.delete(...)` -> `"project.toolboxes.delete"`,
    `shim.type(exc)` -> `"shim.type"`. Returns `None` when the callee isn't a
    plain dotted-name chain (a call on a subscript, another call's return
    value, a lambda, etc.) -- such calls can never match a fixed name
    allowlist and are treated as unresolvable, not silently ignored, by
    every caller below (`_is_call_named`, `_unexpected_handler_calls`,
    `_outer_print_calls`).
    """
    parts: list[str] = []
    target = node.func
    while isinstance(target, ast.Attribute):
        parts.append(target.attr)
        target = target.value
    if isinstance(target, ast.Name):
        parts.append(target.id)
    else:
        return None
    parts.reverse()
    return ".".join(parts)


def _is_call_named(node: ast.AST, dotted_name: str) -> bool:
    """Return True if `node` is a Call whose dotted callee equals `dotted_name`.

    Matches call shapes like ``project.toolboxes.delete(...)`` or
    ``asyncio.run(...)`` via `_call_dotted_name`.
    """
    return isinstance(node, ast.Call) and _call_dotted_name(node) == dotted_name


def _calls_named(stmts: list, dotted_name: str) -> list:
    """Find every call matching `dotted_name` anywhere within a statement list.

    Wraps `stmts` in a synthetic `ast.Module` so `ast.walk` can traverse a
    statement list that isn't itself a full parsed module.
    """
    module = ast.Module(body=list(stmts), type_ignores=[])
    return [n for n in ast.walk(module) if _is_call_named(n, dotted_name)]


def _exception_var_name(handler: ast.ExceptHandler) -> str:
    """Return the identifier an `except ... as <name>:` clause binds.

    `ast.ExceptHandler.name` is a plain `str` (not an `ast.Name`), so a
    missing bind (`except Exception:`) surfaces as `None` -- fail loudly
    rather than let callers silently treat "no binding" as "no leak risk".
    """
    if not handler.name:
        raise AssertionError(
            "except handler does not bind the exception to a name "
            "(expected `except Exception as exc:`)"
        )
    return handler.name


def _unsafe_exception_references(handler: ast.ExceptHandler) -> list[ast.Name]:
    """Return every reference to the handler's bound exception name that leaks it.

    The only permitted shape for referencing the caught exception is as the
    direct, sole, non-keyword argument of a bare `type(...)` call -- e.g.
    `type(exc)`, whose result may then be narrowed further (`.__name__`).
    Every other reference -- `f"{exc}"`, `f"{exc!r}"`, `f"{exc!s}"`,
    `str(exc)`, `exc.args`, string concatenation with `exc`, passing `exc`
    to any other call, etc. -- risks leaking the raw exception object or its
    message and is rejected.

    `ast` nodes carry no parent pointers, so this builds a one-off parent
    map over the handler body before classifying each `ast.Name` match.
    """
    var_name = _exception_var_name(handler)
    module = ast.Module(body=list(handler.body), type_ignores=[])

    parent_of: dict[int, ast.AST] = {}
    for parent in ast.walk(module):
        for child in ast.iter_child_nodes(parent):
            parent_of[id(child)] = parent

    unsafe: list[ast.Name] = []
    for node in ast.walk(module):
        if not (isinstance(node, ast.Name) and node.id == var_name):
            continue
        parent = parent_of.get(id(node))
        is_direct_type_arg = (
            isinstance(parent, ast.Call)
            and isinstance(parent.func, ast.Name)
            and parent.func.id == "type"
            and not parent.keywords
            and len(parent.args) == 1
            and parent.args[0] is node
        )
        if not is_direct_type_arg:
            unsafe.append(node)
    return unsafe


def _handler_calls(handler: ast.ExceptHandler) -> list[ast.Call]:
    """Return every `ast.Call` node anywhere within `handler`'s body."""
    module = ast.Module(body=list(handler.body), type_ignores=[])
    return [n for n in ast.walk(module) if isinstance(n, ast.Call)]


def _unexpected_handler_calls(handler: ast.ExceptHandler) -> list[ast.Call]:
    """Return handler calls whose dotted callee is neither bare `print` nor bare `type`.

    `_unsafe_exception_references` only classifies *references to the bound
    exception name*. An ambient exception-state API that never mentions the
    bound name at all -- `traceback.format_exc()`, `sys.exc_info()`, or any
    other arbitrary helper call -- leaks the same failure detail while
    sailing straight past that name-reference guard. The cleanup handler's
    only permitted operations are emitting one sanitized NOTE via
    `print(...)` and narrowing the caught exception via a nested bare
    `type(exc)` (see `_unsafe_exception_references`); this structural
    allowlist rejects everything else regardless of what it's named or
    whether it references the exception at all. Reusable across both the
    real fixture handler and synthetic mutation snippets.
    """
    return [call for call in _handler_calls(handler) if _call_dotted_name(call) not in ("print", "type")]


def _outer_print_calls(handler: ast.ExceptHandler) -> list[ast.Call]:
    """Return `print(...)` calls used as a direct top-level statement in `handler`'s body.

    Distinguishes the required standalone `print(f"NOTE ...")` statement
    from a `print` name that might appear only nested inside some other
    expression, so the handler can be pinned to emitting *exactly one* such
    statement -- not zero (a rewrite that silently stops reporting the
    cleanup failure) and not several (a rewrite that duplicates/fragments
    the NOTE) -- independent of `_unexpected_handler_calls`, which only
    proves no *other* calls exist.
    """
    return [
        stmt.value
        for stmt in handler.body
        if isinstance(stmt, ast.Expr)
        and isinstance(stmt.value, ast.Call)
        and _call_dotted_name(stmt.value) == "print"
    ]


def _rebindings_of_name(handler: ast.ExceptHandler, name: str) -> list[ast.AST]:
    """Return every node in `handler`'s body that binds/shadows `name` as a local identifier.

    `_unsafe_exception_references`'s "bare `type(...)` call" check matches
    on AST shape (`ast.Name` with `id == "type"`), not on what `type`
    actually resolves to at runtime. A handler that locally reassigns
    `type` (`type = str`) satisfies that shape while `type(exc)` no longer
    invokes the builtin at runtime -- passing the reference guard while
    defeating its intent. This helper flags every local binding form that
    could shadow `name` inside the handler body:

    - `ast.Name` nodes with a `Store`/`Del` context and `id == name`
      (plain assignment, augmented assignment, walrus, and `for`/`with`/
      `except ... as` targets, all of which use `Store` context);
    - `ast.arg` nodes named `name` (function/lambda parameters);
    - `ast.FunctionDef`/`ast.AsyncFunctionDef`/`ast.ClassDef` nodes named
      `name` (a local `def type(...):` or `class type:`);
    - `ast.alias` nodes importing `name` directly or aliasing to it
      (`import name` / `import x as name`).

    Conservative false positives (e.g. flagging an unrelated nested
    function's parameter that also happens to be called `type`) are an
    acceptable trade-off for this fixed, hand-authored fixture snippet --
    the contract only needs to reject the exact-name shadow, not prove the
    absence of shadowing across arbitrary Python.
    """
    module = ast.Module(body=list(handler.body), type_ignores=[])
    hits: list[ast.AST] = []
    for node in ast.walk(module):
        if isinstance(node, ast.Name) and node.id == name and isinstance(node.ctx, (ast.Store, ast.Del)):
            hits.append(node)
        elif isinstance(node, ast.arg) and node.arg == name:
            hits.append(node)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == name:
            hits.append(node)
        elif isinstance(node, ast.alias) and (node.asname == name or (node.asname is None and node.name == name)):
            hits.append(node)
    return hits


def _extract_python_smoke() -> str:
    text = FIXTURE.read_text(encoding="utf-8")
    blocks = PYTHON_FENCE_RE.findall(text)
    if len(blocks) != 1:
        raise AssertionError(
            f"expected exactly one ```python fenced block in the fixture, found {len(blocks)}"
        )
    return blocks[0]


def _find_credential_project_with(tree: ast.Module) -> ast.With:
    """Locate the `with DefaultAzureCredential() as credential, AIProjectClient(...) as project:` block.

    The fixture also contains an unrelated `with open(...) as evidence:` (inside
    `record()`) and an `async with FoundryToolbox(...) as toolbox:` (a distinct
    `ast.AsyncWith` node, not `ast.With`) — filtering by the bound names avoids
    both false matches.
    """
    candidates = []
    for node in ast.walk(tree):
        if isinstance(node, ast.With):
            names = {
                getattr(item.optional_vars, "id", None)
                for item in node.items
                if item.optional_vars is not None
            }
            if {"credential", "project"} <= names:
                candidates.append(node)
    if len(candidates) != 1:
        raise AssertionError(
            "expected exactly one `with ... as credential, ... as project:` block, "
            f"found {len(candidates)}"
        )
    return candidates[0]


class FoundryToolboxCleanupContractTests(unittest.TestCase):
    """Finding #1 — best-effort delete must run from `finally`, not after it."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.source = _extract_python_smoke()
        cls.tree = ast.parse(cls.source)
        cls.target_with = _find_credential_project_with(cls.tree)
        cls.with_body = cls.target_with.body

    def _outer_try(self) -> ast.Try:
        tries = [stmt for stmt in self.with_body if isinstance(stmt, ast.Try)]
        if len(tries) != 1:
            self.fail(
                "expected exactly one top-level try/finally directly inside the "
                f"credential/project `with` block, found {len(tries)}. The "
                "create/get/verify/delete lifecycle must be a single protected "
                "region so cleanup cannot be skipped by an early exception."
            )
        return tries[0]

    def _nested_cleanup_try(self, outer_try: ast.Try) -> ast.Try:
        nested = [stmt for stmt in outer_try.finalbody if isinstance(stmt, ast.Try)]
        if len(nested) != 1:
            self.fail(
                "expected the outer try's `finally` block to contain exactly one "
                "nested try/except performing the best-effort toolbox delete, "
                f"found {len(nested)} nested try statements. Deletion must be "
                "attempted from `finally` so it still runs when create/get/verify "
                "raises."
            )
        return nested[0]

    def test_create_version_precedes_the_protective_try_block(self) -> None:
        create_index = next(
            (
                i
                for i, stmt in enumerate(self.with_body)
                if isinstance(stmt, ast.Assign)
                and isinstance(stmt.value, ast.Call)
                and _is_call_named(stmt.value, "project.toolboxes.create_version")
            ),
            None,
        )
        try_index = next(
            (i for i, stmt in enumerate(self.with_body) if isinstance(stmt, ast.Try)),
            None,
        )
        self.assertIsNotNone(
            create_index, "project.toolboxes.create_version(...) call not found in with-block"
        )
        self.assertIsNotNone(
            try_index, "no top-level try/finally found directly in the with-block"
        )
        self.assertLess(
            create_index,
            try_index,
            "create_version must complete before the protective try/finally begins "
            "-- only a toolbox that was actually created needs cleanup",
        )

    def test_get_version_and_verification_run_inside_the_protected_try_body(self) -> None:
        outer_try = self._outer_try()
        get_version_calls = _calls_named(outer_try.body, "project.toolboxes.get_version")
        verify_calls = _calls_named(outer_try.body, "asyncio.run")
        self.assertTrue(
            get_version_calls,
            "project.toolboxes.get_version(...) must run inside the outer try body "
            "so a raised AssertionError there still reaches the finally cleanup "
            "(currently it runs after the try/except, so its failures skip delete)",
        )
        self.assertTrue(
            verify_calls,
            "asyncio.run(verify_functions(...)) must run inside the outer try body "
            "so a raised meta-tool verification failure still reaches the finally "
            "cleanup (currently it runs after the try/except, so its failures skip "
            "delete)",
        )

    def test_outer_try_has_no_except_clause(self) -> None:
        outer_try = self._outer_try()
        self.assertEqual(
            outer_try.handlers,
            [],
            "the outer try must not itself catch exceptions -- an except clause "
            "here would swallow the original assertion/verification failure "
            "instead of letting it propagate once best-effort cleanup finishes",
        )
        self.assertTrue(
            outer_try.finalbody,
            "the outer try must have a non-empty finally block that performs "
            "best-effort toolbox deletion",
        )

    def test_delete_is_attempted_inside_a_nested_try_in_finally(self) -> None:
        outer_try = self._outer_try()
        nested_try = self._nested_cleanup_try(outer_try)
        delete_calls = _calls_named(nested_try.body, "project.toolboxes.delete")
        self.assertTrue(
            delete_calls,
            "project.toolboxes.delete(toolbox_name) must be attempted inside the "
            "nested try/except that lives in the outer try's finally block",
        )

    def test_delete_failure_is_swallowed_sanitized_and_transcript_only(self) -> None:
        outer_try = self._outer_try()
        nested_try = self._nested_cleanup_try(outer_try)
        self.assertEqual(
            len(nested_try.handlers),
            1,
            "the nested cleanup try must have exactly one except handler",
        )
        handler = nested_try.handlers[0]
        handler_module = ast.Module(body=handler.body, type_ignores=[])
        handler_source = ast.unparse(handler_module)

        raises = [n for n in ast.walk(handler_module) if isinstance(n, ast.Raise)]
        self.assertEqual(
            raises,
            [],
            "a failed delete must not re-raise -- doing so would replace the "
            "original assertion/get/verification exception (or mask a clean "
            "success) with a cleanup-only failure",
        )

        record_calls = _calls_named(handler.body, "record")
        self.assertEqual(
            record_calls,
            [],
            "a failed delete must be transcript-only (print) and must never call "
            "record(...) -- that would append a sidecar evidence line for a "
            "cleanup failure, growing the hard-record count past five",
        )

        # Structural anti-leak guard (AST shape, not a source substring check):
        # every reference to the bound exception name must be the direct sole
        # argument of `type(...)`. A substring check for literal "{exc}" would
        # miss `{exc!r}`, `{exc!s}`, `str(exc)`, `exc.args`, or concatenation.
        unsafe_refs = _unsafe_exception_references(handler)
        self.assertEqual(
            unsafe_refs,
            [],
            "the delete-failure NOTE must reference the caught exception only as "
            "the direct argument of `type(...)` (e.g. `type(exc).__name__`) -- "
            "found raw/unsafe reference(s) at line(s) "
            f"{[n.lineno for n in unsafe_refs]} in handler body: "
            f"{ast.unparse(ast.Module(body=handler.body, type_ignores=[]))!r}",
        )
        self.assertIn(
            "type(exc).__name__",
            handler_source,
            "the delete-failure NOTE must be sanitized to the exception TYPE name",
        )
        self.assertIn(
            "toolbox_name",
            handler_source,
            "the delete-failure NOTE must identify which toolbox failed to delete",
        )

    def _cleanup_handler(self) -> ast.ExceptHandler:
        outer_try = self._outer_try()
        nested_try = self._nested_cleanup_try(outer_try)
        return nested_try.handlers[0]

    def test_handler_contains_no_calls_other_than_print_and_bare_type(self) -> None:
        """Ambient exception-state leak guard: no calls besides print/type are allowed.

        `_unsafe_exception_references` only classifies references to the
        bound exception *name*. An ambient exception-state API that never
        mentions `exc` at all -- `traceback.format_exc()`, `sys.exc_info()`
        -- would leak the same failure detail while sailing straight past
        that guard. This structural allowlist closes that gap regardless of
        what such a call is named.
        """
        handler = self._cleanup_handler()
        unexpected = _unexpected_handler_calls(handler)
        self.assertEqual(
            unexpected,
            [],
            "the cleanup handler must not call anything other than print(...) and "
            "a nested bare type(...) -- ambient exception-state APIs like "
            "traceback.format_exc() or sys.exc_info() must never appear here even "
            "if they never reference `exc` directly. Found unexpected call(s): "
            + ", ".join(
                f"{_call_dotted_name(c) or ast.unparse(c.func)}() at line {c.lineno}"
                for c in unexpected
            ),
        )

    def test_handler_has_exactly_one_outer_print_call(self) -> None:
        handler = self._cleanup_handler()
        outer_prints = _outer_print_calls(handler)
        self.assertEqual(
            len(outer_prints),
            1,
            "the cleanup handler must emit exactly one top-level print(...) NOTE "
            f"statement, found {len(outer_prints)} at line(s) "
            f"{[c.lineno for c in outer_prints]}",
        )

    def test_handler_does_not_rebind_the_name_type(self) -> None:
        """Shadow guard: the handler must not locally reassign/shadow `type`.

        `_unsafe_exception_references`'s bare-`type(...)` check matches on
        AST shape, not on what `type` resolves to at runtime -- a handler
        that reassigns `type` (`type = str`) would satisfy that shape while
        `type(exc)` no longer calls the builtin.
        """
        handler = self._cleanup_handler()
        rebindings = _rebindings_of_name(handler, "type")
        self.assertEqual(
            rebindings,
            [],
            "the cleanup handler must not rebind/shadow the builtin `type` name -- "
            "doing so would silently defeat the bare type(exc) sanitization guard. "
            f"Found rebinding(s) at line(s) "
            f"{[getattr(n, 'lineno', '?') for n in rebindings]}",
        )

    def test_exactly_seven_hard_sidecar_records_remain(self) -> None:
        """Guard: the fixture's seven-record contract must survive the cleanup fix."""
        fixture_text = FIXTURE.read_text(encoding="utf-8")
        python_record_calls = re.findall(r"(?<!def )record\(", self.source)
        bash_record_calls = re.findall(r'record "', fixture_text)
        self.assertEqual(
            len(python_record_calls),
            5,
            "expected exactly 5 python-side record(...) sidecar emission call-sites "
            "(MCP_SOURCE_CREATED, TOOLBOX_RETRIEVED, FOUNDRY_TOOLBOX_FUNCTIONS, "
            "TOOL_SEARCH_CREATED, TOOL_SEARCH_FUNCTIONS)",
        )
        self.assertEqual(
            len(bash_record_calls),
            2,
            'expected exactly 2 bash-side record "..." sidecar emission call-sites '
            "(AZD_SERVICE_CREATED, AZD_CLI_CREATED)",
        )
        self.assertEqual(
            len(python_record_calls) + len(bash_record_calls),
            7,
            "the fixture's hard sidecar-evidence contract requires exactly seven "
            "record emissions total; the cleanup-path fix must not change this",
        )


class FoundryToolboxScratchPathContractTests(unittest.TestCase):
    """PR #437 T3 fixture fix — heredoc-authored programs must live in `.scratch`.

    Live run 30963119751 (job 92171181413) proved the azd smoke passed and then
    the Bash tool was DENIED when it tried `cat > /tmp/foundry-toolbox-smoke.py
    <<'PY'` — "Permission denied and could not request permission from user" —
    so the GA SDK call never ran. The Copilot CLI shell permission gate rejects
    file creation outside `$GITHUB_WORKSPACE` even with `--allow-all-tools`
    (canonical form in the azd-patterns fixture).

    Both programs the fixture authors through OUTER Bash heredocs — the azd
    smoke shell script and the Python smoke program — must be authored at and
    executed from `${GITHUB_WORKSPACE}/.scratch/foundry-toolbox/`. These tests
    deliberately do NOT police the `/tmp` marker/evidence workflow contracts or
    the inner script's own runtime work dirs (venv, `azd env`, delete logs) —
    only the two outer heredoc-authored program files must move.
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.text = FIXTURE.read_text(encoding="utf-8")

    def test_scratch_dir_is_created_before_use(self) -> None:
        self.assertRegex(
            self.text,
            r"mkdir\s+-p\s+[\"']?\$\{GITHUB_WORKSPACE\}/\.scratch/foundry-toolbox\b",
            "the fixture must `mkdir -p ${GITHUB_WORKSPACE}/.scratch/foundry-toolbox` "
            "before authoring either heredoc program there",
        )

    def test_azd_smoke_script_lives_under_scratch_not_tmp(self) -> None:
        self.assertNotIn(
            TMP_AZD_SMOKE_SCRIPT,
            self.text,
            "the azd smoke shell script is authored by an outer Bash heredoc, so "
            f"it must NOT target {TMP_AZD_SMOKE_SCRIPT!r} (the permission gate "
            "denies heredoc writes outside $GITHUB_WORKSPACE)",
        )
        self.assertIn(
            AZD_SMOKE_SCRIPT,
            self.text,
            f"the azd smoke shell script must be authored at {AZD_SMOKE_SCRIPT!r}",
        )

    def test_azd_smoke_script_is_executed_from_scratch(self) -> None:
        self.assertRegex(
            self.text,
            r"bash\s+[\"']?\$\{GITHUB_WORKSPACE\}/\.scratch/foundry-toolbox/"
            r"foundry-toolbox-azd-smoke\.sh",
            "the azd smoke script must be executed from its workspace-local scratch "
            "path via an explicit `${GITHUB_WORKSPACE}` reference (shell vars do not "
            "persist across separate Copilot tool calls)",
        )

    def test_python_smoke_program_lives_under_scratch_not_tmp(self) -> None:
        self.assertNotIn(
            TMP_PY_SMOKE_PROGRAM,
            self.text,
            "the Python smoke program is authored by an outer Bash heredoc, so it "
            f"must NOT target {TMP_PY_SMOKE_PROGRAM!r} — this is the exact write "
            "that was denied in live run 30963119751",
        )
        self.assertIn(
            PY_SMOKE_PROGRAM,
            self.text,
            f"the Python smoke program must be authored at {PY_SMOKE_PROGRAM!r}",
        )

    def test_python_smoke_program_is_executed_from_activated_scratch_venv(self) -> None:
        self.assertRegex(
            self.text,
            r"source \"\$\{GITHUB_WORKSPACE\}/\.scratch/foundry-toolbox/venv/bin/activate\"\n"
            r"python\s+[\"']?\$\{GITHUB_WORKSPACE\}/"
            r"\.scratch/foundry-toolbox/foundry-toolbox-smoke\.py",
            "the Python smoke program must use the activated workspace-local venv "
            "from its workspace-local scratch path via an explicit "
            "`${GITHUB_WORKSPACE}` reference",
        )

    def test_marker_and_evidence_contracts_remain_in_tmp(self) -> None:
        """Guard against over-correction: workflow contract paths must NOT move."""
        for contract in (
            "/tmp/foundry-toolbox-smoke-result",
            "/tmp/foundry-toolbox-smoke-evidence",
        ):
            self.assertIn(
                contract,
                self.text,
                f"the workflow marker/evidence contract {contract!r} must stay in "
                "/tmp; only the outer heredoc-authored program files move to "
                ".scratch",
            )


class FoundryToolboxTroubleshootingContractTests(unittest.TestCase):
    """Finding #2 — remove the dangling 'pin critical tools' remediation text."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.text = SKILL.read_text(encoding="utf-8")

    def test_troubleshooting_row_no_longer_promises_pin_critical_tools(self) -> None:
        self.assertNotIn(
            "pin critical tools",
            self.text,
            "the skill removed all ToolConfig/pinning guidance, so no "
            "troubleshooting remediation may still promise 'pin critical tools'",
        )

    def test_troubleshooting_row_still_documents_tool_search_fix(self) -> None:
        match = re.search(
            r"\|\s*Only `tool_search` and `call_tool` are listed\s*\|([^|]*)\|([^|]*)\|",
            self.text,
        )
        self.assertIsNotNone(
            match, "could not locate the 'Only tool_search and call_tool' troubleshooting row"
        )
        cause, fix = match.group(1).strip(), match.group(2).strip()
        self.assertEqual(cause, "Tool Search is active")
        self.assertEqual(
            fix,
            "Search first, then call the discovered tool",
            "the remaining remediation text must stay intact once the dangling "
            "pinning clause is removed",
        )


class FoundryToolboxValidationDateContractTests(unittest.TestCase):
    """Finding #3 — SKILL.md validated date must match the upstream pin."""

    def test_skill_validated_matches_upstream_pin_last_validated(self) -> None:
        skill_meta = _frontmatter(SKILL.read_text(encoding="utf-8"))["metadata"]
        pin_meta = _frontmatter(PIN.read_text(encoding="utf-8"))

        skill_validated = str(skill_meta["validated"])
        pin_last_validated = str(pin_meta["last_validated"])

        self.assertEqual(
            skill_validated,
            pin_last_validated,
            "SKILL.md metadata.validated must match the upstream pin's last_validated",
        )
        self.assertEqual(
            skill_validated,
            "2026-11-30",
            "both SKILL.md metadata.validated and the upstream pin last_validated "
            "must equal 2026-11-30",
        )

    def test_skill_metadata_version_includes_auth_boundary_correction(self) -> None:
        """Guard: a version/history revert must not be able to go green.

        The auth-boundary PATCH follows 2.1.1. Preserve the earlier cleanup,
        identifier and validation-date assertions as independent guards.
        """
        skill_meta = _frontmatter(SKILL.read_text(encoding="utf-8"))["metadata"]
        self.assertGreaterEqual(
            tuple(int(part) for part in str(skill_meta["version"]).split(".")),
            (2, 1, 2),
            "Later additive versions must retain the delegated-auth boundary correction.",
        )


def _handler_from_snippet(snippet: str) -> ast.ExceptHandler:
    """Parse a standalone `try/except` snippet, returning its single handler.

    Test-only harness for proving `_unsafe_exception_references` itself
    (Finding #1's "prove the guard against mutations" requirement) against
    representative safe/unsafe handler bodies, independent of the fixture
    file on disk.
    """
    tree = ast.parse(textwrap.dedent(snippet))
    stmt = tree.body[0]
    if not isinstance(stmt, ast.Try):
        raise AssertionError(f"snippet's first statement must be a Try, got {type(stmt)}")
    if len(stmt.handlers) != 1:
        raise AssertionError(f"snippet must have exactly one except handler, got {len(stmt.handlers)}")
    return stmt.handlers[0]


class ExceptionReferenceGuardUnitTests(unittest.TestCase):
    """Mutation proof for `_unsafe_exception_references` (Finding #1).

    A plain `assertNotIn("{exc}", handler_source)` substring check -- the
    pre-hardening version of the anti-leak assertion -- passes on every
    snippet below EXCEPT the literal `f"{exc}"` case, meaning it misses
    `{exc!r}`, `{exc!s}`, `str(exc)`, `exc.args`, and concatenation entirely.
    These tests pin the AST-structural replacement against exactly those
    variants, plus the one safe shape it must continue to accept.
    """

    def test_accepts_type_exc_dunder_name(self) -> None:
        handler = _handler_from_snippet(
            """
            try:
                pass
            except Exception as exc:
                print(f"NOTE failed error_type={type(exc).__name__}")
            """
        )
        self.assertEqual(
            _unsafe_exception_references(handler),
            [],
            "type(exc).__name__ is the canonical sanitized shape and must be accepted",
        )

    def test_accepts_bare_type_exc_without_dunder_name(self) -> None:
        handler = _handler_from_snippet(
            """
            try:
                pass
            except Exception as exc:
                kind = type(exc)
                print(f"NOTE failed error_type={kind.__name__}")
            """
        )
        self.assertEqual(
            _unsafe_exception_references(handler),
            [],
            "type(exc) alone (result bound and narrowed later) must also be accepted "
            "-- the guard only constrains how `exc` itself may be referenced",
        )

    def test_rejects_raw_interpolation(self) -> None:
        handler = _handler_from_snippet(
            """
            try:
                pass
            except Exception as exc:
                print(f"NOTE failed error={exc}")
            """
        )
        unsafe = _unsafe_exception_references(handler)
        self.assertEqual(len(unsafe), 1, "f\"{exc}\" must be flagged as an unsafe leak")

    def test_rejects_repr_conversion(self) -> None:
        handler = _handler_from_snippet(
            """
            try:
                pass
            except Exception as exc:
                print(f"NOTE failed error={exc!r}")
            """
        )
        unsafe = _unsafe_exception_references(handler)
        self.assertEqual(len(unsafe), 1, "f\"{exc!r}\" must be flagged as an unsafe leak")

    def test_rejects_str_conversion_field(self) -> None:
        handler = _handler_from_snippet(
            """
            try:
                pass
            except Exception as exc:
                print(f"NOTE failed error={exc!s}")
            """
        )
        unsafe = _unsafe_exception_references(handler)
        self.assertEqual(len(unsafe), 1, "f\"{exc!s}\" must be flagged as an unsafe leak")

    def test_rejects_str_call(self) -> None:
        handler = _handler_from_snippet(
            """
            try:
                pass
            except Exception as exc:
                print("NOTE failed error=" + str(exc))
            """
        )
        unsafe = _unsafe_exception_references(handler)
        self.assertEqual(len(unsafe), 1, "str(exc) must be flagged as an unsafe leak")

    def test_rejects_args_attribute_access(self) -> None:
        handler = _handler_from_snippet(
            """
            try:
                pass
            except Exception as exc:
                print(f"NOTE failed error={exc.args}")
            """
        )
        unsafe = _unsafe_exception_references(handler)
        self.assertEqual(len(unsafe), 1, "exc.args must be flagged as an unsafe leak")

    def test_rejects_bare_concatenation(self) -> None:
        handler = _handler_from_snippet(
            """
            try:
                pass
            except Exception as exc:
                message = "NOTE failed error=" + exc
                print(message)
            """
        )
        unsafe = _unsafe_exception_references(handler)
        self.assertEqual(len(unsafe), 1, "bare string concatenation with exc must be flagged")

    def test_rejects_passing_exc_to_a_non_type_call(self) -> None:
        handler = _handler_from_snippet(
            """
            try:
                pass
            except Exception as exc:
                print(f"NOTE failed error={repr(exc)}")
            """
        )
        unsafe = _unsafe_exception_references(handler)
        self.assertEqual(len(unsafe), 1, "repr(exc) must be flagged as an unsafe leak")

    def test_rejects_exc_as_extra_argument_alongside_type(self) -> None:
        handler = _handler_from_snippet(
            """
            try:
                pass
            except Exception as exc:
                print(f"NOTE failed error_type={type(exc).__name__} raw={exc}")
            """
        )
        unsafe = _unsafe_exception_references(handler)
        self.assertEqual(
            len(unsafe),
            1,
            "the safe type(exc).__name__ reference must not mask a second, unsafe "
            "raw reference to exc in the same handler",
        )

    def test_rejects_exc_passed_as_second_positional_to_type(self) -> None:
        # Written as a plain call (not an f-string expression) purely to
        # keep this synthetic handler snippet simple and parser-portable/
        # readable across whatever Python interpreter a contributor runs
        # this suite with locally -- it has no bearing on the guard itself.
        handler = _handler_from_snippet(
            """
            try:
                pass
            except Exception as exc:
                result = type("unused", exc)
                print(result)
            """
        )
        unsafe = _unsafe_exception_references(handler)
        self.assertEqual(
            len(unsafe),
            1,
            "exc must remain the SOLE argument of type(...) -- passed alongside "
            "other arguments it is no longer the accepted shape",
        )

    def test_rejects_exc_as_first_positional_with_second_argument_to_type(self) -> None:
        """Mutation case independent from the wrong-position test above.

        `type("unused", exc)` exercises `exc` at the *wrong argument
        position*; this snippet instead puts `exc` at the correct position
        (args[0]) but adds a second positional argument, killing any mutant
        of the guard that dropped the `len(parent.args) == 1` check while
        keeping the `parent.args[0] is node` position check.
        """
        handler = _handler_from_snippet(
            """
            try:
                pass
            except Exception as exc:
                result = type(exc, "second")
                print(result)
            """
        )
        unsafe = _unsafe_exception_references(handler)
        self.assertEqual(
            len(unsafe),
            1,
            "exc must remain the SOLE argument of type(...) -- a second positional "
            "argument after exc, even at the correct position, is rejected",
        )

    def test_rejects_attribute_qualified_type_call(self) -> None:
        """Mutation case killing a guard that checked `parent.func.attr` instead of a bare Name.

        `shim.type(exc)` calls an attribute named `type`, not the builtin
        `type` -- `parent.func` is an `ast.Attribute`, never an `ast.Name`,
        so the direct-type-arg shape must not match here.
        """
        handler = _handler_from_snippet(
            """
            try:
                pass
            except Exception as exc:
                result = shim.type(exc)
                print(result)
            """
        )
        unsafe = _unsafe_exception_references(handler)
        self.assertEqual(
            len(unsafe),
            1,
            "shim.type(exc) is an attribute-qualified call, not the bare builtin "
            "type(...) -- it must be flagged as an unsafe leak",
        )

    def test_rejects_type_call_with_keyword_argument(self) -> None:
        """Mutation case killing a guard that dropped the `not parent.keywords` check.

        `type(exc, x=1)` still has `exc` as its sole positional argument,
        so a guard missing the keyword check would wrongly accept this.
        """
        handler = _handler_from_snippet(
            """
            try:
                pass
            except Exception as exc:
                result = type(exc, x=1)
                print(result)
            """
        )
        unsafe = _unsafe_exception_references(handler)
        self.assertEqual(
            len(unsafe),
            1,
            "type(exc, x=1) carries a keyword argument -- it is no longer the bare "
            "direct-sole-argument shape and must be flagged as an unsafe leak",
        )

    def test_reference_requires_a_bound_exception_name(self) -> None:
        handler = _handler_from_snippet(
            """
            try:
                pass
            except Exception:
                print("NOTE failed")
            """
        )
        with self.assertRaises(AssertionError):
            _unsafe_exception_references(handler)


class HandlerCallAllowlistUnitTests(unittest.TestCase):
    """Mutation proof for `_unexpected_handler_calls`/`_outer_print_calls`.

    `_unsafe_exception_references` only classifies *references to the bound
    exception name*. An ambient exception-state API that never mentions
    `exc` at all -- `traceback.format_exc()`, `sys.exc_info()`, or any other
    arbitrary helper call -- leaks the same failure detail while sailing
    straight past that guard entirely. These tests pin the structural
    call-allowlist replacement against exactly that gap, plus the
    "exactly one outer print" shape it must also enforce.
    """

    def test_accepts_print_and_bare_type_only(self) -> None:
        handler = _handler_from_snippet(
            """
            try:
                pass
            except Exception as exc:
                print(f"NOTE failed error_type={type(exc).__name__}")
            """
        )
        self.assertEqual(
            _unexpected_handler_calls(handler),
            [],
            "a handler containing only print(...) and a nested bare type(...) "
            "must not be flagged",
        )
        self.assertEqual(
            len(_outer_print_calls(handler)),
            1,
            "the canonical handler shape has exactly one outer print(...) statement",
        )

    def test_rejects_traceback_format_exc(self) -> None:
        handler = _handler_from_snippet(
            """
            try:
                pass
            except Exception as exc:
                print(
                    f"NOTE failed error_type={type(exc).__name__} "
                    f"trace={traceback.format_exc()}"
                )
            """
        )
        unexpected = _unexpected_handler_calls(handler)
        self.assertEqual(
            [_call_dotted_name(c) for c in unexpected],
            ["traceback.format_exc"],
            "traceback.format_exc() must be flagged even though it never "
            "references `exc` by name -- it still leaks ambient exception state. "
            f"Unexpected call(s) at line(s): {[c.lineno for c in unexpected]}",
        )

    def test_rejects_sys_exc_info(self) -> None:
        handler = _handler_from_snippet(
            """
            try:
                pass
            except Exception as exc:
                info = sys.exc_info()
                print(f"NOTE failed error_type={type(exc).__name__} info={info}")
            """
        )
        unexpected = _unexpected_handler_calls(handler)
        self.assertEqual(
            [_call_dotted_name(c) for c in unexpected],
            ["sys.exc_info"],
            "sys.exc_info() must be flagged even though it never references `exc` "
            f"by name. Unexpected call(s) at line(s): {[c.lineno for c in unexpected]}",
        )

    def test_rejects_arbitrary_helper_call(self) -> None:
        handler = _handler_from_snippet(
            """
            try:
                pass
            except Exception as exc:
                log_failure(exc)
                print(f"NOTE failed error_type={type(exc).__name__}")
            """
        )
        unexpected = _unexpected_handler_calls(handler)
        self.assertEqual(
            [_call_dotted_name(c) for c in unexpected],
            ["log_failure"],
            "an arbitrary helper call must be flagged even though it isn't one of "
            "the well-known exception-state APIs -- the allowlist is print+type "
            "only, not a denylist of specific known-bad calls. Unexpected call(s) "
            f"at line(s): {[c.lineno for c in unexpected]}",
        )

    def test_rejects_a_handler_with_zero_outer_print_calls(self) -> None:
        handler = _handler_from_snippet(
            """
            try:
                pass
            except Exception as exc:
                note = f"NOTE failed error_type={type(exc).__name__}"
            """
        )
        self.assertEqual(
            _outer_print_calls(handler),
            [],
            "a handler that computes the NOTE but never prints it must be "
            "rejected by the 'exactly one outer print' requirement",
        )

    def test_rejects_a_handler_with_two_outer_print_calls(self) -> None:
        handler = _handler_from_snippet(
            """
            try:
                pass
            except Exception as exc:
                print(f"NOTE failed error_type={type(exc).__name__}")
                print("NOTE failed again")
            """
        )
        self.assertEqual(
            len(_outer_print_calls(handler)),
            2,
            "a handler with two outer print(...) statements must not be mistaken "
            "for the required single-print shape",
        )


class HandlerNameShadowUnitTests(unittest.TestCase):
    """Mutation proof for `_rebindings_of_name` (the `type` shadow-bypass guard).

    `_unsafe_exception_references`'s bare-`type(...)`-call check matches on
    AST shape (`ast.Name` with `id == "type"`), not on what `type` actually
    resolves to at runtime. A handler that locally reassigns `type`
    (`type = str`) satisfies that shape while `type(exc)` no longer calls
    the builtin -- passing the reference guard while defeating its intent.
    This is a conservative, fixed-fixture check: it may flag rebindings that
    don't actually reach the `type(exc)` call site, which is an acceptable
    trade-off here.
    """

    def test_accepts_a_handler_that_never_touches_the_name_type(self) -> None:
        handler = _handler_from_snippet(
            """
            try:
                pass
            except Exception as exc:
                print(f"NOTE failed error_type={type(exc).__name__}")
            """
        )
        self.assertEqual(_rebindings_of_name(handler, "type"), [])

    def test_rejects_local_reassignment_of_type(self) -> None:
        handler = _handler_from_snippet(
            """
            try:
                pass
            except Exception as exc:
                type = str
                print(type(exc).__name__)
            """
        )
        # Sanity check documenting exactly the gap this test class closes:
        # the shape-only reference guard alone is expected to miss this
        # shadow, because `type(exc)` still parses as a bare Name-call.
        self.assertEqual(
            _unsafe_exception_references(handler),
            [],
            "sanity check: the shape-only reference guard is expected to miss "
            "this shadow (that is exactly the gap this test class closes)",
        )
        rebindings = _rebindings_of_name(handler, "type")
        self.assertEqual(
            len(rebindings),
            1,
            "shadowing the builtin `type` name inside the handler must be "
            f"rejected; found {len(rebindings)} rebinding(s) instead of 1",
        )


# ---------------------------------------------------------------------------
# PR #437 second live failure — tool-identifier contract.
#
# Live evidence (run 30964266881, job 92174754376): the fixture's Python smoke
# reached Azure and `project.toolboxes.create_version(...)` returned
# `400 invalid_payload: Multiple tools without identifiers found. All tools
# except a single tool must have unique identifiers ('name' or 'server_label')`
# because the payload carried both `ToolSearchToolboxTool()` and
# `CodeInterpreterToolboxTool()` with neither named.
#
# The live invariant (authoritative over the internally-inconsistent Learn
# page): a Toolbox version may contain AT MOST ONE tool without an identifier;
# every remaining tool needs a unique `name` (or `server_label` for MCP). The
# error is NOT limited to duplicate instances of the same tool type.
#
# These tests are structural (AST of the create_version payloads, parsed
# guidance rows) rather than fragile global substring scans.
# ---------------------------------------------------------------------------


def _keyword_value(call: ast.Call, name: str) -> ast.AST | None:
    """Return the AST value node bound to keyword `name` on `call`, or None."""
    for kw in call.keywords:
        if kw.arg == name:
            return kw.value
    return None


def _const_str(node: ast.AST | None) -> str | None:
    """Return the string value of a constant-string AST node, else None."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _tool_identifier(call: ast.Call) -> str | None:
    """Return a tool's non-empty identifier — `name=` or (MCP) `server_label=`.

    Mirrors the live service invariant: a Toolbox tool is "identified" when it
    carries a non-empty `name` string, or — for `MCPToolboxTool` — a non-empty
    `server_label`. Returns None when the tool constructor supplies neither
    (an "unnamed" tool), of which the service permits at most one per version.
    """
    for key in ("name", "server_label"):
        value = _const_str(_keyword_value(call, key))
        if value:
            return value
    return None


def _tools_list_elements(call: ast.Call) -> list[ast.Call]:
    """Return the tool-constructor `ast.Call` elements of a `tools=[...]` kwarg.

    Asserts `tools=` is present as a list literal so a refactor that stops
    passing a literal list (defeating this structural check) fails loudly
    rather than silently reporting zero tools.
    """
    tools = _keyword_value(call, "tools")
    if not isinstance(tools, ast.List):
        raise AssertionError("create_version(...) `tools=` must be a list literal")
    return [element for element in tools.elts if isinstance(element, ast.Call)]


def _create_version_calls(tree: ast.AST) -> list[ast.Call]:
    """Return every `project.toolboxes.create_version(...)` call under `tree`."""
    return [
        node
        for node in ast.walk(tree)
        if _is_call_named(node, "project.toolboxes.create_version")
    ]


def _skill_python_blocks() -> list[str]:
    """Return every ```python fenced block body in SKILL.md."""
    return PYTHON_FENCE_RE.findall(SKILL.read_text(encoding="utf-8"))


def _skill_subsection(heading_prefix: str) -> str:
    """Return the SKILL.md section body whose heading starts with `heading_prefix`.

    Level-aware: slices from the matching heading to the next heading of the
    same-or-higher level (fewer/equal `#`) or the next `---` rule — so a `##`
    section keeps its own `###` subsections instead of stopping at the first
    one. Scopes substring/AST assertions to the intended section rather than
    the whole document.
    """
    text = SKILL.read_text(encoding="utf-8")
    lines = text.splitlines()
    start = None
    start_level = 0
    for i, line in enumerate(lines):
        stripped = line.lstrip()
        if stripped.startswith("#"):
            level = len(stripped) - len(stripped.lstrip("#"))
            if stripped[level:].strip().startswith(heading_prefix):
                start, start_level = i, level
                break
    if start is None:
        raise AssertionError(f"could not find a heading starting with {heading_prefix!r}")
    body: list[str] = []
    for line in lines[start + 1 :]:
        stripped = line.strip()
        if stripped == "---":
            break
        if stripped.startswith("#"):
            level = len(stripped) - len(stripped.lstrip("#"))
            if level <= start_level:
                break
        body.append(line)
    return "\n".join(body)


def _identifier_error_section() -> str:
    """Return the SKILL.md subsection that documents the identifier `400` error.

    Anchors on the stable `400 invalid_payload: Multiple tools without
    identifiers` fenced snippet rather than a heading string, so the guidance
    assertions survive a heading rename. Returns the body from the heading
    directly above that fence down to the next same-or-higher heading / `---`.
    """
    text = SKILL.read_text(encoding="utf-8")
    lines = text.splitlines()
    anchor = next(
        (
            i
            for i, line in enumerate(lines)
            if "400 invalid_payload: Multiple tools without identifiers" in line
        ),
        None,
    )
    if anchor is None:
        raise AssertionError(
            "could not find the '400 invalid_payload: Multiple tools without "
            "identifiers' snippet in SKILL.md"
        )
    heading_idx = None
    heading_level = 0
    for i in range(anchor, -1, -1):
        stripped = lines[i].lstrip()
        if stripped.startswith("#"):
            heading_idx = i
            heading_level = len(stripped) - len(stripped.lstrip("#"))
            break
    if heading_idx is None:
        raise AssertionError("no heading found above the identifier-error snippet")
    body: list[str] = []
    for line in lines[heading_idx + 1 :]:
        stripped = line.strip()
        if stripped == "---":
            break
        if stripped.startswith("#"):
            level = len(stripped) - len(stripped.lstrip("#"))
            if level <= heading_level:
                break
        body.append(line)
    return "\n".join(body)


class FoundryToolboxFixtureIdentifierContractTests(unittest.TestCase):
    """The live create_version payload must name both stable tools distinctly."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tree = ast.parse(_extract_python_smoke())

    def _calls_by_tool_types(self) -> dict[frozenset[str], ast.Call]:
        result: dict[frozenset[str], ast.Call] = {}
        for call in _create_version_calls(self.tree):
            types = frozenset(_call_dotted_name(tool) for tool in _tools_list_elements(call))
            result[types] = call
        return result

    def test_fixture_creates_mcp_source_and_tool_search_versions(self) -> None:
        calls = _create_version_calls(self.tree)
        self.assertEqual(
            len(calls),
            2,
            "expected exactly two project.toolboxes.create_version(...) calls in "
            "the fixture smoke (MCP-source version for FoundryToolbox, then a "
            f"Tool Search version for the KI-003 legacy consumer), found {len(calls)}",
        )
        self.assertEqual(
            set(self._calls_by_tool_types()),
            {
                frozenset({"MCPToolboxTool"}),
                frozenset({"ToolSearchToolboxTool", "CodeInterpreterToolboxTool"}),
            },
        )

    def test_mcp_source_version_uses_learn_server_label(self) -> None:
        call = self._calls_by_tool_types()[frozenset({"MCPToolboxTool"})]
        (tool,) = _tools_list_elements(call)
        self.assertEqual(_const_str(_keyword_value(tool, "server_label")), "learn")
        self.assertEqual(
            _const_str(_keyword_value(tool, "server_url")),
            "https://learn.microsoft.com/api/mcp",
        )

    def test_both_stable_tools_have_distinct_non_empty_names(self) -> None:
        call = self._calls_by_tool_types()[
            frozenset({"ToolSearchToolboxTool", "CodeInterpreterToolboxTool"})
        ]
        tools = _tools_list_elements(call)
        by_type = {}
        for tool in tools:
            type_name = _call_dotted_name(tool)
            by_type.setdefault(type_name, []).append(tool)

        names: dict[str, str] = {}
        for type_name in ("ToolSearchToolboxTool", "CodeInterpreterToolboxTool"):
            (tool,) = by_type[type_name]
            name_value = _const_str(_keyword_value(tool, "name"))
            self.assertTrue(
                name_value,
                f"{type_name}(...) must pass a non-empty name= keyword so the "
                "service does not reject the payload with 'Multiple tools "
                "without identifiers found'",
            )
            names[type_name] = name_value

        self.assertNotEqual(
            names["ToolSearchToolboxTool"],
            names["CodeInterpreterToolboxTool"],
            "the two named tools must have distinct identifiers -- identical "
            "names collide on the 'unique identifiers' requirement too",
        )

    def test_tool_search_version_is_consumed_by_legacy_reference_not_foundry_toolbox(self) -> None:
        source = _extract_python_smoke()
        self.assertIn(
            "from references.python.tool_search_legacy import tool_search_toolbox",
            source,
        )
        functions = {
            node.name: node
            for node in ast.walk(self.tree)
            if isinstance(node, ast.AsyncFunctionDef)
        }
        search_src = ast.unparse(functions["verify_tool_search"])
        self.assertIn("tool_search_toolbox(", search_src)
        self.assertNotIn("FoundryToolbox", search_src)
        self.assertIn("FoundryToolbox(", ast.unparse(functions["verify_mcp_source"]))

    def test_no_tool_in_the_live_payload_is_left_unnamed(self) -> None:
        tools = [
            tool
            for call in _create_version_calls(self.tree)
            for tool in _tools_list_elements(call)
        ]
        unnamed = [t for t in tools if _tool_identifier(t) is None]
        self.assertEqual(
            unnamed,
            [],
            "the fixture's live payload mixes two built-in tool types, so NONE "
            "may rely on the single-unnamed-tool allowance -- every tool needs "
            "its own identifier",
        )


class FoundryToolboxSkillMultiToolExampleTests(unittest.TestCase):
    """SKILL.md multi-tool create examples must obey the live identifier invariant."""

    def test_every_multi_tool_create_example_keeps_at_most_one_unnamed_tool(self) -> None:
        offenders: list[tuple[str, int]] = []
        for block in _skill_python_blocks():
            try:
                tree = ast.parse(block)
            except SyntaxError:
                continue
            for call in _create_version_calls(tree):
                tools = _tools_list_elements(call)
                if len(tools) < 2:
                    continue
                unnamed = sum(1 for tool in tools if _tool_identifier(tool) is None)
                if unnamed > 1:
                    name_kw = _const_str(_keyword_value(call, "name")) or "<unknown>"
                    offenders.append((name_kw, unnamed))
        self.assertEqual(
            offenders,
            [],
            "every multi-tool create_version example must leave at most one tool "
            "without a name/server_label identifier (live invariant); offending "
            f"examples (toolbox name, unnamed count): {offenders}",
        )

    def test_versioning_workflow_example_names_both_tools_distinctly(self) -> None:
        section = _skill_subsection("Versioning workflow")
        blocks = PYTHON_FENCE_RE.findall(section)
        create_calls: list[ast.Call] = []
        for block in blocks:
            try:
                tree = ast.parse(block)
            except SyntaxError:
                continue
            create_calls.extend(_create_version_calls(tree))
        self.assertEqual(
            len(create_calls),
            1,
            "expected exactly one create_version example in the Versioning "
            f"workflow section, found {len(create_calls)}",
        )
        tools = _tools_list_elements(create_calls[0])
        self.assertGreaterEqual(
            len(tools), 2, "the Versioning workflow example must stay multi-tool"
        )
        identifiers = [_tool_identifier(tool) for tool in tools]
        self.assertNotIn(
            None,
            identifiers,
            "the Versioning workflow multi-tool example must not construct any "
            "unnamed tool -- give each a distinct name",
        )
        self.assertEqual(
            len(set(identifiers)),
            len(identifiers),
            f"the Versioning workflow example's tool identifiers must be unique, "
            f"got {identifiers}",
        )


class FoundryToolboxIdentifierGuidanceTests(unittest.TestCase):
    """Public guidance and troubleshooting must state the live invariant accurately."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.text = SKILL.read_text(encoding="utf-8")

    def test_multi_instance_section_no_longer_scopes_error_to_same_type(self) -> None:
        section = _identifier_error_section()
        self.assertNotIn(
            "each instance of the same tool type",
            section,
            "the identifier-error guidance must stop claiming the error only "
            "concerns duplicate instances of the SAME tool type -- the live "
            "service rejects any second unnamed tool of any type",
        )

    def test_multi_instance_section_states_the_at_most_one_unnamed_invariant(self) -> None:
        section = _identifier_error_section().lower()
        self.assertIn(
            "at most one",
            section,
            "the identifier-error guidance must state that at most one tool may be "
            "left unnamed per Toolbox version",
        )
        self.assertIn(
            "server_label",
            section,
            "the identifier-error guidance must state that remaining tools need a "
            "unique name or server_label identifier",
        )

    def test_troubleshooting_row_cause_matches_live_invariant(self) -> None:
        match = re.search(
            r"\|\s*`400 Multiple tools without identifiers`\s*\|([^|]*)\|([^|]*)\|",
            self.text,
        )
        self.assertIsNotNone(
            match,
            "could not locate the '400 Multiple tools without identifiers' "
            "troubleshooting row",
        )
        cause, fix = match.group(1).strip(), match.group(2).strip()
        self.assertNotIn(
            "same type",
            cause.lower(),
            "the troubleshooting cause must not restrict the error to two unnamed "
            f"instances of the SAME type; got cause={cause!r}",
        )
        self.assertIn(
            "unnamed",
            cause.lower(),
            f"the troubleshooting cause must describe more than one unnamed tool; "
            f"got cause={cause!r}",
        )
        self.assertTrue(
            "name" in fix.lower() and "server_label" in fix.lower(),
            "the troubleshooting fix must point at adding a unique name or "
            f"server_label identifier; got fix={fix!r}",
        )

    def test_tool_type_reference_notes_identifier_requirement_for_multi_tool(self) -> None:
        """The otherwise-optional `name` becomes required beyond one unnamed tool."""
        # Scope to the region between the Tool type reference table and the next
        # top-level heading so the note lives with the matrix it qualifies.
        text = self.text
        start = text.index("## Tool type reference")
        end = text.index("## Stable Toolbox request contract", start)
        region = text[start:end].lower()
        self.assertIn(
            "at most one",
            region,
            "the Tool type reference matrix must clarify that although `name` is "
            "otherwise optional, at most one tool per Toolbox may omit an "
            "identifier -- every other tool needs a unique name/server_label",
        )
        self.assertIn(
            "server_label",
            region,
            "the identifier clarification must mention server_label as the MCP "
            "identifier alternative to name",
        )

    def test_standalone_tool_search_serialization_proof_is_preserved(self) -> None:
        """The migration/serialization proof must remain byte-for-byte intact."""
        self.assertIn(
            'assert tool_search.as_dict() == {"type": "toolbox_search"}',
            self.text,
            "the standalone ToolSearchToolboxTool().as_dict() migration proof "
            "must be preserved exactly -- a lone unnamed tool still serializes "
            "to {'type': 'toolbox_search'}",
        )
        self.assertIn(
            "tool_search = ToolSearchToolboxTool()",
            self.text,
            "the standalone (single, unnamed) ToolSearchToolboxTool() "
            "construction that the serialization proof asserts on must remain",
        )


class FoundryToolboxCatalogHistoryIdentifierTests(unittest.TestCase):
    """The 2.1.1 catalog-history entry must record the identifier correction."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.text = SKILL.read_text(encoding="utf-8")

    def test_version_advances_for_the_auth_boundary_correction(self) -> None:
        version = str(_frontmatter(self.text)["metadata"]["version"])
        self.assertGreaterEqual(
            tuple(int(part) for part in version.split(".")),
            (2, 1, 2),
            "Auth boundary guidance follows the retained 2.1.1 correction.",
        )

    def test_catalog_history_2_1_1_entry_mentions_identifier_fix(self) -> None:
        match = re.search(
            r"^- `2\.1\.1`([^\n]*(?:\n(?!- `)[^\n]*)*)",
            self.text,
            re.MULTILINE,
        )
        self.assertIsNotNone(match, "could not locate the 2.1.1 catalog-history entry")
        entry = match.group(0).lower()
        self.assertIn(
            "identifier",
            entry,
            "the 2.1.1 catalog-history entry must record the tool-identifier "
            "correction for the create_version payload",
        )
        self.assertTrue(
            "name" in entry and ("server_label" in entry or "unnamed" in entry),
            "the 2.1.1 entry must reference naming tools / the unnamed-tool "
            "invariant so the history explains the fix",
        )


if __name__ == "__main__":
    unittest.main()
