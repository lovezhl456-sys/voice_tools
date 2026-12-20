"""场景和断言共用的基础字段约束，不依赖场景加载或执行器。"""
import math

DIGITS = "0123456789*#ABCD"


def object_fields(value, allowed, label):
    if not isinstance(value, dict):
        raise ValueError(f"{label} 必须是对象")
    unknown = set(value) - set(allowed)
    if unknown:
        raise ValueError(f"{label} 存在未知字段：{', '.join(sorted(unknown))}")
    return value


def number(value, low, high, label, integer=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or (isinstance(value, float) and not math.isfinite(value)):
        raise ValueError(f"{label} 必须是有限数值")
    if not low <= value <= high or (integer and not isinstance(value, int)):
        raise ValueError(f"{label} 须为 {low}–{high}" + (" 的整数" if integer else ""))
    return value


def text(value, label, max_length=256):
    if not isinstance(value, str) or not value or len(value) > max_length or any(ord(c) < 32 for c in value):
        raise ValueError(f"{label} 必须是非空、无控制字符的字符串")
    return value
