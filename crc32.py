"""
CRC32 校验模块 - 查表法加速实现（标准兼容版）

标准 CRC-32 (IEEE 802.3 / ISO/IEC 13239):
- 生成多项式: 0x04C11DB7
- 反射多项式: 0xEDB88320（用于查表法，结果与 zlib/zip 一致）
- 初始值: 0xFFFFFFFF
- 最终异或: 0xFFFFFFFF
- 标准校验: crc32(b"123456789") == 0xCBF43926
"""


def _crc32_generate_table_reflected(reflect_poly: int = 0xEDB88320) -> list:
    """
    生成 CRC32 反射查找表（标准兼容）

    反射多项式是正向多项式的位反转，每次处理字节的最低位而非最高位，
    这使得结果与 zlib、PNG、ZIP 等标准工具完全一致。

    Args:
        reflect_poly: 反射后的 CRC32 多项式（0xEDB88320）

    Returns:
        长度为 256 的查找表
    """
    table = []
    for i in range(256):
        crc = i
        for _ in range(8):
            if crc & 1:
                crc = (crc >> 1) ^ reflect_poly
            else:
                crc >>= 1
        table.append(crc)
    return table


def _crc32_generate_table_normal(polynomial: int = 0x04C11DB7) -> list:
    """
    生成 CRC32 正向查找表（非标准，保留用于教学对比）

    Args:
        polynomial: CRC32 正向多项式（0x04C11DB7）

    Returns:
        长度为 256 的查找表
    """
    table = []
    for i in range(256):
        crc = i << 24
        for _ in range(8):
            if crc & 0x80000000:
                crc = (crc << 1) ^ polynomial
            else:
                crc = crc << 1
            crc &= 0xFFFFFFFF
        table.append(crc)
    return table


CRC32_TABLE_REFLECTED = _crc32_generate_table_reflected()
CRC32_TABLE_NORMAL = _crc32_generate_table_normal()


def crc32(data: bytes) -> int:
    """
    标准 CRC32 校验（反射查表法，结果与 zlib/binascii 一致）

    等价于 zlib.crc32(data) 的无符号结果。
    crc32(b"123456789") == 0xCBF43926

    Args:
        data: 输入字节数据

    Returns:
        32 位无符号 CRC 值
    """
    crc = 0xFFFFFFFF
    for byte in data:
        index = (crc ^ byte) & 0xFF
        crc = (crc >> 8) ^ CRC32_TABLE_REFLECTED[index]
    return crc ^ 0xFFFFFFFF


def crc32_naive(data: bytes) -> int:
    """
    标准 CRC32 朴素实现（逐位计算，反射多项式）

    结果与 crc32() / zlib 完全一致，用于教学演示逐位计算过程。
    逐字节处理，每字节内逐比特（从最低位到最高位）异或反射多项式。
    crc32_naive(b"123456789") == 0xCBF43926

    Args:
        data: 输入字节数据

    Returns:
        32 位 CRC 值（与标准一致）
    """
    crc = 0xFFFFFFFF
    reflect_poly = 0xEDB88320
    for byte in data:
        crc ^= byte
        for _ in range(8):
            if crc & 1:
                crc = (crc >> 1) ^ reflect_poly
            else:
                crc >>= 1
    return crc ^ 0xFFFFFFFF


def crc32_fast(data: bytes) -> int:
    """
    查表法 CRC32 实现（标准兼容，与 crc32() 相同）

    保留此函数名以兼容旧代码。建议直接使用 crc32()。

    Args:
        data: 输入字节数据

    Returns:
        32 位 CRC 值（与标准一致）
    """
    return crc32(data)


def crc32_compare(data: bytes) -> dict:
    """
    对比查表法和逐位法两种实现的结果与耗时

    Args:
        data: 输入字节数据

    Returns:
        字典包含 naive/fast 的值、耗时、一致性
    """
    import time

    t0 = time.perf_counter()
    v_naive = crc32_naive(data)
    t_naive = time.perf_counter() - t0

    t0 = time.perf_counter()
    v_fast = crc32(data)
    t_fast = time.perf_counter() - t0

    return {
        'naive_value': v_naive,
        'naive_ms': t_naive * 1000,
        'fast_value': v_fast,
        'fast_ms': t_fast * 1000,
        'consistent': v_naive == v_fast,
        'speedup': t_naive / t_fast if t_fast > 0 else 0
    }


def crc32_append(data: bytes, crc_value: int) -> bytes:
    """
    将 CRC32 值追加到数据末尾（小端序）

    Args:
        data: 原始数据
        crc_value: CRC32 值

    Returns:
        追加了 CRC 的数据
    """
    return data + crc_value.to_bytes(4, byteorder='little')


def crc32_verify(data_with_crc: bytes) -> tuple:
    """
    验证带有 CRC32 的数据

    Args:
        data_with_crc: 带有 CRC32 校验码的数据（最后 4 字节是 CRC）

    Returns:
        (是否正确, 原始数据, 计算出的CRC, 附加的CRC)
    """
    if len(data_with_crc) < 4:
        return False, b'', 0, 0

    data = data_with_crc[:-4]
    expected_crc = int.from_bytes(data_with_crc[-4:], byteorder='little')
    actual_crc = crc32(data)

    return actual_crc == expected_crc, data, actual_crc, expected_crc


def crc32_error_detection_capability() -> dict:
    """
    返回 CRC32 的错误检测能力说明

    Returns:
        错误检测能力字典
    """
    return {
        "单比特错误": "可检测全部 1 位错误",
        "双比特错误": "可检测全部 2 位错误（码距 ≥ 3）",
        "奇数个错误": "可检测全部奇数个错误（因多项式含 x+1 因子）",
        "突发错误长度≤32": "可检测全部长度不超过 32 的突发错误",
        "突发错误长度>32": "可检测大部分长度超过 32 的突发错误",
        "检测能力总结": "32 位 CRC 可检测：所有 1、2、3 位错误，所有奇数位错误，所有 ≤32 位突发错误，以及大部分更长的突发错误",
        "纠错能力": "CRC32 本身不具备纠错能力，仅用于错误检测"
    }
