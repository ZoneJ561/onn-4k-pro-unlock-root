# Wireless debugging on experimental 16202347

This fork adds opt-in, serial-bound Wireless debugging transport to the manual
experimental workflow. It addresses units whose USB drive is available only
while USB debugging is off. The existing firmware, slot, payload, consent,
one-use, readback and uncertain-write guards still apply.

A supervised owner run completed unlock, USB temporary root, an internal
boot_a write with verified readback, and permanent Magisk 30.7 root on one
2024 jarvis/SNA unit running 16202347. Wireless port changes required manual
reconnection and guarded startup restoration. The generalized transport in
this branch has offline regression coverage. Its complete packaged workflow
has no separate hardware run. The original experimental risk notices apply.
[Sanitized owner-run summary](../evidence/16202347-owner-run-summary.json)

## Prepare the connection

1. Enable Android's **Wireless debugging** in Developer options. If USB
   debugging prevents USB host storage from mounting, turn USB debugging off.
2. Select **Pair device with pairing code**. Pair from the host using the
   displayed address and code. Pairing codes are short-lived secrets.
3. Connect to the **IP address & port** on the main Wireless debugging screen.
   The pairing and connection ports have different purposes.
4. Read the hardware serial from that connection with
   `adb -s CONNECTION_ADDRESS shell getprop ro.serialno`. Confirm that it is
   your intended device. Use that value for the local setup option below.
5. Confirm the FAT32 drive is mounted on the Onn and record its UUID locally.
   Retain the existing captures and receipts from any previous attempt.

Network ADB on port 5555 and paired Wireless debugging are separate connection
modes. Pairing can be cleared by a factory reset. A reboot can change the
connection port. Keep the display available throughout the experiment.

## Local setup

Use the manual setup described in [the experimental guide](EXPERIMENTAL_UNLOCK.md),
adding `--wireless-serial SERIAL_FROM_DEVICE`. For example, replace all example
values below with your own locally observed values.

```sh
python3 onn.py setup --target 192.0.2.10:40001 --usb-uuid ABCD-1234 \
  --experimental-16202347 --slot a --wireless-serial SERIAL_FROM_DEVICE \
  --accept-untested-brick-risk --accept-sole-responsibility
python3 onn.py doctor
```

The actual active slot must match the connected device. Setup stores the serial
and address under ignored `work/` and copies the shared transport into the
configured helpers. A helper verifies the serial before issuing device
commands. A connection attempt can run while the device is offline, allowing
the existing reconnect loop to keep waiting.

Follow the original manual workflow's separate acknowledgments for the probe,
unlock, optional root, internal write and verification reboot. Successful root
on one device provides limited evidence for other devices and recovery cases.

## Reconnect after a port change

When the same device returns, read the new connection address on its Wireless
debugging screen. Connect to it and update the existing run.

```sh
adb connect 192.0.2.10:40002
adb -s 192.0.2.10:40002 shell getprop ro.serialno
python3 onn.py set-target --target 192.0.2.10:40002
```

The original serial binding stays in place. Opted-in helpers and the command
wrapper read the saved endpoint for each command. This also supports an
already-running wait loop. A different device's serial causes the requested
device command to fail. The guide's automatic discovery still focuses on
port 5555, so use the manual workflow for paired Wireless debugging.

## Interrupted probes and recovery

The observed owner run needed supervised recovery after connection errors.
Keep the original run and all receipts. The existing `restore-startup --kit`
command can restore its own known candidate after reconnection and confirms
stock startup through a fresh service process. Choose the affected kit,
`read`, `unlock`, or `root`, according to the saved attempt.

A helper's `collect` action can collect the existing USB captures into the
original session using `--execute-device-test --session SESSION_DIRECTORY`.
It validates hashes and refuses to overwrite a different capture. Collection
and restoration have separate receipts. A failed outer command can leave a
missing device/boot binding or an unresolved restoration field even after
these actions succeed. Preserve that evidence for review before proceeding.
This branch does not automate the supervised receipt reconciliation used in
the owner run.

After an uncertain unlock or flash, preserve the device state and inspect the
existing receipt. Writer replay is blocked. If the normal reboot already
occurred, reconnect and use `verify-root` without `--reboot` to inspect the new
boot. Read [the recovery guide](RECOVERY.md) for the applicable stopping rules.

## Privacy

Keep hardware serials, LAN addresses, USB UUIDs, Android IDs, boot IDs, pairing
codes, private keys, full USB traces and raw `work/` receipts local. Publish
only reviewed summaries that describe firmware and measured outcomes.
