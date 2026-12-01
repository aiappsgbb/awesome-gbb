---
schema_version: 2
freshness_tier: A
automation_tier: auto
upstream:
  type: github_repo
  repo: Azure-Samples/ai-hub-gateway-solution-accelerator
  ref: citadel-v1
  pinned_sha: 62bec276fa79caf133db752259b7b1b6479e1647
  pinned_commit_message: |
    Merging changes to main with citadel-v1 branch (#164)
  license: MIT
  notes: |
    This pin shares the hub's exact source revision. The Access Contract now
    defaults Foundry connections to ProjectManagedIdentity. Validation script
    is source/file based; the dated live results in section 4 are separate.
packages: []
docs_to_revalidate:
  - https://github.com/Azure-Samples/ai-hub-gateway-solution-accelerator/tree/citadel-v1/bicep/infra/citadel-access-contracts
  - https://github.com/Azure-Samples/ai-hub-gateway-solution-accelerator/blob/citadel-v1/bicep/infra/citadel-access-contracts/citadel-access-contracts-policy.md
  - https://github.com/Azure-Samples/ai-hub-gateway-solution-accelerator/blob/citadel-v1/guides/entraid-auth-validation.md
  - https://github.com/Azure-Samples/ai-hub-gateway-solution-accelerator/blob/citadel-v1/guides/openai-compatible-api-guide.md
known_issues: []
validation:
  requires:
    - github_only
  runnable: true
  script: |
    #!/usr/bin/env bash
    set -euo pipefail

    PINNED_SHA="${PINNED_SHA:-62bec276fa79caf133db752259b7b1b6479e1647}"
    REPO_URL="https://github.com/Azure-Samples/ai-hub-gateway-solution-accelerator"
    WORK="$(mktemp -d)"
    trap 'rm -rf "$WORK"' EXIT
    CONTRACT_DIR="bicep/infra/citadel-access-contracts"

    git clone --quiet --filter=blob:none --no-checkout "$REPO_URL" "$WORK/repo"
    git -C "$WORK/repo" fetch --quiet --depth 1 origin "$PINNED_SHA"
    (cd "$WORK/repo" && git checkout --detach "$PINNED_SHA")
    actual="$(git -C "$WORK/repo" rev-parse HEAD)"
    test "$actual" = "$PINNED_SHA"
    echo "pinned source checkout ok"

    test -f "$WORK/repo/$CONTRACT_DIR/main.bicep"
    test -f "$WORK/repo/$CONTRACT_DIR/main.bicepparam"
    test -f "$WORK/repo/$CONTRACT_DIR/policies/default-ai-product-policy.xml"
    test -f "$WORK/repo/$CONTRACT_DIR/citadel-access-contracts-policy.md"
    grep -R "param services" "$WORK/repo/$CONTRACT_DIR" >/dev/null
    grep -R "apiNameMapping" "$WORK/repo/$CONTRACT_DIR" >/dev/null
    grep -R "endpointSecretName" "$WORK/repo/$CONTRACT_DIR" >/dev/null
    grep -q "scope: product.id" "$WORK/repo/$CONTRACT_DIR/modules/apimOnboardService.bicep"
    grep -q "param authType string = 'ApiKey'" "$WORK/repo/$CONTRACT_DIR/modules/foundryConnection.bicep"
    grep -q "@allowed(\['ApiKey', 'ProjectManagedIdentity'\])" "$WORK/repo/$CONTRACT_DIR/modules/foundryConnection.bicep"
    grep -q "param managedIdentityAudience string = 'https://cognitiveservices.azure.com'" "$WORK/repo/$CONTRACT_DIR/modules/foundryConnection.bicep"
    grep -q "authType: foundryConfig.?authType ?? 'ProjectManagedIdentity'" "$WORK/repo/$CONTRACT_DIR/main.bicep"
    grep -q "Foundry ProjectManagedIdentity JWT Validation Policy" "$WORK/repo/$CONTRACT_DIR/citadel-access-contracts-policy.md"
    echo "access contract schema ok"

    curl -fsSI -L --retry 4 --retry-all-errors --retry-delay 10 "$REPO_URL/tree/$PINNED_SHA/$CONTRACT_DIR" >/dev/null
    curl -fsSI -L --retry 4 --retry-all-errors --retry-delay 10 "$REPO_URL/blob/$PINNED_SHA/$CONTRACT_DIR/citadel-access-contracts-policy.md" >/dev/null
    echo "policy docs link check ok"
  expected_output:
    - "pinned source checkout ok"
    - "access contract schema ok"
    - "policy docs link check ok"
  failure_signatures: []
last_validated: 2026-12-01
validated_by: copilot-bot
known_issues_count: 0
---

# Upstream pin — `citadel-spoke-onboarding` skill

This file is the **machine-readable validation contract** for the
`citadel-spoke-onboarding` skill. The YAML front-matter above is parsed by
`scripts/check-freshness.py` weekly; the prose below is the human audit trail.
Keep them in sync.

---

## 1. Pin

| Field | Value |
|-------|-------|
| **Upstream** | `Azure-Samples/ai-hub-gateway-solution-accelerator` |
| **Branch / tag** | `citadel-v1` |
| **Pinned SHA** | `62bec276fa79caf133db752259b7b1b6479e1647` |
| **Pinned commit subject** | `Merging changes to main with citadel-v1 branch (#164)` |
| **License** | `MIT` |
| **First authored against** | `2026-05-15` |
| **Last source re-validation** | `2026-12-01`; live results in § 4 |

Refresh procedure:
```bash
git ls-remote https://github.com/Azure-Samples/ai-hub-gateway-solution-accelerator citadel-v1
# Compare first column to pinned_sha in front-matter
```

---

## 2. Pinned packages (Tier B / mixed only)

No package is pinned for this Tier-A wrapper. Validation reads Access Contract
source files and public GitHub docs only.

---

## 3. Verification checklist (the executable contract)

Run the frontmatter's `validation.script` verbatim; it is the single executable
definition. It materializes the declared SHA, not the moving branch. Branch
freshness still belongs to the freshness detector; branch drift does not change
the source being validated.

**Expected output** must contain (substring match):

- `pinned source checkout ok`
- `access contract schema ok`
- `policy docs link check ok`

**Failure signatures** (treat as upstream regression — report distinctly):

- None.

---

## 4. Source comparison and acceptance boundary

| Check | Result | Evidence |
|-------|--------|----------|
| Exact pinned source | ✅ | `pinned source checkout ok` |
| Access Contract schema (incl. MI default) | ✅ | `access contract schema ok` |
| Policy docs | ✅ | `policy docs link check ok` |

### Re-pin `63f0f81` → `62bec27` (2026-12-01)

| Consumed surface | Source delta |
|---|---|
| `main.bicep` Foundry connection | `authType` now defaults to `ProjectManagedIdentity` (`foundryConfig.?authType`), with `managedIdentityAudience` default `https://cognitiveservices.azure.com`. Outputs add `authType` and `managedIdentityAudience`. |
| `modules/foundryConnection.bicep` | Allows `ApiKey` and `ProjectManagedIdentity`; module default stays `ApiKey`. Under MI the subscription key moves from `credentials.key` into `metadata.customHeaders` as `api-key`, credentials are empty and `audience` is set. |
| `main.bicep` services | Optional `foundryApiName`, `assetEndpoints`, `publishAllAssetEndpoints` for multi-asset products. Existing `endpointSecretName` / `apiKeySecretName` behaviour retained. |
| Policy guide | New "Foundry ProjectManagedIdentity JWT Validation Policy" section; gateway app roles renamed to `Model.Invoke`, `MCP.Invoke`, `Agent.Invoke`. |
| Default LLM policy, `foundry-integration/` | Unchanged; the standalone template still defaults to `ApiKey`. |

### Live result — 2026-12-01 (run `b4c1201`)

A temporary Access Contract built from this pin was deployed to an existing
Citadel hub (APIM StandardV2, Sweden Central) with direct output (no Key
Vault), a product policy setting `jwtRequired=true` with the managed-identity
audience/issuer and the literal tenant ID (the hub's `JWT-*` named values
were `not-configured`), and a Foundry connection into a disposable Foundry
project. `what-if` reported only `Create` operations on the hub.

| Surface | Outcome |
|---|---|
| Connection GET | `category=ApiManagement`, `authType=ProjectManagedIdentity`, `audience=https://cognitiveservices.azure.com`, credentials empty, `metadata.customHeaders` contains `api-key` (returned by a plain GET) |
| Direct calls | `api-key` only 401; Bearer only 401; wrong-audience token 401; `api-key` + `cognitiveservices` user token 200; disallowed model 403 |
| Prompt agent via `azure-openai-api` target | `GET /openai/deployments/gpt-6-luna` 200, `POST /openai/chat/completions` 404 `OperationNotFound` (also with `deploymentInPath: 'true'`) |
| Prompt agent via `universal-llm-api` target (`foundryApiName`) | `GET /models/deployments/gpt-6-luna` 200, `POST /models/chat/completions` 200, agent answered |
| Same contract, connection switched to `ApiKey` | First call after the switch still passed (propagation lag); after ~5 min: 400 `Upstream gateway returned Unauthorized` |
| Cleanup | Product (with subscription), hub deployment record, subscription deployment record, disposable resource group and purged Foundry account all verified absent through reads |

Not tested: the `appid`/`azp` hardening, private networking, Hosted agents
and Key Vault secret publication.

### Earlier comparisons

The prior `08294f09a70833e282776a07fe7f97a6aead55b1` and
`6820ddb822730162858dfd6dc30eaab9e811a062` are both ancestors of the previous
hub pin, not newer fixes being rolled back. Their consumed Access Contract /
standalone Foundry integration trees are byte-identical to each other.
The comparison from `6820ddb` to `63f0f81` found:

| Consumed surface | Source delta |
|---|---|
| `modules/foundryConnection.bicep`, `foundry-integration/` | Unchanged. Connection auth remains ApiKey; category, target, discovery/auth metadata contract retained. |
| `main.bicep` / `main.bicepparam` | Existing input names and primary product/connection naming retained. Optional multi-gateway and key-rotation inputs/outputs added. Defaults use the primary gateway/key; rotation is disabled. |
| `modules/apimOnboardService.bicep` | Product/API association and `scope: product.id` retained. Optional rotation inputs and secondary/active-key outputs added; existing primary-key output remains. |
| Default LLM policy | Allowed models narrowed from `gpt-4o,deepseek-r1,gpt-4.1,gpt-5.4-mini` to `gpt-4.1,gpt-5.4-mini`. Review selected models; never overwrite an approved deployed policy automatically. |
| TOOL/AGENT/MULTI defaults | New asset-aware default policy; not equivalent to the LLM-only path and not accepted by this source comparison. |

This is source compatibility review of the documented LLM path, **not a live
compatibility claim**. The hub pin's lean gateway evidence and blocked positive
JWT test remain separate. The dated adoption status below records the later
probe execution without implying Hosted runtime or JWT acceptance.

### Adoption status — 2026-09-17

The designated owner executed the canonical probe against an existing approved
APIM from **09:35:14.539855 to 09:35:19.515289 UTC**, using native
`AzureCliCredential` in the approved paired tenant-isolated context. Native SDK
versions were `azure-mgmt-apimanagement` **5.0.0**, `azure-mgmt-resource`
**23.1.1**, and `azure-identity` **1.25.3**.

| Acceptance surface | Source-bound outcome |
|---|---|
| U3 HUB_INVENTORY positive | Existing exact API/product/active scoped subscription: all three booleans true; `hub_contract_status=ok`; Foundry remains `unverified`. |
| U3 HUB_INVENTORY negative | Existing unassociated API against the same product: API true, product/subscription false; `hub_contract_status=missing`. Native association HEAD independently returned HTTP 404; Foundry remains `unverified`. |
| U2 HOSTED_GATEWAY_ROUTE | **NOT TESTED**: the authorization covered hub metadata only, not a model invocation. |
| DOWNSTREAM_JWT | **NOT TESTED**: no inference, keys or new credentials. Connection-managed ApiKey custody is not downstream JWT proof. |
| CLEANUP | **NOT NEEDED**: zero resources, data or access settings created or modified. |

The helper's SHA-256 was verified before and after execution:
`c6de8d1dbdfa7a9edfd5e6facf8eb75ff5ade7a623a8565a02b4721757d9dcfe`.
It matches the implementation committed in
[`652bc158`](https://github.com/aiappsgbb/awesome-gbb/commit/652bc1587cdfad041f6d49d5a1acda1318061ff8).
Sanitized receipt SHA-256:
`3191f175305b463068035b0910995eb0b0330404fdab25c1412ce72756f625e0`.
The [PR evidence](https://github.com/aiappsgbb/awesome-gbb/pull/507) records the
bounded execution; raw target IDs, policy XML and private evidence stay private.
No key/secret retrieval, configuration change, grant or model call occurred.

The frontmatter's `validation.script` remains **source-only T1**, not this live
execution. Wrong-scope returned data, misleading subscription names, failed
pagination and 403 are additional offline native-SDK regressions, not extra
live outcomes. This dated probe result does not certify a hub deployment,
Hosted gateway route, private runtime path, effective policy or governed action.

---

## 5. Known issues at this pin

No known issues are tracked for this pin.

---

## 6. Re-pin procedure

When upstream advances:

1. **Capture new SHA**:
   ```bash
   git ls-remote https://github.com/Azure-Samples/ai-hub-gateway-solution-accelerator citadel-v1
   ```
2. **Update front-matter** with the new SHA and commit subject.
3. **Run the validation script**:
   ```bash
   PINNED_SHA=<new-sha> bash -c "$(yq '.validation.script' upstream-pin.md)"
   ```
4. **Verify expected output** from § 3.
5. **Update audit trail**.
6. **Bump SKILL.md `metadata.version` PATCH** per AGENTS.md § 5.
7. **Open PR** touching only this file and `SKILL.md`.

---

## 7. URLs to re-validate (link-rot detector input)

- <https://github.com/Azure-Samples/ai-hub-gateway-solution-accelerator/tree/citadel-v1/bicep/infra/citadel-access-contracts>
- <https://github.com/Azure-Samples/ai-hub-gateway-solution-accelerator/blob/citadel-v1/bicep/infra/citadel-access-contracts/citadel-access-contracts-policy.md>
- <https://github.com/Azure-Samples/ai-hub-gateway-solution-accelerator/blob/citadel-v1/guides/entraid-auth-validation.md>
- <https://github.com/Azure-Samples/ai-hub-gateway-solution-accelerator/blob/citadel-v1/guides/openai-compatible-api-guide.md>

---

## 8. Cross-references worth bookmarking

- `bicep/infra/citadel-access-contracts/main.bicep` — Access Contract schema.
- `main.bicepparam` — contract template base.
- `policies/default-ai-product-policy.xml` — default product policy.
- `guides/entraid-auth-validation.md` — JWT validation behavior used by spoke onboarding.

---

## 9. Notes for the coding agent

> **If you're GHCP picking up a refresh issue for this skill:**
>
> 1. Run `validation.script`; it performs no live Azure, APIM, or Foundry calls.
> 2. If it passes, update the pin and PATCH-bump `SKILL.md` only.
> 3. If it fails, comment with the failure output and do **not** open a PR.
> 4. Never edit `references/data-realism/**`.
