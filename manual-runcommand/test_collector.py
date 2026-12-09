"""Offline regression tests: no Azure account, network or guest execution."""
import contextlib
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile
import lucidity_azure_publiccloud_assessment as c

TENANT = '11111111-1111-1111-1111-111111111111'
SID = '22222222-2222-2222-2222-222222222222'


def vm(name='test-vm', os_name='Windows'):
    return {'id': f'/subscriptions/{SID}/resourceGroups/test-rg/providers/Microsoft.Compute/virtualMachines/{name}',
            'resourceGroup': 'test-rg', 'name': name, 'location': 'westeurope',
            'powerState': 'VM running', 'storageProfile': {'osDisk': {'osType': os_name}}}


def content(name):
    return {
        'VOLUME_DETAILS': [{'UniqueId': 'vol1', 'Path': 'C:\\', 'Size': 100, 'SizeRemaining': 40}],
        'DISK_DETAILS': [{'Number': 0, 'UniqueId': 'disk1', 'Size': 100}],
        'PARTITION_DETAILS': [{'DiskNumber': 0, 'PartitionNumber': 1, 'AccessPaths': ['C:\\']}],
        'DEVICE_DETAILS_JSON': {'blockdevices': [{'name': 'sda', 'size': 100}]},
        'OS_VERSION': {'Version': '10.0', 'BuildNumber': '20348'},
    }.get(name, [])


def remote(resource, part, os_name='Windows', state='Succeeded', exit_code=0):
    data = content(part['name'])
    if not part['json']:
        data = 'Filesystem Source Avail Size Used\n/ /dev/sda 40 100 60' if part['name'] == 'FILESYSTEM_UTILIZATION' else ('ID=linux\nVERSION_ID=1' if part['name'] == 'OS_VERSION' else 'data')
    else:
        data = json.dumps(data)
    return {'id': resource, 'properties': {'source': {'script': part['script']}, 'instanceView': {
        'executionState': state, 'exitCode': exit_code, 'error': '',
        'output': f'LUCIDITY_BEGIN_{part["name"]}\n{data}\nLUCIDITY_END_{part["name"]}'}}}


class FakeAzure:
    def __init__(self, parts, machines=None):
        self.parts = [p for v in parts.values() for p in v]
        self.machines = machines or [vm()]
        self.resources = {}
        self.puts = 0
        self.put_error_once = False

    def __call__(self, args, timeout=300):
        if args[:2] == ['account', 'list']:
            return [{'id': SID, 'name': 'Example subscription', 'tenantId': TENANT, 'state': 'Enabled'}]
        if args[:2] == ['vm', 'list']:
            return copy.deepcopy(self.machines)
        resource = args[args.index('--url') + 1].split('https://management.azure.com')[1].split('?')[0]
        if args[args.index('--method') + 1] == 'put':
            self.puts += 1
            body = c.read_json(args[args.index('--body') + 1][1:])
            script = body['properties']['source']['script']
            part = next(p for p in self.parts if p['script'] == script)
            self.resources[resource] = remote(resource, part)
            if self.put_error_once:
                self.put_error_once = False
                raise c.CliError('LOCAL_TIMEOUT after accepted PUT', transient=True)
            return {}
        if resource not in self.resources:
            raise c.CliError('404 ResourceNotFound', missing=True)
        return copy.deepcopy(self.resources[resource])


