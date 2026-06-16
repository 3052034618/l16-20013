"""
简化版里德-所罗门 (Reed-Solomon) 编解码模块

基于 GF(2^8) 有限域实现，可纠正多个符号错误。

约定：
- 多项式系数列表：索引 0 是最高次项系数（最高次在前）
- 码字：数据在前，校验在后（系统码形式）
- 数据字节 0 对应多项式最高次项系数

核心思想：
- 将数据看作多项式的系数
- 生成多项式 g(x) 在 α^0, α^1, ..., α^(nsym-1) 处的值为 0
- 码字多项式 C(x) 是 g(x) 的倍数，即 C(α^i) = 0 for i = 0..nsym-1
- 2t 个校验符号可以纠正 t 个符号错误
"""


class GF256:
    """
    GF(2^8) 有限域运算类

    使用本原多项式: x^8 + x^4 + x^3 + x^2 + 1 (0x11D)
    本原元: 2 (即 α = 2)
    """

    PRIMITIVE_POLY = 0x11D
    GF_SIZE = 256

    _exp_table = None
    _log_table = None

    @classmethod
    def _init_tables(cls):
        """初始化指数表和对数表"""
        if cls._exp_table is not None:
            return

        cls._exp_table = [0] * (2 * cls.GF_SIZE)
        cls._log_table = [0] * cls.GF_SIZE

        x = 1
        for i in range(cls.GF_SIZE - 1):
            cls._exp_table[i] = x
            cls._log_table[x] = i
            x <<= 1
            if x & cls.GF_SIZE:
                x ^= cls.PRIMITIVE_POLY

        for i in range(cls.GF_SIZE - 1, 2 * cls.GF_SIZE):
            cls._exp_table[i] = cls._exp_table[i - (cls.GF_SIZE - 1)]

    @classmethod
    def add(cls, a, b):
        return a ^ b

    @classmethod
    def sub(cls, a, b):
        return a ^ b

    @classmethod
    def mul(cls, a, b):
        cls._init_tables()
        if a == 0 or b == 0:
            return 0
        return cls._exp_table[cls._log_table[a] + cls._log_table[b]]

    @classmethod
    def div(cls, a, b):
        cls._init_tables()
        if b == 0:
            raise ZeroDivisionError("Division by zero in GF(2^8)")
        if a == 0:
            return 0
        return cls._exp_table[(cls._log_table[a] - cls._log_table[b]) % (cls.GF_SIZE - 1)]

    @classmethod
    def pow(cls, a, n):
        cls._init_tables()
        if a == 0:
            return 0
        return cls._exp_table[(cls._log_table[a] * n) % (cls.GF_SIZE - 1)]

    @classmethod
    def inverse(cls, a):
        cls._init_tables()
        if a == 0:
            raise ValueError("Zero has no inverse")
        return cls._exp_table[(cls.GF_SIZE - 1) - cls._log_table[a]]


def poly_eval(poly, x):
    """
    霍纳法则计算多项式在 x 处的值
    poly 是最高次项在前的系数列表
    """
    result = 0
    for coeff in poly:
        result = GF256.mul(result, x) ^ coeff
    return result


def rs_generator_poly(nsym):
    """
    生成 RS 码的生成多项式

    g(x) = (x - α^0)(x - α^1)...(x - α^(nsym-1))
         = (x + α^0)(x + α^1)...(x + α^(nsym-1))  (因为在 GF 中减法=加法)

    最高次项系数在前。

    Args:
        nsym: 校验符号数量（= 2 * t，t 是可纠正的错误数）

    Returns:
        生成多项式系数列表（最高次在前）
    """
    result = [1]
    for i in range(nsym):
        term = [1, GF256.pow(2, i)]
        new_result = [0] * (len(result) + 1)
        for j in range(len(result)):
            new_result[j] ^= GF256.mul(result[j], term[0])
            new_result[j + 1] ^= GF256.mul(result[j], term[1])
        result = new_result
    return result


