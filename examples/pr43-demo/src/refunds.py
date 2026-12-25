def calculate_partial_refund(amount_cents: int, fee_bps: int) -> int:
    if amount_cents < 0:
        raise ValueError("amount_cents must be non-negative")
    if not 0 <= fee_bps <= 10_000:
        raise ValueError("fee_bps must be between 0 and 10000")
    return amount_cents - (amount_cents * fee_bps) // 10_000
