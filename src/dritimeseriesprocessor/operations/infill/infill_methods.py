from abc import ABC

import polars as pl
import time_stream as ts
from hydrometlib import meteorology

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
    """
    Fills missing values with a constant (default 0) when the sun is down, for variables that cannot be above zero at
    night, e.g. radiation, PPFD and NDVI. Measured values and missing values in daylight are not changed.
    The night timestamps are worked out here, and time-stream fills the missing values at those times.
    config.params["value"] is the value to fill with, 0 if not given.
    config.params["lat"] and ["lon"] are the site's latitude and longitude, from site_attribute.
    Night comes from `hydrometlib.meteorology.is_daylight`, which matches R's `openair::cutData(type = "daylight")`,
    used by the legacy Auchencorth pipeline. Times are taken as UTC.
    """

    name = "fill_night_time"

    def run(self, tf: ts.TimeFrame, config: DataProcessingMethodConfig) -> ts.TimeFrame:
        daylight = meteorology.is_daylight(
            time=pl.col(tf.time_name), latitude=config.params["lat"], longitude=config.params["lon"]
        )
        night_times = tf.df.filter(~daylight).get_column(tf.time_name).to_list()

        # Assumes time-stream has a generic "constant" infill that fills the missing values at the given timestamps
        return tf.infill(
            "constant",
            tf.metadata["column_name"],
            value=config.params.get("value", 0),
            timestamps=night_times,
            observation_interval=observation_interval(config),
            max_gap_size=config.params.get("max_gap_size"),
        )
