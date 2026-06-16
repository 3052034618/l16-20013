"""
CRC 与纠错码工具库 - 命令行入口

Pipeline-ready CLI: stdin/stdout, --format hex|binary|json, batch mode, manifest.

Usage:
  echo -n "hello" | python cli.py crc32
  python cli.py crc32 --text "123456789" --format json
  python cli.py hamming encode --text "Hi" --format hex
  python cli.py hamming decode --text <hex>
  python cli.py rs encode --text "Hello" --nsym 6 --format binary --out encoded.bin
  python cli.py batch crc32 --dir data/ --output-dir out/ --format json
  python cli.py manifest generate --dir data/ --out manifest.json
  python cli.py manifest verify --manifest manifest.json
"""

import argparse
import sys
import os
import json
import csv
import io
import hashlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from crc32 import crc32, crc32_naive, crc32_compare, crc32_append, crc32_verify
from hamming import (
    hamming_encode_bytes, hamming_decode_bytes,
    hamming_blocks_to_hex, hamming_hex_to_blocks, flip_bit, BLOCK_BITS
)
from reed_solomon import rs_encode, rs_decode


def _read_input_bytes(args, require_one=True):
    if getattr(args, 'file', None):
        with open(args.file, 'rb') as f:
            return f.read(), args.file
    if getattr(args, 'hex', None):
        return bytes.fromhex(args.hex), None
    text_val = getattr(args, 'text', None)
    if text_val is not None:
        return text_val.encode('utf-8'), None
    if not sys.stdin.isatty():
        data = sys.stdin.buffer.read()
        return data, '<stdin>'
    if require_one:
        print("Error: need --text, --hex, --file or pipe stdin", file=sys.stderr)
        sys.exit(1)
    return None, None


def _read_decode_bytes(args, as_hex=False):
    if getattr(args, 'file', None):
        if as_hex:
            with open(args.file, 'r', encoding='utf-8') as f:
                return bytes.fromhex(f.read().strip()), args.file
        else:
            with open(args.file, 'rb') as f:
                return f.read(), args.file
    if getattr(args, 'hex', None):
        return bytes.fromhex(args.hex), None
    text_val = getattr(args, 'text', None)
    if text_val is not None:
        return bytes.fromhex(text_val), None
    if not sys.stdin.isatty():
        raw = sys.stdin.buffer.read()
        if as_hex:
            text = raw.decode('utf-8').strip()
            return bytes.fromhex(text), '<stdin>'
        else:
            try:
                text = raw.decode('utf-8').strip()
                if text and all(c in '0123456789abcdefABCDEF' for c in text):
                    return bytes.fromhex(text), '<stdin>'
            except (UnicodeDecodeError, ValueError):
                pass
            return raw, '<stdin>'
    print("Error: need --text, --hex, --file or pipe stdin", file=sys.stderr)
    sys.exit(1)


def _read_erase_positions(args):
    positions = []
    if getattr(args, 'erase', None):
        positions = [int(p.strip()) for p in args.erase.split(',') if p.strip()]
    if getattr(args, 'erase_file', None):
        with open(args.erase_file, 'rb') as f:
            raw = f.read()
        text = raw.decode('utf-8', errors='ignore')
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            for token in line.replace(',', ' ').replace('\t', ' ').split():
                try:
                    positions.append(int(token))
                except ValueError:
                    pass
    return positions


def _get_format(args):
    return getattr(args, 'format', 'text')


def _output_result(payload, fmt, out_path, label='result'):
    if fmt == 'hex':
        if isinstance(payload, bytes):
            text = payload.hex()
        else:
            text = str(payload)
        if out_path:
            with open(out_path, 'w', encoding='utf-8') as f:
                f.write(text + '\n')
        else:
            sys.stdout.write(text + '\n')
    elif fmt == 'binary':
        if not isinstance(payload, bytes):
            payload = str(payload).encode('utf-8')
        if out_path:
            with open(out_path, 'wb') as f:
                f.write(payload)
        else:
            sys.stdout.buffer.write(payload)
    elif fmt == 'json':
        if isinstance(payload, dict):
            text = json.dumps(payload, ensure_ascii=False, indent=2)
        elif isinstance(payload, list):
            text = json.dumps(payload, ensure_ascii=False, indent=2)
        else:
            text = json.dumps({'value': str(payload)}, ensure_ascii=False)
        if out_path:
            with open(out_path, 'w', encoding='utf-8') as f:
                f.write(text + '\n')
        else:
            sys.stdout.write(text + '\n')
    else:
        sys.stdout.write(str(payload) + '\n')


