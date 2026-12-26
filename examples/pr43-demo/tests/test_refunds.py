import pytest

from src.refunds import calculate_partial_refund


@pytest.mark.parametrize(
    "amount_cents,fee_bps,expected",
    [
        pytest.param(3000, 5, 2999, id="half-fee-1"),
        pytest.param(7000, 5, 6997, id="half-fee-2"),
        pytest.param(11000, 5, 10995, id="half-fee-3"),
        pytest.param(15000, 5, 14993, id="half-fee-4"),
        pytest.param(19000, 5, 18991, id="half-fee-5"),
        pytest.param(23000, 5, 22989, id="half-fee-6"),
        pytest.param(1000, 0, 1000, id="zero-fee"),
        pytest.param(1000, 10000, 0, id="full-fee"),
        pytest.param(1000, 250, 975, id="quarter-percent"),
        pytest.param(2000, 250, 1950, id="quarter-percent-even"),
        pytest.param(4000, 125, 3950, id="small-fee"),
        pytest.param(8000, 125, 7900, id="small-fee-even"),
        pytest.param(10000, 100, 9900, id="one-percent"),
        pytest.param(25000, 200, 24500, id="two-percent"),
        pytest.param(50000, 250, 48750, id="two-point-five-percent"),
        pytest.param(100000, 500, 95000, id="five-percent"),
        pytest.param(12500, 400, 12000, id="four-percent"),
        pytest.param(10100, 100, 9999, id="one-percent-odd"),
        pytest.param(12345, 0, 12345, id="no-fee-large"),
        pytest.param(54321, 10000, 0, id="full-fee-large"),
        pytest.param(43210, 150, 42562, id="one-point-five-percent"),
        pytest.param(76543, 75, 75969, id="low-fee"),
        pytest.param(87600, 333, 84683, id="three-point-three-three-percent"),
        pytest.param(5432, 1250, 4753, id="twelve-point-five-percent"),
    ],
)
def test_calculate_partial_refund(amount_cents: int, fee_bps: int, expected: int) -> None:
    assert calculate_partial_refund(amount_cents, fee_bps) == expected
