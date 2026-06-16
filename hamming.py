"""
扩展汉明码 (Extended Hamming Code / SEC-DED) 模块

SEC-DED = Single Error Correction, Double Error Detection

原理：
- 在标准汉明码基础上增加一个整体校验位（位置 0）
- 位置 0 覆盖所有比特（包括其他校验位和数据位）
- 解码时通过整体校验位 + 伴随式联合判断：
  - 整体校验 OK + 伴随式 = 0 → 无错误
  - 整体校验 FAIL + 伴随式 ≠ 0 → 单比特错误，可纠正
  - 整体校验 OK + 伴随式 ≠ 0 → 双比特错误，不可纠正
  - 整体校验 FAIL + 伴随式 = 0 → 位置 0（整体校验位本身）出错

校验位排布规则（1-indexed）：
- 位置 0: 整体校验位（SEC-DED 扩展）
- 位置 2^k (1, 2, 4, 8, ...): 汉明校验位
- 其余位置: 数据位
- 第 i 个汉明校验位（位置 2^(i-1)）负责位置编号中第 i 位为 1 的比特
"""


def hamming_encode(data_bits: list) -> list:
    """
    扩展汉明码编码（SEC-DED）

    在标准汉明码基础上增加位置 0 的整体校验位。
    8 位数据 → 4 位汉明校验 + 1 位整体校验 = 13 位码字。

    Args:
        data_bits: 数据位列表（0/1 整数）

    Returns:
        编码后的比特列表（索引 0 是整体校验位，索引 1 起是标准汉明码）
    """
    m = len(data_bits)
    r = 0
    while (2 ** r) < (m + r + 1):
        r += 1

    total_hamming = m + r
    hamming = [0] * (total_hamming + 1)

    data_index = 0
    for i in range(1, total_hamming + 1):
        if (i & (i - 1)) == 0:
            pass
        else:
            hamming[i] = data_bits[data_index]
            data_index += 1

    for i in range(r):
        parity_pos = 2 ** i
        parity = 0
        for j in range(parity_pos, total_hamming + 1):
            if j & parity_pos:
                parity ^= hamming[j]
        hamming[parity_pos] = parity

    overall = 0
    for i in range(1, total_hamming + 1):
        overall ^= hamming[i]
    hamming[0] = overall

    return hamming


def hamming_decode(bits: list) -> tuple:
    """
    扩展汉明码解码（SEC-DED）

    通过整体校验位 + 伴随式联合判断错误类型：
    - 无错误: 整体校验 OK + 伴随式 = 0
    - 单比特可纠正: 整体校验 FAIL + 伴随式 ≠ 0
    - 双比特不可纠正: 整体校验 OK + 伴随式 ≠ 0
    - 整体校验位本身出错: 整体校验 FAIL + 伴随式 = 0

    Args:
        bits: 编码比特列表（索引 0 是整体校验位）

    Returns:
        (数据位列表, 错误位置, 错误类型)
        - 错误位置: 0 = 无错/整体校验位, >0 = 出错比特位置
        - 错误类型: "none" | "correctable" | "double" | "parity_bit"
    """
    overall_check = 0
    for b in bits:
        overall_check ^= b

    total_hamming = len(bits) - 1
    r = 0
    while (2 ** r) <= total_hamming:
        r += 1

    syndrome = 0
    for i in range(r):
        parity_pos = 2 ** i
        parity = 0
        for j in range(parity_pos, total_hamming + 1):
            if j & parity_pos:
                parity ^= bits[j]
        if parity != 0:
            syndrome += parity_pos

    if overall_check == 0 and syndrome == 0:
        error_type = "none"
        error_pos = 0
    elif overall_check != 0 and syndrome != 0:
        if syndrome <= total_hamming:
            error_type = "correctable"
            error_pos = syndrome
            bits[error_pos] ^= 1
        else:
            error_type = "double"
            error_pos = syndrome
    elif overall_check != 0 and syndrome == 0:
        error_type = "parity_bit"
        error_pos = 0
        bits[0] ^= 1
    else:
        error_type = "double"
        error_pos = syndrome

    data_bits = []
    for i in range(1, total_hamming + 1):
        if (i & (i - 1)) != 0:
            data_bits.append(bits[i])

    return data_bits, error_pos, error_type


