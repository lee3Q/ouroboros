"""Only public HUD integer arguments gain integral float support."""

import math

import pytest

from ouroboros.mcp.tools.ac_tree_hud_handler import _coerce_int, _hud_integer_argument


@pytest.mark.parametrize(
    "value", [True, False, "2", "2.0", None, 1.5, math.nan, math.inf, -math.inf]
)
def test_other_inputs_retain_legacy_coercion(value: object) -> None:
    assert _hud_integer_argument(value, 50) == _coerce_int(value, 50)


@pytest.mark.parametrize("value", [-1.0, -0.0, 1.0, 2.0, 1e30])
def test_integer_conversion_is_local_to_arguments(value: float) -> None:
    result = _hud_integer_argument(value, 50)
    assert type(result) is int and result == value
    assert _coerce_int(value, 50) == 50
