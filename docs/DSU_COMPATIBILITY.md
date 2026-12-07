# Offline DSU compatibility for jarvis/SNA

These findings describe the earlier offline DSU investigation. A later
supervised USB unlock/root run is recorded in the
[sanitized owner-run summary](../evidence/16202347-owner-run-summary.json).
DSU boot remains untested.

**Build 16202347 meets the AOSP DSU kernel requirements, but manufacturer-authorized
DSU boot on the locked device remains unestablished.** The stock OTA system
image lacks a standalone AVB signature, and neither stock ramdisk contains an
AVB key file for the standard DSU trust path. No separate manufacturer-authorized
DSU package for this build was identified. A vendor-specific trust path and
actual boot acceptance remain unverified.

The target is the 2024 Onn 4K Pro, URO4.260304.092 / 16202347, Android 14,
bootloader 01.01.260304.175641, locked on slot A. The owner reports normal
`gsi_tool status`, F2FS userdata, and about 15 GB free. AOSP recommends
10 GB as a general baseline. Actual allocations depend on the candidate
image and DSU userdata size. No device was contacted. [AOSP DSU requirements](https://source.android.com/docs/core/ota/dynamic-system-updates)

## Verified stock inputs

Downloaded the exact Google-hosted OTA pinned in
[`build-16202347.json`](../firmware/build-16202347.json). Its size is
899,267,233 bytes and SHA-256 is
`522a0a4b365f2e45f3620d1831043e487a4596cea99c5137485dcf352c61ecde`.
Both match the profile. The SHA-256 also matches the existing
[offline evidence](../evidence/firmware-16202347-offline.json).
The existing receipt records a prior OTA certificate check. This run verified
the pinned hash and size.

Extracted all 16 recorded partitions. Every raw SHA-256 matches the offline
evidence, including `boot`, `vendor_boot`, `vbmeta`, `vbmeta_system`,
`system`, `system_ext`, `vendor`, `product`, and `odm`.
The boot image also matches the independently pinned, bundled stock boot image.
Local artifacts and the generated JSON are under `/tmp/onn-dsu-16202347`.

## Findings

| Check | Result |
| --- | --- |
| Stock Android and ABI | Android 14, primary ABI `armeabi-v7a`, vendor SDK and VNDK 34. Vendor build properties enable Virtual A/B. |
| Stock filesystem formats | `system`, `system_ext`, `vendor`, `product`, and `odm` are EROFS. EROFS integrity checks passed on all five. |
| First-stage mounts | Vendor ramdisk fstab configures ext4 `/metadata` for first-stage mount, F2FS `/data`, and logical `/system` with EROFS and ext4 entries. The OTA does not establish the live metadata partition size. |
| Kernel | Embedded config has `CONFIG_BLK_DEV_DM=y`, `CONFIG_DM_VERITY=y`, `CONFIG_DM_VERITY_FEC=y`, `CONFIG_EROFS_FS=y`, and `CONFIG_F2FS_FS=y`. |
| DSU software | The system filesystem contains DynamicSystemInstallationService, `gsid`, and `gsi_tool`. Vendor contains a Gatekeeper HAL. Its handling of DSU user IDs remains untested. |
| Stock AVB | Top-level `vbmeta`, `oem`, and `vbmeta_system` use SHA256_RSA4096 with flags 0. Embedded signatures and referenced hashes and hashtrees verified with `avbtool`. Both child key fingerprints match their parent chain descriptors. |
| Rollback | Top-level index 0. The OEM chain uses location 1 with index 0. The system chain uses location 2 with index 1788220800. The signed system patch descriptor is 2026-09-01. The rollback indexes stored on the device were outside this check. |
| OTA system as DSU | The footer reports algorithm `NONE` and index 0. The stock boot chain authenticates its hashtree through `vbmeta_system`. |
| Locked DSU trust | Fstab specifies `avb_keys=/avb` for system. The CPIO inventory, including both concatenated vendor archives, found no AVB public-key files in the two stock ramdisks. The OTA boot-chain key does not establish standalone DSU trust. |

AOSP's first-stage code uses ramdisk keys for DSU and checks a candidate's
security patch level against the built-in image. A separate candidate would
need an authorized signature, compatible ABI and vendor interfaces, and a
security patch level accepted by the device. The 2026 reference verified DSU
after unlocking different `jarvis2` hardware. That result provides no
evidence of locked DSU acceptance on this firmware.
[AOSP Android 14 first-stage code](https://raw.githubusercontent.com/aosp-mirror/platform_system_core/android-14.0.0_r75/init/first_stage_mount.cpp)
[2026 Windows project](https://github.com/kushmint/onn-4k-pro-2026-unlock-root-windows)
[2024 project](https://github.com/openensemble/onn-4k-pro-unlock-root)

## Reproduce the offline check

Verify the local ZIP before extraction. The abbreviated checker invocation
uses the bundled stock boot gzip as an additional cross-check.

```sh
python3 tools/check-dsu-stock.py --ota /path/to/ota.zip
payload-dumper-go -o /path/to/images /path/to/ota.zip
python3 tools/check-dsu-stock.py \
  --ota /path/to/ota.zip --partition-dir /path/to/images \
  --avbtool /path/to/avbtool.py --lz4 /path/to/lz4
python3 -m unittest discover -s tests
```

This run used payload-dumper-go 1.3.0, LineageOS's Android 14 AVB tool,
and Ubuntu LZ4 and EROFS utilities. Full inspection requires the complete
set of receipt-matched partitions so `avbtool` can follow both chains and
verify the referenced partition data. The JSON distinguishes stock signature
verification from the unresolved manufacturer-authorized DSU assessment.

## Final technical assessment

| Bootloader state | Assessment for 16202347 |
| --- | --- |
| Locked | The DSU service and kernel prerequisites are present. Manufacturer-authorized boot remains unestablished. The extracted OTA images have stock AVB chain coverage, but the OTA system footer lacks a standalone signature and the inspected ramdisks supplied no DSU trust keys. A separate manufacturer-authorized candidate and a confirmed trust path are required. |
| Already legitimately unlocked | Technically plausible as a stock-image rehearsal on a healthy, already-unlocked unit. Android's unlocked state relaxes bootloader enforcement, while DSU still depends on the build's installation and first-stage mount policy, image compatibility, storage, and return path. Even in this state, there is no measured DSU boot or return for 16202347. The prior unlocked upgrade proved ordinary boot and root retention on one unit. |

The Android unlocked-state specification describes platform behavior. Device
support and approval still depend on the manufacturer.
[AOSP Verified Boot device state](https://source.android.com/docs/security/features/verifiedboot/device-state)
[2024 project evidence](https://github.com/openensemble/onn-4k-pro-unlock-root)

| Reference architecture | Applicability to jarvis |
| --- | --- |
| Pin firmware, extract and verify stock images, inspect EROFS and AVB on the host | Directly applicable. The 16202347 OTA and all recorded partition hashes passed offline verification. |
| Temporary logical system and isolated userdata, then return to the original system | The underlying DSU and Virtual A/B infrastructure is present. The rehearsal sequence transfers as a test design. Staging, boot, return, and cleanup are unverified on jarvis. |
| Build and stage a temporary image | Requires an approved jarvis candidate and an exact build, ABI, VNDK and AVB policy match. A shared primary ABI and EROFS format establish only part of compatibility. The reference uses jarvis2 firmware and partition assumptions. |
| Preflight, reconnect, resume and verify | The guard design transfers. A jarvis implementation would need its own identity, slot, stock baseline and temporary-system checks. DSU display, input, storage allocation, metadata capacity, Gatekeeper behavior and recovery remain unverified. |
| Permanent-root phase and boot image target | Outside a stock DSU rehearsal. The reference uses jarvis2 `init_boot`. The jarvis OTA contains `boot` and `vendor_boot` and has no `init_boot` partition. |

[2026 reference project](https://github.com/kushmint/onn-4k-pro-2026-unlock-root-windows)

## Manufacturer support and rehearsal conditions

- **Unlocking.** No public onn/Walmart procedure, unlock token program, or
  documented OEM unlocking support was identified for jarvis/SNA on 16202347.
  Android documents a standard OEM unlocking and fastboot procedure for
  products that expose it, with physical confirmation and a data wipe.
  The community project's fresh-unlock path on this build is experimental.
  [AOSP bootloader unlocking](https://source.android.com/docs/core/architecture/bootloader/locking_unlocking)
  [2024 project](https://github.com/openensemble/onn-4k-pro-unlock-root)
- **Recovery.** Google TV documents normal System Update and factory reset,
  and directs device-specific recovery questions to the manufacturer. The
  product guide identifies a physical Reset button. The community project
  observed factory reset from stock recovery on 15051976. This is evidence
  of a userdata reset, with no demonstrated stock partition repair.
  No public manufacturer-documented full reflash, signed recovery sideload,
  or unbrick procedure for 16202347 was identified. The OTA is verified as
  an update artifact and its acceptance by stock recovery remains untested.
  [Google TV troubleshooting](https://support.google.com/googletv/answer/10070482)
  [Product quick-start guide filed with the FCC](https://fccid.co/fcc/2AYYS-ORPK4VTG)
  [Google TV manufacturer support directory](https://support.google.com/googletv/answer/10408804)
  [Project recovery evidence](RECOVERY.md)
- **Rehearsal.** A supported rehearsal requires a manufacturer-documented
  DSU entry point and a candidate approved for the exact hardware, build
  and existing lock state. For locked testing, its standalone signature must
  match an accepted, non-revoked key with Verified Boot enforcing. For an
  already legitimately unlocked unit, manufacturer support must cover that
  state and the candidate must pass the firmware's normal DSU policy.
  Confirm ARM32 and vendor interface compatibility, acceptable signed patch
  metadata, actual image and userdata headroom, and first-stage metadata
  capacity. Establish the supported return, discard and recovery paths
  before staging. Separate explicit device authorization is still required.
  Success would require a temporary stock DSU boot, return to the original
  build and slot, and verified discard of the temporary system.
  [AOSP DSU requirements](https://source.android.com/docs/core/ota/dynamic-system-updates)

No rehearsal is ready on the current evidence. All device operations stayed
disabled throughout the assessment.

## Stock catalog follow-up

A host-only search of the extracted system, system_ext, vendor and product
configuration found no static setting for an OEM DSU catalog. A string search
of the DSU service APK and installed overlay APKs in those partitions found
Google's standard GSI key-revocation URL in the service resources and no OEM
catalog URL matching the search criteria. The revocation URL is not an image
catalog. These checks cover the shipped configuration and selected APK
resources. Runtime settings and unpublished vendor channels remain outside
the evidence.

The missing input for a supported locked-device rehearsal is an onn-approved
DSU artifact and accompanying instructions for this firmware. A support request
can cite model 100135769, hardware jarvis/SNA, build
URO4.260304.092 / 16202347 and bootloader 01.01.260304.175641. Ask whether there is
a DSU package explicitly supported while locked, and request its official
location, checksum, signing-key fingerprint, and supported return and recovery
procedure. If support confirms no such release for this build, the supported
locked-device investigation can close without a device rehearsal.
[Google TV manufacturer support directory](https://support.google.com/googletv/answer/10408804)
