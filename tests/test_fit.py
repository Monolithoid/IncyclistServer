"""A minimal FIT file, built by hand with made-up positions."""
import struct

import pytest

from route_server.fit import read_fit


def crc(data):
    table = (0x0000, 0xCC01, 0xD801, 0x1400, 0xF001, 0x3C00, 0x2800, 0xE401,
             0xA001, 0x6C00, 0x7800, 0xB401, 0x5000, 0x9C01, 0x8801, 0x4400)
    value = 0
    for byte in data:
        for nibble in (byte & 0xF, byte >> 4):
            value = ((value >> 4) & 0x0FFF) ^ table[value & 0xF] ^ table[nibble]
    return value


def fit_file(records):
    # definition of message 20 (record): position_lat, position_long, altitude
    body = struct.pack("<BBBHB", 0x40, 0, 0, 20, 3)
    body += bytes([0, 4, 0x85, 1, 4, 0x85, 2, 2, 0x84])
    for lat, lng, altitude in records:
        body += struct.pack("<BiiH", 0, round(lat * 2 ** 31 / 180), round(lng * 2 ** 31 / 180),
                            round((altitude + 500) * 5))
    header = struct.pack("<BBHI4s", 12, 16, 2100, len(body), b".FIT")
    return header + body + struct.pack("<H", crc(header + body))


def test_reads_positions_in_degrees_and_altitude_in_metres():
    track = read_fit(fit_file([(45.0, 6.0, 500.0), (45.001, 6.0, 505.0)]))
    assert track[1] == pytest.approx((45.001, 6.0, 505.0), abs=1e-6)
