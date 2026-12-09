# Lucidity Azure Public Cloud RunCommand Assessment
## Execution guide · version 3.0.0 · 3 November 2026

Use this customer-executed collector for point-in-time Windows and Linux storage inventory on ordinary Azure public cloud VMs. It captures guest disk/volume relationships, mount points, capacity, used/free space and OS identity. It supports discovery, parallel collection, resume, controlled retries and retrieval of retained runs after local file loss.

## 1. Extract the complete package and choose a host

Download `Lucidity_Azure_PublicCloud_Assessment_v3.0.0.zip` and extract it. Keep the main Python file, both launchers, `parts.json` and the entire `payloads` folder together. Do not run from inside the ZIP. No customer tenant or subscription IDs are embedded.

Cloud Shell: Azure portal → Cloud Shell → Bash. Check `python3 --version` and `az version`. Python 3.9 or later and Azure CLI are required. Upload/extract the package into the session; enter the extracted folder.

Windows: use an approved workstation/server with PowerShell 7.2+, Python 3.9+ and Azure CLI installed through normal IT processes. Check `$PSVersionTable.PSVersion`, `python --version` (or `py -3 --version`) and `az version`. The PowerShell launcher calls the same Python core used by Bash. No Python packages or Az PowerShell module are required. Follow the customer's script review/execution policy; do not bypass it.

For the commands below, Bash uses `bash lucidity_azure_publiccloud_assessment.sh`. On Windows replace that prefix with `.\lucidity_azure_publiccloud_assessment.ps1`; keep every `--option` unchanged. PowerShell-style `-TenantId` switches from earlier packages are not used.

Version check:

```bash
bash lucidity_azure_publiccloud_assessment.sh --version
```

Expected: `3.0.0`. The collector can also be invoked directly as `python3 lucidity_azure_publiccloud_assessment.py` (Windows: `py -3 lucidity_azure_publiccloud_assessment.py`).

## 2. Confirm the executing identity and permissions

Replace `TENANT_ID` and other uppercase placeholders with customer-approved values. Authenticate the customer's executing identity and activate any required PIM access:

```bash
az login --tenant TENANT_ID
az account list --all --output table
```

The identity needs subscription/resource-group/VM discovery reads, VM instance-view reads, and `Microsoft.Compute/virtualMachines/runCommands/read` plus `Microsoft.Compute/virtualMachines/runCommands/write` on the approved VM scope. A Reader assignment at the intended discovery scope plus approved scoped Run Command rights is one option. Owner is not specifically required. The legacy `Microsoft.Compute/virtualMachines/runCommand/action` permission alone does not cover this named Managed Run Command API.

The script does not assign permissions, register providers or enable extensions. No permissions are granted to a Lucidity service principal. Existing Azure VM agents, required agent connectivity, tenant policies and proxy access must allow Managed Run Command. Guest commands normally run as root/SYSTEM. No delete permission is requested because the collector retains command resources.

## 3. Select the subscription scope

Choose exactly one scope option: `--subscription SUBSCRIPTION_ID`, `--subscription-file subscription_ids.txt`, or `--tenant-wide`.

For a list, copy `subscription_ids.example.txt` to `subscription_ids.txt` and add one approved subscription GUID per line. Blank lines and `#` comments are ignored; duplicates are removed. The script checks all requested subscriptions are accessible, enabled and in the selected tenant before collection. An invalid/inaccessible entry stops the run rather than silently disappearing.

`--tenant-wide` means every enabled subscription visible to that identity in the specified tenant. It cannot enumerate subscriptions the identity cannot see. All scopes enumerate ordinary Microsoft.Compute VMs; Azure Arc/Local, dedicated VMSS instance endpoints and sovereign-cloud ARM endpoints are outside this package.

Optional `--resource-group RG_NAME` restricts discovery. `--machine VM_NAME` additionally requires a single `--subscription` and `--resource-group`. Exact scope and payload version must remain the same when resuming. Use a new output folder for a different scope or a fresh measurement.

## 4. Audit discovery before guest collection

List-based example (one line):

```bash
bash lucidity_azure_publiccloud_assessment.sh --tenant TENANT_ID --subscription-file subscription_ids.txt --audit --output customer-azure-audit
```

Audit creates local inventory, manifest, summary and ZIP, but submits no guest commands. Review the VM names, operating systems and power states. Audit does not prove Run Command rights, agent readiness or Lucidity supportability. Keep audit and execute output folders separate; do not resume an audit folder in execute mode.

## 5. Run a small pilot

Use the intended collection scope with `--max-vms 1`. This processes the first discovered VM only and prepares durable local section plans for the remaining discovered VMs. If the first VM is stopped, the result may only be SKIPPED; do not treat that as a successful collection pilot.