def rs_encode(data, nsym):
    """
    里德-所罗门编码（系统码）

    原理：
    1. 将数据看作多项式 D(x)，最高次项对应第一个数据字节
    2. 计算 D(x) * x^nsym mod g(x)，得到校验多项式 R(x)
    3. 编码结果为 D(x) * x^nsym + R(x)（系统码形式）
       即：数据 + 校验符号

    Args:
        data: 输入数据（bytes 或 list of int）
        nsym: 校验符号数量

    Returns:
        编码后的数据（bytes）: 原始数据 + 校验符号
    """
    data = list(data)
    gen = rs_generator_poly(nsym)

    msg = data + [0] * nsym

    for i in range(len(data)):
        coeff = msg[i]
        if coeff != 0:
            for j in range(len(gen)):
                msg[i + j] ^= GF256.mul(gen[j], coeff)

    return bytes(data + msg[-nsym:])


def rs_calc_syndromes(msg, nsym):
    """
    计算伴随式（校正子）

    对于接收到的消息 R(x)，计算 S_i = R(α^i) for i = 0..nsym-1
    如果所有伴随式都为 0，则没有错误。

    Args:
        msg: 接收到的消息（list of int，数据在前，校验在后）
        nsym: 校验符号数量

    Returns:
        伴随式列表 [S0, S1, ..., S(nsym-1)]
    """
    syndromes = []
    for i in range(nsym):
        s = poly_eval(msg, GF256.pow(2, i))
        syndromes.append(s)
    return syndromes


def berlekamp_massey(syndromes):
    """
    Berlekamp-Massey 算法 - 求错误位置多项式 Λ(x)

    输入伴随式 S0, S1, ..., S(nsym-1)
    输出错误位置多项式 Λ(x) = 1 + Λ1*x + Λ2*x^2 + ... + Λv*x^v

    注意：这里的多项式是最低次在前（常数项在索引 0）

    Args:
        syndromes: 伴随式列表 [S0, S1, ..., S(nsym-1)]

    Returns:
        错误位置多项式系数列表（最低次在前，常数项为 1）
    """
    n = len(syndromes)

    C = [1]
    B = [1]
    L = 0
    m = 1
    b = 1

    for n_iter in range(n):
        d = syndromes[n_iter]
        for i in range(1, L + 1):
            d ^= GF256.mul(C[i], syndromes[n_iter - i])

        if d == 0:
            m += 1
        else:
            T = C.copy()

            factor = GF256.div(d, b)

            while len(C) < len(B) + m:
                C.append(0)

            for i in range(len(B)):
                C[i + m] ^= GF256.mul(B[i], factor)

            if 2 * L <= n_iter:
                L = n_iter + 1 - L
                B = T
                b = d
                m = 1
            else:
                m += 1

    return C


def chien_search(error_loc_poly, msg_len):
    """
    Chien 搜索算法 - 找出错误位置

    求 Λ(x) = 0 的根
    错误位置多项式是最低次在前：Λ(x) = Λ0 + Λ1*x + Λ2*x^2 + ...
    其中 Λ0 = 1

    注意：
    - 位置 i 对应多项式的 x^(msg_len-1-i) 项系数
    - 错误位置多项式的根是 1/Xi，其中 Xi = α^(msg_len-1-i)
    - 因此，如果 α^k 是根，则错误位置 i = (k + msg_len - 1) mod 255

    Args:
        error_loc_poly: 错误位置多项式 Λ(x)（最低次在前）
        msg_len: 消息总长度（数据 + 校验）

    Returns:
        错误位置列表（索引从 0 开始）
    """
    errors = []

    for k in range(255):
        x = GF256.pow(2, k)
        val = 0
        for j in range(len(error_loc_poly) - 1, -1, -1):
            val = GF256.mul(val, x) ^ error_loc_poly[j]
        if val == 0:
            pos = (k + msg_len - 1) % 255
            if 0 <= pos < msg_len:
                errors.append(pos)

    return sorted(errors)


