#!/usr/bin/env python3
"""
Slide Anonymizer — Desktop GUI

Whites out label & macro images and strips identifying metadata from
SVS, NDPI, and MRXS whole-slide images.

Requires: Python 3.8+, tkinter (included with standard Python)
Optional: windnd (pip install windnd) for native drag-and-drop on Windows

No external dependencies (Pillow NOT required).

Copyright (c) 2007-2013 Carnegie Mellon University
Copyright (c) 2011      Google, Inc.
Copyright (c) 2014      Benjamin Gilbert
Copyright (c) 2021      Toby C. Cornish
Copyright (c) 2025      Christopher Woods
All rights reserved.

Licensed under the GNU General Public License v2.
See LICENSE file or https://www.gnu.org/licenses/old-licenses/gpl-2.0.html
"""

from glob import glob
from io import BytesIO, StringIO
import os
import re
import struct
import sys

PROG_DESCRIPTION = '''
Remove identifying information from whole-slide images. Whites out label and
macro images, and optionally strips identifying metadata (timestamps, filenames,
scanner IDs) from SVS and NDPI files.
'''.strip()
PROG_VERSION = '2.1.0'
DEBUG = False


# ═══════════════════════════════════════════════════════════════════════════════
#  Constants
# ═══════════════════════════════════════════════════════════════════════════════

# TIFF types
ASCII = 2
SHORT = 3
LONG = 4
FLOAT = 11
DOUBLE = 12
LONG8 = 16

# TIFF tags
IMAGE_DESCRIPTION = 270
MAKE = 271
MODEL = 272
SOFTWARE = 305
DATETIME = 306
IMAGE_WIDTH = 256
IMAGE_HEIGHT = 257
BITS_PER_SAMPLE = 258
COMPRESSION = 259
STRIP_OFFSETS = 273
SAMPLES_PER_PIXEL = 277
ROWS_PER_STRIP = 278
STRIP_BYTE_COUNTS = 279
NDPI_MAGIC = 65420
NDPI_SOURCELENS = 65421
NDPI_REFERENCE = 65442

# Compression types
COMPRESSION_LZW = 5
COMPRESSION_JPEG_OLD = 6
COMPRESSION_JPEG = 7

# Format headers
LZW_CLEARCODE = b'\x80'
JPEG_SOI = b'\xff\xd8'
UTF8_BOM = b'\xef\xbb\xbf'

# MRXS
MRXS_HIERARCHICAL = 'HIERARCHICAL'
MRXS_NONHIER_ROOT_OFFSET = 41

# SVS metadata fields to strip (contain identifying / PHI-adjacent info).
# ScannerType is intentionally preserved — useful for research studies.
SVS_STRIP_FIELDS = [
    'ScanScope ID',
    'DSR ID',
    'Time',
    'Time Zone',
    'Filename',
    'Date',
]

# NDPI TIFF tags to strip (contain identifying info).
# Make, Model, and Software (scanner type) are intentionally preserved.
NDPI_STRIP_TAGS = [
    DATETIME,          # Scan date/time
    NDPI_REFERENCE,    # Often contains original filename
]


# ═══════════════════════════════════════════════════════════════════════════════
#  White image generation (pure Python — no external dependencies)
# ═══════════════════════════════════════════════════════════════════════════════

# Standard JPEG Huffman tables from JPEG Annex K

dc_luma_bits = bytes([0,1,5,1,1,1,1,1,1,0,0,0,0,0,0,0])
dc_luma_vals = bytes([0,1,2,3,4,5,6,7,8,9,10,11])

dc_chroma_bits = bytes([0,3,1,1,1,1,1,1,1,1,1,0,0,0,0,0])
dc_chroma_vals = bytes([0,1,2,3,4,5,6,7,8,9,10,11])

ac_luma_bits = bytes([0,2,1,3,3,2,4,3,5,5,4,4,0,0,1,0x7d])
ac_luma_vals = bytes([
    0x01,0x02,0x03,0x00,0x04,0x11,0x05,0x12,0x21,0x31,0x41,0x06,0x13,0x51,0x61,
    0x07,0x22,0x71,0x14,0x32,0x81,0x91,0xa1,0x08,0x23,0x42,0xb1,0xc1,0x15,0x52,
    0xd1,0xf0,0x24,0x33,0x62,0x72,0x82,0x09,0x0a,0x16,0x17,0x18,0x19,0x1a,0x25,
    0x26,0x27,0x28,0x29,0x2a,0x34,0x35,0x36,0x37,0x38,0x39,0x3a,0x43,0x44,0x45,
    0x46,0x47,0x48,0x49,0x4a,0x53,0x54,0x55,0x56,0x57,0x58,0x59,0x5a,0x63,0x64,
    0x65,0x66,0x67,0x68,0x69,0x6a,0x73,0x74,0x75,0x76,0x77,0x78,0x79,0x7a,0x83,
    0x84,0x85,0x86,0x87,0x88,0x89,0x8a,0x93,0x94,0x95,0x96,0x97,0x98,0x99,0x9a,
    0xa2,0xa3,0xa4,0xa5,0xa6,0xa7,0xa8,0xa9,0xaa,0xb2,0xb3,0xb4,0xb5,0xb6,0xb7,
    0xb8,0xb9,0xba,0xc2,0xc3,0xc4,0xc5,0xc6,0xc7,0xc8,0xc9,0xca,0xd2,0xd3,0xd4,
    0xd5,0xd6,0xd7,0xd8,0xd9,0xda,0xe1,0xe2,0xe3,0xe4,0xe5,0xe6,0xe7,0xe8,0xe9,
    0xea,0xf1,0xf2,0xf3,0xf4,0xf5,0xf6,0xf7,0xf8,0xf9,0xfa,
])

ac_chroma_bits = bytes([0,2,1,2,4,4,3,4,7,5,4,4,0,1,2,0x77])
ac_chroma_vals = bytes([
    0x00,0x01,0x02,0x03,0x11,0x04,0x05,0x21,0x31,0x06,0x12,0x41,0x51,0x07,0x61,
    0x71,0x13,0x22,0x32,0x81,0x08,0x14,0x42,0x91,0xa1,0xb1,0xc1,0x09,0x23,0x33,
    0x52,0xf0,0x15,0x62,0x72,0xd1,0x0a,0x16,0x24,0x34,0xe1,0x25,0xf1,0x17,0x18,
    0x19,0x1a,0x26,0x27,0x28,0x29,0x2a,0x35,0x36,0x37,0x38,0x39,0x3a,0x43,0x44,
    0x45,0x46,0x47,0x48,0x49,0x4a,0x53,0x54,0x55,0x56,0x57,0x58,0x59,0x5a,0x63,
    0x64,0x65,0x66,0x67,0x68,0x69,0x6a,0x73,0x74,0x75,0x76,0x77,0x78,0x79,0x7a,
    0x82,0x83,0x84,0x85,0x86,0x87,0x88,0x89,0x8a,0x92,0x93,0x94,0x95,0x96,0x97,
    0x98,0x99,0x9a,0xa2,0xa3,0xa4,0xa5,0xa6,0xa7,0xa8,0xa9,0xaa,0xb2,0xb3,0xb4,
    0xb5,0xb6,0xb7,0xb8,0xb9,0xba,0xc2,0xc3,0xc4,0xc5,0xc6,0xc7,0xc8,0xc9,0xca,
    0xd2,0xd3,0xd4,0xd5,0xd6,0xd7,0xd8,0xd9,0xda,0xe2,0xe3,0xe4,0xe5,0xe6,0xe7,
    0xe8,0xe9,0xea,0xf2,0xf3,0xf4,0xf5,0xf6,0xf7,0xf8,0xf9,0xfa,
])


