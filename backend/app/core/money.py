import re
from decimal import Decimal

MAX_PAISE = 2**63 - 1


def to_paise(rupees: Decimal | int | str) -> int:
    if isinstance(rupees, (bool, float)):
        raise TypeError("Use exact INR amounts")
    raw = str(rupees).strip()
    match = re.fullmatch(
        r"(?:₹|INR|Rs\.?)?\s*([0-9]{1,17})(?:\.([0-9]{1,2}))?", raw, re.IGNORECASE
    )
    if not match:
        raise ValueError("Expected nonnegative INR with at most two decimal places")
    value = int(match[1]) * 100 + int((match[2] or "").ljust(2, "0"))
    if value > MAX_PAISE:
        raise ValueError("Amount exceeds storage range")
    return value


def to_rupees(paise: int) -> Decimal:
    if type(paise) is not int or not 0 <= paise <= MAX_PAISE:
        raise ValueError("Expected nonnegative integer paise")
    return Decimal(f"{paise // 100}.{paise % 100:02}")