def cmd_crc32(args):
    data, src = _read_input_bytes(args)
    fmt = _get_format(args)
    cmp = crc32_compare(data)
    val = cmp['fast_value']

    if fmt == 'hex':
        _output_result('{:08X}'.format(val), fmt, getattr(args, 'out', None))
    elif fmt == 'binary':
        _output_result(val.to_bytes(4, 'big'), fmt, getattr(args, 'out', None))
    elif fmt == 'json':
        result = {
            'algorithm': 'crc32',
            'input_bytes': len(data),
            'crc32': '0x{:08X}'.format(val),
            'crc32_int': val,
            'naive_ms': round(cmp['naive_ms'], 4),
            'fast_ms': round(cmp['fast_ms'], 4),
            'consistent': cmp['consistent'],
            'speedup': round(cmp['speedup'], 1),
            'source': src or '',
        }
        _output_result(result, fmt, getattr(args, 'out', None))
    else:
        print("=" * 55)
        print("CRC32 Check Result")
        print("=" * 55)
        if src:
            print("Source:     {}".format(src))
        print("Input size: {} bytes".format(len(data)))
        print()
        print("Bitwise:    0x{:08X}   {:.4f} ms".format(cmp['naive_value'], cmp['naive_ms']))
        print("Table:      0x{:08X}   {:.4f} ms".format(cmp['fast_value'], cmp['fast_ms']))
        print("Consistent: {}".format('[OK]' if cmp['consistent'] else '[X]'))
        if cmp['consistent']:
            print("Speedup:    {:.1f}x".format(cmp['speedup']))
        print()
        import zlib
        ok = val == (zlib.crc32(data) & 0xFFFFFFFF)
        print("zlib align: {}".format('[OK]' if ok else '[X]'))


def cmd_hamming_encode(args):
    data, src = _read_input_bytes(args)
    fmt = _get_format(args)
    blocks = hamming_encode_bytes(data)
    hex_str = hamming_blocks_to_hex(blocks)
    out_path = getattr(args, 'out', None)

    if fmt == 'hex':
        _output_result(hex_str, fmt, out_path)
    elif fmt == 'binary':
        _output_result(bytes.fromhex(hex_str), fmt, out_path)
    elif fmt == 'json':
        result = {
            'algorithm': 'hamming_encode',
            'input_bytes': len(data),
            'blocks': len(blocks),
            'block_bits': BLOCK_BITS,
            'encoded_hex': hex_str,
            'output_file': out_path or '',
            'source': src or '',
        }
        _output_result(result, fmt, out_path)
    else:
        print("=" * 55)
        print("Hamming SEC-DED Encode")
        print("=" * 55)
        if src:
            print("Source:     {}".format(src))
        print("Input:      {} bytes".format(len(data)))
        print("Blocks:     {} ({} bits each)".format(len(blocks), BLOCK_BITS))
        print()
        for i, blk in enumerate(blocks[:8]):
            print("  Blk {:2d}: {}".format(i, ''.join(str(b) for b in blk)))
        if len(blocks) > 8:
            print("  ... {} more blocks".format(len(blocks) - 8))
        print()
        print("=== Copy-to-decode hex:")
        print(hex_str)

        if out_path:
            with open(out_path, 'w', encoding='utf-8') as f:
                f.write(hex_str + '\n')
            print("\nWrote: {}".format(out_path))


