#!/usr/bin/env python3
"""Verify and inspect local stock firmware for the jarvis DSU investigation."""

import argparse
import gzip
import hashlib
import io
import json
import re
import stat
import struct
import subprocess
import sys
import zlib
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FIRMWARE = ROOT / "firmware"
KERNEL_OPTIONS = ("BLK_DEV_DM", "DM_VERITY", "DM_VERITY_FEC", "F2FS_FS", "EROFS_FS")
SIGNED_METADATA = ("vbmeta", "vbmeta_system", "oem")


def verify(stream, expected_sha256, expected_size=None):
    digest = hashlib.sha256()
    header = stream.read(4096)
    digest.update(header)
    size = len(header)
    while chunk := stream.read(1024 * 1024):
        digest.update(chunk)
        size += len(chunk)
        if expected_size is not None and size > expected_size:
            raise ValueError("artifact exceeds pinned size")
    if digest.hexdigest() != expected_sha256 or (expected_size is not None and size != expected_size):
        raise ValueError("artifact does not match pinned size and SHA-256")
    return header


def align(offset, size):
    return (offset + size - 1) // size * size


def boot_parts(image):
    with image.open("rb") as stream:
        header = stream.read(4096)
        if header[:8] == b"ANDROID!" and struct.unpack_from("<I", header, 40)[0] == 4:
            kernel_size, ramdisk_size = struct.unpack_from("<II", header, 8)
            kernel = stream.read(kernel_size)
            stream.seek(4096 + align(kernel_size, 4096))
        elif header[:8] == b"VNDRBOOT" and struct.unpack_from("<I", header, 8)[0] == 4:
            page, ramdisk_size = struct.unpack_from("<I8xI", header, 12)
            header_size = struct.unpack_from("<I", header, 2096)[0]
            stream.seek(align(header_size, page))
            kernel = None
        else:
            raise ValueError(f"unexpected boot image format: {image}")
        ramdisk = stream.read(ramdisk_size)
        if len(ramdisk) != ramdisk_size:
            raise ValueError(f"truncated ramdisk: {image}")
    return kernel, ramdisk


def kernel_config(kernel):
    if kernel.startswith(b"\x1f\x8b"):
        kernel = gzip.decompress(kernel)
    start = kernel.find(b"IKCFG_ST\x1f\x8b")
    end = kernel.find(b"IKCFG_ED", start + 8)
    if start < 0 or end < 0:
        raise ValueError("embedded kernel configuration not found")
    config = gzip.decompress(kernel[start + 8:end]).decode("ascii")
    return {
        name: next(iter(re.findall(rf"^CONFIG_{name}=(.+)$", config, re.MULTILINE)), None)
        for name in KERNEL_OPTIONS
    }


def cpio_entries(data):
    offset = 0
    while offset < len(data):
        while offset < len(data) and data[offset] == 0:
            offset += 1
        if offset == len(data):
            break
        header = data[offset:offset + 110]
        if len(header) != 110 or header[:6] not in (b"070701", b"070702"):
            raise ValueError("invalid ramdisk CPIO header")
        mode = int(header[14:22], 16)
        size = int(header[54:62], 16)
        name_size = int(header[94:102], 16)
        name_start = offset + 110
        name_end = name_start + name_size
        body = align(name_end, 4)
        if not name_size or data[name_end - 1:name_end] != b"\0" or body + size > len(data):
            raise ValueError("invalid ramdisk CPIO entry")
        name = data[name_start:name_end - 1].decode()
        if name.startswith("./"):
            name = name[2:]
        if name != "TRAILER!!!":
            yield name, mode, data[body:body + size]
        offset = align(body + size, 4)


