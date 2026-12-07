import gzip
import importlib.util
import io
import stat
import unittest
from pathlib import Path


CHECKER = Path(__file__).resolve().parents[1] / "tools/check-dsu-stock.py"
spec = importlib.util.spec_from_file_location("check_dsu_stock", CHECKER)
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)


def newc(name, content):
    name = name.encode() + b"\0"
    fields = (0, stat.S_IFREG | 0o644, 0, 0, 1, 0, len(content), 0, 0, 0, 0, len(name), 0)
    entry = b"070701" + "".join(f"{field:08x}" for field in fields).encode() + name
    entry = entry.ljust(checker.align(len(entry), 4), b"\0") + content
    return entry.ljust(checker.align(len(entry), 4), b"\0")


class StockDsuTests(unittest.TestCase):
    def test_pinned_hash_and_size_checks(self):
        digest = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        self.assertEqual(checker.verify(io.BytesIO(b"abc"), digest, 3), b"abc")
        with self.assertRaises(ValueError):
            checker.verify(io.BytesIO(b"abx"), digest, 3)
        with self.assertRaises(ValueError):
            checker.verify(io.BytesIO(b"abc"), digest, 4)

    def test_key_inventory_checks_concatenated_archives(self):
        fstab = b"system /system erofs ro logical,first_stage_mount,avb_keys=/avb\n"
        archive = newc("first_stage_ramdisk/fstab.amlogic", fstab) + newc("TRAILER!!!", b"")
        archive = archive.ljust(checker.align(len(archive), 512), b"\0")
        archive += newc("avb/test.avbpubkey", b"sample") + newc("TRAILER!!!", b"")
        result = checker.inspect_ramdisk(gzip.compress(archive), "unused")
        self.assertIn("avb/test.avbpubkey", result["avb_key_files"])
        self.assertIn("avb_keys=/avb", result["fstab_mounts"][0]["fs_mgr_flags"])

    def test_invalid_ramdisk_is_an_error(self):
        with self.assertRaises(ValueError):
            list(checker.cpio_entries(b"unexpected"))

    def test_embedded_kernel_config_reports_missing_option(self):
        embedded = gzip.compress(b"CONFIG_DM_VERITY=y\nCONFIG_DM_VERITY_FEC=y\n")
        config = checker.kernel_config(gzip.compress(b"IKCFG_ST" + embedded + b"IKCFG_ED"))
        self.assertEqual(config["DM_VERITY"], "y")
        self.assertEqual(config["DM_VERITY_FEC"], "y")
        self.assertIsNone(config["F2FS_FS"])

    def test_erofs_signature(self):
        self.assertEqual(checker.image_format(bytes(1024) + bytes.fromhex("e2e1f5e0")), "erofs")
