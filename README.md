# CRC & ECC Toolkit

CRC32 | Hamming SEC-DED | Reed-Solomon

Pipeline-ready CLI: stdin/stdout, `--format hex|binary|json`, batch with output directory, manifest verification.

## Project Structure

```
├── crc32.py            # CRC32: bitwise + table, both match zlib
├── hamming.py          # Hamming SEC-DED (1-bit correct / 2-bit detect)
├── reed_solomon.py     # Reed-Solomon (multi-symbol + erasure)
├── cli.py              # CLI (stdin/pipe, --format, batch, manifest)
├── demo.py             # Interactive demo
├── test_all.py         # 71 tests
└── README.md
```

## Quick Start

```bash
python -m pytest test_all.py -v
python demo.py
```

## CLI Usage

### Input Sources (unified across all commands)

| Source | Flag | Example |
|--------|------|---------|
| Text | `--text "hello"` | UTF-8 encoded |
| Hex string | `--hex 48656c6c6f` | Raw hex input |
| File | `--file data.bin` | Binary read |
| Stdin pipe | *(none needed)* | `echo -n "hello" \| python cli.py crc32` |

For decode commands, stdin hex input is auto-detected — pipe `--format hex` output of encode directly into decode.

### Output Formats (unified `--format` flag)

| Format | Description | Example |
|--------|-------------|---------|
| `text` | Human-readable (default) | `0xCBF43926` |
| `hex` | Pure hex to stdout | `CBF43926` |
| `binary` | Raw bytes to stdout | 4-byte big-endian |
| `json` | Structured JSON | `{"algorithm":"crc32","crc32":"0xCBF43926",...}` |

### 1. CRC32

```bash
# Basic usage
python cli.py crc32 --text "123456789"

# Pipeline: pipe data in, get hex out
echo -n "123456789" | python cli.py crc32 --format hex
# CBF43926

# Structured JSON output (script-friendly)
python cli.py crc32 --text "test" --format json
# {"algorithm": "crc32", "crc32": "0xD87F7E0C", "consistent": true, ...}

# Empty string returns 0x00000000
python cli.py crc32 --text "" --format hex
# 00000000

# Binary output (4 bytes, big-endian)
python cli.py crc32 --text "123456789" --format binary > crc.bin
```

### 2. Hamming SEC-DED

**Encode** (text → hex for copy-paste back to decode):

```bash
# Human-readable
python cli.py hamming encode --text "Hi"

# Pipeline-ready hex output
python cli.py hamming encode --text "Hi" --format hex
# 0cc17240

# JSON with metadata (includes output_file path if --out is given)
python cli.py hamming encode --text "Hi" --format json

# Pipe data in
echo -n "Hi" | python cli.py hamming encode --format hex
```

**Decode** (hex from text arg / file / stdin → recovered data):

```bash
# Decode with --text (pass hex directly)
python cli.py hamming decode --text 0cc17240 --format hex
# 4869

# Full pipeline round-trip (encode hex → decode via stdin)
python cli.py hamming encode --text "Test!" --format hex | \
  python cli.py hamming decode --format json
# {"recovered_text": "Test!", "has_uncorrectable": false, ...}

# File-based round-trip
python cli.py hamming encode --text "Hello" --out hello.hex
python cli.py hamming decode --file hello.hex --out recovered.bin

# Inject errors to test correction
python cli.py hamming decode --text 0cc17240 --errors 5 --format json
```

### 3. Reed-Solomon

**Encode**:

```bash
python cli.py rs encode --text "Hello RS" --nsym 6 --format hex
python cli.py rs encode --file data.bin --nsym 8 --out data.rs8

# Pipeline
echo -n "AB" | python cli.py rs encode --nsym 4 --format hex
```

**Decode (auto-detects hex from stdin)**:

```bash
# Pipeline: encode hex → decode
python cli.py rs encode --text "payload" --nsym 4 --format hex | \
  python cli.py rs decode --nsym 4 --format hex
# 7061796c6f6164

# Erasure file
python cli.py rs decode --file data.rs6 --nsym 6 \
    --erase-file erasures.txt --out recovered.bin

# Decode failure: no overwrite
python cli.py rs decode --file broken.bin --nsym 4 --out maybe.bin
# [WARN] Decode failed, not writing maybe.bin
```

### 4. Batch Mode

```bash
# Multiple files → JSON
python cli.py batch crc32 --files a.bin b.bin c.bin --format json

# Directory scan → CSV (skips .json/.csv result files auto)
python cli.py batch crc32 --dir data/ --format csv --out results.csv

# Recursive with RS
python cli.py batch rs --dir files/ --recursive --nsym 6 --format json

# Missing files are reported as failures, batch doesn't abort
python cli.py batch crc32 --files good.bin missing.bin --format json
# [ {"path": "good.bin", "success": true, ...},
#   {"path": "missing.bin", "success": false, "error": "File not found", ...} ]
```

**Output directory** — encode each file, preserve relative paths:

```bash
# data/a.bin       → out/a.bin.ham
# data/sub/b.bin   → out/sub/b.bin.ham
python cli.py batch hamming --dir data/ --recursive --output-dir out/ --format text

# JSON/CSV records include output_file path for each source
python cli.py batch rs --dir files/ --nsym 6 --output-dir rs_out/ --format json
```

Each batch record includes: `path`, `abspath`, `size`, `algorithm`, `success`, `error`, `output_file`.

### 5. Manifest Mode (Checklist Verification)

