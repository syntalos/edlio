# -*- coding: utf-8 -*-
#
# Copyright (C) 2026 Matthias Klumpp <matthias@tenstral.net>
#
# Licensed under the GNU Lesser General Public License Version 3
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Lesser General Public License as published by
# the Free Software Foundation, either version 3 of the license, or
# (at your option) any later version.
#
# This software is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Lesser General Public License for more details.
#
# You should have received a copy of the GNU Lesser General Public License
# along with this software.  If not, see <http://www.gnu.org/licenses/>.

"""Minimal tsync writer, so tests can create files with exactly the content they need."""

import struct
import typing as T
from uuid import UUID
from pathlib import Path

from xxhash import xxh3_64

from edlio.dataio.tsyncfile import (
    TSYNC_MAGIC,
    TSYNC_BLOCK_TERM,
    TSYNC_VERSION_MAJOR,
    TSYNC_VERSION_MINOR,
    TSyncDataType,
    TSyncFileMode,
    TSyncTimeUnit,
)


def _pack_str(s: str) -> bytes:
    data = s.encode('utf-8')
    return struct.pack('<I', len(data)) + data


def write_tsync(
    fname: Path,
    times: T.Sequence[tuple[int, int]],
    *,
    mode: TSyncFileMode = TSyncFileMode.CONTINUOUS,
    units: tuple[TSyncTimeUnit, TSyncTimeUnit] = (
        TSyncTimeUnit.INDEX,
        TSyncTimeUnit.MICROSECONDS,
    ),
    labels: tuple[str, str] = ('frame-no', 'master-time'),
    generator: str = 'edlio-tests',
    collection_id: UUID = UUID(int=0),
    block_size: int = 8,
) -> None:
    """Write a tsync file with 64-bit signed integer times."""
    header = struct.pack('<HH', TSYNC_VERSION_MAJOR, TSYNC_VERSION_MINOR)
    header += struct.pack('<q', 1796523389)
    header += _pack_str(generator) + _pack_str(str(collection_id)) + _pack_str('')
    header += struct.pack('<Hi', mode, block_size)
    for label, unit in zip(labels, units):
        header += _pack_str(label) + struct.pack('<HH', unit, TSyncDataType.INT64)
    # the magic number is not part of the header checksum, but counts for alignment
    header += b'\0' * ((-(8 + len(header))) & 7)

    out = struct.pack('<Q', TSYNC_MAGIC) + header
    out += struct.pack('<QQ', TSYNC_BLOCK_TERM, xxh3_64(header).intdigest())
    for i in range(0, len(times), block_size):
        block = b''.join(struct.pack('<qq', a, b) for a, b in times[i : i + block_size])
        out += block + struct.pack('<QQ', TSYNC_BLOCK_TERM, xxh3_64(block).intdigest())

    fname.write_bytes(out)
