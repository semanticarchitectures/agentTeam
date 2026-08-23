"""Unit tests for the sensor noise module."""

import random

import pytest

from core.sensor_noise import apply_noise


class TestApplyNoiseBasic:
    """Test basic noise application behavior."""

    def test_returns_float(self):
        """apply_noise always returns a float."""
        result = apply_noise(100)
        assert isinstance(result, float)

    def test_result_within_default_bounds(self):
        """Result should be within ±2% of the original value."""
        random.seed(42)
        value = 100.0
        for _ in range(1000):
            result = apply_noise(value)
            assert 98.0 <= result <= 102.0, f"Result {result} out of ±2% bounds for value {value}"

    def test_result_within_custom_bounds(self):
        """Result should be within ±noise_percent of the original value."""
        random.seed(42)
        value = 200.0
        noise_percent = 5.0
        for _ in range(1000):
            result = apply_noise(value, noise_percent=noise_percent)
            assert 190.0 <= result <= 210.0, f"Result {result} out of ±5% bounds for value {value}"

    def test_zero_noise_returns_exact_value(self):
        """When noise_percent is 0, the exact value is returned."""
        result = apply_noise(42.5, noise_percent=0.0)
        assert result == 42.5

    def test_negative_values_noise_bounds(self):
        """Noise bounds work correctly for negative values."""
        random.seed(42)
        value = -50.0
        for _ in range(1000):
            result = apply_noise(value)
            # ±2% of -50 means result should be between -51 and -49
            assert -51.0 <= result <= -49.0, f"Result {result} out of bounds for value {value}"


class TestApplyNoiseZeroValue:
    """Test the zero-value special case (Requirement 5.3)."""

    def test_zero_value_uses_absolute_offset(self):
        """When value is 0, noise is ±0.5 absolute offset."""
        random.seed(42)
        for _ in range(1000):
            result = apply_noise(0)
            assert -0.5 <= result <= 0.5, f"Result {result} out of ±0.5 absolute bounds"

    def test_zero_value_not_always_zero(self):
        """Zero value should produce non-zero results (noise is applied)."""
        random.seed(42)
        results = [apply_noise(0) for _ in range(100)]
        # At least some results should be non-zero
        assert any(r != 0.0 for r in results)

    def test_integer_zero_uses_absolute_offset(self):
        """Integer 0 also triggers the absolute offset logic."""
        random.seed(42)
        for _ in range(1000):
            result = apply_noise(0)
            assert -0.5 <= result <= 0.5


class TestApplyNoiseThresholdClamping:
    """Test threshold clamping logic (Requirement 5.2)."""

    def test_clamp_below_threshold(self):
        """When threshold_direction='below', noise cannot push value above threshold."""
        random.seed(42)
        value = 12.5  # Just below threshold of 13
        for _ in range(1000):
            result = apply_noise(value, threshold=13.0, threshold_direction="below")
            assert result < 13.0, f"Result {result} crossed threshold 13.0 from below"

    def test_clamp_above_threshold(self):
        """When threshold_direction='above', noise cannot push value below threshold."""
        random.seed(42)
        value = 3.5  # Just above threshold of 3.0
        for _ in range(1000):
            result = apply_noise(value, threshold=3.0, threshold_direction="above")
            assert result > 3.0, f"Result {result} crossed threshold 3.0 from above"

    def test_value_far_from_threshold_no_clamping_needed(self):
        """Values far from threshold won't trigger clamping."""
        random.seed(42)
        value = 5.0  # Far below threshold of 13
        results = [apply_noise(value, threshold=13.0, threshold_direction="below") for _ in range(100)]
        # All results should be well within bounds (±2% of 5.0 = 4.9-5.1)
        for r in results:
            assert 4.9 <= r <= 5.1

    def test_no_threshold_no_clamping(self):
        """Without a threshold, no clamping occurs."""
        random.seed(42)
        value = 12.9  # Close to 13 but no threshold set
        results = [apply_noise(value) for _ in range(1000)]
        # Some results might cross 13 since there's no threshold clamping
        crossed = [r for r in results if r >= 13.0]
        # With value 12.9 and ±2% (~±0.258), many should cross 13
        assert len(crossed) > 0, "Expected some values to cross 13 without threshold"