def _build_huffman_codes(bits, vals):
    """Build {symbol: (code, length)} from JPEG-style bits/vals tables."""
    codes = {}
    code = 0
    vi = 0
    for length in range(1, 17):
        count = bits[length - 1]
        for _ in range(count):
            codes[vals[vi]] = (code, length)
            vi += 1
            code += 1
        code <<= 1
    return codes


# Pre-built Huffman code tables
DC_LUMA_CODES = _build_huffman_codes(dc_luma_bits, dc_luma_vals)
DC_CHROMA_CODES = _build_huffman_codes(dc_chroma_bits, dc_chroma_vals)
AC_LUMA_CODES = _build_huffman_codes(ac_luma_bits, ac_luma_vals)
AC_CHROMA_CODES = _build_huffman_codes(ac_chroma_bits, ac_chroma_vals)


def _make_white_jpeg_raw(width, height):
    """
    Generate a minimal white JPEG image (pure Python, no dependencies).

    White in YCbCr: Y=255, Cb=128, Cr=128.
    After JPEG level-shift (-128): Y=127, Cb=0, Cr=0.
    8×8 DCT of constant block: DC = value × 8, all AC = 0.
    So Y DC = 1016, Cb DC = 0, Cr DC = 0.
    """

    class BitWriter:
        """MSB-first bit writer with JPEG byte stuffing (0xFF → 0xFF 0x00)."""
        def __init__(self):
            self.data = bytearray()
            self.byte = 0
            self.bits_left = 8

        def write_bits(self, value, length):
            for i in range(length - 1, -1, -1):
                bit = (value >> i) & 1
                self.byte = (self.byte << 1) | bit
                self.bits_left -= 1
                if self.bits_left == 0:
                    self.data.append(self.byte)
                    if self.byte == 0xFF:
                        self.data.append(0x00)  # byte stuffing
                    self.byte = 0
                    self.bits_left = 8

        def flush(self):
            if self.bits_left < 8:
                self.byte <<= self.bits_left
                self.data.append(self.byte)
                if self.byte == 0xFF:
                    self.data.append(0x00)
                self.byte = 0
                self.bits_left = 8

    def encode_dc(value, huff_codes):
        """Encode a DC coefficient: category + additional bits."""
        if value == 0:
            category = 0
        else:
            category = value.bit_length() if value > 0 else (-value).bit_length()
        code, code_len = huff_codes[category]
        bits = [(code, code_len)]
        if category > 0:
            if value > 0:
                bits.append((value, category))
            else:
                bits.append((value + (1 << category) - 1, category))
        return bits

    def encode_block_dc_only(dc_value, dc_codes):
        """Encode a block with only a DC coefficient (all AC = 0)."""
        bits = encode_dc(dc_value, dc_codes)
        # EOB (end of block) = AC code for (0, 0) = symbol 0x00
        eob_code, eob_len = AC_LUMA_CODES[0x00]
        bits.append((eob_code, eob_len))
        return bits

    def encode_block_dc_only_chroma(dc_value, dc_codes):
        bits = encode_dc(dc_value, dc_codes)
        eob_code, eob_len = AC_CHROMA_CODES[0x00]
        bits.append((eob_code, eob_len))
        return bits

    # Standard quantization tables (JPEG Annex K quality ~75)
    luma_qt = bytes([
        16,11,10,16,24,40,51,61, 12,12,14,19,26,58,60,55,
        14,13,16,24,40,57,69,56, 14,17,22,29,51,87,80,62,
        18,22,37,56,68,109,103,77, 24,35,55,64,81,104,113,92,
        49,64,78,87,103,121,120,101, 72,92,95,98,112,100,103,99,
    ])
    chroma_qt = bytes([
        17,18,24,47,99,99,99,99, 18,21,26,66,99,99,99,99,
        24,26,56,99,99,99,99,99, 47,66,99,99,99,99,99,99,
        99,99,99,99,99,99,99,99, 99,99,99,99,99,99,99,99,
        99,99,99,99,99,99,99,99, 99,99,99,99,99,99,99,99,
    ])

    blocks_h = (width + 7) // 8
    blocks_v = (height + 7) // 8

    # For a uniform white image, every block has the same DC.
    # Y DC = 1016 / Q[0] (quantized). Cb/Cr DC = 0 / Q[0] = 0.
    y_dc_quantized = round(1016 / luma_qt[0])   # 1016/16 = 63 (with default qt)
    cb_dc_quantized = round(0 / chroma_qt[0])    # 0
    cr_dc_quantized = round(0 / chroma_qt[0])    # 0

    writer = BitWriter()

    prev_y_dc = 0
    prev_cb_dc = 0
    prev_cr_dc = 0

    for _row in range(blocks_v):
        for _col in range(blocks_h):
            # Y block
            y_diff = y_dc_quantized - prev_y_dc
            prev_y_dc = y_dc_quantized
            for code, length in encode_block_dc_only(y_diff, DC_LUMA_CODES):
                writer.write_bits(code, length)

            # Cb block
            cb_diff = cb_dc_quantized - prev_cb_dc
            prev_cb_dc = cb_dc_quantized
            for code, length in encode_block_dc_only_chroma(cb_diff, DC_CHROMA_CODES):
                writer.write_bits(code, length)

            # Cr block
            cr_diff = cr_dc_quantized - prev_cr_dc
            prev_cr_dc = cr_dc_quantized
            for code, length in encode_block_dc_only_chroma(cr_diff, DC_CHROMA_CODES):
                writer.write_bits(code, length)

    writer.flush()
    scan_data = bytes(writer.data)

    # ── Assemble JPEG file ──────────────────────────────────────────────
    out = bytearray()

    # SOI
    out += b'\xff\xd8'

    # APP0 (JFIF)
    app0_payload = b'JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00'
    out += b'\xff\xe0' + struct.pack('>H', len(app0_payload) + 2) + app0_payload

    # DQT — luma (table 0)
    out += b'\xff\xdb' + struct.pack('>H', 67) + b'\x00' + luma_qt
    # DQT — chroma (table 1)
    out += b'\xff\xdb' + struct.pack('>H', 67) + b'\x01' + chroma_qt

    # SOF0 (baseline, 3 components, 1×1 subsampling)
    sof_payload = struct.pack('>BHH', 8, height, width)  # precision, height, width
    sof_payload += b'\x03'  # 3 components
    sof_payload += b'\x01\x11\x00'  # Y:  id=1, sampling=1×1, qt=0
    sof_payload += b'\x02\x11\x01'  # Cb: id=2, sampling=1×1, qt=1
    sof_payload += b'\x03\x11\x01'  # Cr: id=3, sampling=1×1, qt=1
    out += b'\xff\xc0' + struct.pack('>H', len(sof_payload) + 2) + sof_payload

    # DHT — 4 separate markers
    def make_dht(cls_id, bits_table, vals_table):
        payload = bytes([cls_id]) + bits_table + vals_table
        return b'\xff\xc4' + struct.pack('>H', len(payload) + 2) + payload

    out += make_dht(0x00, dc_luma_bits, dc_luma_vals)
    out += make_dht(0x10, ac_luma_bits, ac_luma_vals)
    out += make_dht(0x01, dc_chroma_bits, dc_chroma_vals)
    out += make_dht(0x11, ac_chroma_bits, ac_chroma_vals)

    # SOS
    sos_payload = b'\x03'  # 3 components
    sos_payload += b'\x01\x00'  # Y:  DC table 0, AC table 0
    sos_payload += b'\x02\x11'  # Cb: DC table 1, AC table 1
    sos_payload += b'\x03\x11'  # Cr: DC table 1, AC table 1
    sos_payload += b'\x00\x3f\x00'  # Ss=0, Se=63, Ah=0, Al=0
    out += b'\xff\xda' + struct.pack('>H', len(sos_payload) + 2) + sos_payload

    out += scan_data

    # EOI
    out += b'\xff\xd9'

    return bytes(out)


