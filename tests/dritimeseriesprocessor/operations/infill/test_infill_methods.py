from datetime import datetime
from unittest.mock import MagicMock

import polars as pl
import pytest
from polars.testing import assert_frame_equal

from dritimeseriesprocessor.models.domain_models.processing_config import DataProcessingMethodConfig
from dritimeseriesprocessor.operations.infill.infill_methods import (
    AltData,
    AltDataDynamic,
    FillNightTime,
    Linear,
)
from utils.data_creation import create_timeframe


def create_method_config(
    start_date: datetime | None = None,
    end_date: datetime | None = None,
    **extra_params,
) -> DataProcessingMethodConfig:
    """Create a test MethodConfig.

    Args:
        start_date: Start date for the config
        end_date: End date for the config
        **extra_params: Additional parameters to add to config.params

    Returns:
        MethodConfig for testing
    """
    params = {}
    params.update(extra_params)

    return DataProcessingMethodConfig(
        method="test",
        params=params,
        start_date=start_date,
        end_date=end_date,
    )


class TestLinear:
    def test_linear_simple(self) -> None:
        """Test that the infill function works across the full DataFrame."""
        tf = create_timeframe([1.0, None, 3.0, None, 5.0, None, 7.0])
        config = create_method_config()

        result = Linear().run(tf, config)

        expected = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0]
        expected_df = pl.DataFrame({"time": [datetime(2025, 1, 1, h) for h in range(7)], "value": expected})

        assert_frame_equal(result.df, expected_df)

    def test_linear_with_date_filter(self) -> None:
        """Test that the infill function works with a date filter."""
        tf = create_timeframe([1.0, None, 3.0, None, 5.0, None, 7.0])
        config = create_method_config(
            start_date=datetime(2025, 1, 1, 2),
            end_date=datetime(2025, 1, 1, 4, 59),
        )

        result = Linear().run(tf, config)

        expected = [1.0, None, 3.0, 4.0, 5.0, None, 7.0]
        expected_df = pl.DataFrame({"time": [datetime(2025, 1, 1, h) for h in range(7)], "value": expected})

        assert_frame_equal(result.df, expected_df)


class TestAltData:
    def test_alt_data_simple(self) -> None:
        """Test that the alt_data function works across the full DataFrame."""
        tf = create_timeframe([1.0, None, 3.0, None, 5.0, None, 7.0])
        alt_data_source = create_timeframe([10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0], "alt")
        config = create_method_config(
            alt_data_source=alt_data_source,
        )

        result = AltData().run(tf, config)

        expected = [1.0, 20.0, 3.0, 40.0, 5.0, 60.0, 7.0]
        expected_df = pl.DataFrame({"time": [datetime(2025, 1, 1, h) for h in range(7)], "value": expected})

        assert_frame_equal(result.df, expected_df)

    def test_alt_data_with_date_filter(self) -> None:
        """Test that the alt_data function works with a date filter."""
        tf = create_timeframe([1.0, None, 3.0, None, 5.0, None, 7.0])
        alt_data_source = create_timeframe([10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0], "alt")
        config = create_method_config(
            alt_data_source=alt_data_source,
            start_date=datetime(2025, 1, 1, 2),
            end_date=datetime(2025, 1, 1, 4, 59),
        )

        result = AltData().run(tf, config)

        expected = [1.0, None, 3.0, 40.0, 5.0, None, 7.0]
        expected_df = pl.DataFrame({"time": [datetime(2025, 1, 1, h) for h in range(7)], "value": expected})

        assert_frame_equal(result.df, expected_df)

    def test_alt_data_source_sharing_column_name_with_tf(self) -> None:
        """Tests that an alternative dataset with the same column name as the data being infilled is used to fill it."""
        tf = create_timeframe([1.0, None, 3.0, None, 5.0, None, 7.0])
        alt_data_source = create_timeframe([10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0])
        config = create_method_config(alt_data_source=alt_data_source)

        result = AltData().run(tf, config)

        expected = [1.0, 20.0, 3.0, 40.0, 5.0, 60.0, 7.0]
        expected_df = pl.DataFrame({"time": [datetime(2025, 1, 1, h) for h in range(7)], "value": expected})

        assert_frame_equal(result.df, expected_df)