def hamming_encode_bytes(data: bytes) -> list:
    """
    对字节数据进行扩展汉明编码

    将每个字节编码为一个 SEC-DED 块。
    8 位数据 → 13 位码字（4 汉明校验 + 1 整体校验）。

    Args:
        data: 输入字节数据

    Returns:
        汉明码块列表，每个块是一个比特列表
    """
    blocks = []
    for byte in data:
        bits = [(byte >> (7 - i)) & 1 for i in range(8)]
        encoded = hamming_encode(bits)
        blocks.append(encoded)
    return blocks


BLOCK_BITS = 13


def hamming_blocks_to_hex(blocks: list) -> str:
    """
    将汉明码块序列打包为可复制的十六进制串

    每 8 个比特打包为 1 个字节，不足补 0。

    Args:
        blocks: 汉明码块列表

    Returns:
        十六进制字符串，可直接用于 hamming_hex_to_blocks 还原
    """
    all_bits = []
    for blk in blocks:
        all_bits.extend(blk)
    padding = (8 - len(all_bits) % 8) % 8
    all_bits.extend([0] * padding)

    out = bytearray()
    for i in range(0, len(all_bits), 8):
        b = 0
        for j in range(8):
            b = (b << 1) | all_bits[i + j]
        out.append(b)
    return out.hex()


def hamming_hex_to_blocks(hex_str: str) -> list:
    """
    将十六进制串还原为汉明码块列表（与 hamming_blocks_to_hex 互逆）

    Args:
        hex_str: 十六进制字符串

    Returns:
        汉明码块列表
    """
    raw = bytes.fromhex(hex_str)
    bits = [(byte >> (7 - i)) & 1 for byte in raw for i in range(8)]

    blocks = []
    for start in range(0, len(bits), BLOCK_BITS):
        chunk = bits[start:start + BLOCK_BITS]
        if len(chunk) == BLOCK_BITS or any(chunk):
            while len(chunk) < BLOCK_BITS:
                chunk.append(0)
            blocks.append(chunk)
    return blocks


def hamming_decode_bytes(blocks: list) -> tuple:
    """
    对扩展汉明码块列表进行解码

    Args:
        blocks: 汉明码块列表

    Returns:
        (恢复的字节数据, 错误信息列表)
        错误信息中 error_type 为 "none"/"correctable"/"double"/"parity_bit"
    """
    result_bytes = []
    errors = []

    for block_idx, block in enumerate(blocks):
        block_copy = block.copy()
        data_bits, error_pos, error_type = hamming_decode(block_copy)

        byte_val = 0
        for bit in data_bits:
            byte_val = (byte_val << 1) | bit

        result_bytes.append(byte_val)
        errors.append({
            'block': block_idx,
            'error_pos': error_pos,
            'error_type': error_type
        })

    return bytes(result_bytes), errors


def flip_bit(bits: list, pos: int) -> None:
    """
    翻转指定位置的比特（模拟传输错误）

    Args:
        bits: 比特列表
        pos: 位置（0-indexed，0 是整体校验位，1-12 是汉明码位）
    """
    if 0 <= pos < len(bits):
        bits[pos] ^= 1


def hamming_error_capability(m: int = 8) -> dict:
    """
    返回扩展汉明码的错误检测和纠错能力

    Args:
        m: 数据位数量

    Returns:
        能力说明字典
    """
    r = 0
    while (2 ** r) < (m + r + 1):
        r += 1

    return {
        "数据位数": m,
        "汉明校验位数": r,
        "整体校验位数": 1,
        "总校验位数": r + 1,
        "总码长": m + r + 1,
        "码率": f"{m}/{m + r + 1} ≈ {m / (m + r + 1):.2f}",
        "纠错能力": "可纠正 1 个比特错误（SEC）",
        "检错能力": "可检测 2 个比特错误（DED），明确区分单错/双错",
        "最小汉明距离": 4,
        "原理说明": "扩展汉明码（SEC-DED）在标准汉明码基础上增加一个整体校验位，"
                    "使最小汉明距离从 3 提升到 4，从而能区分单比特错和双比特错。"
    }
