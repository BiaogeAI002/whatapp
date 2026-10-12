"""真实 TOTP 测试共享取码助手：避开零漂移校验的窗口边界。"""

import time

import pyotp

_TOTP_PERIOD = 30
# DTO 允许 6..8 字符；非数字串永远不是六位 TOTP，稳定走验证码错误分支。
INVALID_TOTP = "invalid"


def _current_window() -> int:
    return int(time.time() // _TOTP_PERIOD)


def _totp_now(secret: str) -> str:
    """在 30s 窗的安全区取码：totp_verify 是 valid_window=0（零漂移容忍），
    取码与校验分处相邻窗会直接判失败；避开窗边界给 HTTP 往返留 ≥3s 余量。
    （pyotp verify 无跨挑战重放台账，同窗同码不会被判重放——取码只需避边界。）"""
    while not 3 <= time.time() % _TOTP_PERIOD <= 26:
        time.sleep(0.2)
    return pyotp.TOTP(secret).now()


def _totp_after_window(secret: str, used_window: int) -> str:
    """等跨入 used_window 之后的下一个 30s 窗再取码。confirm 与 verify 用同一
    TOTP secret，相邻同窗取码会得到相同 6 位码：当前实现虽无重放台账、同码可通过，
    但错开窗口既满足“相邻取码不同窗”的验收前提，也彻底消除跨窗边界抖动。"""
    while _current_window() <= used_window:
        time.sleep(0.5)
    return _totp_now(secret)