def cmd_hamming_decode(args):
    raw, src = _read_decode_bytes(args, as_hex=True)
    blocks = hamming_hex_to_blocks(raw.hex())

    if getattr(args, 'errors', None):
        for pos_str in args.errors.split(','):
            pos = int(pos_str.strip())
            bidx = pos // BLOCK_BITS
            bpos = pos % BLOCK_BITS
            if bidx < len(blocks):
                flip_bit(blocks[bidx], bpos)

    decoded, errors = hamming_decode_bytes(blocks)
    fmt = _get_format(args)
    has_bad = any(e['error_type'] == 'double' for e in errors)
    out_path = getattr(args, 'out', None)

    if fmt == 'hex':
        _output_result(decoded.hex(), fmt, out_path if not has_bad else None)
    elif fmt == 'binary':
        if has_bad:
            print("[WARN] Uncorrectable errors, not writing binary", file=sys.stderr)
        else:
            _output_result(decoded, fmt, out_path)
    elif fmt == 'json':
        result = {
            'algorithm': 'hamming_decode',
            'input_bytes': len(raw),
            'blocks': len(blocks),
            'has_uncorrectable': has_bad,
            'recovered_hex': decoded.hex(),
            'errors': errors,
            'output_file': out_path if (out_path and not has_bad) else '',
            'source': src or '',
        }
        try:
            result['recovered_text'] = decoded.decode('utf-8')
        except UnicodeDecodeError:
            pass
        _output_result(result, fmt, None)
    else:
        print("=" * 55)
        print("Hamming SEC-DED Decode")
        print("=" * 55)
        print("Blocks: {}".format(len(blocks)))
        for err in errors:
            t = err['error_type']
            if t == 'none':
                continue
            if t == 'correctable':
                print("  Blk {}: 1-bit error pos {}, corrected [OK]".format(err['block'], err['error_pos']))
            elif t == 'double':
                print("  Blk {}: 2-bit error, uncorrectable [X]".format(err['block']))
            elif t == 'parity_bit':
                print("  Blk {}: parity bit error, corrected [OK]".format(err['block']))
        if not any(e['error_type'] != 'none' for e in errors):
            print("  All blocks: no errors [OK]")
        print()

        try:
            text = decoded.decode('utf-8')
            print("Recovered text: {!r}".format(text))
        except UnicodeDecodeError:
            print("Recovered hex: {}".format(decoded.hex()))

        if has_bad:
            print("[WARN] Uncorrectable errors present!")

        if out_path:
            if has_bad:
                print("[WARN] Not writing {} (uncorrectable errors)".format(out_path))
            else:
                with open(out_path, 'wb') as f:
                    f.write(decoded)
                print("Wrote: {}".format(out_path))