def inspect_ramdisk(data, lz4):
    if data.startswith(b"\x1f\x8b"):
        data = gzip.decompress(data)
    elif data.startswith((b"\x02\x21\x4c\x18", b"\x04\x22\x4d\x18")):
        data = subprocess.run([lz4, "-dc"], input=data, capture_output=True, check=True).stdout
    keys = {}
    mounts = []
    for name, mode, content in cpio_entries(data):
        if not stat.S_ISREG(mode):
            continue
        if name.startswith(("avb/", "first_stage_ramdisk/avb/")) or name.endswith(".avbpubkey"):
            keys[name] = hashlib.sha256(content).hexdigest()
        if name.startswith("first_stage_ramdisk/fstab."):
            for line in content.decode().splitlines():
                fields = line.split("#", 1)[0].split()
                if len(fields) >= 5 and fields[1] in ("/system", "/metadata", "/data"):
                    mounts.append({"source": fields[0], "mount": fields[1],
                                   "filesystem": fields[2], "fs_mgr_flags": fields[4].split(",")})
    return {"avb_key_files": keys, "fstab_mounts": mounts}


def image_format(header):
    if header[:8] in (b"ANDROID!", b"VNDRBOOT"):
        return header[:8].decode()
    if header[:4] == b"AVB0":
        return "vbmeta"
    if header[1024:1028] == b"\xe2\xe1\xf5\xe0":
        return "erofs"
    if header[1024:1028] == b"\x10\x20\xf5\xf2":
        return "f2fs"
    if header[1080:1082] == b"\x53\xef":
        return "ext-family"
    return "unknown"


def has_avb_footer(image):
    with image.open("rb") as stream:
        stream.seek(-64, io.SEEK_END)
        return stream.read(4) == b"AVBf"