```bash
bash lucidity_azure_publiccloud_assessment.sh --tenant TENANT_ID --subscription-file subscription_ids.txt --execute --max-vms 1 --parallel 1 --output customer-azure-collection --yes
```

`--yes` bypasses the local YES prompt. It does not grant access, override policy or start stopped VMs. Without `--yes`, type `YES` when prompted; non-interactive sessions should supply `--yes` only when the collection is already approved.

For an exact one-VM pilot instead, use `--subscription SUBSCRIPTION_ID --resource-group RG_NAME --machine VM_NAME` with a separate output folder. Moving from that narrower scope to a subscription list requires a fresh folder; it is not the same resumable run.

Review `execution-summary.csv` and the per-VM raw and parsed results. SUCCESS means all required sections passed local validation; mapping and product supportability still require analysis. Record the 16-character Run ID printed in the console and saved in `run-manifest.json`. Download the pilot ZIP and retain it before closing Cloud Shell.

## 6. Continue across the same scope, up to 10 VMs at a time

After the pilot is reviewed, omit the pilot limit and resume the same output folder:

```bash
bash lucidity_azure_publiccloud_assessment.sh --tenant TENANT_ID --subscription-file subscription_ids.txt --execute --output customer-azure-collection --resume --parallel 10 --yes
```

Saved successful sections are revalidated and skipped. Pending named commands are polled again; remaining locally PLANNED sections can be submitted. Each VM runs its sections sequentially. The next queued VM starts when a worker is available; the default is five VM workers, configurable from one to ten. Azure agent delivery may still take minutes, and a slow VM's local wait is per section, not per estate.

The same single-subscription operation is:

```bash
bash lucidity_azure_publiccloud_assessment.sh --tenant TENANT_ID --subscription SUBSCRIPTION_ID --execute --output customer-single-sub --parallel 10 --yes
```

Run separately for each subscription with a distinct output name, or put all approved IDs into one file for a single collection package. Do not run another folder/host against the same VMs concurrently. The collector locks only its own local output folder.

## 7. Network failure, cancellation and normal resume

Ctrl+C stops local clients/workers; Azure-side execution can continue. Keep the entire output directory and rerun the continuation command from step 6 with `--resume`. The collector retains pre-submit command identity and payload hashes so it can recover a submitted operation without blindly executing it again.

The ZIP is recreated at normal completion and handled interruption. An abrupt shell/process termination can prevent ZIP generation; retain the directory and resume to generate a fresh ZIP. Existing ZIP files are replaced with an updated archive after a completed resume. Saved data files and checkpoints are included.

If Cloud Shell loses the directory but you have the downloaded results ZIP, upload and extract that ZIP back into the shell, then use `--resume` with the restored original folder and the same scope. Example:

```bash
unzip -o customer-azure-collection.zip
```

Then rerun step 6. Keep the script package separate from the results ZIP; upload/extract both if both disappeared.

## 8. If both local results and the results ZIP disappear

Use the original v3 Run ID and the same tenant/subscription scope to retrieve retained Azure commands into a new output folder:

```bash
bash lucidity_azure_publiccloud_assessment.sh --tenant TENANT_ID --subscription-file subscription_ids.txt --execute --recover-run RUN_ID --output customer-azure-recovered --parallel 10 --yes
```

Recovery is retrieval-only: it reconstructs matching checkpoints/results and creates `customer-azure-recovered.zip`, without submitting guest commands. It checks deterministic command names and the exact payload against this package. Only v3 runs from the same payload version are recoverable this way. Retain the same package, scope details and Run ID outside Cloud Shell.

Commands deleted from Azure, inaccessible VMs, missing Run IDs or unavailable/truncated output cannot be reconstructed. These remain NOT_CAPTURED, PENDING or INCOMPLETE for review, never zero usage. One subscription's discovery failure is reported separately; it does not invalidate recovered results in other accessible scopes. Resume the recovered folder with `--resume` (without `--recover-run`) for another retrieval attempt; the manifest keeps it retrieval-only.

## 9. Timeouts and controlled retries

Defaults: `--parallel 5`, `--wait-timeout 900`, `--api-timeout 300`, `--guest-timeout 5400`, `--poll-seconds 5`, `--read-retries 2`.

The local polling window is up to 900 seconds per section, not a forced sleep. Collection proceeds as soon as Azure reports execution Succeeded, exit code zero and valid complete output. ProvisioningState Succeeded alone is insufficient. A submit API call has its own separate timeout; each poll is bounded by the remaining local wait. Reducing `--wait-timeout` can move slow VMs to PENDING sooner; it does not shorten an Azure command already submitted.

