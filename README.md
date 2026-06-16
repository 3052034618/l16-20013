# CRC 与纠错码工具库

CRC32 校验 | 扩展汉明码 (SEC-DED) | 里德-所罗门码

真正可用的命令行小工具：支持文本/十六进制/文件输入、编解码往返、多文件批处理、JSON/CSV 导出。

## 项目结构

```
├── crc32.py            # CRC32：逐位法 + 查表法，均与 zlib 标准一致
├── hamming.py          # 扩展汉明码 SEC-DED（单比特纠错 + 双比特检测）
├── reed_solomon.py     # 里德-所罗门码（多符号纠错 + 擦除支持）
├── cli.py              # 命令行工具（文本/hex/文件、批处理、JSON/CSV）
├── demo.py             # 交互式演示
├── test_all.py         # 自动化测试（44 项）
└── README.md
```

## 快速开始

```bash
# 运行所有测试
python -m pytest test_all.py -v

# 运行完整演示
python demo.py
```

## 命令行用法

### 1. CRC32 —— 逐位法 vs 查表法对比（均与标准一致）

```bash
python cli.py crc32 --text "123456789"
# 逐位法(朴素): 0xCBF43926   耗时 0.0187 ms
# 查表法(标准): 0xCBF43926   耗时 0.0069 ms
# 结果一致性: [OK] 完全一致
# 查表加速比: 2.7x
# 标准样例:   0xCBF43926  [OK] 匹配
# zlib 对齐:   [OK] 与 Python zlib.crc32() 完全一致

python cli.py crc32 --hex 48656c6c6f
python cli.py crc32 --file data.bin
```

两种实现在所有输入（空数据、二进制、大文件）上都得到完全一致的结果。

### 2. 扩展汉明码 SEC-DED

**编码**（text/hex/file 三种输入）：

```bash
python cli.py hamming encode --text "Hi" --out hi.hex
# 可直接复制到 decode 的十六进制:
# 4488...

python cli.py hamming encode --hex 4869
python cli.py hamming encode --file data.bin --out data.ham.hex
```

**解码**（hex 或 hex 文件输入，自动还原文本，成功时写二进制）：

```bash
python cli.py hamming decode --file hi.hex --out recovered.bin
# 所有块: 无错误 [OK]
# 恢复文本: 'Hi'
# 已写入: recovered.bin

python cli.py hamming decode --hex 4488 --errors 5,6
# 块0: 双比特错误, 不可纠正 [X] (汉明码仅能纠正单比特错)
# [WARN] 存在不可纠正错误，恢复数据可能不正确！
# [WARN] 不写入 recovered.bin
```

### 3. 里德-所罗门码

**编码**：

```bash
python cli.py rs encode --text "Hello RS" --nsym 6 --out data.rs6
python cli.py rs encode --file payload.bin --nsym 8 --out payload.rs8
```

**解码（带擦除文件）**：

```bash
# 已知丢失字节位置写入 erasures.txt（每行一个或逗号分隔，# 为注释）
python cli.py rs decode --file data.rs6 --nsym 6 \
    --erase-file erasures.txt --out recovered.bin
# 擦除位置: [0, 3, 5]
# 状态:   发现错误并已纠正 [OK]
# 已写入: recovered.bin
```

**超过纠错能力时不覆盖原文件**：

```bash
python cli.py rs decode --file broken.rs4 --nsym 4 --out maybe.bin
# 状态:   纠正失败 [X]
# 原因:   未知错误数(3)超过纠正能力(2)...
# [WARN] 纠正失败, 未写入 maybe.bin (为防止覆盖原)
```

### 4. 批处理模式 —— 多文件 / 目录，JSON / CSV 输出

```bash
# 多个文件，CRC 结果输出为 JSON
python cli.py batch crc32 \
    --files a.bin b.bin c.bin \
    --format json --out results.json

# 整个目录，输出 CSV（可直接用 Excel 打开）
python cli.py batch crc32 \
    --dir data/ --recursive \
    --format csv --out crc_summary.csv

# RS 批处理：每个文件生成 RS 编码信息
python cli.py batch rs --dir files/ --nsym 6 --format json
```

