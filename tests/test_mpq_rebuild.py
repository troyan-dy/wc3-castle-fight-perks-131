"""Unit tests for hash-preserving MPQ rebuild and probe-chain invariants."""
from __future__ import annotations

import struct
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import mpq_archive as ma
from project_config import import_wc3mcp_modules


def _build_synthetic_protected_mpq(
    real_files: dict[str, bytes],
    decoy_name: str,
    unknown_name: str,
    unknown_data: bytes,
    *,
    sector_size: int = 16777216,
) -> bytes:
    """Create a synthetic MPQ where decoy_name and unknown_name collide on HASH_OFFSET."""
    hash_size = 64
    prefix = b"HM3W\x00\x00\x00\x00Test Map\x00" + struct.pack("<II", 0, 12)
    prefix = prefix.ljust(512, b"\x00")

    body = bytearray(32)
    blocks: list[tuple[int, int, int, int]] = []
    slots: list[tuple[int, int, int, int, int]] = [
        (ma.M32, ma.M32, 0xFFFF, 0xFFFF, ma.HASH_EMPTY)
    ] * hash_size

    def insert(name: str, data: bytes, *, bogus_encrypted: bool = False) -> None:
        pos = len(body)
        if bogus_encrypted:
            stored = b"\xde\xad\xbe\xef" * 4
            flags = ma.F_EXISTS | ma.F_ENCRYPTED | ma.F_COMPRESS
            fsize = 4096
        else:
            stored, flags = ma._pack_file_sectors(name, data, pos, sector_size, encrypted=False)
            fsize = len(data)
        body.extend(stored)
        bi = len(blocks)
        blocks.append((pos, len(stored), fsize, flags))

        ha = ma.hash_string(name, ma.HASH_A)
        hb = ma.hash_string(name, ma.HASH_B)
        start = ma.hash_string(name, ma.HASH_OFFSET) % hash_size
        for k in range(hash_size):
            idx = (start + k) % hash_size
            if slots[idx][4] == ma.HASH_EMPTY:
                slots[idx] = (ha, hb, 0, 0, bi)
                return
        raise AssertionError("hash table full")

    for nm, data in real_files.items():
        insert(nm, data)
    # Force decoy first, then unknown_name into same probe chain
    insert(decoy_name, b"", bogus_encrypted=True)
    insert(unknown_name, unknown_data)

    hash_pos = len(body)
    body.extend(
        ma.encrypt(
            b"".join(struct.pack("<IIHHI", *s) for s in slots),
            ma.hash_string("(hash table)", ma.HASH_KEY),
        )
    )
    block_pos = len(body)
    body.extend(
        ma.encrypt(
            b"".join(struct.pack("<4I", *b) for b in blocks),
            ma.hash_string("(block table)", ma.HASH_KEY),
        )
    )
    shift = sector_size.bit_length() - 10
    struct.pack_into(
        "<4sIIHHIIII",
        body,
        0,
        b"MPQ\x1a",
        32,
        len(body),
        0,
        shift,
        hash_pos,
        block_pos,
        hash_size,
        len(blocks),
    )
    return prefix + bytes(body)


def _find_colliding_pair(hash_size: int = 64) -> tuple[str, str]:
    buckets: dict[int, str] = {}
    for i in range(1000):
        name = f"war3mapImported\\Probe_{i}.mdx"
        b = ma.hash_string(name, ma.HASH_OFFSET) % hash_size
        if b in buckets:
            return buckets[b], name
        buckets[b] = name
    raise AssertionError("no collision found")


class MpqRebuildTests(unittest.TestCase):
    def test_probe_chain_survives_deleted_decoy_and_sector_change(self) -> None:
        decoy_name, unknown_name = _find_colliding_pair(64)
        unknown_payload = b"MDLX" + b"\x01\x02\x03\x04" * 20000
        raw = _build_synthetic_protected_mpq(
            {"war3map.w3i": b"old-w3i", "war3map.lua": b"old-lua"},
            decoy_name,
            unknown_name,
            unknown_payload,
            sector_size=16777216,
        )
        src = ma.MPQArchive(raw)

        rebuilt_bytes = ma.rebuild_w3x_preserving_unknowns(
            src,
            replacements={"war3map.w3i": b"new-w3i", "war3map.lua": b"new-lua"},
            additions={"war3mapImported\\added.toc": b"added.fdf\r\n"},
            prefix=ma.update_hm3w_title(src.prefix, "Adapted Map"),
            sector_size=65536,
            transform_unknown_span=lambda b: b.replace(b"MDLX", b"MD80", 1),
        )
        rebuilt = ma.MPQArchive(rebuilt_bytes)

        self.assertEqual(rebuilt.sector_size, 65536)
        self.assertEqual(rebuilt.read("war3map.w3i"), b"new-w3i")
        self.assertEqual(rebuilt.read("war3map.lua"), b"new-lua")
        self.assertEqual(rebuilt.read("war3mapImported\\added.toc"), b"added.fdf\r\n")
        # Unknown file must still be reachable past the deleted decoy slot!
        self.assertEqual(rebuilt.read(unknown_name), b"MD80" + unknown_payload[4:])
        self.assertIsNone(rebuilt.read(decoy_name))

        # Verify decoy slot was marked HASH_DELETED (never HASH_EMPTY)
        decoy_start = ma.hash_string(decoy_name, ma.HASH_OFFSET) % len(rebuilt.hashes)
        self.assertEqual(rebuilt.hashes[decoy_start][4], ma.HASH_DELETED)

        # Verify wc3mcp reader opens and reads the rebuilt archive cleanly
        _, Wc3Reader = import_wc3mcp_modules()
        arch = Wc3Reader(rebuilt_bytes)
        self.assertEqual(arch.read("war3map.w3i"), b"new-w3i")
        self.assertEqual(arch.read(unknown_name), b"MD80" + unknown_payload[4:])
        self.assertEqual(arch.read("war3mapImported\\added.toc"), b"added.fdf\r\n")


if __name__ == "__main__":
    unittest.main()