def forney_algorithm(syndromes, error_loc_poly, error_positions, msg_len):
    """
    Forney 算法 - 计算错误值

    公式：Yj = Xj * Ω(1/Xj) / Λ'(1/Xj)
    其中：
    - Ω(x) = S(x) * Λ(x) mod x^(2t) (错误求值多项式)
    - Λ'(x) 是 Λ(x) 的形式导数
    - Xj = α^(msg_len-1-pos_j) 是错误位置对应的域元素

    Args:
        syndromes: 伴随式列表
        error_loc_poly: 错误位置多项式 Λ(x)（最低次在前）
        error_positions: 错误位置列表
        msg_len: 消息总长度

    Returns:
        错误值列表（与错误位置对应）
    """
    nsym = len(syndromes)

    s_poly = list(syndromes)

    omega = [0] * nsym
    for i in range(len(s_poly)):
        for j in range(len(error_loc_poly)):
            if i + j < nsym:
                omega[i + j] ^= GF256.mul(s_poly[i], error_loc_poly[j])

    error_values = []
    for pos in error_positions:
        Xj = GF256.pow(2, msg_len - 1 - pos)
        Xj_inv = GF256.inverse(Xj)

        omega_val = 0
        for i in range(len(omega) - 1, -1, -1):
            omega_val = GF256.mul(omega_val, Xj_inv) ^ omega[i]

        deriv_val = 0
        for i in range(1, len(error_loc_poly), 2):
            deriv_val ^= GF256.mul(error_loc_poly[i], GF256.pow(Xj_inv, i - 1))

        if deriv_val == 0:
            error_values.append(0)
        else:
            numerator = GF256.mul(Xj, omega_val)
            error_values.append(GF256.div(numerator, deriv_val))

    return error_values


def rs_decode(msg_with_ecc, nsym, erase_pos=None):
    """
    里德-所罗门解码与纠错（支持擦除位置）

    擦除（erasure）是已知位置的错误。已知擦除位置后：
    - 纯擦除：可纠正 nsym 个符号
    - 擦除 + 未知错误：需满足 2*t + e ≤ nsym（e = 擦除数，t = 未知错误数）

    步骤：
    1. 计算伴随式
    2. 如果伴随式全为 0 且无擦除，无错误
    3. 用擦除位置初始化错误位置多项式
    4. 用 Berlekamp-Massey 算法求未知错误位置多项式
    5. 合并擦除和错误位置
    6. 用 Forney 算法计算错误值
    7. 纠正错误

    Args:
        msg_with_ecc: 带有校验符号的数据（bytes）
        nsym: 校验符号数量
        erase_pos: 擦除位置列表（0-indexed，可选）

    Returns:
        (原始数据, 错误信息字典)
        错误信息字典包含：
        - has_error: 是否有错误
        - error_positions: 所有错误位置（含擦除）
        - error_values: 对应的错误值
        - failed: 是否纠正失败
        - failure_reason: 失败原因字符串（失败时）
    """
    if erase_pos is None:
        erase_pos = []

    msg = list(msg_with_ecc)
    msg_len = len(msg)

    erase_pos = [p for p in erase_pos if 0 <= p < msg_len]

    syndromes = rs_calc_syndromes(msg, nsym)

    if all(s == 0 for s in syndromes) and not erase_pos:
        data = bytes(msg[:-nsym]) if nsym > 0 else bytes(msg)
        return data, {
            'has_error': False,
            'error_positions': [],
            'error_values': [],
            'failed': False,
            'failure_reason': ''
        }

    e = len(erase_pos)
    if e > nsym:
        data = bytes(msg[:-nsym]) if nsym > 0 else bytes(msg)
        return data, {
            'has_error': True,
            'error_positions': erase_pos,
            'error_values': [],
            'failed': True,
            'failure_reason': f'擦除数({e})超过校验符号数({nsym})，无法纠正'
        }

    erase_loc = _erase_location_poly(erase_pos, msg_len)

    modified_syndromes = _modify_syndromes_for_erasures(syndromes, erase_loc)

    if e == nsym:
        error_loc = [1]
    else:
        error_loc = berlekamp_massey(modified_syndromes)

    combined_loc = poly_mul_lowest_first(erase_loc, error_loc)

    all_positions = chien_search(combined_loc, msg_len)

    max_errors = (nsym - e) // 2
    unknown_positions = [p for p in all_positions if p not in erase_pos]

    if len(unknown_positions) > max_errors:
        data = bytes(msg[:-nsym]) if nsym > 0 else bytes(msg)
        return data, {
            'has_error': True,
            'error_positions': all_positions,
            'error_values': [],
            'failed': True,
            'failure_reason': f'未知错误数({len(unknown_positions)})超过纠正能力({max_errors})，'
                              f'擦除数({e}) + 2*未知错误({len(unknown_positions)}) = '
                              f'{e + 2 * len(unknown_positions)} > nsym({nsym})'
        }

    if not all_positions and e > 0:
        all_positions = list(erase_pos)

    if not all_positions:
        data = bytes(msg[:-nsym]) if nsym > 0 else bytes(msg)
        return data, {
            'has_error': True,
            'error_positions': [],
            'error_values': [],
            'failed': True,
            'failure_reason': '伴随式非零但无法定位错误'
        }

    error_values = forney_algorithm(syndromes, combined_loc, all_positions, msg_len)

    for pos, val in zip(all_positions, error_values):
        msg[pos] ^= val

    syndromes_after = rs_calc_syndromes(msg, nsym)
    if all(s == 0 for s in syndromes_after):
        data = bytes(msg[:-nsym]) if nsym > 0 else bytes(msg)
        return data, {
            'has_error': True,
            'error_positions': all_positions,
            'error_values': error_values,
            'failed': False,
            'failure_reason': ''
        }
    else:
        data = bytes(msg[:-nsym]) if nsym > 0 else bytes(msg)
        return data, {
            'has_error': True,
            'error_positions': all_positions,
            'error_values': error_values,
            'failed': True,
            'failure_reason': '纠错后伴随式仍非零，纠正失败'
        }