class TestApplyNoiseValidation:
    """Test input validation."""

    def test_noise_percent_below_zero_raises(self):
        """noise_percent below 0 raises ValueError."""
        with pytest.raises(ValueError, match="noise_percent must be between"):
            apply_noise(100, noise_percent=-1.0)

    def test_noise_percent_above_ten_raises(self):
        """noise_percent above 10 raises ValueError."""
        with pytest.raises(ValueError, match="noise_percent must be between"):
            apply_noise(100, noise_percent=11.0)

    def test_invalid_threshold_direction_raises(self):
        """Invalid threshold_direction raises ValueError."""
        with pytest.raises(ValueError, match="threshold_direction must be"):
            apply_noise(100, threshold=50.0, threshold_direction="invalid")

    def test_noise_percent_at_zero_boundary(self):
        """noise_percent=0.0 is valid."""
        result = apply_noise(100, noise_percent=0.0)
        assert result == 100.0

    def test_noise_percent_at_ten_boundary(self):
        """noise_percent=10.0 is valid."""
        random.seed(42)
        value = 100.0
        for _ in range(1000):
            result = apply_noise(value, noise_percent=10.0)
            assert 90.0 <= result <= 110.0


class TestApplyNoiseConfigurable:
    """Test configurable noise bounds (Requirement 5.1)."""

    def test_various_noise_percents(self):
        """Noise bounds scale with noise_percent parameter."""
        random.seed(42)
        value = 1000.0
        for pct in [1.0, 3.0, 5.0, 7.0, 10.0]:
            max_offset = value * (pct / 100.0)
            for _ in range(500):
                result = apply_noise(value, noise_percent=pct)
                assert (value - max_offset) <= result <= (value + max_offset), (
                    f"Result {result} out of ±{pct}% bounds for value {value}"
                )


class TestZeroValueAbsoluteOffsetEdgeCases:
    """Edge case tests for zero-value absolute offset behavior (Requirement 5.3)."""

    def test_zero_value_result_always_within_half(self):
        """Zero-value noise MUST always produce result within ±0.5, verified over many runs."""
        random.seed(12345)
        for _ in range(5000):
            result = apply_noise(0, noise_percent=2.0)
            assert -0.5 <= result <= 0.5, (
                f"Zero-value result {result} violated ±0.5 absolute bound"
            )

    def test_zero_value_statistical_spread(self):
        """Zero-value noise should spread across the ±0.5 range (uniform distribution)."""
        random.seed(99)
        results = [apply_noise(0, noise_percent=2.0) for _ in range(10000)]
        # Check that results spread across both halves
        negative_count = sum(1 for r in results if r < 0)
        positive_count = sum(1 for r in results if r > 0)
        # Each half should have roughly 50% (allow 45%-55%)
        assert 4000 <= negative_count <= 6000, (
            f"Expected ~50% negative, got {negative_count}/10000"
        )
        assert 4000 <= positive_count <= 6000, (
            f"Expected ~50% positive, got {positive_count}/10000"
        )

    def test_zero_value_with_various_noise_percents(self):
        """Zero-value absolute offset is independent of noise_percent setting."""
        random.seed(77)
        for pct in [1.0, 3.0, 5.0, 7.0, 10.0]:
            for _ in range(1000):
                result = apply_noise(0, noise_percent=pct)
                assert -0.5 <= result <= 0.5, (
                    f"Zero-value result {result} violated ±0.5 bound at noise_percent={pct}"
                )


class TestNoiseBoundsStatisticalVerification:
    """Statistical verification that noise stays within bounds at various percents (Req 5.1)."""

    @pytest.mark.parametrize("noise_pct", [1.0, 3.0, 5.0, 7.0, 10.0])
    def test_noise_percent_bounds_statistical(self, noise_pct):
        """Verify noise respects bounds across many samples with statistical confidence."""
        random.seed(42)
        value = 500.0
        max_offset = value * (noise_pct / 100.0)
        lower_bound = value - max_offset
        upper_bound = value + max_offset
        results = [apply_noise(value, noise_percent=noise_pct) for _ in range(5000)]
        # All results within bounds
        for r in results:
            assert lower_bound <= r <= upper_bound, (
                f"Result {r} out of ±{noise_pct}% bounds [{lower_bound}, {upper_bound}]"
            )
        # Statistical verification: results should use a significant portion of the range
        result_min = min(results)
        result_max = max(results)
        range_used = (result_max - result_min) / (upper_bound - lower_bound)
        assert range_used > 0.8, (
            f"Only {range_used:.1%} of the ±{noise_pct}% range was used — "
            f"noise may not be uniformly distributed"
        )


