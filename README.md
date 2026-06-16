# CRC & ECC Toolkit

CRC32 | Hamming SEC-DED | Reed-Solomon

Pipeline-ready CLI: stdin/stdout, `--format hex|binary|json`, batch mode with JSON/CSV export.

## Project Structure

```
├── crc32.py            # CRC32: bitwise + table, both match zlib
├── hamming.py          # Hamming SEC-DED (1-bit correct / 2-bit detect)
├── reed_solomon.py     # Reed-Solomon (multi-symbol + erasure)
├── cli.py              # CLI (stdin/pipe, --format, batch, JSON/CSV)
├── demo.py             # Interactive demo
├── test_all.py         # 57 tests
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

# JSON with metadata
python cli.py hamming encode --text "Hi" --format json

# Pipe data in
echo -n "Hi" | python cli.py hamming encode --format hex
```

**Decode** (hex text/file → recovered data):

```bash
# Decode with --text (pass hex directly from encode output)
python cli.py hamming decode --text 0cc17240 --format hex
# 4869

# Full round-trip with JSON
python cli.py hamming encode --text "Test!" --format hex | \
  python cli.py hamming decode --format json
# {"recovered_text": "Test!", "has_uncorrectable": false, ...}

# File-based round-trip
python cli.py hamming encode --text "Hello" --out hello.hex
python cli.py hamming decode --file hello.hex --out recovered.bin

# Inject errors to test correction
python cli.py hamming decode --text 0cc17240 --errors 5 --format json
# {"has_uncorrectable": false, "errors": [{"error_type": "correctable", ...}]}
```

### 3. Reed-Solomon

**Encode**:

```bash
python cli.py rs encode --text "Hello RS" --nsym 6 --format hex
python cli.py rs encode --file data.bin --nsym 8 --out data.rs8

# Pipeline
echo -n "AB" | python cli.py rs encode --nsym 4 --format hex
```

**Decode with erasure file**:

```bash
# Create erasure positions file (one per line, # comments OK)
echo "0\n3\n5" > erasures.txt

python cli.py rs decode --file data.rs6 --nsym 6 \
    --erase-file erasures.txt --out recovered.bin

# Using --text to pass hex directly
ENCODED=$(python cli.py rs encode --text "test" --nsym 4 --format hex)
python cli.py rs decode --text "$ENCODED" --nsym 4 --format hex
# 74657374  (= "test" in hex)
```

**Decode failure: no overwrite**:

```bash
python cli.py rs decode --file broken.bin --nsym 4 --out maybe.bin
# [WARN] Decode failed, not writing maybe.bin
# (file is NOT created)
```

### 4. Batch Mode

```bash
# Multiple files → JSON
python cli.py batch crc32 --files a.bin b.bin c.bin --format json

# Directory scan → CSV (skips .json/.csv result files automatically)
python cli.py batch crc32 --dir data/ --format csv --out results.csv

# Recursive with RS
python cli.py batch rs --dir files/ --recursive --nsym 6 --format json
```

**JSON output includes** per-file: `path` (relative), `algorithm`, `success`, `error`, `abspath`.

```json
[
  {"path": "a.bin", "abspath": "/full/path/a.bin", "size": 1234,
   "algorithm": "crc32", "success": true, "error": "", "crc32": "0x12345678"},
  {"path": "corrupt.bin", "abspath": "/full/path/corrupt.bin", "size": 0,
   "algorithm": "crc32", "success": false, "error": "Permission denied", "crc32": ""}
]
```

**Failed files don't stop the batch** — they get `success: false` with `error` filled in.

### Scripting Patterns

```bash
# Chain encode → decode
HEX=$(python cli.py hamming encode --text "secret" --format hex)
python cli.py hamming decode --text "$HEX" --format hex | xxd -r -p

# CRC all files, filter with jq
python cli.py batch crc32 --dir ./src --format json | \
  jq '.[] | select(.crc32 == "0xDEADBEEF")'

# RS encode → corrupt → decode (erasure)
python cli.py rs encode --text "payload" --nsym 6 --format hex > enc.hex
python cli.py rs decode --text "$(cat enc.hex)" --nsym 6 --erase 0,3 --format hex

# Get just the CRC value for a file
python cli.py crc32 --file important.dat --format hex
# Just prints: A1B2C3D4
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