def describe_avb(avbtool, partitions, tree):
    command = [sys.executable, str(avbtool)]
    metadata = {}
    for name in partitions:
        if name not in SIGNED_METADATA and not has_avb_footer(tree / f"{name}.img"):
            continue
        output = subprocess.run(command + ["info_image", "--image", str(tree / f"{name}.img")],
                                capture_output=True, text=True, check=True).stdout
        header, descriptors = output.split("Descriptors:", 1)
        fields = dict(line.split(":", 1) for line in header.splitlines() if ":" in line)
        metadata[name] = {
            "algorithm": fields["Algorithm"].strip(),
            "embedded_key_sha1": (fields.get("Public key (sha1)") or "").strip() or None,
            "rollback_index": int(fields["Rollback Index"]),
            "header_rollback_index_location": int(fields["Rollback Index Location"]),
            "flags": int(fields["Flags"]),
            "security_patch_properties": dict(re.findall(
                r"^ +Prop: (\S+\.security_patch) -> '([^']+)'", descriptors, re.MULTILINE)),
            "chains": [
                {"partition": partition, "rollback_index_location": int(location), "key_sha1": key}
                for partition, location, key in re.findall(
                    r"Chain Partition descriptor:\n +Partition Name: +(\S+)\n"
                    r" +Rollback Index Location: +(\d+)\n +Public key \(sha1\): +(\w+)",
                    descriptors)
            ],
        }

    chains = metadata["vbmeta"]["chains"]
    if {chain["partition"] for chain in chains} != {"oem", "vbmeta_system"}:
        raise ValueError("unexpected stock AVB chain descriptors")
    for chain in chains:
        if chain["key_sha1"] != metadata[chain["partition"]]["embedded_key_sha1"]:
            raise ValueError(f"AVB chain key mismatch: {chain['partition']}")
    if any(metadata[name]["algorithm"] == "NONE" for name in SIGNED_METADATA):
        raise ValueError("expected signed stock vbmeta")
    subprocess.run(command + ["verify_image", "--image", str(tree / "vbmeta.img"),
                              "--follow_chain_partitions"], capture_output=True, text=True, check=True)
    return {
        "metadata": metadata,
        "embedded_signatures_and_descriptors": "verified",
        "chain_key_fingerprints": "matched",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--boot-gzip", type=Path,
                        default=FIRMWARE / "stock-boot-16202347.img.gz")
    parser.add_argument("--ota", type=Path, help="local copy of the pinned OTA ZIP")
    parser.add_argument("--partition-dir", type=Path, help="directory of raw OTA partition images")
    parser.add_argument("--avbtool", type=Path, help="path to Android's avbtool.py for full inspection")
    parser.add_argument("--lz4", default="lz4", help="LZ4 executable for ramdisk inspection")
    args = parser.parse_args()
    if args.avbtool and not args.partition_dir:
        parser.error("--avbtool requires --partition-dir")
    if args.partition_dir is not None and not args.partition_dir.is_dir():
        parser.error("--partition-dir must be an existing directory")

    profile = json.loads((FIRMWARE / "build-16202347.json").read_text())
    evidence = json.loads((ROOT / "evidence/firmware-16202347-offline.json").read_text())
    report = {
        "firmware": profile["fingerprint"],
        "primary_abi": profile["abi"],
        "profile_security_patch": profile["security_patch"],
        "locked_dsu_compatibility": "manufacturer_authorized_candidate_not_established",
    }
    try:
        if args.ota:
            if (evidence["ota_sha256"] != profile["ota_sha256"]
                    or evidence["source_url"] != profile["ota_url"]):
                raise ValueError("OTA pins disagree between profile and evidence")
            with args.ota.open("rb") as stream:
                verify(stream, profile["ota_sha256"], profile["ota_size"])
            report["ota_sha256"] = profile["ota_sha256"]

        with args.boot_gzip.open("rb") as compressed:
            verify(compressed, profile["stock_boot_gzip_sha256"])
            compressed.seek(0)
            with gzip.GzipFile(fileobj=compressed) as boot:
                header = verify(boot, profile["stock_boot_sha256"], profile["stock_boot_size"])
        if header[:8] != b"ANDROID!":
            raise ValueError("expected Android boot image magic")
        kernel_size, ramdisk_size = struct.unpack_from("<II", header, 8)
        report["boot"] = {"status": "verified", "kernel_bytes": kernel_size,
                          "ramdisk_bytes": ramdisk_size,
                          "header_version": struct.unpack_from("<I", header, 40)[0]}

        partitions = {}
        for entry in evidence["extracted_partition_checks"]:
            name = entry["partition"]
            partitions[name] = {"status": "missing"}
            if args.partition_dir is None:
                continue
            path = args.partition_dir / f"{name}.img"
            try:
                with path.open("rb") as image:
                    physical = profile["physical_partition_images"].get(name, {})
                    if physical and physical["sha256"] != entry["sha256"]:
                        raise ValueError("partition pins disagree between profile and evidence")
                    header = verify(image, entry["sha256"], physical.get("size"))
            except FileNotFoundError:
                continue
            except ValueError as exc:
                raise ValueError(f"{path}: {exc}") from exc
            partitions[name] = {"status": "verified", "sha256": entry["sha256"],
                                "format": image_format(header)}
        report["stock_partitions"] = partitions

        if args.avbtool:
            missing = [name for name in partitions if partitions[name]["status"] != "verified"]
            if missing:
                raise ValueError("full inspection requires verified images: " + ", ".join(missing))
            tree = args.partition_dir
            report["avb"] = describe_avb(args.avbtool, partitions, tree)
            kernel, boot_ramdisk = boot_parts(tree / "boot.img")
            _, vendor_ramdisk = boot_parts(tree / "vendor_boot.img")
            config = kernel_config(kernel)
            report["kernel_config"] = config
            report["aosp_dsu_verity_requirements_met"] = all(
                config[name] == "y" for name in ("DM_VERITY", "DM_VERITY_FEC"))
            ramdisks = {"boot": inspect_ramdisk(boot_ramdisk, args.lz4),
                        "vendor_boot": inspect_ramdisk(vendor_ramdisk, args.lz4)}
            report["ramdisks"] = ramdisks
            metadata = report["avb"]["metadata"]
            report["dsu_evidence"] = {
                "system_security_patch": metadata["vbmeta_system"]["security_patch_properties"][
                    "com.android.build.system.security_patch"],
                "ota_system_standalone_signature_present": metadata["system"]["embedded_key_sha1"] is not None,
                "ramdisk_avb_key_files_found": any(item["avb_key_files"] for item in ramdisks.values()),
            }
    except subprocess.CalledProcessError as exc:
        details = exc.stderr.decode(errors="replace") if isinstance(exc.stderr, bytes) else exc.stderr
        print(f"Stock artifact check failed: {details or exc}", file=sys.stderr)
        return 1
    except (OSError, EOFError, ValueError, KeyError, zlib.error, struct.error) as exc:
        print(f"Stock artifact check failed: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
