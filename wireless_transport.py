"""Opt-in, serial-bound ADB transport for changing Wireless debugging ports."""
import ipaddress
import json
from pathlib import Path
import re
import subprocess


def validate_serial(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9._-]{4,128}', value):
        raise ValueError('Supply the hardware serial reported by ro.serialno')
    if value.lower() in ('unknown', 'null', '0123456789abcdef'):
        raise ValueError('A stable hardware serial is required')
    return value


def call(adb, configuration_path, expected_serial, *args, check=True, timeout=25):
    """Refresh the endpoint while retaining the original hardware binding."""
    validate_serial(expected_serial)
    path = Path(configuration_path)
    config = json.loads(path.read_text())
    if config.get('run_id') != path.parent.name:
        raise RuntimeError('Wireless configuration belongs to a different run')
    if config.get('wireless_serial') != expected_serial:
        raise RuntimeError('Wireless hardware binding changed')
    host, separator, port = config['target'].rpartition(':')
    ipaddress.IPv4Address(host)
    if not separator or not port.isdecimal() or not 1 <= int(port) <= 65535:
        raise ValueError('Invalid Wireless debugging endpoint')
    target = host + ':' + str(int(port))
    if args and args[0] == 'connect':
        # Connection attempts must work before a shell is available. Device
        # commands below always verify the hardware identity first.
        return subprocess.run([str(adb), 'connect', target], capture_output=True,
                              text=True, check=check, timeout=timeout)
    identity_command = [str(adb), '-s', target, 'shell', 'getprop', 'ro.serialno']
    identity = subprocess.run(identity_command, capture_output=True, text=True,
                              timeout=min(timeout, 10))
    if identity.returncode != 0:
        # Existing reconnect loops catch SubprocessError and keep waiting.
        raise subprocess.CalledProcessError(identity.returncode, identity_command,
                                            output=identity.stdout, stderr=identity.stderr)
    if identity.stdout.strip() != expected_serial:
        raise RuntimeError('Wireless hardware serial mismatch; command refused')
    return subprocess.run([str(adb), '-s', target, *args], capture_output=True,
                          text=True, check=check, timeout=timeout)
