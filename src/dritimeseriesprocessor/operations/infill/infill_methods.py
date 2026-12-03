from abc import ABC

import polars as pl
import time_stream as ts
from hydrometlib import solar

from dritimeseriesprocessor.models.domain_models.processing_config import DataProcessingMethodConfig
from dritimeseriesprocessor.operations.operation_method import TransformMethod, observation_interval
from dritimeseriesprocessor.utils.enums import ConfigurationType


class InfillMethod(TransformMethod[ts.TimeFrame], ABC):
    operation_type = ConfigurationType.INFILLING


@InfillMethod.register
class Linear(InfillMethod):
    name = "linear_interp"

    def run(self, tf: ts.TimeFrame, config: DataProcessingMethodConfig) -> ts.TimeFrame:
        return tf.infill(
            "linear",
            tf.metadata["column_name"],
            observation_interval=observation_interval(config),
            max_gap_size=config.params.get("max_gap_size"),
        )


@InfillMethod.register
class AltData(InfillMethod):
    name = "alt_data"

    def run(self, tf: ts.TimeFrame, config: DataProcessingMethodConfig) -> ts.TimeFrame:
        alt_tf = config.params["alt_data_source"]
        return tf.infill(
            "alt_data",
            tf.metadata["column_name"],
            alt_df=alt_tf.df,
            alt_data_column=alt_tf.metadata["column_name"],
            observation_interval=observation_interval(config),
            max_gap_size=config.params.get("max_gap_size"),
            correction_factor=config.params.get("correction_factor", 1),
        )


@InfillMethod.register
class AltDataDynamic(InfillMethod):
    name = "alt_data_dynamic"

    def run(self, tf: ts.TimeFrame, config: DataProcessingMethodConfig) -> ts.TimeFrame:
        alt_tf = config.params["alt_data_source"]
        return tf.infill(
            "alt_data_dynamic",
            tf.metadata["column_name"],
            alt_df=alt_tf.df,
            alt_data_column=alt_tf.metadata["column_name"],
            observation_interval=observation_interval(config),
            max_gap_size=config.params.get("max_gap_size"),
            min_threshold=config.params.get("min_threshold", 0),
            max_threshold=config.params.get("max_threshold"),
            window_size=config.params["window"],
        )


@InfillMethod.register
class FillNightTime(InfillMethod):
    """Fill missing values at night with a fixed value.

    Fills missing values with a constant when the sun is down, for variables that cannot be above zero at night, e.g.
    radiation, PPFD and NDVI. Measured values and missing values in daylight are not changed.

    See `hydrometlib.solar.is_daylight` for how night is worked out. Times are taken as UTC.

    Config params:
        lat: Site latitude, from `site_attribute`.
        lon: Site longitude, from `site_attribute`.
        value: The value to fill with.
        max_gap_size: Longest gap to fill, counting any daylight part of the gap. Defaults to no limit
    """

    name = "fill_night_time"

    def run(self, tf: ts.TimeFrame, config: DataProcessingMethodConfig) -> ts.TimeFrame:
        # The mask covers every time step, including any missing from the data, so those rows are filled too
        time_steps = tf.pad().df.select(tf.time_name)
        daylight = solar.is_daylight(
            time=pl.col(tf.time_name), latitude=config.params["lat"], longitude=config.params["lon"]
        )
        night_mask = time_steps.select(pl.col(tf.time_name), (~daylight).alias("is_night"))

        return tf.infill(
            "fixed_value",
            tf.metadata["column_name"],
            value=config.params["value"],
            infill_mask=night_mask,
            observation_interval=observation_interval(config),
            max_gap_size=config.params.get("max_gap_size"),
        )
