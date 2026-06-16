# CRC 与纠错码工具库

CRC32 校验 | 扩展汉明码 (SEC-DED) | 里德-所罗门码

## 项目结构

```
├── crc32.py            # CRC32 标准兼容校验（反射查表法 + 朴素法对比）
├── hamming.py          # 扩展汉明码 SEC-DED（单比特纠错 + 双比特检测）
├── reed_solomon.py     # 里德-所罗门码（多符号纠错 + 擦除支持）
├── cli.py              # 命令行工具入口
├── demo.py             # 完整交互式演示
└── test_all.py         # 自动化测试（35 项）
```

## 快速开始

```bash
# 运行完整演示
python demo.py

# 运行全部测试
python -m pytest test_all.py -v
```

## 命令行用法

### CRC32 校验

```bash
# 文本校验
python cli.py crc32 --text "123456789"
# 输出: 标准 CRC32: 0xCBF43926 (与 zlib 一致)

# 十六进制输入
python cli.py crc32 --hex 48656c6c6f

# 文件校验
python cli.py crc32 --file readme.md
```

标准校验值验证：`crc32(b"123456789") == 0xCBF43926`，与 zlib/ZIP/PNG 完全一致。

### 扩展汉明码 (SEC-DED)

```bash
# 编码
python cli.py hamming encode --text "Hi"

# 解码（可注入错误测试）
python cli.py hamming decode --hex <encoded_hex> --errors 5
```

SEC-DED 特性：
- 单比特错误：自动定位并纠正，报告 `correctable`
- 双比特错误：明确检测，报告 `double`，**不会误纠**
- 整体校验位出错：报告 `parity_bit`

### 里德-所罗门码

```bash
# 编码（6 个校验符号，可纠正 3 个错误）
python cli.py rs encode --text "Hello RS!" --nsym 6

# 解码（纯错误纠正）
python cli.py rs decode --hex <encoded_hex> --nsym 6

# 解码（已知擦除位置，可恢复更多符号）
python cli.py rs decode --hex <encoded_hex> --nsym 6 --erase 0,2,4

# 解码（注入错误测试）
python cli.py rs decode --hex <encoded_hex> --nsym 6 --errors 1,4,7
```

擦除支持：
- 纯擦除：可纠正 `nsym` 个符号
- 擦除 + 未知错误：需满足 `2×t_unknown + e_erasure ≤ nsym`

## 编程接口

### CRC32

```python
from crc32 import crc32, crc32_append, crc32_verify

# 计算校验值（标准兼容）
checksum = crc32(b"Hello")  # 0xF7D18982

# 附加校验到数据
data_with_crc = crc32_append(b"Hello", checksum)

# 验证
is_valid, original, actual, expected = crc32_verify(data_with_crc)
```

### 扩展汉明码

```python
from hamming import hamming_encode, hamming_decode, hamming_encode_bytes, hamming_decode_bytes, flip_bit

# 比特级编解码
encoded = hamming_encode([1, 0, 1, 1, 0, 0, 1, 0])  # 13 位
decoded, error_pos, error_type = hamming_decode(encoded)

# error_type: "none" | "correctable" | "double" | "parity_bit"

# 字节级编解码
blocks = hamming_encode_bytes(b"Hi")
decoded, errors = hamming_decode_bytes(blocks)
```

### 里德-所罗门码

```python
from reed_solomon import rs_encode, rs_decode

# 编码
encoded = rs_encode(b"Hello", nsym=6)  # 5 数据 + 6 校验 = 11 字节

# 解码（无擦除）
decoded, info = rs_decode(corrupted_data, nsym=6)
# info = {'has_error': bool, 'error_positions': list, 'error_values': list,
#         'failed': bool, 'failure_reason': str}

# 解码（带擦除位置）
decoded, info = rs_decode(corrupted_data, nsym=6, erase_pos=[0, 2, 4])
```

## 错误能力对比

| 特性 | CRC32 | 扩展汉明码 | 里德-所罗门码 |
|------|-------|-----------|-------------|
| 类型 | 错误检测码 | SEC-DED 纠错码 | 多符号纠错码 |
| 纠错 | 无 | 1 比特 | t 个符号 |
| 检错 | 强 | 2 比特（明确区分） | 2t 个符号 |
| 汉明距离 | — | 4 | 2t+1 |
| 冗余 | 固定 32 位 | 5 位/字节 | 2t 字节 |
| 标准 | IEEE 802.3 | ECC 内存 | CD/DVD/QR 码 |

## 原理说明

### CRC32 — 多项式除法与查表加速

CRC 将数据视为多项式系数，用生成多项式做模 2 除法，余数即为校验值。标准 CRC-32 使用反射多项式 `0xEDB88320`（正向 `0x04C11DB7` 的位反转），初始值和最终异或均为 `0xFFFFFFFF`。

查表法预计算 256 个字节值对应的 CRC，每次处理一个字节（8 比特）而非逐比特，速度提升约 8 倍。

### 扩展汉明码 — SEC-DED

标准汉明码（最小距离 3）能纠正 1 位错误，但无法区分 1 位错还是 2 位错。扩展汉明码在位置 0 增加一个覆盖全部比特的整体校验位，使最小距离提升到 4：

- 整体校验 OK + 伴随式 = 0 → 无错
- 整体校验 FAIL + 伴随式 ≠ 0 → 1 位错（可纠正）
- 整体校验 OK + 伴随式 ≠ 0 → 2 位错（不可纠正，明确报告）
- 整体校验 FAIL + 伴随式 = 0 → 整体校验位本身出错

### 里德-所罗门码 — 多项式点值与擦除

RS 码将数据视为多项式系数，在多个点上求值产生冗余。2t 个校验符号可纠正 t 个未知错误。当已知擦除位置时，每个擦除只需 1 个校验符号（而非 2 个），因此纯擦除可纠正 nsym 个符号。

约束：`2 × t_unknown + e_erasure ≤ nsym`
