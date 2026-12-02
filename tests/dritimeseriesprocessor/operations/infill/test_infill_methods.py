from datetime import datetime
from typing import Any

import polars as pl
import pytest
from polars.testing import assert_frame_equal

from dritimeseriesprocessor.models.domain_models.processing_config import DataProcessingMethodConfig
from dritimeseriesprocessor.operations.infill.infill_methods import AltData, AltDataDynamic, FillNightTime, Linear
from utils.data_creation import create_timeframe, dataframe_to_timeframe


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
    # Auchencorth. On 1 January 2025 the hourly time steps from 09:00 to 15:00 (UTC) are daylight, the rest are night.
    SITE: dict[str, Any] = {"lat": 55.792, "lon": -3.243}
    NIGHT_HOURS = [0, 1, 2, 3, 4, 5, 6, 7, 8, 16, 17, 18, 19, 20, 21, 22, 23]

    @staticmethod
    def expected_df(values: list[float | None]) -> pl.DataFrame:
        """Create the expected result for a day of hourly values."""
        return pl.DataFrame({"time": [datetime(2025, 1, 1, hour) for hour in range(24)], "value": values})

    def test_fills_missing_values_at_night_only(self) -> None:
        """Tests that missing values are filled with 0 at night and left missing in daylight."""
        values: list[float | None] = [None] * 24
        values[12] = 123.0
        tf = create_timeframe(values)

        result = FillNightTime().run(tf, create_method_config(value=0, **self.SITE))

        expected = [0.0 if hour in self.NIGHT_HOURS else None for hour in range(24)]
        expected[12] = 123.0  # check the original value unchanged
        assert_frame_equal(result.df, self.expected_df(expected))

    def test_measured_values_are_not_changed(self) -> None:
        """Tests that measured values are kept, both at night and in daylight."""
        values: list[float | None] = [float(hour + 1) for hour in range(24)]
        tf = create_timeframe(values)

        result = FillNightTime().run(tf, create_method_config(value=0, **self.SITE))

        assert_frame_equal(result.df, self.expected_df(values))

    def test_fills_with_given_value(self) -> None:
        """Tests that missing values at night are filled with the value in the config, keeping measured values."""
        values: list[float | None] = [1.0] * 24
        values[2] = None
        values[12] = None
        tf = create_timeframe(values)

        result = FillNightTime().run(tf, create_method_config(value=5.0, **self.SITE))

        expected = values.copy()
        expected[2] = 5.0
        assert_frame_equal(result.df, self.expected_df(expected))

    def test_fill_with_date_filter(self) -> None:
        """Tests that only the missing values at night within the date range are filled."""
        values: list[float | None] = [None] * 24
        values[12] = 1.0
        tf = create_timeframe(values)
        config = create_method_config(
            start_date=datetime(2025, 1, 1, 14), end_date=datetime(2025, 1, 1, 18), value=0, **self.SITE
        )

        result = FillNightTime().run(tf, config)

        expected = [0.0 if hour in (16, 17, 18) else None for hour in range(24)]
        expected[12] = 1.0
        assert_frame_equal(result.df, self.expected_df(expected))

    def test_fills_night_rows_missing_from_data(self) -> None:
        """Tests that a time step with no row in the data is added, and filled if it is at night."""
        values: list[float | None] = [1.0] * 24
        full_df = self.expected_df(values)
        missing_times = [datetime(2025, 1, 1, 2), datetime(2025, 1, 1, 12)]
        tf = dataframe_to_timeframe(
            full_df.filter(~pl.col("time").is_in(missing_times)),
            resolution="PT1H",
            metadata={"column_name": "value"},
        )

        result = FillNightTime().run(tf, create_method_config(value=0, **self.SITE))

        expected = values.copy()
        expected[2] = 0.0
        expected[12] = None
        assert_frame_equal(result.df, self.expected_df(expected))

    @pytest.mark.parametrize("missing_param", ["lat", "lon", "value"])
    def test_missing_param_raises(self, missing_param: str) -> None:
        """Tests that a KeyError is raised when the latitude, longitude or fill value is not given in the config."""
        params = {"value": 0, **self.SITE}
        del params[missing_param]

        with pytest.raises(KeyError, match=missing_param):
            FillNightTime().run(create_timeframe([None] * 24), create_method_config(**params))