def _make_white_lzw_raw(width, height, samples_per_pixel=3):
    """
    Generate TIFF LZW-compressed white pixel data (pure Python).
    Uses MSB-first bit packing per the TIFF spec.
    """
    row_bytes = width * samples_per_pixel
    total_bytes = row_bytes * height

    CLEAR_CODE = 256
    EOI_CODE = 257
    FIRST_CODE = 258

    class LZWBitWriter:
        def __init__(self):
            self.data = bytearray()
            self.buffer = 0
            self.bits_in_buffer = 0

        def write_code(self, code, code_size):
            self.buffer = (self.buffer << code_size) | code
            self.bits_in_buffer += code_size
            while self.bits_in_buffer >= 8:
                self.bits_in_buffer -= 8
                self.data.append((self.buffer >> self.bits_in_buffer) & 0xFF)

        def flush(self):
            if self.bits_in_buffer > 0:
                self.data.append((self.buffer << (8 - self.bits_in_buffer)) & 0xFF)
                self.bits_in_buffer = 0

    writer = LZWBitWriter()

    code_size = 9
    next_code = FIRST_CODE

    writer.write_code(CLEAR_CODE, code_size)

    # For all-0xFF data: emit initial 0xFF literal, then build run codes
    writer.write_code(0xFF, code_size)

    bytes_encoded = 1
    run_start_code = 0xFF

    while bytes_encoded < total_bytes:
        # run_start_code + 0xFF is known in the table as next_code - 1
        # (or the last assigned code). For the optimized all-same-byte case:

        if next_code > (1 << code_size) - 1:
            code_size += 1

        if next_code >= 4094:
            writer.write_code(CLEAR_CODE, code_size)
            code_size = 9
            next_code = FIRST_CODE
            writer.write_code(0xFF, code_size)
            bytes_encoded += 1
            run_start_code = 0xFF
            continue

        # The new table entry represents run_start_code + 0xFF
        current_entry_code = next_code
        run_length = next_code - FIRST_CODE + 2
        bytes_can_encode = min(run_length, total_bytes - bytes_encoded)

        if bytes_can_encode == run_length:
            writer.write_code(run_start_code, code_size)
            run_start_code = current_entry_code
            next_code += 1
            bytes_encoded += bytes_can_encode
        else:
            # Can't use the full new run; find the right existing code
            # For remaining bytes, emit the longest matching run
            remaining = total_bytes - bytes_encoded
            # Binary search for the right code
            best_code = 0xFF
            best_len = 1
            for c in range(FIRST_CODE, next_code):
                c_len = c - FIRST_CODE + 2
                if c_len <= remaining and c_len > best_len:
                    best_code = c
                    best_len = c_len
            writer.write_code(best_code, code_size)
            bytes_encoded += best_len
            # Don't add to table if we're about to finish
            if bytes_encoded < total_bytes:
                if next_code <= (1 << code_size) - 1:
                    pass
                else:
                    code_size += 1
                next_code += 1
                run_start_code = 0xFF

    if next_code > (1 << code_size) - 1:
        code_size += 1
    writer.write_code(EOI_CODE, code_size)
    writer.flush()

    return bytes(writer.data)


def _pad_jpeg_to_size(jpeg_data, target_size):
    """Pad a JPEG to exactly target_size bytes using COM marker segments."""
    if len(jpeg_data) >= target_size:
        return jpeg_data[:target_size]

    if jpeg_data[-2:] == b'\xff\xd9':
        body = jpeg_data[:-2]
        eoi = b'\xff\xd9'
    else:
        body = jpeg_data
        eoi = b''

    needed = target_size - len(jpeg_data)
    chunks = []

    while needed > 0:
        if needed < 4:
            eoi += b'\x00' * needed
            needed = 0
        else:
            max_payload = min(needed - 4, 65533)
            length_field = max_payload + 2
            chunks.append(b'\xff\xfe')
            chunks.append(struct.pack('>H', length_field))
            chunks.append(b'\x00' * max_payload)
            needed -= (4 + max_payload)

    result = body + b''.join(chunks) + eoi
    assert len(result) == target_size, f'Pad error: {len(result)} != {target_size}'
    return result


def _get_jpeg_dimensions(data):
    """Parse JPEG markers to find SOF and extract width/height."""
    try:
        if data[0:2] != b'\xff\xd8':
            return (0, 0)
        i = 2
        while i < len(data) - 1:
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                          0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                if i + 9 <= len(data):
                    height = (data[i + 5] << 8) | data[i + 6]
                    width = (data[i + 7] << 8) | data[i + 8]
                    return (width, height)
                return (0, 0)
            elif marker == 0xD9:
                return (0, 0)
            elif marker == 0x00 or (0xD0 <= marker <= 0xD7):
                i += 2
            else:
                if i + 3 < len(data):
                    seg_len = (data[i + 2] << 8) | data[i + 3]
                    i += 2 + seg_len
                else:
                    return (0, 0)
    except (IndexError, TypeError):
        pass
    return (0, 0)


def _make_white_jpeg_strip(width, height, target_size):
    """Generate a white JPEG padded to exactly target_size bytes."""
    jpeg_data = _make_white_jpeg_raw(width, height)
    if len(jpeg_data) > target_size:
        return None
    return _pad_jpeg_to_size(jpeg_data, target_size)


def _make_white_lzw_strip(width, height, bps, spp, target_size):
    """Generate LZW-compressed white strip padded to target_size bytes."""
    lzw_data = _make_white_lzw_raw(width, height, spp)
    if len(lzw_data) > target_size:
        if DEBUG:
            print(f'    LZW data ({len(lzw_data)}) > target ({target_size})')
        return None
    return lzw_data + b'\x00' * (target_size - len(lzw_data))


# ═══════════════════════════════════════════════════════════════════════════════
#  TIFF parsing and manipulation
# ═══════════════════════════════════════════════════════════════════════════════

class UnrecognizedFile(Exception):
    pass


