**Skill under test:** `azure-backup-readiness`

**CRITICAL — never invoke `copilot` recursively from a Bash tool.**
You ARE the running Copilot CLI process. Do NOT run `copilot -p ...`,
`copilot --version`, `npm install -g @github/copilot`, or any other
`copilot ...` invocation from inside a Bash tool call. (AGENTS.md
§9.7 Pattern 27.)

This is an EXECUTION smoke, not a catalog inspection.
Run each numbered step in order. Do not combine cleanup with marker
emission, and do not run any command after the final marker tool call.

### Step −1 — Acknowledge skill contract

```bash
echo "skills/azure-backup-readiness/SKILL.md"
```

### Step 0 — Verify CI auth contract

```bash
echo "AZURE_CLIENT_ID=${AZURE_CLIENT_ID:+set}"
echo "AZURE_TENANT_ID=${AZURE_TENANT_ID:+set}"
echo "AZURE_SUBSCRIPTION_ID=${AZURE_SUBSCRIPTION_ID:+set}"
az account show --output table || echo "(az cache not inherited)"
```

### Step 1 — Install SDKs + run probe

```bash
pip install -q "azure-mgmt-recoveryservices~=4.3.0" \
                "azure-mgmt-recoveryservicesbackup~=11.2.0" \
                "azure-mgmt-dataprotection~=2.2.0" \
                "azure-identity~=1.27.0"
mkdir -p out/abr-smoke
AZURE_BACKUP_READINESS_OUT=out/abr-smoke \
  python skills/azure-backup-readiness/references/python/__main__.py \
    --sub "$AZURE_SUBSCRIPTION_ID" \
    --rg  "${CI_RESOURCE_GROUP:-<ci-resource-group>}"
```

### Step 2 — Validate shape

```bash
ls out/abr-smoke/*.json | head -1 | xargs -I{} python -c "
import json, sys
d = json.load(open(sys.argv[1]))
required = {'finding_id','skill','subscription_id','resource_group','vaults','findings','summary','manifest_path','probed_at'}
missing = required - set(d.keys())
assert not missing, f'missing keys: {missing}'
assert d['skill'] == 'azure-backup-readiness'
print('shape OK')
" {}
```

### Step 3 — Clean up scratch output

Cleanup must finish before the result marker is written. Remove the
repo-local probe output and any stale marker from an earlier attempt,
then prove the checkout is clean.

```bash
rm -rf out/abr-smoke
rm -f /tmp/azure-backup-readiness-smoke-result
test -z "$(git status --short)"
```

### Step N — Write the result marker (MANDATORY)

Your FINAL action is a Bash tool call that writes exactly one marker.
Use PASS only when Steps −1 through 3 succeeded.

```bash
printf 'SMOKE_RESULT=PASS\n' > /tmp/azure-backup-readiness-smoke-result
```

On failure:

```bash
printf 'SMOKE_RESULT=FAIL <one-line reason>\n' > /tmp/azure-backup-readiness-smoke-result
```

The marker file is single-source-of-truth (Pattern 12). Do not print
the marker token anywhere else in your reply — no echoes, no summaries,
no fenced code blocks containing the literal string. The Bash tool
`printf` is the only legitimate emission path.
After that Bash tool call completes, do not invoke another tool and do
not remove or modify the marker file.
