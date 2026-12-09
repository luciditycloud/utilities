#!/usr/bin/env python3
"""Customer-executed Azure public cloud inventory. Standard library only.

Guest commands read inventory. Managed Run Command creates control-plane resources.
No resources are deleted; ambiguous submissions are never blindly repeated.
"""
import argparse
import concurrent.futures
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid
import zipfile
from datetime import datetime, timezone

VERSION = '3.0.0'
SCHEMA = 'lucidity-azure-publiccloud-3'
API = '2024-07-01'
ROOT = Path(__file__).resolve().parent
STOP = threading.Event()
PRINT_LOCK = threading.Lock()
TERMINAL = {'Succeeded', 'Failed', 'TimedOut', 'Canceled', 'Cancelled'}
FAILURE = TERMINAL - {'Succeeded'}
FIELDS = ['subscription_id', 'resource_group', 'vm_name', 'resource_id',
          'os_type', 'power_state', 'status', 'completed_sections', 'total_sections', 'note']


def now():
    return datetime.now(timezone.utc).isoformat()


def say(message):
    with PRINT_LOCK:
        print(message, flush=True)


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def save_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        with temp.open('w', encoding='utf-8', newline='\n') as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()


class CollectionError(Exception):
    pass


class Interrupted(CollectionError):
    pass


class CliError(CollectionError):
    def __init__(self, message, transient=False, missing=False):
        super().__init__(message)
        self.transient = transient
        self.missing = missing