JSON 输出示例：

```json
[
  {"path": "files/a.bin", "size": 1234, "crc32": "0x12345678", "crc32_match_standard": true},
  {"path": "files/b.bin", "size": 567,  "crc32": "0xABCDEF01", "crc32_match_standard": true}
]
```

## 编程接口

### CRC32（两种实现结果完全一致）

```python
from crc32 import crc32, crc32_naive, crc32_compare

# 两种方式结果相同，均与 zlib 一致
assert crc32(b"123456789") == 0xCBF43926
assert crc32_naive(b"123456789") == 0xCBF43926

# 对比耗时
cmp = crc32_compare(large_data)
print(f"一致: {cmp['consistent']}, 加速: {cmp['speedup']:.1f}x")
```

### 扩展汉明码（支持可复制 hex 往返）

```python
from hamming import hamming_encode_bytes, hamming_decode_bytes
from hamming import hamming_blocks_to_hex, hamming_hex_to_blocks

blocks = hamming_encode_bytes(b"Hello")
hex_str = hamming_blocks_to_hex(blocks)       # 可复制
recovered = hamming_hex_to_blocks(hex_str)    # 从 hex 还原
data, errors = hamming_decode_bytes(recovered)
# errors[i]['error_type']: 'none' | 'correctable' | 'double' | 'parity_bit'
```

### 里德-所罗门码（支持擦除）

```python
from reed_solomon import rs_encode, rs_decode

encoded = rs_encode(b"payload", nsym=6)

# 纯纠错
decoded, info = rs_decode(corrupted, nsym=6)

# 带擦除位置（可多纠正一倍符号）
decoded, info = rs_decode(corrupted, nsym=6, erase_pos=[0, 3, 5])

if info['failed']:
    print("失败:", info['failure_reason'])
else:
    print("纠正位置:", info['error_positions'])
```

## 错误能力对比

| 特性 | CRC32 | 扩展汉明码 | 里德-所罗门码 |
|------|-------|-----------|-------------|
| 类型 | 错误检测码 | SEC-DED 纠错码 | 多符号纠错码 |
| 纠错 | 无 | 1 比特 | t 个符号 |
| 检错 | 强 | 2 比特（明确区分单/双错） | 2t 个符号 |
| 汉明距离 | — | 4 | 2t+1 |
| 冗余 | 固定 32 位 | 5 位/字节 | 2t 字节 |
| 擦除支持 | — | — | ✅ 纯擦除可纠正 nsym 个 |
| 标准 | IEEE 802.3 | ECC 内存 | CD/DVD/QR 码 |

## 原理说明

### CRC32

将数据视为多项式系数，用生成多项式 `0x04C11DB7`（反射形式 `0xEDB88320`）做模 2 除法，余数即为 32 位校验值。逐位法和查表法均使用**反射多项式**，因此结果完全一致，也与 zlib/ZIP/PNG 等通用工具对齐。查表法预计算 256 个字节对应的 CRC，每次处理一个字节，加速约 8 倍。

### 扩展汉明码 SEC-DED

在标准汉明码基础上增加位 0 的整体校验位，使最小距离从 3 提升到 4：
- 整体校验 OK + 伴随式 = 0 → 无错
- 整体校验 FAIL + 伴随式 ≠ 0 → 1 位错（可纠正）
- 整体校验 OK + 伴随式 ≠ 0 → 2 位错（明确报告，**不会误纠**）

### 里德-所罗门码

将数据视为多项式系数，在 GF(2⁸) 上多点求值产生冗余。2t 个校验符号可纠正 t 个未知错误。当知道错误位置（擦除）时，每个擦除只需 1 个校验符号，因此纯擦除可纠正 nsym 个符号，公式：`2·t_未知 + e_擦除 ≤ nsym`。纠正失败时命令行工具不会写入输出文件，防止覆盖原始数据。
