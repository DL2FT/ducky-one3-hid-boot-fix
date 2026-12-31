#!/usr/bin/env python3
"""Investigate USB boot keyboard descriptors offline. Start with inspect on
your own raw image. Only extract and build are restricted to the verified
Ducky One 3 SF RGB V1.16 inputs. No USB access or updater execution."""
import argparse
import hashlib
from pathlib import Path
import struct
import sys

EXE = 'cae6e350762b7eb5ecf82d4213aba2fde3d9fc974933675b80d930bdbaa863cc'
STOCK = '966742624d64e5d6de7efed1dc10ff7e080f5e99298397409cfb5264b5568844'
PATCH = 'd708df0db218113937d317723063f3d126fdaced3cbf617d172fc37c20b8a14e'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def decode(data, limit=65536):
    """Decode literals and overlapping back-references. Reject incomplete tokens."""
    pos = 0
    out = bytearray()

    def take():
        nonlocal pos
        require(pos < len(data), 'truncated token')
        pos += 1
        return data[pos - 1]

    while pos < len(data):
        t = take()
        literals = (t & 3) - 1
        if literals < 0:
            literals = take() + 2
        match = t >> 4
        if match == 15:
            match += take()
        for _ in range(literals):
            out.append(take())
        if match:
            distance = take()
            high = (t >> 2) & 3
            distance += 256 * (take() if high == 3 else high)
            require(0 < distance <= len(out), 'invalid distance')
            for _ in range(match + 2):
                out.append(out[-distance])
        require(len(out) <= limit, 'output too large')
    return out


def encode(x):
    """Shortest path over token boundaries. Tie order reproduces the tested build."""
    size = len(x)
    require(0 < size <= 2048, 'encoder designed for small initialization blocks')
    cost = [10**9] * (size + 1)
    cost[0] = 0
    trace = {}
    for i in range(size):
        # Cheapest literal prefix ending at i, including the control byte.
        c, j = min((cost[j] + 1 + i-j + (i-j >= 3), j)
                   for j in range(max(0, i-257), i+1))
        if c < cost[i]:
            cost[i] = c
            trace[i] = (j, 0, 0)
        split = max(0, i-767)
        for low, high, extra in [(split, i, 0), (0, split, 1)]:
            longest = 2
            for k in range(low, high):
                n = 0
                while n < 272 and i+n < size and x[k+n] == x[i+n]:
                    n += 1
                for m in range(longest+1, n+1):
                    candidate = c + 1 + extra + (m >= 17)
                    if candidate < cost[i+m]:
                        cost[i+m] = candidate
                        trace[i+m] = (j, m, i-k)
                longest = max(n, longest)
    tokens = []
    end = size
    while end:
        j, m, distance = trace[end]
        n = end - m - j
        control = (min(m-2, 15) << 4 if m else 0)
        control |= min(distance >> 8, 3) << 2
        token = bytearray([control | (n+1 if n < 3 else 0)])
        if n >= 3:
            token.append(n-2)
        if m >= 17:
            token.append(m-17)
        token.extend(x[j:j+n])
        if m:
            token.append(distance & 255)
            if distance >= 768:
                token.append(distance >> 8)
        tokens.append(token)
        end = j
    result = b''.join(reversed(tokens))
    require(len(result) == cost[size] and decode(result) == x, 'round trip failed')
    return result


def configs(data):
    """Heuristic USB configuration parser. All offsets are local to data."""
    for p in range(len(data)-8):
        if data[p:p+2] != b'\x09\x02':
            continue
        end = p + int.from_bytes(data[p+2:p+4], 'little')
        if not (p+18 <= end <= len(data) and data[p+7] & 128):
            continue
        q = p+9
        rows = []
        while q+2 <= end:
            length, kind = data[q:q+2]
            if length < 2 or q+length > end:
                break
            if kind == 4 and length == 9:
                rows.append((q, data[q+2], data[q+3], data[q+5:q+8].hex('/')))
            q += length
        if q == end and rows and len({row[1] for row in rows}) == data[p+4]:
            yield p, rows


def inspect(data):
    found = 0

    def show(buf, label):
        nonlocal found
        for p, rows in configs(buf):
            found += 1
            print(f'{label} config +{p:#x}')
            for q, number, alt, codes in rows:
                print(f'  +{q:#x} interface {number} alt {alt}: {codes}')
    show(data, 'raw')
    # Only a hypothesis for other devices: same relative header and RAM region.
    attempts = 0
    for h in range(0, len(data)-11, 4):
        rel, flags, dest = struct.unpack_from('<III', data, h)
        start, length = h+rel, flags >> 1
        if not (0x20000000 <= dest < 0x20020000 and 12 <= rel <= 65536
                and flags % 2 == 0 and 32 <= length <= 8192 and start+length <= len(data)):
            continue
        attempts += 1
        require(attempts <= 128, 'too many candidate headers')
        try:
            buf = decode(data[start:start+length])
        except ValueError:
            continue
        show(buf, f'candidate header {h:#x}, stream {start:#x}, packed {length}, '
                  f'unpacked {len(buf)}, RAM {dest:#x}, decoded')
    if not found:
        print('No recognized layout. Inconclusive. Do not copy SF offsets.')
    print('Inspection only. Candidates do not establish device compatibility.')


def build(data):
    require(digest(data) == STOCK, 'not the exact unmodified SF RGB V1.16 image')
    h = 0xa4b8
    require(struct.unpack_from('<III', data, h) == (0x96, 1248, 0x20000000), 'header')
    start = h + 0x96
    require(len(data) == start+624, 'image boundary')
    old = decode(data[start:])
    require(len(old) == 1044, 'decoded size')
    require(old[0x1b9:0x1c2].hex() == '090401000103000100', 'interface 1')
    require(old[0x1eb:0x1f4].hex() == '090403000103000100', 'interface 3')
    new = old.copy()
    new[0x1bf] = 1  # IF1 bInterfaceSubClass
    new[0x1f2] = 0  # IF3 bInterfaceProtocol
    packed = encode(new)
    require(len(packed) == 624, 'packed length changed')
    result = data[:start] + packed
    diff = [(i, u, v) for i, (u, v) in enumerate(zip(old, decode(result[start:]))) if u != v]
    require(diff == [(447, 0, 1), (498, 1, 0)], 'unexpected decoded change')
    require(digest(result) == PATCH, 'output differs from tested build')
    print('Verified decoded changes:', diff)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['inspect', 'extract', 'build'],
                        help='inspect: read-only candidates; extract/build: SF RGB V1.16 only')
    parser.add_argument('input', type=Path)
    parser.add_argument('output', type=Path, nargs='?', help='new .bin for extract/build')
    args = parser.parse_args()
    require(args.input.stat().st_size <= 16*1024*1024, 'input exceeds 16 MiB')
    data = args.input.read_bytes()
    print('Input:', len(data), digest(data))
    if digest(data) == EXE:
        data = data[0x1a9f68:0x1b4726]
        require(digest(data) == STOCK, 'extraction failed')
        print('Extracted in memory:', len(data), digest(data))
    if args.action == 'inspect':
        require(args.output is None, 'inspect takes no output path')
        inspect(data)
        return
    require(args.output and args.output.suffix.lower() == '.bin', 'provide a new .bin path')
    require(digest(data) == STOCK, 'unsupported input; use inspect with a raw image')
    if args.action == 'build':
        data = build(data)
    with args.output.open('xb') as f:
        f.write(data)
    require(args.output.read_bytes() == data, 'file verification failed')
    print('Saved:', args.output, len(data), digest(data))


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError) as error:
        sys.exit(f'Stopped: {error}')