class OutputLock:
    def __init__(self, path):
        self.path = Path(path)
        self.handle = None

    def __enter__(self):
        self.handle = self.path.open('a+b')
        self.handle.seek(0)
        if self.path.stat().st_size == 0:
            self.handle.write(b'0')
            self.handle.flush()
        self.handle.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(self.handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            self.handle.close()
            raise CollectionError('Another collector is using this output directory.') from exc
        return self

    def __exit__(self, *_):
        # Keep the lock file: unlinking it can let another process lock a new inode.
        self.handle.close()


def azure_cli(arguments, timeout=300):
    if STOP.is_set():
        raise Interrupted('Local collection interrupted; Azure operations retained.')
    az = shutil.which('az')
    if not az:
        raise CollectionError('Azure CLI (az) is not on PATH.')
    proc = subprocess.Popen([az, *arguments, '--only-show-errors', '-o', 'json'],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            encoding='utf-8', errors='replace')
    started = time.monotonic()
    while True:
        try:
            out, err = proc.communicate(timeout=0.25)
            break
        except subprocess.TimeoutExpired:
            if STOP.is_set() or time.monotonic() - started >= timeout:
                proc.terminate()
                try:
                    proc.communicate(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.communicate()
                if STOP.is_set():
                    raise Interrupted('Local client stopped; Azure operation may still be running.')
                raise CliError('LOCAL_TIMEOUT: Azure state may still be unresolved.', transient=True)
    if proc.returncode:
        text = (err or out).strip()[-5000:]
        missing = bool(re.search(r'ResourceNotFound|NotFound|Not Found|\b404\b', text, re.I))
        transient = bool(re.search(r'\b(408|429|500|502|503|504)\b|TooManyRequests|throttl|timed? ?out|connection|temporar|ServiceUnavailable', text, re.I))
        raise CliError(text or 'Azure CLI failed without a message.', transient, missing)
    try:
        return json.loads(out)
    except ValueError as exc:
        raise CliError('Azure CLI did not return valid JSON.', transient=True) from exc


def read_retry(arguments, opts, deadline=None):
    """Only reads retry automatically. PUT is deliberately not routed here."""
    for attempt in range(opts.read_retries + 1):
        remaining = opts.api_timeout if deadline is None else min(opts.api_timeout, deadline - time.monotonic())
        if remaining <= 0:
            raise CliError('Local wait window elapsed.', transient=True)
        try:
            return azure_cli(arguments, remaining)
        except CliError as exc:
            if attempt == opts.read_retries or not (exc.transient or exc.missing):
                raise
            delay = min(2 ** attempt, 8)
            if deadline is not None:
                delay = min(delay, max(0, deadline - time.monotonic()))
            if STOP.wait(delay):
                raise Interrupted('Local collection interrupted.')


def valid_guid(value):
    try:
        return str(uuid.UUID(value))
    except ValueError as exc:
        raise argparse.ArgumentTypeError('Use an Azure GUID, not a subscription name.') from exc


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--version', action='version', version=VERSION)
    p.add_argument('--tenant', required=True, type=valid_guid)
    scope = p.add_mutually_exclusive_group(required=True)
    scope.add_argument('--subscription', type=valid_guid)
    scope.add_argument('--subscription-file', type=Path)
    scope.add_argument('--tenant-wide', action='store_true')
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--audit', action='store_true', help='Discover only; no guest commands.')
    mode.add_argument('--execute', action='store_true')
    p.add_argument('--resource-group')
    p.add_argument('--machine', help='Exact VM name; requires single subscription and resource group.')
    p.add_argument('--output', type=Path, default=Path('lucidity-azure-assessment'))
    p.add_argument('--resume', action='store_true')
    p.add_argument('--recover-run', help='16-character run ID from a v3 manifest or console; retrieval only.')
    p.add_argument('--parallel', type=int, default=5)
    p.add_argument('--max-vms', type=int)
    p.add_argument('--wait-timeout', '--vm-timeout', dest='wait_timeout', type=int, default=900)
    p.add_argument('--api-timeout', '--discovery-timeout', dest='api_timeout', type=int, default=300)
    p.add_argument('--guest-timeout', type=int, default=5400)
    p.add_argument('--poll-seconds', type=int, default=5)
    p.add_argument('--read-retries', type=int, default=2)
    p.add_argument('--retry-failed', action='store_true', help='Retry only a confirmed terminal failed command; never a missing/running/invalid result.')
    p.add_argument('--max-attempts', type=int, default=2, help='Total attempts per section, maximum 3; applies only with --retry-failed.')
    p.add_argument('--yes', action='store_true')
    o = p.parse_args(argv)
    if not 1 <= o.parallel <= 10 or not 1 <= o.max_attempts <= 3 or not 0 <= o.read_retries <= 5:
        p.error('parallel must be 1–10, max-attempts 1–3, read-retries 0–5.')
    if min(o.api_timeout, o.wait_timeout, o.guest_timeout) < 1 or o.guest_timeout > 5400 or not 1 <= o.poll_seconds <= 60:
        p.error('Use positive timeouts; guest-timeout <= 5400 and poll-seconds 1–60.')
    if o.max_vms is not None and o.max_vms < 1:
        p.error('max-vms must be positive.')
    if o.machine and not (o.subscription and o.resource_group):
        p.error('--machine requires --subscription and --resource-group.')
    if o.recover_run and (not re.fullmatch(r'[0-9a-f]{16}', o.recover_run) or o.resume or o.retry_failed or o.audit):
        p.error('--recover-run requires a v3 run ID, --execute and a fresh output folder; no --resume or --retry-failed.')
    if o.retry_failed and (not o.resume or o.audit):
        p.error('--retry-failed requires --execute --resume.')
    o.output = o.output.resolve()
    return o


def load_parts():
    parts = read_json(ROOT / 'parts.json')
    for os_name in ('Windows', 'Linux'):
        for part in parts[os_name]:
            path = (ROOT / 'payloads' / part['file']).resolve()
            if path.parent != (ROOT / 'payloads').resolve():
                raise CollectionError('Invalid payload path.')
            part['script'] = path.read_text(encoding='utf-8-sig')
            part['sha256'] = hashlib.sha256(part['script'].encode()).hexdigest()
    return parts


def payload_fingerprint(parts):
    return hashlib.sha256(json.dumps({k: [(p['name'], p['sha256']) for p in v] for k, v in parts.items()}, sort_keys=True).encode()).hexdigest()


def select_subscriptions(opts):
    accounts = read_retry(['account', 'list', '--all'], opts)
    available = {a['id'].lower(): a for a in accounts if a.get('state') == 'Enabled' and a.get('tenantId', '').lower() == opts.tenant}
    if opts.tenant_wide:
        requested = sorted(available)
    elif opts.subscription:
        requested = [opts.subscription]
    else:
        requested = []
        for line in opts.subscription_file.read_text(encoding='utf-8-sig').splitlines():
            line = line.split('#', 1)[0].strip()
            if line:
                try:
                    value = valid_guid(line)
                except argparse.ArgumentTypeError as exc:
                    raise CollectionError(f'Invalid subscription-file entry: {line}') from exc
                if value not in requested:
                    requested.append(value)
    missing = [s for s in requested if s not in available]
    if not requested or missing:
        raise CollectionError('No valid accessible scope, or inaccessible subscriptions: ' + ', '.join(missing) + '. Check az login, tenant and PIM activation.')
    return [available[s] for s in sorted(requested)]


def scope_identity(opts, subscriptions, fingerprint):
    return {'schema': SCHEMA, 'tenant': opts.tenant,
            'subscriptions': sorted(a['id'].lower() for a in subscriptions),
            'resource_group': (opts.resource_group or '').lower(),
            'machine': (opts.machine or '').lower(), 'mode': 'audit' if opts.audit else 'execute',
            'payload_fingerprint': fingerprint}


def initialize_manifest(opts, subscriptions, parts):
    path = opts.output / 'run-manifest.json'
    identity = scope_identity(opts, subscriptions, payload_fingerprint(parts))
    if opts.resume:
        if not path.exists():
            raise CollectionError('Resume requires run-manifest.json. Restore the full ZIP or use --recover-run with the original v3 run ID.')
        previous = read_json(path)
        if previous.get('identity') != identity:
            raise CollectionError('Scope, tenant, mode or payload version differs from the saved run. Restore original parameters or use a fresh output folder.')
        previous['last_resume_utc'] = now()
        manifest = previous
    else:
        manifest = {'version': VERSION, 'run_id': opts.recover_run or uuid.uuid4().hex[:16],
                    'identity': identity, 'created_utc': now(), 'recovery_only': bool(opts.recover_run),
                    'subscriptions': [{'id': a['id'], 'name': a['name']} for a in subscriptions],
                    'guest_units': {'Windows': 'bytes', 'Linux_df': 'KiB', 'Linux_block': 'bytes'}}
    save_json(path, manifest)
    return manifest


def validate_section(remote, part, os_name):
    iv = remote.get('properties', {}).get('instanceView', {})
    if iv.get('executionState') != 'Succeeded' or type(iv.get('exitCode')) is not int or iv['exitCode'] != 0:
        raise CollectionError('Guest execution has not succeeded with exit code zero.')
    stdout, stderr = iv.get('output') or '', iv.get('error') or ''
    begin, end = 'LUCIDITY_BEGIN_' + part['name'], 'LUCIDITY_END_' + part['name']
    if stderr.strip() or stdout.count(begin) != 1 or stdout.count(end) != 1:
        raise CollectionError('INCOMPLETE: guest error, missing/duplicate sentinels or truncated inline output.')
    left, right = stdout.index(begin) + len(begin), stdout.index(end)
    if right < left:
        raise CollectionError('INCOMPLETE: invalid section ordering.')
    content = stdout[left:right].strip()
    data = json.loads(content or '[]') if part['json'] else content
    rows = data if isinstance(data, list) else [data]
    name = part['name']
    def number(n):
        return isinstance(n, (int, float)) and not isinstance(n, bool) and math.isfinite(n)
    if name in {'VOLUME_DETAILS', 'DISK_DETAILS', 'PARTITION_DETAILS'} and not rows:
        raise CollectionError('INCOMPLETE: required mapping/capacity section is empty.')
    if name == 'VOLUME_DETAILS':
        for v in rows:
            if not (number(v.get('Size')) and number(v.get('SizeRemaining')) and 0 <= v['SizeRemaining'] <= v['Size'] and (v.get('UniqueId') or v.get('Path'))):
                raise CollectionError('INCOMPLETE: invalid volume identity/capacity.')
    if name == 'DISK_DETAILS':
        for d in rows:
            if d.get('Number') is None or not (d.get('UniqueId') or d.get('SerialNumber')) or not number(d.get('Size')) or d['Size'] <= 0:
                raise CollectionError('INCOMPLETE: invalid disk identity/capacity.')
    if name == 'PARTITION_DETAILS' and any(p.get('DiskNumber') is None or p.get('PartitionNumber') is None for p in rows):
        raise CollectionError('INCOMPLETE: invalid partition identity.')
    if name == 'DEVICE_DETAILS_JSON' and (not isinstance(data, dict) or not data.get('blockdevices')):
        raise CollectionError('INCOMPLETE: block-device mapping is empty.')
    if name == 'FILESYSTEM_UTILIZATION':
        fs_rows = content.splitlines()[1:]
        if not fs_rows:
            raise CollectionError('INCOMPLETE: no filesystem rows.')
        for row in fs_rows:
            fields = row.split()
            try:
                available, capacity, used = map(int, fields[-3:])
                assert 0 <= available <= capacity and 0 <= used <= capacity
            except (ValueError, AssertionError):
                raise CollectionError('INCOMPLETE: invalid filesystem capacity row.')
    if name == 'OS_VERSION':
        if os_name == 'Windows' and (not isinstance(data, dict) or not data.get('Version') or not data.get('BuildNumber')):
            raise CollectionError('INCOMPLETE: missing Windows version/build.')
        if os_name == 'Linux' and not re.search(r'^ID=', content, re.M):
            raise CollectionError('INCOMPLETE: missing Linux OS identity.')
    return data


def command_name(run_id, part, attempt):
    token = hashlib.sha256((part['name'] + part['sha256']).encode()).hexdigest()[:12]
    return f'lucidity-v3-{run_id}-{token}-{attempt}'


class Collector:
    def __init__(self, opts, manifest, parts):
        self.opts, self.manifest, self.parts = opts, manifest, parts

    def get_remote(self, resource, deadline=None):
        return read_retry(['rest', '--method', 'get', '--url', f'https://management.azure.com{resource}?api-version={API}&$expand=instanceView'], self.opts, deadline)

    def confirm_identity(self, remote, vm, part, resource):
        if remote.get('id', '').lower() != resource.lower():
            raise CollectionError('UNRESOLVED: returned Azure command ID differs from the saved intent.')
        source = remote.get('properties', {}).get('source', {}).get('script')
        if source != part['script']:
            raise CollectionError('UNRESOLVED: Azure command payload does not match this package.')

    def wait_remote(self, resource, vm, part):
        deadline = time.monotonic() + self.opts.wait_timeout
        last_error = ''
        while True:
            try:
                remote = self.get_remote(resource, deadline)
                self.confirm_identity(remote, vm, part, resource)
                state = remote.get('properties', {}).get('instanceView', {}).get('executionState', 'Unknown')
                say(f'WAIT {vm["name"]} {part["name"]} {state}')
                if state in TERMINAL:
                    return remote
            except CliError as exc:
                last_error = str(exc)
                if not (exc.missing or exc.transient):
                    raise
            if time.monotonic() >= deadline:
                raise CollectionError('PENDING: local wait elapsed; Azure command retained. ' + last_error)
            if STOP.wait(min(self.opts.poll_seconds, max(0, deadline - time.monotonic()))):
                raise Interrupted('Local collection interrupted; Azure command retained.')

    def section(self, vm, directory, part, os_name):
        opts = self.opts
        record_path = directory / (part['name'] + '.checkpoint.json')
        raw_path = directory / (part['name'] + '.raw.json')
        identity = {'tenant': opts.tenant, 'vm_id': vm['id'].lower(), 'payload_sha256': part['sha256'], 'run_id': self.manifest['run_id']}
        if opts.resume and raw_path.exists():
            try:
                saved = read_json(raw_path)
                if saved['identity'] != identity:
                    raise CollectionError('Identity mismatch')
                data = validate_section(saved['remote'], part, os_name)
                save_json(directory / (part['name'] + '.data.json'), data)
                save_json(record_path, {**identity, 'state': 'COMPLETE', 'resource': saved['remote']['id'], 'validated_utc': now()})
                return 'SAVED'
            except (ValueError, KeyError, TypeError, CollectionError):
                pass
        checkpoint = read_json(record_path) if record_path.exists() else None
        if checkpoint and any(checkpoint.get(k) != v for k, v in identity.items()):
            raise CollectionError('UNRESOLVED: checkpoint identity or payload mismatch.')
        if checkpoint and checkpoint.get('state') == 'PLANNED' and not self.manifest['recovery_only']:
            if vm.get('powerState') != 'VM running':
                raise CollectionError('SKIPPED: VM not confirmed running; remaining unsubmitted sections were not queued. Partial results retained.')
            checkpoint.update(state='INTENT', created_utc=now())
            save_json(record_path, checkpoint)
            self.submit(vm, directory, part, checkpoint)
        elif checkpoint is None:
            attempt = 0
            resource = vm['id'] + '/runCommands/' + command_name(self.manifest['run_id'], part, attempt)
            checkpoint = {**identity, 'state': 'INTENT', 'attempt': attempt, 'resource': resource, 'created_utc': now()}
            if self.manifest['recovery_only']:
                found = None
                for candidate in range(3):
                    rid = vm['id'] + '/runCommands/' + command_name(self.manifest['run_id'], part, candidate)
                    try:
                        remote = self.get_remote(rid)
                        self.confirm_identity(remote, vm, part, rid)
                        found = (candidate, rid)
                    except CliError as exc:
                        if not exc.missing:
                            raise
                if found is None:
                    raise CollectionError('NOT_CAPTURED: no matching retained command found; no command submitted. Missing is not proof of cancellation.')
                checkpoint.update(attempt=found[0], resource=found[1], state='RECOVERED')
                save_json(record_path, checkpoint)
            elif opts.resume:
                # Lost local intent is ambiguous. Reconstruct by GET; never PUT.
                try:
                    remote = self.get_remote(resource)
                    self.confirm_identity(remote, vm, part, resource)
                    checkpoint['state'] = 'RECOVERED'
                    save_json(record_path, checkpoint)
                except CliError as exc:
                    if exc.missing:
                        raise CollectionError('NOT_CAPTURED: local checkpoint missing and retained command unavailable. Restore the full ZIP; no command submitted.') from exc
                    raise
            else:
                # A durable intent exists before the only PUT for this attempt.
                save_json(record_path, checkpoint)
                self.submit(vm, directory, part, checkpoint)
        while True:
            remote = self.wait_remote(checkpoint['resource'], vm, part)
            save_json(directory / (part['name'] + '.remote.json'), remote)
            state = remote['properties']['instanceView']['executionState']
            exit_code = remote['properties']['instanceView'].get('exitCode')
            if state in FAILURE or (state == 'Succeeded' and type(exit_code) is int and exit_code != 0):
                next_attempt = checkpoint.get('attempt', 0) + 1
                if opts.retry_failed and not self.manifest['recovery_only'] and vm.get('powerState') == 'VM running' and next_attempt < opts.max_attempts:
                    checkpoint.update(attempt=next_attempt, resource=vm['id'] + '/runCommands/' + command_name(self.manifest['run_id'], part, next_attempt), state='INTENT', created_utc=now())
                    save_json(record_path, checkpoint)
                    self.submit(vm, directory, part, checkpoint)
                    continue
                raise CollectionError(f'TERMINAL_FAILED: {state} exit={exit_code}; resource retained. Controlled retry requires --resume --retry-failed.')
            # Preserve failed validation evidence too; no automatic retry of truncation.
            save_json(raw_path, {'identity': identity, 'remote': remote})
            try:
                data = validate_section(remote, part, os_name)
            except (ValueError, TypeError, KeyError) as exc:
                raise CollectionError('INCOMPLETE: malformed guest data.') from exc
            save_json(directory / (part['name'] + '.data.json'), data)
            checkpoint.update(state='COMPLETE', validated_utc=now())
            save_json(record_path, checkpoint)
            return 'COLLECTED'

    def submit(self, vm, directory, part, checkpoint):
        body = directory / (part['name'] + '.request.json')
        save_json(body, {'location': vm['location'], 'properties': {'source': {'script': part['script']}, 'asyncExecution': True, 'timeoutInSeconds': self.opts.guest_timeout}})
        say(f'SUBMIT {vm["name"]} {part["name"]} attempt {checkpoint["attempt"] + 1}')
        # No automatic PUT retry. A timeout, 403 or other uncertain outcome leaves intent.
        azure_cli(['rest', '--method', 'put', '--url', f'https://management.azure.com{checkpoint["resource"]}?api-version={API}', '--body', '@' + str(body)], self.opts.api_timeout)

    def vm(self, vm):
        sid = vm['id'].split('/')[2]
        os_name = vm.get('storageProfile', {}).get('osDisk', {}).get('osType', '')
        row = dict(zip(FIELDS, [sid, vm.get('resourceGroup', ''), vm['name'], vm['id'], os_name, vm.get('powerState', 'Unknown'), '', 0, len(self.parts.get(os_name, [])), '']))
        key = hashlib.sha256(vm['id'].lower().encode()).hexdigest()[:24]
        directory = self.opts.output / 'machines' / key
        directory.mkdir(parents=True, exist_ok=True)
        save_json(directory / 'identity.json', {'tenant': self.opts.tenant, 'vm': vm, 'run_id': self.manifest['run_id']})
        if os_name not in self.parts:
            row.update(status='SKIPPED', note='Unknown guest OS; usage remains unknown.')
            return row
        # Resume/recovery may retrieve already completed commands on a stopped VM.
        if vm.get('powerState') != 'VM running' and not (self.opts.resume or self.manifest['recovery_only']):
            row.update(status='SKIPPED', note='VM not confirmed running; not started by collector.')
            return row
        try:
            for part in self.parts[os_name]:
                self.section(vm, directory, part, os_name)
                row['completed_sections'] += 1
            row.update(status='SUCCESS', note='All sections validated; disk mapping and supportability still require analysis.')
        except Interrupted as exc:
            row.update(status='PENDING', note=str(exc))
        except (CollectionError, OSError, ValueError, KeyError, TypeError) as exc:
            message = str(exc)
            status = next((s for s in ('SKIPPED', 'NOT_CAPTURED', 'TERMINAL_FAILED', 'INCOMPLETE') if message.startswith(s)), 'PENDING')
            row.update(status=status, note=message)
            (directory / 'error.txt').write_text(message, encoding='utf-8')
        save_json(directory / 'status.json', row)
        say(f'{row["status"]} {vm["name"]} {row["completed_sections"]}/{row["total_sections"]}')
        return row


def write_summary(output, rows):
    path = output / 'execution-summary.csv'
    temp = path.with_suffix('.csv.tmp')
    with temp.open('w', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    os.replace(temp, path)


def package(output):
    target = output.with_name(output.name + '.zip')
    temp = target.with_suffix('.zip.tmp')
    with zipfile.ZipFile(temp, 'w', zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(output.rglob('*')):
            if path.is_file() and path.name != 'collector.lock' and not path.name.endswith('.tmp'):
                archive.write(path, Path(output.name) / path.relative_to(output))
    os.replace(temp, target)
    return target


def main(argv=None):
    STOP.clear()
    opts = parse_args(argv)
    parts = load_parts()
    subscriptions = select_subscriptions(opts)
    if opts.output.exists() and not opts.resume:
        raise CollectionError('Output directory already exists. Use --resume with the original scope, or a new --output.')
    if opts.resume and not opts.output.exists():
        raise CollectionError('Resume directory is missing. Restore the full ZIP first, or recover a retained v3 run into a new folder.')
    opts.output.mkdir(parents=True, exist_ok=True)
    with OutputLock(opts.output / 'collector.lock'):
        manifest = initialize_manifest(opts, subscriptions, parts)
        say(f'Lucidity Azure Public Cloud Assessment {VERSION}\nRun ID: {manifest["run_id"]}\nOutput: {opts.output}')
        rows, machines = [], []
        try:
            for account in subscriptions:
                sid = account['id']
                arguments = ['vm', 'list', '-d', '--subscription', sid]
                if opts.resource_group:
                    arguments += ['--resource-group', opts.resource_group]
                try:
                    discovered = read_retry(arguments, opts)
                    save_json(opts.output / ('inventory-' + sid + '.json'), discovered)
                    if opts.machine:
                        discovered = [v for v in discovered if v['name'].lower() == opts.machine.lower()]
                        if not discovered:
                            raise CollectionError('Requested VM was not found in this scope.')
                    machines.extend(discovered)
                except Interrupted:
                    raise
                except (CollectionError, ValueError) as exc:
                    rows.append(dict(zip(FIELDS, [sid, opts.resource_group or '', '', '', '', '', 'DISCOVERY_FAILED', 0, 0, str(exc)])))
            machines = sorted({v['id'].lower(): v for v in machines}.values(), key=lambda v: v['id'].lower())
            if opts.execute and not opts.resume and not manifest['recovery_only']:
                # Plan every discovered section before worker submission, including
                # VMs beyond a pilot limit. PLANNED is proof no PUT was attempted.
                for vm in machines:
                    os_name = vm.get('storageProfile', {}).get('osDisk', {}).get('osType', '')
                    key = hashlib.sha256(vm['id'].lower().encode()).hexdigest()[:24]
                    for part in parts.get(os_name, []):
                        resource = vm['id'] + '/runCommands/' + command_name(manifest['run_id'], part, 0)
                        save_json(opts.output / 'machines' / key / (part['name'] + '.checkpoint.json'),
                                  {'tenant': opts.tenant, 'vm_id': vm['id'].lower(), 'payload_sha256': part['sha256'],
                                   'run_id': manifest['run_id'], 'state': 'PLANNED', 'attempt': 0, 'resource': resource})
            if opts.max_vms:
                machines = machines[:opts.max_vms]
            save_json(opts.output / 'selected-vms.json', machines)
            say(f'Selected {len(machines)} VM(s) across {len(subscriptions)} subscription(s).')
            if opts.audit:
                for vm in machines:
                    row = dict(zip(FIELDS, [vm['id'].split('/')[2], vm['resourceGroup'], vm['name'], vm['id'], vm['storageProfile']['osDisk'].get('osType', ''), vm.get('powerState', 'Unknown'), 'AUDIT', 0, 0, 'Discovery only; Run Command permission and guest readiness not proven.']))
                    rows.append(row)
            else:
                if not opts.yes and not manifest['recovery_only']:
                    say('Guest inventory is read-only. Azure Managed Run Command resources and agent logs are created and retained.')
                    try:
                        confirmation = input('Type YES to continue: ').strip()
                    except (EOFError, KeyboardInterrupt):
                        confirmation = ''
                    if confirmation != 'YES':
                        raise CollectionError('Collection not confirmed. No guest commands submitted.')
                collector = Collector(opts, manifest, parts)
                with concurrent.futures.ThreadPoolExecutor(max_workers=opts.parallel) as pool:
                    futures = [pool.submit(collector.vm, vm) for vm in machines]
                    for future in concurrent.futures.as_completed(futures):
                        rows.append(future.result())
                        write_summary(opts.output, rows)
            return 130 if STOP.is_set() else (2 if any(r['status'] in {'DISCOVERY_FAILED', 'PENDING', 'INCOMPLETE', 'NOT_CAPTURED', 'TERMINAL_FAILED'} for r in rows) else 0)
        finally:
            write_summary(opts.output, rows)
            manifest['last_finished_utc'] = now()
            manifest['interrupted'] = STOP.is_set()
            save_json(opts.output / 'run-manifest.json', manifest)
            say('Package: ' + str(package(opts.output)))


if __name__ == '__main__':
    if sys.version_info < (3, 9):
        sys.exit('Python 3.9 or later is required.')
    signal.signal(signal.SIGINT, lambda *_: STOP.set())
    if hasattr(signal, 'SIGTERM'):
        signal.signal(signal.SIGTERM, lambda *_: STOP.set())
    try:
        sys.exit(main())
    except (CollectionError, OSError, ValueError) as exc:
        print('ERROR: ' + str(exc), file=sys.stderr)
        sys.exit(2)