def cmd_rs_encode(args):
    data, src = _read_input_bytes(args)
    fmt = _get_format(args)
    nsym = args.nsym
    encoded = rs_encode(data, nsym)
    out_path = getattr(args, 'out', None)

    if fmt == 'hex':
        _output_result(encoded.hex(), fmt, out_path)
    elif fmt == 'binary':
        _output_result(encoded, fmt, out_path)
    elif fmt == 'json':
        result = {
            'algorithm': 'rs_encode',
            'input_bytes': len(data),
            'nsym': nsym,
            'encoded_hex': encoded.hex(),
            'encoded_size': len(encoded),
            'data_hex': encoded[:len(data)].hex(),
            'ecc_hex': encoded[len(data):].hex(),
            'output_file': out_path or '',
            'source': src or '',
        }
        _output_result(result, fmt, out_path)
    else:
        print("=" * 55)
        print("Reed-Solomon Encode")
        print("=" * 55)
        if src:
            print("Source:     {}".format(src))
        print("Input:      {} bytes".format(len(data)))
        print("NSym:       {} (correct {} errors / {} erasures)".format(nsym, nsym // 2, nsym))
        print("Encoded:    {} bytes".format(len(encoded)))
        print("Hex:        {}".format(encoded.hex()))

        if out_path:
            with open(out_path, 'wb') as f:
                f.write(encoded)
            print("\nWrote: {}".format(out_path))


def cmd_rs_decode(args):
    encoded, src = _read_decode_bytes(args, as_hex=False)
    fmt = _get_format(args)
    nsym = args.nsym
    erase_pos = _read_erase_positions(args)
    out_path = getattr(args, 'out', None)

    if getattr(args, 'errors', None):
        corrupted = bytearray(encoded)
        for pos_str in args.errors.split(','):
            pos = int(pos_str.strip())
            if 0 <= pos < len(corrupted):
                corrupted[pos] ^= 0xFF
        encoded = bytes(corrupted)

    decoded, info = rs_decode(encoded, nsym, erase_pos=erase_pos)

    if fmt == 'hex':
        _output_result(decoded.hex(), fmt, out_path if not info['failed'] else None)
    elif fmt == 'binary':
        if info['failed']:
            print("[WARN] Decode failed, not writing binary", file=sys.stderr)
        else:
            _output_result(decoded, fmt, out_path)
    elif fmt == 'json':
        result = {
            'algorithm': 'rs_decode',
            'input_bytes': len(encoded),
            'nsym': nsym,
            'erase_positions': erase_pos,
            'has_error': info['has_error'],
            'failed': info['failed'],
            'error_positions': info['error_positions'],
            'error_values': info['error_values'],
            'failure_reason': info['failure_reason'],
            'recovered_hex': decoded.hex(),
            'output_file': out_path if (out_path and not info['failed']) else '',
            'source': src or '',
        }
        try:
            result['recovered_text'] = decoded.decode('utf-8')
        except UnicodeDecodeError:
            pass
        _output_result(result, fmt, None)
    else:
        print("=" * 55)
        print("Reed-Solomon Decode")
        print("=" * 55)
        if src:
            print("Source:     {}".format(src))
        print("Input:      {} bytes, nsym={}".format(len(encoded), nsym))
        if erase_pos:
            print("Erasures:   {}".format(erase_pos))
        print()

        if not info['has_error']:
            print("Status:     No errors [OK]")
        elif not info['failed']:
            print("Status:     Corrected [OK]")
            print("Positions:  {}".format(info['error_positions']))
        else:
            print("Status:     Failed [X]")
            print("Reason:     {}".format(info['failure_reason']))
            if info['error_positions']:
                print("Detected:   {}".format(info['error_positions']))

        print()
        try:
            text = decoded.decode('utf-8')
            print("Recovered text: {!r}".format(text))
        except UnicodeDecodeError:
            print("Recovered hex: {}".format(decoded.hex()))

        if out_path:
            if info['failed']:
                print("\n[WARN] Decode failed, not writing {}".format(out_path))
            else:
                with open(out_path, 'wb') as f:
                    f.write(decoded)
                print("\nWrote: {}".format(out_path))


def _collect_files_batch(args):
    base_dir = getattr(args, 'dir', None)
    out_path = getattr(args, 'out', None)
    output_dir = getattr(args, 'output_dir', None)
    skip_exts = {'.json', '.csv'}
    explicit = getattr(args, 'files', None) or []

    entries = []
    for p in explicit:
        abspath = os.path.abspath(p)
        if os.path.isfile(abspath):
            entries.append(abspath)
        else:
            entries.append(('__missing__', abspath, "File not found"))

    if base_dir and os.path.isdir(base_dir):
        base_dir = os.path.abspath(base_dir)
        for root, _, names in os.walk(base_dir):
            if not getattr(args, 'recursive', False) and root != base_dir:
                continue
            for n in names:
                full = os.path.join(root, n)
                if out_path and os.path.abspath(full) == os.path.abspath(out_path):
                    continue
                if output_dir and full.startswith(os.path.abspath(output_dir)):
                    continue
                _, ext = os.path.splitext(n)
                if ext.lower() in skip_exts:
                    continue
                entries.append(full)

    files = []
    missing = []
    for e in entries:
        if isinstance(e, tuple):
            missing.append((e[1], e[2]))
        else:
            files.append(e)

    files = sorted(set(files))
    base = base_dir or os.getcwd()
    return files, missing, base


def _make_output_path(relpath, algorithm, nsym, output_dir):
    if not output_dir:
        return None
    if algorithm == 'crc32':
        out_name = relpath + '.crc32'
    elif algorithm == 'hamming':
        out_name = relpath + '.ham'
    elif algorithm == 'rs':
        out_name = relpath + '.rs{}'.format(nsym)
    else:
        out_name = relpath + '.out'
    return os.path.join(output_dir, out_name)


def cmd_batch(args):
    files, missing, base = _collect_files_batch(args)
    if not files and not missing:
        print("Error: no files found", file=sys.stderr)
        sys.exit(1)

    algorithm = args.algorithm
    nsym = getattr(args, 'nsym', 6)
    fmt = getattr(args, 'format', 'text')
    out_path = getattr(args, 'out', None)
    output_dir = getattr(args, 'output_dir', None)

    if output_dir:
        os.makedirs(output_dir, exist_ok=True)

    results = []

    for abspath in files:
        try:
            relpath = os.path.relpath(abspath, base)
        except ValueError:
            relpath = abspath
        out_file = _make_output_path(relpath, algorithm, nsym, output_dir) if output_dir else ''
        entry = {
            'path': relpath,
            'abspath': abspath,
            'size': 0,
            'algorithm': algorithm,
            'success': False,
            'error': '',
            'output_file': out_file,
        }
        try:
            with open(abspath, 'rb') as f:
                data = f.read()
            entry['size'] = len(data)

            if algorithm == 'crc32':
                val = crc32(data)
                entry['crc32'] = '0x{:08X}'.format(val)
                entry['success'] = True
                if out_file:
                    with open(out_file, 'w', encoding='utf-8') as f:
                        f.write(entry['crc32'] + '\n')
            elif algorithm == 'hamming':
                blocks = hamming_encode_bytes(data)
                hex_str = hamming_blocks_to_hex(blocks)
                entry['hamming_blocks'] = len(blocks)
                entry['hamming_hex'] = hex_str
                entry['success'] = True
                if out_file:
                    os.makedirs(os.path.dirname(out_file), exist_ok=True)
                    with open(out_file, 'w', encoding='utf-8') as f:
                        f.write(hex_str + '\n')
            elif algorithm == 'rs':
                enc = rs_encode(data, nsym)
                entry['rs_nsym'] = nsym
                entry['rs_encoded_hex'] = enc.hex()
                entry['rs_encoded_size'] = len(enc)
                entry['success'] = True
                if out_file:
                    os.makedirs(os.path.dirname(out_file), exist_ok=True)
                    with open(out_file, 'wb') as f:
                        f.write(enc)
        except Exception as e:
            entry['error'] = str(e)

        results.append(entry)

    for abspath, err_msg in missing:
        try:
            relpath = os.path.relpath(abspath, base)
        except ValueError:
            relpath = abspath
        results.append({
            'path': relpath,
            'abspath': abspath,
            'size': 0,
            'algorithm': algorithm,
            'success': False,
            'error': err_msg,
            'output_file': '',
        })

    results.sort(key=lambda r: r['path'])

    if fmt == 'json':
        _output_result(results, 'json', out_path)
    elif fmt == 'csv':
        fieldnames = []
        if results:
            fieldnames = list(results[0].keys())
            for r in results:
                for k in r:
                    if k not in fieldnames:
                        fieldnames.append(k)
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=fieldnames, extrasaction='ignore')
        writer.writeheader()
        for r in results:
            writer.writerow(r)
        csv_text = buf.getvalue()
        if out_path:
            with open(out_path, 'w', encoding='utf-8', newline='') as f:
                f.write(csv_text)
        else:
            sys.stdout.write(csv_text)
    else:
        for r in results:
            tag = '[OK]' if r['success'] else '[FAIL]'
            line = "{} {:6d}B {}".format(r['path'], r['size'], tag)
            if algorithm == 'crc32' and r['success']:
                line += " crc32={}".format(r['crc32'])
            elif algorithm == 'hamming' and r['success']:
                line += " blocks={}".format(r['hamming_blocks'])
            elif algorithm == 'rs' and r['success']:
                line += " nsym={} size={}".format(r['rs_nsym'], r['rs_encoded_size'])
            if r['error']:
                line += " err={}".format(r['error'])
            if r['output_file']:
                line += " -> {}".format(r['output_file'])
            print(line)


def cmd_manifest_generate(args):
    base_dir = args.dir
    if not base_dir or not os.path.isdir(base_dir):
        print("Error: --dir must be an existing directory", file=sys.stderr)
        sys.exit(1)

    base_dir = os.path.abspath(base_dir)
    algorithm = args.algorithm
    nsym = getattr(args, 'nsym', 6)
    out_path = getattr(args, 'out', None)
    recursive = getattr(args, 'recursive', False)
    fmt = getattr(args, 'format', 'json')

    entries = []
    for root, _, names in os.walk(base_dir):
        if not recursive and root != base_dir:
            continue
        for n in sorted(names):
            full = os.path.join(root, n)
            if out_path and os.path.abspath(full) == os.path.abspath(out_path):
                continue
            relpath = os.path.relpath(full, base_dir)
            try:
                with open(full, 'rb') as f:
                    data = f.read()
                entry = {
                    'path': relpath,
                    'size': len(data),
                }
                if algorithm == 'crc32':
                    entry['crc32'] = '0x{:08X}'.format(crc32(data))
                elif algorithm == 'hamming':
                    blocks = hamming_encode_bytes(data)
                    entry['hamming_hex'] = hamming_blocks_to_hex(blocks)
                    entry['hamming_blocks'] = len(blocks)
                elif algorithm == 'rs':
                    enc = rs_encode(data, nsym)
                    entry['rs_nsym'] = nsym
                    entry['rs_encoded_hex'] = enc.hex()
                entries.append(entry)
            except Exception as e:
                entries.append({
                    'path': relpath,
                    'size': 0,
                    'error': str(e),
                })

    manifest = {
        'version': 1,
        'algorithm': algorithm,
        'base_dir': base_dir,
        'recursive': recursive,
        'entry_count': len(entries),
        'entries': entries,
    }
    if algorithm == 'rs':
        manifest['rs_nsym'] = nsym

    if fmt == 'json':
        _output_result(manifest, 'json', out_path)
    else:
        _output_result(manifest, 'json', out_path)


def cmd_manifest_verify(args):
    manifest_path = args.manifest
    if not os.path.isfile(manifest_path):
        print("Error: manifest file not found: {}".format(manifest_path), file=sys.stderr)
        sys.exit(1)

    with open(manifest_path, 'r', encoding='utf-8') as f:
        manifest = json.load(f)

    base_dir = manifest.get('base_dir', '')
    algorithm = manifest.get('algorithm', 'crc32')
    nsym = manifest.get('rs_nsym', 6)
    fmt = getattr(args, 'format', 'text')
    out_path = getattr(args, 'out', None)

    existing_paths = {}
    for e in manifest.get('entries', []):
        existing_paths[e['path']] = e

    current_files = set()
    if os.path.isdir(base_dir):
        recursive = manifest.get('recursive', False)
        for root, _, names in os.walk(base_dir):
            if not recursive and root != base_dir:
                continue
            for n in names:
                if n == os.path.basename(manifest_path):
                    continue
                full = os.path.join(root, n)
                rel = os.path.relpath(full, base_dir)
                current_files.add(rel)

    results = []
    changed = 0
    unchanged = 0
    missing = 0
    added = 0

    for entry in manifest.get('entries', []):
        path = entry['path']
        result = {
            'path': path,
            'status': 'unknown',
            'expected': '',
            'actual': '',
        }
        full = os.path.join(base_dir, path)
        if not os.path.isfile(full):
            result['status'] = 'missing'
            missing += 1
            if 'crc32' in entry:
                result['expected'] = entry['crc32']
            results.append(result)
            continue

        try:
            with open(full, 'rb') as f:
                data = f.read()

            if algorithm == 'crc32' and 'crc32' in entry:
                actual = '0x{:08X}'.format(crc32(data))
                expected = entry['crc32']
                result['expected'] = expected
                result['actual'] = actual
                if actual == expected:
                    result['status'] = 'unchanged'
                    unchanged += 1
                else:
                    result['status'] = 'changed'
                    changed += 1
            elif algorithm == 'hamming' and 'hamming_hex' in entry:
                blocks = hamming_encode_bytes(data)
                actual = hamming_blocks_to_hex(blocks)
                expected = entry['hamming_hex']
                result['expected'] = expected[:20] + '...'
                result['actual'] = actual[:20] + '...'
                if actual == expected:
                    result['status'] = 'unchanged'
                    unchanged += 1
                else:
                    result['status'] = 'changed'
                    changed += 1
            elif algorithm == 'rs' and 'rs_encoded_hex' in entry:
                actual_enc = rs_encode(data, nsym)
                actual = actual_enc.hex()
                expected = entry['rs_encoded_hex']
                result['expected'] = expected[:20] + '...'
                result['actual'] = actual[:20] + '...'
                if actual == expected:
                    result['status'] = 'unchanged'
                    unchanged += 1
                else:
                    result['status'] = 'changed'
                    changed += 1
            else:
                result['status'] = 'skipped'
                result['error'] = 'Algorithm mismatch'
        except Exception as e:
            result['status'] = 'error'
            result['error'] = str(e)

        results.append(result)

    for rel in sorted(current_files):
        if rel not in existing_paths:
            results.append({
                'path': rel,
                'status': 'added',
                'expected': '',
                'actual': '',
            })
            added += 1

    summary = {
        'total': len(results),
        'unchanged': unchanged,
        'changed': changed,
        'missing': missing,
        'added': added,
    }

    if fmt == 'json':
        _output_result({'summary': summary, 'results': results}, 'json', out_path)
    elif fmt == 'csv':
        fieldnames = ['path', 'status', 'expected', 'actual']
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=fieldnames, extrasaction='ignore')
        writer.writeheader()
        for r in results:
            writer.writerow(r)
        if out_path:
            with open(out_path, 'w', encoding='utf-8', newline='') as f:
                f.write(buf.getvalue())
        else:
            sys.stdout.write(buf.getvalue())
    else:
        print("=" * 60)
        print("Manifest Verification")
        print("=" * 60)
        print("Algorithm:  {}".format(algorithm))
        print("Base dir:   {}".format(base_dir))
        print("Total:      {} files".format(summary['total']))
        print("  Unchanged: {}".format(unchanged))
        print("  Changed:   {}".format(changed))
        print("  Missing:   {}".format(missing))
        print("  Added:     {}".format(added))
        print()
        for r in results:
            status = r['status']
            if status == 'unchanged':
                tag = '[OK]'
            elif status == 'changed':
                tag = '[CHANGED]'
            elif status == 'missing':
                tag = '[MISSING]'
            elif status == 'added':
                tag = '[ADDED]'
            else:
                tag = '[ERR]'
            print("  {}  {}".format(tag, r['path']))
            if status == 'changed':
                print("         expected: {}".format(r['expected']))
                print("         actual:   {}".format(r['actual']))

    if changed > 0 or missing > 0:
        sys.exit(2)


