# Lucidity manual RunCommand assessment for Azure

The customer runs this collector to capture point-in-time disk and volume inventory on Windows and Linux Azure public cloud VMs. It records guest storage capacity, free space, mount points, disk and partition relationships, and OS details. Lucidity uses the results for disk mapping and savings analysis.

Collector version: **3.0.0**. See the [changelog](CHANGELOG.md).

## Before you run it

- **Where to run it:** Azure Cloud Shell in Bash mode, with Azure CLI and Python 3.9 or later. On an approved Windows workstation, install Azure CLI, Python 3.9 or later, and PowerShell 7.2 or later. Both launchers use the same Python collector.
- **Your account needs:** Azure discovery reads for the agreed subscription, resource group, and VM scope, including VM instance-view reads. For collection, the operator also needs `Microsoft.Compute/virtualMachines/runCommands/read` and `Microsoft.Compute/virtualMachines/runCommands/write` on the approved VMs. Activate any required privileged access before running.
- **Your VMs need:** A working Azure VM Agent and a policy that permits [Managed Run Command](https://learn.microsoft.com/azure/virtual-machines/run-command-overview). The collector skips stopped VMs. It targets standard Azure public cloud VMs. Azure Arc, Azure Local, dedicated VM scale-set instance endpoints and sovereign-cloud endpoints are outside scope.

## Running it

### 1. Download and check the package

Download the repository ZIP from GitHub, extract it, and upload the complete `manual-runcommand` folder to Cloud Shell, or upload the ZIP and extract it there. Open the folder containing the launcher. Keep `parts.json`, `payloads/` and both launchers alongside the Python script.

```bash
bash lucidity_azure_publiccloud_assessment.sh --version
az login --tenant TENANT_ID
```

Expect `3.0.0`. Replace the uppercase placeholders below with your approved Azure values. On Windows, run from PowerShell and replace `bash lucidity_azure_publiccloud_assessment.sh` with `.\lucidity_azure_publiccloud_assessment.ps1`. Keep the same options.

### 2. Run a one-VM pilot

```bash
bash lucidity_azure_publiccloud_assessment.sh --tenant TENANT_ID --subscription SUBSCRIPTION_ID --resource-group RESOURCE_GROUP_NAME --machine VM_NAME --execute --parallel 1 --output azure-one-vm-pilot
```

Review the selected scope and type `YES` to start. For discovery only, use `--audit` in place of `--execute` and choose a separate output directory. Audit submits no guest commands.

### 3. Verify the metrics and expand

```bash
cat azure-one-vm-pilot/execution-summary.csv
find azure-one-vm-pilot/machines -name 'VOLUME_DETAILS.data.json' -print -exec cat {} \;
```

Look for `SUCCESS` and all required sections completed. On Windows, verify an expected data volume in `VOLUME_DETAILS.data.json`. `Size` is capacity and `SizeRemaining` is free space, both in bytes. Subtract free space from capacity to calculate used space. For folder mount points, check `AccessPaths` in `PARTITION_DETAILS.data.json`. On Linux, check mount points and usage in `FILESYSTEM_UTILIZATION.data.json`.

Once the pilot readings check out, audit the broader scope and run the approved subscription in a fresh output directory:

```bash
bash lucidity_azure_publiccloud_assessment.sh --tenant TENANT_ID --subscription SUBSCRIPTION_ID --execute --parallel 5 --output azure-subscription-collection
```

## Options

| Option | What it does |
|---|---|
| `--subscription ID` | Select one subscription. |
| `--subscription-file FILE` | Select the subscriptions listed in a file, one GUID per line. See the [example](subscription_ids.example.txt). |
| `--tenant-wide` | Select every enabled subscription visible to the operator in the specified tenant. |
| `--resource-group NAME` | Narrow collection to a resource group. |
| `--machine NAME` | Target one VM. Requires `--subscription` and `--resource-group`. |
| `--audit` / `--execute` | Discover targets only, or run guest collection. |
| `--parallel N` | Run 1–10 VMs in parallel. Defaults to 5. |
| `--resume` | Continue the same run from its existing output directory. |
| `--recover-run RUN_ID` | Retrieve retained Azure results into a new output directory. |
| `--help` | Show all options and timeout controls. |

## What changes in Azure

Guest payloads query storage and OS metadata and typically run as SYSTEM on Windows or root on Linux through the Azure VM Agent. Azure creates named Managed Run Command resources and retains them for recovery. The collector does not install a Lucidity agent, reboot VMs, resize disks, or grant roles to Lucidity. Agree resource cleanup with your Azure administrator after securing the results.

## Results and troubleshooting

- Review `execution-summary.csv` for coverage and the per-VM `*.data.json` files for parsed readings. Treat pending, incomplete, failed, and skipped rows as coverage gaps. Managed Run Command inline output can truncate large sections, which the collector flags as incomplete when validation fails.
- The results ZIP sits alongside the output directory. It contains infrastructure identifiers and paths. Review it and share it through the secure channel agreed with Lucidity. The collector performs no automatic upload.
- If Cloud Shell disconnects, use the same package, scope and output directory and add `--resume`. Azure can continue executing after the client disconnects. Restore a downloaded results ZIP to recover a missing local folder. If both are missing, use the original Run ID and same scope to retrieve retained results. See the [execution guide](Execution_Guide.md) for the full commands and controlled retry procedure.
- These readings are a point-in-time inventory. Historical IOPS and throughput, cost estimates and Autoscaler eligibility require separate assessment.

## Further reading

[Full execution guide](Execution_Guide.md) · [Validation and tests](VALIDATION.md) · [Changelog](CHANGELOG.md)
