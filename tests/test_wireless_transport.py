"""Offline regression checks for paired Wireless debugging endpoint changes."""
import json
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import onn
import onnlib
import wireless_transport as wireless


class WirelessTransportTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.run = Path(self.temporary.name) / '20260101T000000Z-1234abcd'
        self.run.mkdir()
        self.path = self.run / 'configuration.json'
        self.config = {'run_id': self.run.name, 'target': '192.0.2.10:40001',
                       'wireless_serial': 'TESTSERIAL'}
        self.write_config()

    def write_config(self):
        self.path.write_text(json.dumps(self.config))

    def call(self, *args, **kwargs):
        return wireless.call('adb', self.path, 'TESTSERIAL', *args, **kwargs)

    def identity(self, serial='TESTSERIAL', returncode=0):
        return subprocess.CompletedProcess([], returncode, serial + '\n', 'offline' if returncode else '')

    def test_connect_can_run_before_a_shell_exists(self):
        with patch.object(wireless.subprocess, 'run', return_value=self.identity()) as run:
            self.call('connect', '192.0.2.10:39999', check=False, timeout=5)
        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args.args[0], ['adb', 'connect', '192.0.2.10:40001'])
        self.assertFalse(run.call_args.kwargs['check'])

    def test_endpoint_is_refreshed_after_configuration_changes(self):
        with patch.object(wireless.subprocess, 'run', return_value=self.identity()) as run:
            self.call('shell', 'id')
            self.config['target'] = '192.0.2.10:40002'
            self.write_config()
            self.call('shell', 'id')
        self.assertEqual(run.call_args.args[0], ['adb', '-s', '192.0.2.10:40002', 'shell', 'id'])
        self.assertEqual(run.call_count, 4)

    def test_wrong_device_cannot_receive_a_mutating_command(self):
        with patch.object(wireless.subprocess, 'run', return_value=self.identity('OTHERDEVICE')) as run:
            with self.assertRaisesRegex(RuntimeError, 'serial mismatch'):
                self.call('reboot', check=False)
        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args.args[0][-2:], ['getprop', 'ro.serialno'])

    def test_offline_identity_raises_retryable_subprocess_error(self):
        with patch.object(wireless.subprocess, 'run', return_value=self.identity('', 1)) as run:
            with self.assertRaises(subprocess.SubprocessError):
                self.call('shell', 'id', check=False)
        self.assertEqual(run.call_count, 1)

    def test_connection_timeout_remains_retryable(self):
        error = subprocess.TimeoutExpired(['adb'], 5)
        with patch.object(wireless.subprocess, 'run', side_effect=error):
            with self.assertRaises(subprocess.SubprocessError):
                self.call('connect', self.config['target'], check=False, timeout=5)

    def test_changed_binding_is_rejected_without_device_contact(self):
        for field, value in (('wireless_serial', 'OTHERDEVICE'), ('run_id', 'different')):
            with self.subTest(field=field):
                saved = self.config[field]
                self.config[field] = value
                self.write_config()
                with patch.object(wireless.subprocess, 'run') as run:
                    with self.assertRaises(RuntimeError):
                        self.call('shell', 'id')
                    run.assert_not_called()
                self.config[field] = saved

    def test_invalid_endpoint_is_rejected_without_device_contact(self):
        for value in ('example.org:40001', '192.0.2.10:0', '192.0.2.10:65536'):
            self.config['target'] = value
            self.write_config()
            with self.subTest(value=value), patch.object(wireless.subprocess, 'run') as run:
                with self.assertRaises(ValueError):
                    self.call('shell', 'id')
                run.assert_not_called()

    def test_serial_validation_rejects_placeholders_and_control_characters(self):
        for serial in ('unknown', 'null', '0123456789abcdef', 'test\nserial', ''):
            with self.subTest(serial=serial), self.assertRaises(ValueError):
                wireless.validate_serial(serial)


class WirelessSessionTests(unittest.TestCase):
    def test_setup_and_all_configured_entry_points_keep_serial_binding(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            args = SimpleNamespace(target='192.0.2.10:40001', usb_uuid='ABCD-1234',
                                   adb=None, new_run=False, experimental_16202347=True,
                                   slot='a', accept_untested_brick_risk=True,
                                   accept_sole_responsibility=True, wireless_serial='TESTSERIAL')
            with patch.object(onn, 'WORK', work), patch.object(onnlib, 'WORK', work):
                onn.setup(args)
                config, run = onnlib.configuration()
                self.assertEqual(config['wireless_serial'], 'TESTSERIAL')
                device = onnlib.Device(config, run)
                with patch.object(wireless, 'call') as call:
                    device.call('shell', 'id')
                    self.assertEqual(call.call_args.args[2], 'TESTSERIAL')
                for kind in ('read', 'unlock', 'root'):
                    module = onnlib.load_transport(run / kind)
                    plan = module.verify_local()
                    self.assertEqual(plan['wireless_serial'], 'TESTSERIAL')
                    self.assertEqual(onnlib.digest(run / kind / 'wireless_transport.py'),
                                     onnlib.digest(onnlib.ROOT / 'wireless_transport.py'))
                    transport = module.Device(plan, run / kind, {})
                    with patch.object(wireless, 'call') as call:
                        transport.adb('shell', 'id')
                        self.assertEqual(call.call_args.args[2], 'TESTSERIAL')
                onn.set_target(SimpleNamespace(target='192.0.2.10:40002'), config, run)
                self.assertEqual(onnlib.read(run / 'configuration.json')['wireless_serial'], 'TESTSERIAL')
                for kind in ('read', 'unlock', 'root'):
                    onnlib.load_transport(run / kind).verify_local()

    def test_existing_configuration_keeps_legacy_transport(self):
        device = onnlib.Device({'target':'192.0.2.10:5555'}, Path('/fixture'))
        with patch.object(wireless, 'call') as wireless_call, \
                patch.object(onnlib.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, '', '')) as run:
            device.call('shell', 'id')
            wireless_call.assert_not_called()
            self.assertEqual(run.call_args.args[0][-2:], ['shell', 'id'])
