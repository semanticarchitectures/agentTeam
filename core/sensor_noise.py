"""Sensor noise utility for applying bounded perturbations to authoritative values.

This module provides a pure-function utility that applies small, bounded random noise
to numeric values from the EnvironmentStateStore. The noise simulates realistic
instrument variation without contradicting GO/NO-GO decisions.
"""

import random
from typing import Optional, Union


def apply_noise(
    value: Union[float, int],
    noise_percent: float = 2.0,
    threshold: Optional[float] = None,
    threshold_direction: str = "below",  # "below" means value must stay below threshold
) -> float:
    """Apply bounded sensor noise to a value.

    Applies a uniformly distributed random offset within a configurable bound
    (default ±2% of the authoritative value). If the authoritative value is zero,
    an absolute offset of ±0.5 is used instead of a percentage.

    If threshold is set, clamps the result so it never crosses the threshold
    from the same side as the authoritative value.

    Args:
        value: The authoritative base value to apply noise to.
        noise_percent: The noise bound as a percentage (0.0 to 10.0). Default is 2.0 (±2%).
        threshold: Optional GO/NO-GO threshold. If set, the noised value will be
            clamped so it does not cross this boundary.
        threshold_direction: Direction constraint relative to the threshold.
            "below" means the value must stay below the threshold (value < threshold).
            "above" means the value must stay above the threshold (value > threshold).

    Returns:
        The value with bounded noise applied, clamped if necessary.

    Raises:
        ValueError: If noise_percent is outside the range [0.0, 10.0].
        ValueError: If threshold_direction is not "below" or "above".
    """
    # Validate inputs
    if noise_percent < 0.0 or noise_percent > 10.0:
        raise ValueError(
            f"noise_percent must be between 0.0 and 10.0, got {noise_percent}"
        )

    if threshold_direction not in ("below", "above"):
        raise ValueError(
            f"threshold_direction must be 'below' or 'above', got '{threshold_direction}'"
        )

    # If noise is zero, return the value unchanged
    if noise_percent == 0.0:
        return float(value)

    # Calculate noise offset
    if value == 0:
        # Requirement 5.3: For zero values, use absolute offset ±0.5
        offset = random.uniform(-0.5, 0.5)
    else:
        # Requirement 5.1: Uniformly distributed random offset within ±noise_percent
        max_offset = abs(value) * (noise_percent / 100.0)
        offset = random.uniform(-max_offset, max_offset)

    noised_value = float(value) + offset

    # Requirement 5.2: Threshold clamping logic
    if threshold is not None:
        if threshold_direction == "below":
            # Value must stay below the threshold — clamp if noise pushed it above
            if value < threshold and noised_value >= threshold:
                noised_value = threshold - abs(threshold) * 0.001  # just below threshold
                # Ensure we don't go below original value minus allowed noise
                noised_value = max(noised_value, float(value) - abs(offset))
        elif threshold_direction == "above":
            # Value must stay above the threshold — clamp if noise pushed it below
            if value > threshold and noised_value <= threshold:
                noised_value = threshold + abs(threshold) * 0.001  # just above threshold
                # Ensure we don't go above original value plus allowed noise
                noised_value = min(noised_value, float(value) + abs(offset))

    return noised_value