Transient reads/discovery requests and 404 reads are retried with bounded backoff. PUT submissions are never automatically retried. A local timeout, 404, connection failure or permission error does not prove cancellation and never authorises a duplicate command. Resources are retained after success and failure; there is no cleanup race with an active command.

For a verified terminal failed guest execution, this optional command permits a new attempt (maximum two total attempts by default):

```bash
bash lucidity_azure_publiccloud_assessment.sh --tenant TENANT_ID --subscription-file subscription_ids.txt --execute --output customer-azure-collection --resume --retry-failed --max-attempts 2 --parallel 10 --yes
```

The script first re-reads Azure state. Running, missing, inaccessible or invalid/truncated results are not automatically retried by this switch. The hard limit is three attempts per section. Review the cause first; repeated deterministic failures usually require a payload/permission fix and a new validated run. Retrieval-only recovery cannot submit retries. Do not delete checkpoints to force a new attempt.

## 10. Interpret and return the output

The result ZIP is alongside the output directory. Return the complete ZIP through the agreed secure channel. It contains `execution-summary.csv`, `run-manifest.json` (including subscription display names), subscription VM inventories, selected VM records, and a `machines` folder with per-VM identity, section checkpoints, request/remote/raw/parsed results and errors. These files contain infrastructure identifiers and metadata; handle them under the customer's normal data-sharing rules.

SUCCESS: all required sections validated; final mapping/supportability is still separate.
SKIPPED: no collection, usually a VM not confirmed running or an unknown OS.
PENDING: Azure operation is unresolved; resume to recheck it.
TERMINAL_FAILED: Azure confirmed terminal failure; review before optional controlled retry.
INCOMPLETE: missing/invalid/truncated guest output; exclude from savings until resolved.
NOT_CAPTURED: recovery cannot establish a retained matching result; no new command was submitted.
DISCOVERY_FAILED: a subscription/resource scope could not be enumerated.
AUDIT: discovery only; no guest measurement.

Exit code 0 means the processed scope has no pending/failure statuses (it may still include skipped VMs). Exit code 2 means review is needed or setup failed. Exit code 130 means a handled interruption. Always inspect the summary, not just the process exit code. Repeated resume summaries report the latest pass; earlier raw and remote section evidence remains in the folder.

## 11. Captured data and analysis boundaries

Windows sections: logical drive capacity/free space; partition mapping; physical disk metadata; Storage Spaces structure; volume identity/capacity/free space; partition access paths including folder mount points and volume links; disk IDs/serials/location/boot flags; virtual-disk backing; actual OS version/build.

Linux sections: filesystem mount/device/capacity/used/available; block mapping; byte-size block-device JSON with parent names and IDs; Azure LUN links; serial/mount observations; BTRFS diagnostics; OS release. Network/pseudo filesystems may be present in these original guest payloads; filter them appropriately during mapping, not as Azure managed disks. Windows quantities are bytes, Linux df is KiB, block sizes are bytes.

Azure inline instance-view output is bounded to the last 4 KB. Nine Windows / seven Linux sections reduce truncation risk; a very large individual section can still exceed that limit. Missing sentinels or malformed data are rejected. This version has no Blob/SAS fallback and does not page individual oversized sections.

The package collects raw inventory, not a final CARR workbook or a supportability decision. Merge with the internal assessment for managed-disk SKU/type, billed capacity, region, caching/encryption, performance history, pricing and product status. Do not invent missing values or sum partitions/LVM backing/multiple mount points as separate billable disks. OS/disks supported by collection are not necessarily supported by AutoScaler.

## 12. Validation and first customer use

The included offline regression suite uses mocked Azure responses to test validation, resume, ambiguous submissions, 404 handling, retries, scope guards, recovery, locking, audit and packaging. Python/Bash syntax checks and those tests pass locally. No live Azure customer run has been performed for this generic v3 release. PowerShell launcher execution and Windows-specific runtime locking require the initial Windows pilot. Use a one-VM pilot before expanding a new deployment.

Run local tests without contacting Azure:

```bash
python3 -m unittest -v test_collector.py
```

## Microsoft references

Managed Run Command (Windows): https://learn.microsoft.com/en-us/azure/virtual-machines/windows/run-command-managed
Managed Run Command (Linux): https://learn.microsoft.com/en-us/azure/virtual-machines/linux/run-command-managed
Azure Compute permissions: https://learn.microsoft.com/en-us/azure/role-based-access-control/permissions/compute
REST GET and instance view: https://learn.microsoft.com/en-us/rest/api/compute/virtual-machine-run-commands/get-by-virtual-machine?view=rest-compute-2024-07-01