Generate a manifest from a directory, then verify later to detect changes, missing files, and new files.

```bash
# Generate CRC32 manifest for a directory
python cli.py manifest generate --dir data/ --algorithm crc32 \
    --recursive --out manifest.json

# Verify files against the manifest
python cli.py manifest verify --manifest manifest.json
# ============================================================
# Manifest Verification
# ============================================================
# Algorithm:  crc32
# Base dir:   /path/to/data
# Total:      12 files
#   Unchanged: 10
#   Changed:   1
#   Missing:   0
#   Added:     1
#
#   [OK]       file1.bin
#   [CHANGED]  file2.bin
#            expected: 0x12345678
#            actual:   0xABCDEF01
#   [MISSING]  old.bin
#   [ADDED]    new.bin
```

**Exit codes** for `manifest verify`:
- `0`: all files unchanged
- `2`: files changed or missing (script-friendly)

**Output formats**:

```bash
# JSON report with full details
python cli.py manifest verify --manifest manifest.json --format json

# CSV report
python cli.py manifest verify --manifest manifest.json --format csv --out report.csv
```

**Supported algorithms**: `crc32`, `hamming`, `rs` (with `--nsym` for RS).

### 6. Scripting Patterns

```bash
# Chain encode → decode with pipe
HEX=$(python cli.py hamming encode --text "secret" --format hex)
python cli.py hamming decode --text "$HEX" --format hex | xxd -r -p

# Same with RS
python cli.py rs encode --text "data" --nsym 6 --format hex | \
  python cli.py rs decode --nsym 6 --format binary > recovered.bin

# Batch-encode a directory, then verify manifest
python cli.py manifest generate --dir ./src --algorithm crc32 --out src.json
# ... later ...
python cli.py manifest verify --manifest src.json || echo "Files changed!"

# Filter manifest results with jq
python cli.py manifest verify --manifest man.json --format json | \
  jq '.results[] | select(.status == "changed") | .path'

# Get just the CRC hex value for scripting
python cli.py crc32 --file important.dat --format hex
# A1B2C3D4

# Verify integrity in CI
python cli.py manifest verify --manifest build_manifest.json --format text
```

## Python API

### CRC32

```python
from crc32 import crc32, crc32_naive, crc32_compare

assert crc32(b"123456789") == 0xCBF43926
assert crc32_naive(b"123456789") == 0xCBF43926  # same result, slower

cmp = crc32_compare(large_data)
print(f"Consistent: {cmp['consistent']}, Speedup: {cmp['speedup']:.1f}x")
```

### Hamming

```python
from hamming import hamming_encode_bytes, hamming_decode_bytes
from hamming import hamming_blocks_to_hex, hamming_hex_to_blocks

blocks = hamming_encode_bytes(b"Hello")
hex_str = hamming_blocks_to_hex(blocks)       # serializable
restored = hamming_hex_to_blocks(hex_str)      # deserialize
data, errors = hamming_decode_bytes(restored)
# errors[i]['error_type']: 'none' | 'correctable' | 'double' | 'parity_bit'
```

### Reed-Solomon

```python
from reed_solomon import rs_encode, rs_decode

encoded = rs_encode(b"payload", nsym=6)
decoded, info = rs_decode(corrupted, nsym=6, erase_pos=[0, 3, 5])

if info['failed']:
    print("Failed:", info['failure_reason'])
else:
    print("Corrected positions:", info['error_positions'])
```

## Error Capability Comparison

| Feature | CRC32 | Hamming SEC-DED | Reed-Solomon |
|---------|-------|-----------------|--------------|
| Type | Detection | Correction | Correction |
| Correct | — | 1 bit | t symbols |
| Detect | Strong | 2 bits (distinct from 1-bit) | 2t symbols |
| Distance | — | 4 | 2t+1 |
| Overhead | Fixed 32 bits | 5 bits/byte | 2t bytes |
| Erasure | — | — | nsym symbols (pure erasure) |
| Standard | IEEE 802.3 | ECC RAM | CD/DVD/QR |

## Algorithm Notes

### CRC32

Data as polynomial coefficients, divided by generator `0x04C11DB7` (reflected: `0xEDB88320`) in GF(2). Both bitwise and table implementations use the reflected polynomial, so results match zlib/ZIP/PNG exactly. Table lookup precomputes 256 byte-CRCs, processing one byte at a time (~8x speedup).

### Hamming SEC-DED

Extended Hamming code adds an overall parity bit at position 0, raising minimum distance from 3 to 4:
- Overall parity OK + syndrome = 0 → no error
- Overall parity FAIL + syndrome ≠ 0 → 1-bit error (correctable)
- Overall parity OK + syndrome ≠ 0 → 2-bit error (detected, **not mis-corrected**)

### Reed-Solomon

Data as polynomial coefficients evaluated at multiple points in GF(2⁸). With 2t parity symbols, can correct t unknown errors. When error positions are known (erasures), each needs only 1 parity symbol, so pure erasures can correct nsym symbols: `2·t_unknown + e_erasure ≤ nsym`. On decode failure, the CLI does **not** write the output file, preventing data loss.

### Manifest

Generates a JSON checklist of all files in a directory with their algorithm-specific signatures. On verification, compares current files against the manifest and reports four categories:
- **Unchanged**: file exists and signature matches
- **Changed**: file exists but signature differs
- **Missing**: file was in manifest but no longer exists
- **Added**: file exists now but wasn't in manifest