def _erase_location_poly(erase_pos, msg_len):
    """
    由擦除位置构造擦除位置多项式

    Λ_e(x) = Π(1 - α^(msg_len-1-pos_j) * x) for each erasure pos_j

    返回最低次在前的系数列表。

    Args:
        erase_pos: 擦除位置列表（0-indexed）
        msg_len: 消息总长度

    Returns:
        擦除位置多项式系数列表（最低次在前）
    """
    result = [1]
    for pos in erase_pos:
        Xj = GF256.pow(2, msg_len - 1 - pos)
        term = [1, GF256.mul(Xj, 1)]
        new_result = [0] * (len(result) + 1)
        for i in range(len(result)):
            new_result[i] ^= result[i]
            new_result[i + 1] ^= GF256.mul(result[i], term[1])
        result = new_result
    return result


def _modify_syndromes_for_erasures(syndromes, erase_loc):
    """
    利用擦除位置多项式修正伴随式，用于 BM 算法求未知错误

    Args:
        syndromes: 原始伴随式
        erase_loc: 擦除位置多项式（最低次在前）

    Returns:
        修正后的伴随式
    """
    nsym = len(syndromes)
    e = len(erase_loc) - 1

    modified = list(syndromes)
    for i in range(nsym - 1, e - 1, -1):
        for j in range(1, e + 1):
            modified[i] ^= GF256.mul(erase_loc[j], modified[i - j])

    return modified[e:]


def poly_mul_lowest_first(p1, p2):
    """多项式乘法（最低次在前）"""
    if not p1 or not p2:
        return [0]
    result = [0] * (len(p1) + len(p2) - 1)
    for i in range(len(p1)):
        for j in range(len(p2)):
            result[i + j] ^= GF256.mul(p1[i], p2[j])
    while len(result) > 1 and result[-1] == 0:
        result.pop()
    return result


def rs_error_capability(nsym):
    """
    返回里德-所罗门码的错误检测和纠错能力

    Args:
        nsym: 校验符号数量

    Returns:
        能力说明字典
    """
    t = nsym // 2
    return {
        "校验符号数": nsym,
        "可纠正符号错误数": t,
        "可检测符号错误数": nsym,
        "码率": "取决于数据长度，数据越长码率越高",
        "最小汉明距离": nsym + 1,
        "原理说明": f"RS 码基于有限域和多项式插值。{nsym} 个校验符号提供 {nsym + 1} 的最小汉明距离，"
                    f"因此可以检测 {nsym} 个错误，纠正 {t} 个错误（floor(nsym/2)）。",
        "适用场景": "适用于纠正突发错误、多符号错误，广泛应用于 CD、DVD、QR 码、深空通信等"
    }