class CollectorTests(unittest.TestCase):
    def setUp(self):
        c.STOP.clear()
        self.temp = tempfile.TemporaryDirectory()
        self.output = Path(self.temp.name) / 'run'
        self.parts = c.load_parts()
        self.opts = c.parse_args(['--tenant', TENANT, '--subscription', SID, '--execute', '--yes', '--output', str(self.output), '--read-retries', '0', '--wait-timeout', '1', '--poll-seconds', '1'])
        self.output.mkdir()
        self.manifest = {'run_id': 'abcdef0123456789', 'recovery_only': False}
        self.worker = c.Collector(self.opts, self.manifest, self.parts)
        self.part = next(p for p in self.parts['Windows'] if p['name'] == 'VOLUME_DETAILS')
        self.directory = self.output / 'one'
        self.directory.mkdir()

    def tearDown(self):
        self.temp.cleanup()
        c.STOP.clear()

    def test_valid_windows_volume(self):
        self.assertEqual(c.validate_section(remote('/r', self.part), self.part, 'Windows')[0]['Size'], 100)

    def test_invalid_volume_capacity_rejected(self):
        r = remote('/r', self.part)
        r['properties']['instanceView']['output'] = 'LUCIDITY_BEGIN_VOLUME_DETAILS\n[{"Size":10,"SizeRemaining":20,"Path":"C"}]\nLUCIDITY_END_VOLUME_DETAILS'
        with self.assertRaises(c.CollectionError): c.validate_section(r, self.part, 'Windows')

    def test_truncation_rejected(self):
        r = remote('/r', self.part)
        r['properties']['instanceView']['output'] = r['properties']['instanceView']['output'].split('LUCIDITY_END')[0]
        with self.assertRaises(c.CollectionError): c.validate_section(r, self.part, 'Windows')

    def test_duplicate_sentinel_rejected(self):
        r = remote('/r', self.part)
        r['properties']['instanceView']['output'] += 'LUCIDITY_END_VOLUME_DETAILS'
        with self.assertRaises(c.CollectionError): c.validate_section(r, self.part, 'Windows')

    def test_guest_stderr_rejected(self):
        r = remote('/r', self.part)
        r['properties']['instanceView']['error'] = 'permission denied'
        with self.assertRaises(c.CollectionError): c.validate_section(r, self.part, 'Windows')

    def test_empty_required_section_rejected(self):
        r = remote('/r', self.part)
        r['properties']['instanceView']['output'] = 'LUCIDITY_BEGIN_VOLUME_DETAILS [] LUCIDITY_END_VOLUME_DETAILS'
        with self.assertRaises(c.CollectionError): c.validate_section(r, self.part, 'Windows')

    def test_provisioning_success_is_not_guest_success(self):
        r = remote('/r', self.part, state='Running')
        r['properties']['provisioningState'] = 'Succeeded'
        with self.assertRaises(c.CollectionError): c.validate_section(r, self.part, 'Windows')

    def test_missing_exit_code_rejected(self):
        with self.assertRaises(c.CollectionError): c.validate_section(remote('/r', self.part, exit_code=None), self.part, 'Windows')

    def test_linux_capacity_validated(self):
        p = self.parts['Linux'][0]
        self.assertIn('/dev/sda', c.validate_section(remote('/r', p, 'Linux'), p, 'Linux'))
        r = remote('/r', p, 'Linux')
        r['properties']['instanceView']['output'] = 'LUCIDITY_BEGIN_FILESYSTEM_UTILIZATION\nheader\n/ /dev/sda 0 100 110\nLUCIDITY_END_FILESYSTEM_UTILIZATION'
        with self.assertRaises(c.CollectionError): c.validate_section(r, p, 'Linux')

    def test_success_resume_uses_no_azure_calls(self):
        fake = FakeAzure(self.parts)
        with patch.object(c, 'azure_cli', fake): self.worker.section(vm(), self.directory, self.part, 'Windows')
        self.opts.resume = True
        with patch.object(c, 'azure_cli', side_effect=AssertionError('Azure called for saved success')):
            self.assertEqual(self.worker.section(vm(), self.directory, self.part, 'Windows'), 'SAVED')

    def test_raw_rebuilds_lost_completion_marker(self):
        fake = FakeAzure(self.parts)
        with patch.object(c, 'azure_cli', fake): self.worker.section(vm(), self.directory, self.part, 'Windows')
        (self.directory / 'VOLUME_DETAILS.checkpoint.json').unlink()
        self.opts.resume = True
        with patch.object(c, 'azure_cli', side_effect=AssertionError('Azure called')):
            self.worker.section(vm(), self.directory, self.part, 'Windows')
        self.assertEqual(c.read_json(self.directory / 'VOLUME_DETAILS.checkpoint.json')['state'], 'COMPLETE')

    def test_accepted_but_timed_out_put_is_not_resubmitted(self):
        fake = FakeAzure(self.parts)
        fake.put_error_once = True
        with patch.object(c, 'azure_cli', fake):
            with self.assertRaises(c.CliError): self.worker.section(vm(), self.directory, self.part, 'Windows')
            self.opts.resume = True
            self.worker.section(vm(), self.directory, self.part, 'Windows')
        self.assertEqual(fake.puts, 1)

    def test_404_never_resubmits(self):
        fake = FakeAzure(self.parts)
        rid = vm()['id'] + '/runCommands/' + c.command_name(self.manifest['run_id'], self.part, 0)
        c.save_json(self.directory / 'VOLUME_DETAILS.checkpoint.json', {'tenant': TENANT, 'vm_id': vm()['id'].lower(), 'payload_sha256': self.part['sha256'], 'run_id': self.manifest['run_id'], 'state': 'INTENT', 'attempt': 0, 'resource': rid})
        self.opts.resume = True
        with patch.object(c, 'azure_cli', fake):
            with self.assertRaises(c.CollectionError): self.worker.section(vm(), self.directory, self.part, 'Windows')
        self.assertEqual(fake.puts, 0)

    def test_missing_checkpoint_is_retrieved_without_put(self):
        fake = FakeAzure(self.parts)
        rid = vm()['id'] + '/runCommands/' + c.command_name(self.manifest['run_id'], self.part, 0)
        fake.resources[rid] = remote(rid, self.part)
        self.opts.resume = True
        with patch.object(c, 'azure_cli', fake): self.worker.section(vm(), self.directory, self.part, 'Windows')
        self.assertEqual(fake.puts, 0)

    def test_missing_checkpoint_and_missing_remote_never_submits(self):
        fake = FakeAzure(self.parts)
        self.opts.resume = True
        with patch.object(c, 'azure_cli', fake):
            with self.assertRaisesRegex(c.CollectionError, 'NOT_CAPTURED'): self.worker.section(vm(), self.directory, self.part, 'Windows')
        self.assertEqual(fake.puts, 0)

    def test_remote_payload_mismatch_rejected(self):
        fake = FakeAzure(self.parts)
        rid = vm()['id'] + '/runCommands/' + c.command_name(self.manifest['run_id'], self.part, 0)
        fake.resources[rid] = remote(rid, self.part)
        fake.resources[rid]['properties']['source']['script'] = 'different script'
        self.opts.resume = True
        with patch.object(c, 'azure_cli', fake):
            with self.assertRaisesRegex(c.CollectionError, 'payload'): self.worker.section(vm(), self.directory, self.part, 'Windows')
        self.assertEqual(fake.puts, 0)

    def test_terminal_failure_retries_only_with_explicit_switch(self):
        fake = FakeAzure(self.parts)
        rid = vm()['id'] + '/runCommands/' + c.command_name(self.manifest['run_id'], self.part, 0)
        fake.resources[rid] = remote(rid, self.part, state='Failed', exit_code=1)
        self.opts.resume = True
        with patch.object(c, 'azure_cli', fake):
            with self.assertRaisesRegex(c.CollectionError, 'TERMINAL_FAILED'): self.worker.section(vm(), self.directory, self.part, 'Windows')
            self.opts.retry_failed = True
            self.worker.section(vm(), self.directory, self.part, 'Windows')
        self.assertEqual(fake.puts, 1)

    def test_scope_change_blocks_resume(self):
        accounts = [{'id': SID, 'name': 'Example'}]
        c.initialize_manifest(self.opts, accounts, self.parts)
        self.opts.resume = True
        self.opts.machine = 'different'
        with self.assertRaisesRegex(c.CollectionError, 'Scope'): c.initialize_manifest(self.opts, accounts, self.parts)

    def test_running_operation_never_retries(self):
        fake = FakeAzure(self.parts)
        rid = vm()['id'] + '/runCommands/' + c.command_name(self.manifest['run_id'], self.part, 0)
        fake.resources[rid] = remote(rid, self.part, state='Running')
        self.opts.resume = True
        self.opts.retry_failed = True
        with patch.object(c, 'azure_cli', fake):
            with self.assertRaisesRegex(c.CollectionError, 'PENDING'): self.worker.section(vm(), self.directory, self.part, 'Windows')
        self.assertEqual(fake.puts, 0)

    def test_retry_attempt_limit_is_enforced(self):
        fake = FakeAzure(self.parts)
        rid = vm()['id'] + '/runCommands/' + c.command_name(self.manifest['run_id'], self.part, 1)
        fake.resources[rid] = remote(rid, self.part, state='Failed', exit_code=1)
        c.save_json(self.directory / 'VOLUME_DETAILS.checkpoint.json', {'tenant': TENANT, 'vm_id': vm()['id'].lower(), 'payload_sha256': self.part['sha256'], 'run_id': self.manifest['run_id'], 'state': 'INTENT', 'attempt': 1, 'resource': rid})
        self.opts.resume = True
        self.opts.retry_failed = True
        with patch.object(c, 'azure_cli', fake):
            with self.assertRaisesRegex(c.CollectionError, 'TERMINAL_FAILED'): self.worker.section(vm(), self.directory, self.part, 'Windows')
        self.assertEqual(fake.puts, 0)

    def test_stopped_vm_does_not_submit_planned_sections_on_resume(self):
        fake = FakeAzure(self.parts)
        target = vm()
        target['powerState'] = 'VM stopped'
        rid = target['id'] + '/runCommands/' + c.command_name(self.manifest['run_id'], self.part, 0)
        c.save_json(self.directory / 'VOLUME_DETAILS.checkpoint.json', {'tenant': TENANT, 'vm_id': target['id'].lower(), 'payload_sha256': self.part['sha256'], 'run_id': self.manifest['run_id'], 'state': 'PLANNED', 'attempt': 0, 'resource': rid})
        self.opts.resume = True
        with patch.object(c, 'azure_cli', fake):
            with self.assertRaisesRegex(c.CollectionError, 'SKIPPED'): self.worker.section(target, self.directory, self.part, 'Windows')
        self.assertEqual(fake.puts, 0)

    def test_stopped_vm_never_gets_a_controlled_retry_submission(self):
        fake = FakeAzure(self.parts)
        target = vm()
        target['powerState'] = 'VM stopped'
        rid = target['id'] + '/runCommands/' + c.command_name(self.manifest['run_id'], self.part, 0)
        fake.resources[rid] = remote(rid, self.part, state='Failed', exit_code=1)
        self.opts.resume = True
        self.opts.retry_failed = True
        with patch.object(c, 'azure_cli', fake):
            with self.assertRaisesRegex(c.CollectionError, 'TERMINAL_FAILED'): self.worker.section(target, self.directory, self.part, 'Windows')
        self.assertEqual(fake.puts, 0)

    def test_corrupt_cached_raw_is_not_accepted_as_success(self):
        fake = FakeAzure(self.parts)
        with patch.object(c, 'azure_cli', fake): self.worker.section(vm(), self.directory, self.part, 'Windows')
        (self.directory / 'VOLUME_DETAILS.raw.json').write_text('{broken')
        self.opts.resume = True
        with patch.object(c, 'azure_cli', fake):
            self.assertEqual(self.worker.section(vm(), self.directory, self.part, 'Windows'), 'COLLECTED')
        self.assertEqual(fake.puts, 1)

    def test_immutable_payload_change_blocks_resume(self):
        accounts = [{'id': SID, 'name': 'Example'}]
        c.initialize_manifest(self.opts, accounts, self.parts)
        self.opts.resume = True
        self.parts['Windows'][0]['sha256'] = 'different'
        with self.assertRaises(c.CollectionError): c.initialize_manifest(self.opts, accounts, self.parts)

    def test_recover_run_retrieves_and_never_puts(self):
        fake = FakeAzure(self.parts)
        self.manifest['recovery_only'] = True
        rid = vm()['id'] + '/runCommands/' + c.command_name(self.manifest['run_id'], self.part, 0)
        fake.resources[rid] = remote(rid, self.part)
        with patch.object(c, 'azure_cli', fake): self.worker.section(vm(), self.directory, self.part, 'Windows')
        self.assertEqual(fake.puts, 0)

    def test_recover_missing_remote_is_not_cancellation(self):
        fake = FakeAzure(self.parts)
        self.manifest['recovery_only'] = True
        with patch.object(c, 'azure_cli', fake):
            with self.assertRaisesRegex(c.CollectionError, 'NOT_CAPTURED'): self.worker.section(vm(), self.directory, self.part, 'Windows')
        self.assertEqual(fake.puts, 0)

    def test_output_lock_excludes_second_process(self):
        with c.OutputLock(self.output / 'lock'):
            with self.assertRaises(c.CollectionError):
                with c.OutputLock(self.output / 'lock'): pass

    def test_archive_contains_checkpoints_and_no_lock(self):
        c.save_json(self.output / 'checkpoint.json', {'state': 'INTENT'})
        (self.output / 'collector.lock').touch()
        with zipfile.ZipFile(c.package(self.output)) as archive:
            self.assertIn('run/checkpoint.json', archive.namelist())
            self.assertNotIn('run/collector.lock', archive.namelist())

    def test_pilot_then_parallel_resume_completes_remaining_vms(self):
        self.output.rmdir() if not any(self.output.iterdir()) else None
        # Reuse another path: main requires a fresh directory.
        path = Path(self.temp.name) / 'end-to-end'
        fake = FakeAzure(self.parts, [vm('a'), vm('b')])
        args = ['--tenant', TENANT, '--subscription', SID, '--execute', '--yes', '--output', str(path), '--parallel', '2', '--read-retries', '0']
        with patch.object(c, 'azure_cli', fake), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(c.main(args + ['--max-vms', '1']), 0)
            first = fake.puts
            self.assertEqual(c.main(args + ['--resume']), 0)
        self.assertEqual(first, 9)
        self.assertEqual(fake.puts, 18)
        self.assertTrue(path.with_suffix('.zip').exists())

    def test_audit_never_submits(self):
        path = Path(self.temp.name) / 'audit'
        fake = FakeAzure(self.parts)
        with patch.object(c, 'azure_cli', fake), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(c.main(['--tenant', TENANT, '--tenant-wide', '--audit', '--output', str(path)]), 0)
        self.assertEqual(fake.puts, 0)

    def test_subscription_file_rejects_inaccessible_scope(self):
        path = Path(self.temp.name) / 'ids.txt'
        path.write_text('33333333-3333-3333-3333-333333333333\n')
        self.opts.subscription = None
        self.opts.subscription_file = path
        with patch.object(c, 'azure_cli', FakeAzure(self.parts)):
            with self.assertRaises(c.CollectionError): c.select_subscriptions(self.opts)


if __name__ == '__main__':
    unittest.main(verbosity=2)