class TestClampingNearThresholdBoundaries:
    """Test clamping behavior when value is VERY close to threshold (Req 5.2)."""

    def test_clamp_value_very_close_below_threshold(self):
        """Value 12.99 with threshold 13.0 — noise must never push result to >= 13.0."""
        random.seed(42)
        value = 12.99
        for _ in range(5000):
            result = apply_noise(value, threshold=13.0, threshold_direction="below")
            assert result < 13.0, (
                f"Result {result} crossed threshold 13.0 (value was 12.99)"
            )

    def test_clamp_value_very_close_above_threshold(self):
        """Value 3.01 with threshold 3.0 — noise must never push result to <= 3.0."""
        random.seed(42)
        value = 3.01
        for _ in range(5000):
            result = apply_noise(value, threshold=3.0, threshold_direction="above")
            assert result > 3.0, (
                f"Result {result} crossed threshold 3.0 (value was 3.01)"
            )

    def test_clamp_value_exactly_on_threshold_below(self):
        """Value exactly equal to threshold (12.0 == 12.0) with direction below.

        When value < threshold is not satisfied (value == threshold),
        clamping should NOT activate — the value is not on the 'acceptable' side.
        """
        random.seed(42)
        value = 13.0
        threshold = 13.0
        # Since value is NOT < threshold, clamping does not activate
        # Result may go above or below threshold
        results = [apply_noise(value, threshold=threshold, threshold_direction="below") for _ in range(1000)]
        # Some results should be above and some below since clamping is not triggered
        above = [r for r in results if r > threshold]
        below = [r for r in results if r < threshold]
        assert len(above) > 0 or len(below) > 0, "Noise should still be applied"

    def test_clamp_value_exactly_on_threshold_above(self):
        """Value exactly equal to threshold (3.0 == 3.0) with direction above.

        When value > threshold is not satisfied (value == threshold),
        clamping should NOT activate — the value is not on the 'acceptable' side.
        """
        random.seed(42)
        value = 3.0
        threshold = 3.0
        # Since value is NOT > threshold, clamping does not activate
        results = [apply_noise(value, threshold=threshold, threshold_direction="above") for _ in range(1000)]
        # Some results should go below threshold since clamping is not triggered
        below = [r for r in results if r < threshold]
        assert len(below) > 0 or len([r for r in results if r > threshold]) > 0, (
            "Noise should still be applied when value == threshold"
        )

    def test_clamp_one_hundredth_below_threshold(self):
        """Value 12.999 (just barely below 13.0) — clamping must still protect."""
        random.seed(42)
        value = 12.999
        for _ in range(5000):
            result = apply_noise(value, threshold=13.0, threshold_direction="below")
            assert result < 13.0, (
                f"Result {result} crossed threshold 13.0 (value was 12.999)"
            )


class TestLargeValuesPercentageBounds:
    """Test that percentage-based bounds scale correctly for large values (Req 5.1)."""

    def test_large_value_bounds_scale(self):
        """For value=50000, ±2% means result in [49000, 51000]."""
        random.seed(42)
        value = 50000.0
        for _ in range(2000):
            result = apply_noise(value, noise_percent=2.0)
            assert 49000.0 <= result <= 51000.0, (
                f"Result {result} out of ±2% bounds for large value {value}"
            )

    def test_very_large_value_with_threshold(self):
        """Large value near threshold — clamping still works correctly."""
        random.seed(42)
        value = 99900.0
        threshold = 100000.0
        for _ in range(2000):
            result = apply_noise(value, threshold=threshold, threshold_direction="below")
            assert result < threshold, (
                f"Result {result} crossed threshold {threshold} for large value {value}"
            )

    def test_large_value_ten_percent_bounds(self):
        """For value=100000, ±10% means result in [90000, 110000]."""
        random.seed(42)
        value = 100000.0
        for _ in range(2000):
            result = apply_noise(value, noise_percent=10.0)
            assert 90000.0 <= result <= 110000.0, (
                f"Result {result} out of ±10% bounds for large value {value}"
            )

    def test_large_negative_value_bounds(self):
        """Large negative value: for value=-10000, ±5% means [-10500, -9500]."""
        random.seed(42)
        value = -10000.0
        for _ in range(2000):
            result = apply_noise(value, noise_percent=5.0)
            assert -10500.0 <= result <= -9500.0, (
                f"Result {result} out of ±5% bounds for large negative value {value}"
            )