class TestAltDataDynamic:
    def test_alt_data_simple(self) -> None:
        """Test that the alt_data_dynamic function works across the full DataFrame."""
        tf = create_timeframe([1.0, None, 3.0, None, 5.0, None, 7.0])
        alt_data_source = create_timeframe([10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0], "alt")
        config = create_method_config(
            alt_data_source=alt_data_source,
            max_threshold=2,
            window="PT1H",
        )

        result = AltDataDynamic().run(tf, config)

        expected = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0]
        expected_df = pl.DataFrame({"time": [datetime(2025, 1, 1, h) for h in range(7)], "value": expected})

        assert_frame_equal(result.df, expected_df)

    def test_alt_data_with_date_filter(self) -> None:
        """Test that the alt_data function works with a date filter."""
        tf = create_timeframe([1.0, None, 3.0, None, 5.0, None, 7.0])
        alt_data_source = create_timeframe([10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0], "alt")
        config = create_method_config(
            alt_data_source=alt_data_source,
            start_date=datetime(2025, 1, 1, 2),
            end_date=datetime(2025, 1, 1, 4, 59),
            min_threshold=2,
            max_threshold=2,
            window="PT1H",
        )

        result = AltDataDynamic().run(tf, config)

        expected = [1.0, None, 3.0, 4.0, 5.0, None, 7.0]
        expected_df = pl.DataFrame({"time": [datetime(2025, 1, 1, h) for h in range(7)], "value": expected})

        assert_frame_equal(result.df, expected_df)

    def test_alt_data_missing_window_raises(self) -> None:
        """Test that the alt_data_dynamic function raises a KeyError when window is not given in config."""
        tf = create_timeframe([1.0, None, 3.0, None, 5.0, None, 7.0])
        alt_data_source = create_timeframe([10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0], "alt")
        config = create_method_config(
            alt_data_source=alt_data_source,
        )

        with pytest.raises(KeyError):
            AltDataDynamic().run(tf, config)


class TestFillNightTime:
    # Auchencorth on 1 January 2025: R's openair says it is daylight from 09:00 to 15:00 (UTC) and night otherwise
    SITE = {"lat": 55.792, "lon": -3.243}
    NIGHT = [datetime(2025, 1, 1, h) for h in [*range(0, 9), *range(16, 24)]]

    def _tf(self) -> MagicMock:
        """A stand-in time frame holding a day of hourly data, to check what is passed to its infill."""
        real = create_timeframe([None] * 24)
        tf = MagicMock()
        tf.df, tf.time_name, tf.metadata = real.df, real.time_name, real.metadata
        return tf

    def test_infills_night_timestamps_with_constant(self) -> None:
        """Test that time-stream is asked to fill the night timestamps with the value."""
        tf = self._tf()

        result = FillNightTime().run(tf, create_method_config(value=5.0, **self.SITE))

        tf.infill.assert_called_once_with(
            "constant",
            "value",
            value=5.0,
            timestamps=self.NIGHT,
            observation_interval=None,
            max_gap_size=None,
        )
        assert result is tf.infill.return_value

    def test_default_value_and_limits(self) -> None:
        """Test that the value defaults to 0, and that the date range and maximum gap size are passed on."""
        tf = self._tf()
        start, end = datetime(2025, 1, 1, 16), datetime(2025, 1, 1, 20)

        FillNightTime().run(tf, create_method_config(start_date=start, end_date=end, max_gap_size=3, **self.SITE))

        kwargs = tf.infill.call_args.kwargs
        assert kwargs["value"] == 0
        assert kwargs["observation_interval"] == (start, end)
        assert kwargs["max_gap_size"] == 3