def _add_io_args(parser):
    parser.add_argument('--text', nargs='?', const='', default=None, help='Text input (UTF-8)')
    parser.add_argument('--hex', help='Hex string input')
    parser.add_argument('--file', help='File input')
    parser.add_argument('--format', choices=['text', 'hex', 'binary', 'json'], default='text',
                        help='Output format (default: text)')
    parser.add_argument('--out', help='Output file path')


def build_parser():
    parser = argparse.ArgumentParser(
        description='CRC & ECC Toolkit - pipeline-ready CLI',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  echo -n "hello" | python cli.py crc32
  python cli.py crc32 --text "123456789" --format json
  python cli.py hamming encode --text "Hi" --format hex
  python cli.py hamming decode --text <hex> --format binary --out recovered.bin
  python cli.py rs encode --text "Hello" --nsym 6 --format hex
  python cli.py rs decode --file encoded.bin --nsym 6 --erase-file erasures.txt --format json
  python cli.py batch crc32 --dir data/ --output-dir out/ --format json
  python cli.py manifest generate --dir data/ --algorithm crc32 --out manifest.json
  python cli.py manifest verify --manifest manifest.json
        """
    )

    sub = parser.add_subparsers(dest='command', help='Command')
    sub.required = True

    p_crc = sub.add_parser('crc32', help='CRC32 checksum')
    _add_io_args(p_crc)

    p_ham = sub.add_parser('hamming', help='Hamming SEC-DED encode/decode')
    ham_sub = p_ham.add_subparsers(dest='ham_action')
    ham_sub.required = True

    p_he = ham_sub.add_parser('encode', help='Encode')
    _add_io_args(p_he)

    p_hd = ham_sub.add_parser('decode', help='Decode')
    p_hd.add_argument('--text', help='Encoded hex as text argument')
    p_hd.add_argument('--hex', help='Encoded hex string')
    p_hd.add_argument('--file', help='Encoded file (hex text for hamming)')
    p_hd.add_argument('--errors', help='Inject bit errors (comma-separated positions)')
    p_hd.add_argument('--format', choices=['text', 'hex', 'binary', 'json'], default='text')
    p_hd.add_argument('--out', help='Output file (binary)')

    p_rs = sub.add_parser('rs', help='Reed-Solomon encode/decode')
    rs_sub = p_rs.add_subparsers(dest='rs_action')
    rs_sub.required = True

    p_re = rs_sub.add_parser('encode', help='Encode')
    _add_io_args(p_re)
    p_re.add_argument('--nsym', type=int, default=6)

    p_rd = rs_sub.add_parser('decode', help='Decode')
    p_rd.add_argument('--text', help='Encoded hex as text argument')
    p_rd.add_argument('--hex', help='Encoded hex string')
    p_rd.add_argument('--file', help='Encoded binary file')
    p_rd.add_argument('--nsym', type=int, default=6)
    p_rd.add_argument('--erase', help='Erasure positions (comma-separated)')
    p_rd.add_argument('--erase-file', help='Erasure positions file')
    p_rd.add_argument('--errors', help='Inject byte errors (comma-separated positions)')
    p_rd.add_argument('--format', choices=['text', 'hex', 'binary', 'json'], default='text')
    p_rd.add_argument('--out', help='Output file (binary, only on success)')

    p_batch = sub.add_parser('batch', help='Batch mode (multi-file / directory)')
    batch_sub = p_batch.add_subparsers(dest='algorithm')
    batch_sub.required = True
    for alg in ('crc32', 'hamming', 'rs'):
        p = batch_sub.add_parser(alg, help='{} each file'.format(alg))
        p.add_argument('--files', nargs='*', default=[])
        p.add_argument('--dir', help='Directory to scan')
        p.add_argument('--recursive', action='store_true')
        p.add_argument('--output-dir', help='Write encoded files to this dir (preserving relative paths)')
        p.add_argument('--format', choices=['text', 'json', 'csv'], default='text')
        p.add_argument('--out', help='Summary output file (json/csv)')
        if alg == 'rs':
            p.add_argument('--nsym', type=int, default=6)

    p_man = sub.add_parser('manifest', help='Manifest generation and verification')
    man_sub = p_man.add_subparsers(dest='man_action')
    man_sub.required = True

    p_mg = man_sub.add_parser('generate', help='Generate manifest from directory')
    p_mg.add_argument('--dir', required=True, help='Directory to scan')
    p_mg.add_argument('--algorithm', choices=['crc32', 'hamming', 'rs'], default='crc32',
                      help='Algorithm to use (default: crc32)')
    p_mg.add_argument('--recursive', action='store_true')
    p_mg.add_argument('--format', choices=['json'], default='json')
    p_mg.add_argument('--out', help='Manifest output file')
    p_mg.add_argument('--nsym', type=int, default=6, help='RS nsym (only for rs algorithm)')

    p_mv = man_sub.add_parser('verify', help='Verify files against manifest')
    p_mv.add_argument('--manifest', required=True, help='Manifest file to verify against')
    p_mv.add_argument('--format', choices=['text', 'json', 'csv'], default='text')
    p_mv.add_argument('--out', help='Verification report output file')

    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()

    if args.command == 'crc32':
        cmd_crc32(args)
    elif args.command == 'hamming':
        if args.ham_action == 'encode':
            cmd_hamming_encode(args)
        elif args.ham_action == 'decode':
            cmd_hamming_decode(args)
    elif args.command == 'rs':
        if args.rs_action == 'encode':
            cmd_rs_encode(args)
        elif args.rs_action == 'decode':
            cmd_rs_decode(args)
    elif args.command == 'batch':
        cmd_batch(args)
    elif args.command == 'manifest':
        if args.man_action == 'generate':
            cmd_manifest_generate(args)
        elif args.man_action == 'verify':
            cmd_manifest_verify(args)


if __name__ == '__main__':
    main()