class TiffFile(object):
    def __init__(self, path):
        self._fh = open(path, 'r+b')

        endian = self._fh.read(2)
        if endian == b'II':
            self._fmt_prefix = '<'
        elif endian == b'MM':
            self._fmt_prefix = '>'
        else:
            raise UnrecognizedFile

        version = struct.unpack(self._fmt_prefix + 'H', self._fh.read(2))[0]
        self._bigtiff = False
        self._ndpi = False

        if version == 42:
            pass
        elif version == 43:
            self._bigtiff = True
            magic2, reserved = struct.unpack(self._fmt_prefix + 'HH', self._fh.read(4))
            if magic2 != 8 or reserved != 0:
                raise UnrecognizedFile
        else:
            raise UnrecognizedFile

        self.directories = []
        while True:
            in_pointer_offset = self._fh.tell()
            directory_offset = self.read_fmt('D')
            if directory_offset == 0:
                break
            self._fh.seek(directory_offset)
            directory = TiffDirectory(self, len(self.directories),
                                      in_pointer_offset)
            if not self.directories and not self._bigtiff:
                if NDPI_MAGIC in directory.entries:
                    if DEBUG:
                        print('Enabling NDPI mode.')
                    self._ndpi = True
            self.directories.append(directory)
        if not self.directories:
            raise IOError('No directories')

    def __enter__(self):
        return self

    def __exit__(self, type, value, traceback):
        self._fh.close()

    def _convert_format(self, fmt):
        if self._bigtiff:
            fmt = fmt.translate(str.maketrans('yYzZD', 'qQqQQ'))
        elif self._ndpi:
            fmt = fmt.translate(str.maketrans('yYzZD', 'hHiIQ'))
        else:
            fmt = fmt.translate(str.maketrans('yYzZD', 'hHiII'))
        return self._fmt_prefix + fmt

    def fmt_size(self, fmt):
        return struct.calcsize(self._convert_format(fmt))

    def near_pointer(self, base, offset):
        if self._ndpi and offset < base:
            seg_size = 1 << 32
            offset += ((base - offset) // seg_size) * seg_size
        return offset

    def read_fmt(self, fmt, force_list=False):
        fmt = self._convert_format(fmt)
        vals = struct.unpack(fmt, self._fh.read(struct.calcsize(fmt)))
        if len(vals) == 1 and not force_list:
            return vals[0]
        else:
            return vals

    def write_fmt(self, fmt, *args):
        fmt = self._convert_format(fmt)
        self._fh.write(struct.pack(fmt, *args))


class TiffDirectory(object):
    def __init__(self, tf, number, in_pointer_offset):
        self.entries = {}
        count = tf.read_fmt('Y')
        for _ in range(count):
            entry = TiffEntry(tf)
            self.entries[entry.tag] = entry
        self._in_pointer_offset = in_pointer_offset
        self._out_pointer_offset = tf._fh.tell()
        self._number = number
        self._tf = tf

    def _read_tag_int(self, tag):
        """Read a single integer value from a tag."""
        try:
            v = self.entries[tag].value()
            if isinstance(v, (list, tuple)):
                return int(v[0])
            return int(v)
        except (KeyError, IndexError):
            return 0

    def whiteout(self):
        """
        Replace strip data with solid white, handling JPEG and LZW
        compression. Each strip is replaced individually.
        """
        try:
            offsets = self.entries[STRIP_OFFSETS].value()
            lengths = self.entries[STRIP_BYTE_COUNTS].value()
        except KeyError:
            raise IOError('Directory is not stripped -- cannot white out')

        if not isinstance(offsets, (list, tuple)):
            offsets = [offsets]
        if not isinstance(lengths, (list, tuple)):
            lengths = [lengths]

        saved_pos = self._tf._fh.tell()

        img_width = self._read_tag_int(IMAGE_WIDTH)
        img_height = self._read_tag_int(IMAGE_HEIGHT)
        rows_per_strip = self._read_tag_int(ROWS_PER_STRIP)
        compression = self._read_tag_int(COMPRESSION)
        spp = self._read_tag_int(SAMPLES_PER_PIXEL) or 3

        if rows_per_strip == 0:
            rows_per_strip = img_height

        is_jpeg = compression in (COMPRESSION_JPEG, COMPRESSION_JPEG_OLD)
        is_lzw = (compression == COMPRESSION_LZW)

        # Single-strip JPEG (NDPI label): read dims from JPEG SOF marker
        if len(offsets) == 1 and is_jpeg:
            real_offset = self._tf.near_pointer(self._out_pointer_offset, offsets[0])
            strip_len = lengths[0]

            self._tf._fh.seek(real_offset)
            header_size = min(strip_len, 65536)
            jpeg_header = self._tf._fh.read(header_size)

            jpeg_w, jpeg_h = _get_jpeg_dimensions(jpeg_header)
            if jpeg_w > 0 and jpeg_h > 0:
                w, h = jpeg_w, jpeg_h
            else:
                w, h = img_width, img_height

            if w > 0 and h > 0:
                replacement = _make_white_jpeg_strip(w, h, strip_len)
            else:
                replacement = None

            self._tf._fh.seek(real_offset)
            if replacement and len(replacement) == strip_len:
                self._tf._fh.write(replacement)
            else:
                self._tf._fh.write(b'\xff' * strip_len)

            self._tf._fh.seek(saved_pos)
            return

        # Multi-strip path (SVS label/macro)
        remaining_rows = img_height if img_height > 0 else rows_per_strip * len(offsets)

        for offset_val, length_val in zip(offsets, lengths):
            real_offset = self._tf.near_pointer(self._out_pointer_offset, offset_val)
            strip_len = length_val
            strip_rows = min(rows_per_strip, remaining_rows) if remaining_rows > 0 else rows_per_strip
            remaining_rows -= strip_rows

            w = img_width if img_width > 0 else 1
            h = strip_rows if strip_rows > 0 else 1

            replacement = None
            if is_jpeg:
                replacement = _make_white_jpeg_strip(w, h, strip_len)
            elif is_lzw:
                replacement = _make_white_lzw_strip(w, h, 8, spp, strip_len)

            self._tf._fh.seek(real_offset)
            if replacement and len(replacement) == strip_len:
                self._tf._fh.write(replacement)
            else:
                self._tf._fh.write(b'\xff' * strip_len)

            if DEBUG:
                tag = 'OK' if (replacement and len(replacement) == strip_len) else 'FALLBACK'
                print(f'  Strip {w}x{h} len={strip_len}: {tag}')

        self._tf._fh.seek(saved_pos)

    def delete_entry(self, tag):
        if tag in self.entries:
            del self.entries[tag]


class TiffEntry(object):
    def __init__(self, tf):
        self.start = tf._fh.tell()
        self.tag, self.type, self.count, self.value_offset = tf.read_fmt('HHZZ')
        self._tf = tf

    def _seek_to_value(self):
        """Seek the file handle to the start of this entry's value data."""
        fmt = '%d%s' % (self.count, 'c' if self.type == ASCII else 'I')
        length = self._tf.fmt_size(fmt)
        if length <= self._tf.fmt_size('Z'):
            self._tf._fh.seek(self.start + self._tf.fmt_size('HHZ'))
        else:
            self._tf._fh.seek(self._tf.near_pointer(self.start, self.value_offset))

    def value(self):
        if self.type == ASCII:
            item_fmt = 'c'
        elif self.type == SHORT:
            item_fmt = 'H'
        elif self.type == LONG:
            item_fmt = 'I'
        elif self.type == LONG8:
            item_fmt = 'Q'
        elif self.type == FLOAT:
            item_fmt = 'f'
        elif self.type == DOUBLE:
            item_fmt = 'd'
        else:
            raise ValueError('Unsupported type')

        fmt = '%d%s' % (self.count, item_fmt)
        length = self._tf.fmt_size(fmt)
        if length <= self._tf.fmt_size('Z'):
            self._tf._fh.seek(self.start + self._tf.fmt_size('HHZ'))
        else:
            self._tf._fh.seek(self._tf.near_pointer(self.start, self.value_offset))
        items = self._tf.read_fmt(fmt, force_list=True)
        if self.type == ASCII:
            if items and items[-1] != b'\x00':
                raise ValueError('String not null-terminated')
            return b''.join(items[:-1]).decode('utf-8') if items else ''
        else:
            return items

    def write_ascii_inplace(self, new_string):
        """
        Overwrite this ASCII tag's value in-place.
        new_string must encode to <= (self.count - 1) bytes (null terminator).
        Pads with spaces if shorter.
        """
        if self.type != ASCII:
            raise ValueError('Not an ASCII tag')
        max_len = self.count - 1  # reserve 1 byte for null terminator
        encoded = new_string.encode('utf-8')
        if len(encoded) > max_len:
            encoded = encoded[:max_len]
        padded = encoded + b' ' * (max_len - len(encoded)) + b'\x00'
        assert len(padded) == self.count
        self._seek_to_value()
        self._tf._fh.write(padded)


# ═══════════════════════════════════════════════════════════════════════════════
#  MRXS support
# ═══════════════════════════════════════════════════════════════════════════════

class MrxsFile(object):
    def __init__(self, filename):
        dirname, ext = os.path.splitext(filename)
        if ext != '.mrxs':
            raise UnrecognizedFile

        self._slidedatfile = os.path.join(dirname, 'Slidedat.ini')
        self._dat = RawConfigParser()
        self._dat.optionxform = str
        try:
            with open(self._slidedatfile, 'rb') as fh:
                self._have_bom = (fh.read(len(UTF8_BOM)) == UTF8_BOM)
                if not self._have_bom:
                    fh.seek(0)
                self._dat.read_file(fh)
        except IOError:
            raise UnrecognizedFile

        self._indexfile = os.path.join(dirname,
                self._dat.get(MRXS_HIERARCHICAL, 'INDEXFILE'))
        self._datafiles = [os.path.join(dirname,
                self._dat.get('DATAFILE', 'FILE_%d' % i))
                for i in range(self._dat.getint('DATAFILE', 'FILE_COUNT'))]
        self._make_levels()

    def _make_levels(self):
        self._levels = {}
        self._level_list = []
        layer_count = self._dat.getint(MRXS_HIERARCHICAL, 'NONHIER_COUNT')
        for layer_id in range(layer_count):
            level_count = self._dat.getint(MRXS_HIERARCHICAL,
                                           f'NONHIER_{layer_id}_COUNT')
            for level_id in range(level_count):
                level = MrxsNonHierLevel(self._dat, layer_id, level_id,
                                         len(self._level_list))
                self._levels[(level.layer_name, level.name)] = level
                self._level_list.append(level)

    @classmethod
    def _read_int32(cls, f):
        buf = f.read(4)
        if len(buf) != 4:
            raise IOError('Short read')
        return struct.unpack('<i', buf)[0]

    @classmethod
    def _assert_int32(cls, f, value):
        v = cls._read_int32(f)
        if v != value:
            raise ValueError('%d != %d' % (v, value))

    def _get_data_location(self, record):
        with open(self._indexfile, 'rb') as fh:
            fh.seek(MRXS_NONHIER_ROOT_OFFSET)
            table_base = self._read_int32(fh)
            fh.seek(table_base + record * 4)
            list_head = self._read_int32(fh)
            fh.seek(list_head)
            self._assert_int32(fh, 0)
            page = self._read_int32(fh)
            fh.seek(page)
            self._assert_int32(fh, 1)
            self._read_int32(fh)
            self._assert_int32(fh, 0)
            self._assert_int32(fh, 0)
            position = self._read_int32(fh)
            size = self._read_int32(fh)
            fileno = self._read_int32(fh)
            return (self._datafiles[fileno], position, size)

    def _zero_record(self, record):
        path, offset, length = self._get_data_location(record)
        with open(path, 'r+b') as fh:
            fh.seek(offset)
            buf = fh.read(len(JPEG_SOI))
            if buf != JPEG_SOI:
                raise IOError('Unexpected data in nonhier image (not JPEG?).')
            fh.seek(offset)
            fh.write(b'\0' * length)

    def blackout_level(self, layer_name, level_name):
        level = self._levels[(layer_name, level_name)]
        record = level.record
        self._zero_record(record)
        self._write()

    def _write(self):
        buf = StringIO()
        self._dat.write(buf)
        with open(self._slidedatfile, 'wb') as fh:
            if self._have_bom:
                fh.write(UTF8_BOM)
            fh.write(buf.getvalue().replace('\n', '\r\n'))


class MrxsNonHierLevel(object):
    def __init__(self, dat, layer_id, level_id, record):
        self.layer_id = layer_id
        self.id = level_id
        self.record = record
        self.layer_name = dat.get(MRXS_HIERARCHICAL, f'NONHIER_{layer_id}_NAME')
        self.key_prefix = f'NONHIER_{layer_id}_VAL_{level_id}'
        self.name = dat.get(MRXS_HIERARCHICAL, self.key_prefix)
        self.section_key = self.key_prefix + '_SECTION'
        self.section = dat.get(MRXS_HIERARCHICAL, self.section_key)


# ═══════════════════════════════════════════════════════════════════════════════
#  Format handlers
# ═══════════════════════════════════════════════════════════════════════════════

def accept(filename, fmt):
    if DEBUG:
        print(filename + ':', fmt)


def _strip_svs_description(desc_string, fields_to_strip):
    """
    Strip specified key=value fields from an Aperio SVS ImageDescription string.
    Fields are pipe-delimited. Values are replaced with spaces, preserving
    exact byte length so the TIFF structure remains valid.
    """
    if not fields_to_strip:
        return desc_string
    result = desc_string
    for field in fields_to_strip:
        pattern = r'(\|' + re.escape(field) + r'\s*=\s*)([^|]*)'
        def replacer(m):
            return m.group(1) + ' ' * len(m.group(2))
        result = re.sub(pattern, replacer, result)
    return result


def do_aperio_svs(filename, strip_metadata_fields=None):
    """Anonymize an Aperio SVS file."""
    with TiffFile(filename) as tf:
        try:
            desc0 = tf.directories[0].entries[IMAGE_DESCRIPTION].value()
            if not desc0.startswith('Aperio'):
                raise UnrecognizedFile
        except KeyError:
            raise UnrecognizedFile
        accept(filename, 'SVS')

        found_label = False
        found_macro = False

        for directory in tf.directories:
            try:
                lines = directory.entries[IMAGE_DESCRIPTION].value().splitlines()
            except KeyError:
                continue

            if len(lines) >= 2:
                second_line = lines[1].strip().lower()

                if second_line.startswith('label'):
                    directory.whiteout()
                    found_label = True

                if second_line.startswith('macro'):
                    directory.whiteout()
                    found_macro = True

        # Strip identifying metadata from ImageDescription
        if strip_metadata_fields:
            for directory in tf.directories:
                if IMAGE_DESCRIPTION in directory.entries:
                    entry = directory.entries[IMAGE_DESCRIPTION]
                    try:
                        desc = entry.value()
                        new_desc = _strip_svs_description(desc, strip_metadata_fields)
                        if new_desc != desc:
                            entry.write_ascii_inplace(new_desc)
                    except Exception as e:
                        if DEBUG:
                            print(f'  Failed to strip metadata: {e}')

        if not found_label:
            raise IOError("No label in SVS file (or label not recognized).")

        if not found_macro:
            print("Warning: No macro found or recognized in this SVS file.")


def do_hamamatsu_ndpi(filename, strip_metadata=False):
    """Anonymize a Hamamatsu NDPI file."""
    with TiffFile(filename) as tf:
        if NDPI_MAGIC not in tf.directories[0].entries:
            raise UnrecognizedFile
        accept(filename, 'NDPI')

        found_label = False
        for directory in tf.directories:
            if NDPI_SOURCELENS in directory.entries:
                if directory.entries[NDPI_SOURCELENS].value()[0] == -1:
                    directory.whiteout()
                    found_label = True
                    break

        # Strip identifying metadata from TIFF tags
        if strip_metadata:
            for directory in tf.directories:
                for tag_id in NDPI_STRIP_TAGS:
                    if tag_id in directory.entries:
                        entry = directory.entries[tag_id]
                        if entry.type == ASCII:
                            try:
                                entry.write_ascii_inplace('')
                            except Exception as e:
                                if DEBUG:
                                    print(f'  Failed to strip tag {tag_id}: {e}')

                # Blank ImageDescription for label/macro directories
                if IMAGE_DESCRIPTION in directory.entries:
                    entry = directory.entries[IMAGE_DESCRIPTION]
                    if entry.type == ASCII and NDPI_SOURCELENS in directory.entries:
                        try:
                            sourcelens = directory.entries[NDPI_SOURCELENS].value()[0]
                            if sourcelens in (-1, -2):
                                entry.write_ascii_inplace('')
                        except Exception as e:
                            if DEBUG:
                                print(f'  Failed to strip ImageDescription: {e}')

        if not found_label:
            raise IOError("No label in NDPI file (or none recognized).")


def do_3dhistech_mrxs(filename):
    """Anonymize a 3DHISTECH MRXS file."""
    mrxs = MrxsFile(filename)
    accept(filename, 'MRXS')

    try:
        mrxs.blackout_level('Scan data layer', 'ScanDataLayer_SlideBarcode')
    except KeyError:
        raise IOError('No label in MRXS file')


format_handlers = [
    do_aperio_svs,
    do_hamamatsu_ndpi,
    do_3dhistech_mrxs,
]


def anonymize_file(filename, strip_metadata=True):
    """
    Anonymize a single whole-slide image file.

    Args:
        filename: Path to the slide file (.svs, .ndpi, or .mrxs)
        strip_metadata: If True, strip identifying metadata from SVS/NDPI files.

    Returns:
        (success: bool, message: str)
    """
    strip_fields = SVS_STRIP_FIELDS if strip_metadata else None

    for handler in format_handlers:
        try:
            if handler == do_aperio_svs and strip_fields:
                handler(filename, strip_metadata_fields=strip_fields)
            elif handler == do_hamamatsu_ndpi and strip_metadata:
                handler(filename, strip_metadata=True)
            else:
                handler(filename)
            msg = "Label & macro whited out"
            if strip_metadata and handler in (do_aperio_svs, do_hamamatsu_ndpi):
                msg += " + metadata stripped"
            return True, msg
        except UnrecognizedFile:
            continue
        except Exception as e:
            return False, str(e)
    return False, "Unrecognized file type"
import tkinter as tk
from tkinter import filedialog, font as tkfont
import threading
import ctypes

try:
    import windnd
    HAS_WINDND = True
except ImportError:
    HAS_WINDND = False

if sys.platform == 'win32':
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

BG            = "#1A1A2E"
BG_CARD       = "#16213E"
ACCENT        = "#0F3460"
HIGHLIGHT     = "#E94560"
TEXT_PRIMARY   = "#EAEAEA"
TEXT_DIM       = "#7A7A9E"
TEXT_SUCCESS   = "#4ADE80"
TEXT_ERROR     = "#F87171"
TEXT_FILE      = "#60A5FA"
DROP_BORDER    = "#0F3460"
DROP_ACTIVE    = "#E94560"


class SlideAnonymizerApp:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Slide Anonymizer")
        self.root.configure(bg=BG)
        self.root.resizable(False, True)
        w, h = 540, 680
        self.root.geometry(f"{w}x{h}")
        self.root.update_idletasks()
        sx = (self.root.winfo_screenwidth() - w) // 2
        sy = (self.root.winfo_screenheight() - h) // 2
        self.root.geometry(f"+{sx}+{sy}")
        self._set_dark_titlebar()
        self._processing = False
        # Rename state
        self._rename_enabled = tk.BooleanVar(value=False)
        self._rename_prefix = tk.StringVar(value="SLIDE")
        self._rename_start = tk.IntVar(value=1)
        self._rename_digits = tk.IntVar(value=3)
        self._rename_copy = tk.BooleanVar(value=True)  # True=copy, False=rename in-place
        # Metadata strip state
        self._meta_enabled = tk.BooleanVar(value=True)
        self._build_ui()
        if HAS_WINDND:
            windnd.hook_dropfiles(self.root, func=self._on_windnd_drop)

    def _set_dark_titlebar(self):
        if sys.platform != 'win32':
            return
        try:
            import ctypes.wintypes
            self.root.update()
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
            DWMWA_USE_IMMERSIVE_DARK_MODE = 20
            value = ctypes.c_int(1)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE,
                ctypes.byref(value), ctypes.sizeof(value))
        except Exception:
            pass

    def _build_ui(self):
        root = self.root
        title_frame = tk.Frame(root, bg=BG)
        title_frame.pack(pady=(28, 0))
        tk.Label(title_frame, text="\U0001f52c", font=("Segoe UI Emoji", 28), bg=BG).pack()
        tk.Label(title_frame, text="Slide Anonymizer", font=("Segoe UI", 22, "bold"),
                 fg=TEXT_PRIMARY, bg=BG).pack(pady=(4, 0))
        tk.Label(title_frame, text="White out label & macro images from digital slides",
                 font=("Segoe UI", 11), fg=TEXT_DIM, bg=BG).pack(pady=(2, 0))

        self.drop_frame = tk.Frame(root, bg=BG_CARD, highlightbackground=DROP_BORDER,
                                   highlightthickness=2, bd=0)
        self.drop_frame.pack(padx=36, pady=(24, 0), fill="x", ipady=24)
        self.inner_drop = tk.Frame(self.drop_frame, bg=BG_CARD)
        self.inner_drop.pack(padx=16, pady=16, fill="both", expand=True)
        self.drop_icon = tk.Label(self.inner_drop, text="\u2b07", font=("Segoe UI", 34),
                                  fg=TEXT_DIM, bg=BG_CARD)
        self.drop_icon.pack(pady=(8, 0))
        self.drop_text = tk.Label(self.inner_drop, text="Drop digital slides here",
                                  font=("Segoe UI", 16, "bold"), fg=TEXT_PRIMARY, bg=BG_CARD)
        self.drop_text.pack(pady=(8, 0))
        self.drop_hint = tk.Label(self.inner_drop, text=".svs  \u00b7  .ndpi  \u00b7  .mrxs",
                                  font=("Consolas", 11), fg=TEXT_DIM, bg=BG_CARD)
        self.drop_hint.pack(pady=(4, 0))
        self.choose_btn = tk.Button(self.inner_drop, text="or choose files\u2026",
                                    font=("Segoe UI", 12), fg=HIGHLIGHT, bg=BG_CARD,
                                    activeforeground="#fff", activebackground=ACCENT,
                                    bd=0, highlightthickness=0, cursor="hand2",
                                    command=self._choose_files)
        self.choose_btn.pack(pady=(10, 4))

        if not HAS_WINDND:
            for widget in (self.drop_frame, self.inner_drop, self.drop_icon,
                           self.drop_text, self.drop_hint):
                widget.bind("<Button-1>", lambda e: self._choose_files())
                widget.configure(cursor="hand2")
            tk.Label(self.inner_drop, text="(install windnd for drag & drop:  pip install windnd)",
                     font=("Segoe UI", 9), fg=TEXT_DIM, bg=BG_CARD).pack(pady=(2, 0))

        # ── Rename Options Panel ─────────────────────────────────────────
        rename_outer = tk.Frame(root, bg=BG)
        rename_outer.pack(padx=36, pady=(14, 0), fill="x")

        # Enable checkbox
        self.rename_check = tk.Checkbutton(
            rename_outer, text="Rename files", font=("Segoe UI", 11, "bold"),
            variable=self._rename_enabled, fg=TEXT_PRIMARY, bg=BG,
            activebackground=BG, activeforeground=TEXT_PRIMARY,
            selectcolor=BG_CARD, highlightthickness=0, bd=0,
            command=self._toggle_rename_panel)
        self.rename_check.pack(anchor="w")

        self.rename_panel = tk.Frame(rename_outer, bg=BG_CARD, highlightbackground=DROP_BORDER,
                                     highlightthickness=1, bd=0)
        # Panel starts hidden
        self._rename_panel_visible = False

        # Row 1: Prefix
        row1 = tk.Frame(self.rename_panel, bg=BG_CARD)
        row1.pack(fill="x", padx=12, pady=(10, 4))
        tk.Label(row1, text="Prefix:", font=("Segoe UI", 10),
                 fg=TEXT_DIM, bg=BG_CARD, width=8, anchor="e").pack(side="left")
        self.prefix_entry = tk.Entry(
            row1, textvariable=self._rename_prefix, font=("Consolas", 11),
            bg=ACCENT, fg=TEXT_PRIMARY, insertbackground=TEXT_PRIMARY,
            highlightthickness=1, highlightbackground=DROP_BORDER,
            highlightcolor=HIGHLIGHT, bd=0, width=20)
        self.prefix_entry.pack(side="left", padx=(8, 0))

        # Row 2: Start # and Digits
        row2 = tk.Frame(self.rename_panel, bg=BG_CARD)
        row2.pack(fill="x", padx=12, pady=4)
        tk.Label(row2, text="Start #:", font=("Segoe UI", 10),
                 fg=TEXT_DIM, bg=BG_CARD, width=8, anchor="e").pack(side="left")
        self.start_spin = tk.Spinbox(
            row2, from_=0, to=99999, textvariable=self._rename_start,
            font=("Consolas", 11), bg=ACCENT, fg=TEXT_PRIMARY,
            insertbackground=TEXT_PRIMARY, highlightthickness=1,
            highlightbackground=DROP_BORDER, highlightcolor=HIGHLIGHT,
            bd=0, width=6, buttonbackground=ACCENT)
        self.start_spin.pack(side="left", padx=(8, 0))

        tk.Label(row2, text="Digits:", font=("Segoe UI", 10),
                 fg=TEXT_DIM, bg=BG_CARD).pack(side="left", padx=(16, 0))
        self.digits_spin = tk.Spinbox(
            row2, from_=1, to=6, textvariable=self._rename_digits,
            font=("Consolas", 11), bg=ACCENT, fg=TEXT_PRIMARY,
            insertbackground=TEXT_PRIMARY, highlightthickness=1,
            highlightbackground=DROP_BORDER, highlightcolor=HIGHLIGHT,
            bd=0, width=3, buttonbackground=ACCENT)
        self.digits_spin.pack(side="left", padx=(8, 0))

        # Row 3: Preview
        row3 = tk.Frame(self.rename_panel, bg=BG_CARD)
        row3.pack(fill="x", padx=12, pady=4)
        tk.Label(row3, text="Preview:", font=("Segoe UI", 10),
                 fg=TEXT_DIM, bg=BG_CARD, width=8, anchor="e").pack(side="left")
        self.preview_label = tk.Label(
            row3, text="", font=("Consolas", 11, "bold"),
            fg=HIGHLIGHT, bg=BG_CARD, anchor="w")
        self.preview_label.pack(side="left", padx=(8, 0))

        # Row 4: Copy vs Rename radio buttons
        row4 = tk.Frame(self.rename_panel, bg=BG_CARD)
        row4.pack(fill="x", padx=12, pady=(4, 10))
        tk.Label(row4, text="Mode:", font=("Segoe UI", 10),
                 fg=TEXT_DIM, bg=BG_CARD, width=8, anchor="e").pack(side="left")
        tk.Radiobutton(
            row4, text="Copy to new name", variable=self._rename_copy,
            value=True, font=("Segoe UI", 10), fg=TEXT_PRIMARY, bg=BG_CARD,
            activebackground=BG_CARD, activeforeground=TEXT_PRIMARY,
            selectcolor=BG_CARD, highlightthickness=0, bd=0
        ).pack(side="left", padx=(8, 0))
        tk.Radiobutton(
            row4, text="Rename in-place", variable=self._rename_copy,
            value=False, font=("Segoe UI", 10), fg=TEXT_PRIMARY, bg=BG_CARD,
            activebackground=BG_CARD, activeforeground=TEXT_PRIMARY,
            selectcolor=BG_CARD, highlightthickness=0, bd=0
        ).pack(side="left", padx=(12, 0))

        # Bind preview updates
        self._rename_prefix.trace_add("write", lambda *_: self._update_preview())
        self._rename_start.trace_add("write", lambda *_: self._update_preview())
        self._rename_digits.trace_add("write", lambda *_: self._update_preview())
        self._update_preview()

        # ── Metadata Strip Option ─────────────────────────────────────────
        meta_outer = tk.Frame(root, bg=BG)
        meta_outer.pack(padx=36, pady=(10, 0), fill="x")

        tk.Checkbutton(
            meta_outer, text="Strip identifying metadata",
            font=("Segoe UI", 11, "bold"),
            variable=self._meta_enabled, fg=TEXT_PRIMARY, bg=BG,
            activebackground=BG, activeforeground=TEXT_PRIMARY,
            selectcolor=BG_CARD, highlightthickness=0, bd=0
        ).pack(side="left")

        log_header = tk.Frame(root, bg=BG)
        log_header.pack(padx=40, pady=(18, 4), fill="x")
        tk.Label(log_header, text="PROCESSING LOG", font=("Segoe UI", 9, "bold"),
                 fg=TEXT_DIM, bg=BG, anchor="w").pack(side="left")
        self.clear_btn = tk.Button(log_header, text="Clear", font=("Segoe UI", 9),
                                   fg=TEXT_DIM, bg=BG, activeforeground=TEXT_PRIMARY,
                                   activebackground=BG, bd=0, highlightthickness=0,
                                   cursor="hand2", command=self._clear_log)
        self.clear_btn.pack(side="right")

        log_frame = tk.Frame(root, bg=ACCENT, bd=0)
        log_frame.pack(padx=36, fill="both", expand=True, pady=(0, 24))
        scrollbar = tk.Scrollbar(log_frame, orient="vertical", bg=BG_CARD,
                                 troughcolor=BG_CARD, highlightthickness=0, bd=0)
        scrollbar.pack(side="right", fill="y", padx=(0, 1), pady=1)
        self.log_text = tk.Text(log_frame, bg=BG_CARD, fg=TEXT_PRIMARY, font=("Consolas", 11),
                                bd=0, highlightthickness=0, wrap="word", padx=12, pady=10,
                                insertbackground=TEXT_PRIMARY, state="disabled",
                                yscrollcommand=scrollbar.set)
        self.log_text.pack(fill="both", expand=True, padx=(1, 0), pady=1)
        scrollbar.config(command=self.log_text.yview)
        self.log_text.tag_configure("success", foreground=TEXT_SUCCESS)
        self.log_text.tag_configure("error", foreground=TEXT_ERROR)
        self.log_text.tag_configure("info", foreground=TEXT_DIM)
        self.log_text.tag_configure("file", foreground=TEXT_FILE)

    def _log(self, text, tag=None):
        self.log_text.configure(state="normal")
        if tag:
            self.log_text.insert("end", text + "\n", tag)
        else:
            self.log_text.insert("end", text + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _clear_log(self):
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

    def _toggle_rename_panel(self):
        if self._rename_enabled.get():
            self.rename_panel.pack(fill="x", pady=(6, 0))
            self._rename_panel_visible = True
        else:
            self.rename_panel.pack_forget()
            self._rename_panel_visible = False
        h = 820 if self._rename_panel_visible else 680
        self.root.geometry(f"540x{h}")

    def _update_preview(self):
        try:
            prefix = self._rename_prefix.get()
            start = self._rename_start.get()
            digits = self._rename_digits.get()
            if digits < 1:
                digits = 1
            if digits > 6:
                digits = 6
            sep = "_" if prefix else ""
            example = f"{prefix}{sep}{str(start).zfill(digits)}.svs"
            self.preview_label.configure(text=example)
        except (tk.TclError, ValueError):
            self.preview_label.configure(text="...")

    def _generate_new_name(self, original_path, index):
        """Generate new filename for the given index."""
        prefix = self._rename_prefix.get()
        digits = self._rename_digits.get()
        if digits < 1:
            digits = 1
        if digits > 6:
            digits = 6
        ext = os.path.splitext(original_path)[1]  # preserves .svs, .ndpi, etc.
        directory = os.path.dirname(original_path)
        sep = "_" if prefix else ""
        new_name = f"{prefix}{sep}{str(index).zfill(digits)}{ext}"
        return os.path.join(directory, new_name)

    def _copy_or_rename_file(self, src, dst, is_copy):
        """
        Copy or rename a slide file. Handles MRXS companion data folders.
        MRXS: slide.mrxs has a companion folder 'slide/' in the same directory.
        Returns (success, error_message).
        """
        import shutil

        src_base, src_ext = os.path.splitext(src)
        dst_base, dst_ext = os.path.splitext(dst)
        is_mrxs = src_ext.lower() == '.mrxs'
        src_folder = src_base  # companion folder for MRXS
        dst_folder = dst_base

        try:
            if is_copy:
                shutil.copy2(src, dst)
                if is_mrxs and os.path.isdir(src_folder):
                    shutil.copytree(src_folder, dst_folder)
            else:
                os.rename(src, dst)
                if is_mrxs and os.path.isdir(src_folder):
                    os.rename(src_folder, dst_folder)
            return True, None
        except Exception as e:
            return False, str(e)

    def _on_windnd_drop(self, filepaths):
        if self._processing:
            return
        decoded = []
        for fp in filepaths:
            decoded.append(fp.decode('utf-8', errors='replace') if isinstance(fp, bytes) else str(fp))
        if decoded:
            self._process_files(decoded)

    def _choose_files(self):
        if self._processing:
            return
        filepaths = filedialog.askopenfilenames(
            title="Select Whole-Slide Images",
            filetypes=[("Whole-Slide Images", "*.svs *.ndpi *.mrxs"),
                       ("Aperio SVS", "*.svs"), ("Hamamatsu NDPI", "*.ndpi"),
                       ("3DHISTECH MRXS", "*.mrxs"), ("All files", "*.*")])
        if filepaths:
            self._process_files(list(filepaths))

    def _process_files(self, filepaths):
        if self._processing:
            return
        self._processing = True
        self.choose_btn.configure(state="disabled")
        self.drop_text.configure(text="Processing\u2026")
        # Snapshot rename settings on main thread (tkinter vars not thread-safe)
        rename_opts = None
        if self._rename_enabled.get():
            try:
                start_num = self._rename_start.get()
            except (tk.TclError, ValueError):
                start_num = 1
            try:
                digits = self._rename_digits.get()
            except (tk.TclError, ValueError):
                digits = 3
            rename_opts = {
                'prefix': self._rename_prefix.get(),
                'start': start_num,
                'digits': max(1, min(6, digits)),
                'copy': self._rename_copy.get(),
            }
        # Snapshot metadata strip setting on main thread
        strip_meta = self._meta_enabled.get()
        thread = threading.Thread(target=self._process_worker,
                                  args=(filepaths, rename_opts, strip_meta), daemon=True)
        thread.start()

    def _process_worker(self, filepaths, rename_opts, strip_meta):
        total = len(filepaths)
        success_count = 0
        error_count = 0

        do_rename = rename_opts is not None
        if do_rename:
            is_copy = rename_opts['copy']
            mode_str = "copy + anonymize" if is_copy else "rename + anonymize"
            self.root.after(0, self._log,
                f"\u2500\u2500 Processing {total} file(s) ({mode_str}) \u2500\u2500", "info")
        else:
            self.root.after(0, self._log,
                f"\u2500\u2500 Processing {total} file(s) \u2500\u2500", "info")

        for i, fp in enumerate(filepaths, 0):
            basename = os.path.basename(fp)
            self.root.after(0, self._log, f"[{i+1}/{total}]  {basename}", "file")

            # Determine the working path (copy first, or work on original)
            work_path = fp
            new_path = None

            if do_rename:
                prefix = rename_opts['prefix']
                digits = rename_opts['digits']
                index = rename_opts['start'] + i
                ext = os.path.splitext(fp)[1]
                directory = os.path.dirname(fp)
                sep = "_" if prefix else ""
                new_name = f"{prefix}{sep}{str(index).zfill(digits)}{ext}"
                new_path = os.path.join(directory, new_name)
                new_basename = new_name

                # Check for collision
                if os.path.exists(new_path) and os.path.abspath(new_path) != os.path.abspath(fp):
                    self.root.after(0, self._log,
                        f"  \u2717  Target already exists: {new_basename}", "error")
                    error_count += 1
                    continue

                if is_copy:
                    ok_op, err_op = self._copy_or_rename_file(fp, new_path, is_copy=True)
                    if ok_op:
                        work_path = new_path
                        self.root.after(0, self._log,
                            f"  \u2192  Copied to {new_basename}", "info")
                    else:
                        self.root.after(0, self._log,
                            f"  \u2717  Copy failed: {err_op}", "error")
                        error_count += 1
                        continue
                else:
                    ok_op, err_op = self._copy_or_rename_file(fp, new_path, is_copy=False)
                    if ok_op:
                        work_path = new_path
                        self.root.after(0, self._log,
                            f"  \u2192  Renamed to {new_basename}", "info")
                    else:
                        self.root.after(0, self._log,
                            f"  \u2717  Rename failed: {err_op}", "error")
                        error_count += 1
                        continue

            # Anonymize
            ok, msg = anonymize_file(work_path, strip_metadata=strip_meta)
            if ok:
                self.root.after(0, self._log, f"  \u2713  {msg}", "success")
                success_count += 1
            else:
                self.root.after(0, self._log, f"  \u2717  {msg}", "error")
                error_count += 1

        summary = f"\u2500\u2500 Done: {success_count} succeeded"
        if error_count:
            summary += f", {error_count} failed"
        summary += " \u2500\u2500"
        self.root.after(0, self._log, summary, "info")
        self.root.after(0, self._finish_processing)

    def _finish_processing(self):
        self._processing = False
        self.choose_btn.configure(state="normal")
        self.drop_text.configure(text="Drop digital slides here")

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    app = SlideAnonymizerApp()
    app.run()
