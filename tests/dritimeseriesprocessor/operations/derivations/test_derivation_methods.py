from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import polars as pl
import pytest
import time_stream as ts
from hydrometlib import evapotranspiration, meteorology, solar
from isoperiod import Period
from polars.testing import assert_frame_equal

from dritimeseriesprocessor.models.domain_models.processing_config import DataProcessingMethodConfig
from dritimeseriesprocessor.operations.derivation.derivation_methods import (
    CalcFluxEtL1,
    CalcFluxEtL2,
    CalcFluxLeL1,
    CalcFluxLeL2,
    CalcFluxMeanShf,
    DerivationMethod,
    DistanceToWaterLevel,
    GetPrecipTipping,
    GetSnowEstimatedCounts,
    MeanOfInputs,
    NetRadiation,
    SolarZenith,
    VolumetricWaterContent,
    VolumetricWaterContentWithSnow,
)
from dritimeseriesprocessor.operations.eddypro.eddypro_run_method import EddyProRun
from utils.data_creation import dataframe_to_timeframe


class SimpleAddition(DerivationMethod):
    name = "add"
    inputs = ("a", "b")

    def expr(self, columns: dict[str, pl.Expr]) -> pl.Expr:
        return columns["a"] + columns["b"]


class AddAnnotationAttribute(DerivationMethod):
    name = "add_annotation_attribute"
    inputs = ("a",)

    def expr(self, columns: dict[str, pl.Expr]) -> pl.Expr:
        return columns["a"] + columns["saturation"]


class AddDeploymentAttribute(DerivationMethod):
    name = "add_deployment_attribute"
    inputs = ("a",)

    def expr(self, columns: dict[str, pl.Expr]) -> pl.Expr:
        return columns["a"] + columns["sensor_height"]


class SubtractListed(DerivationMethod):
    name = "subtract_listed"

    def expr(self, columns: dict[str, pl.Expr]) -> pl.Expr:
        first, second = self.dataset_list_columns(columns)
        return first - second


def make_timeframe(column_name: str, values: Sequence[float | None]) -> ts.TimeFrame:
    """Create a test TimeFrame holding one data column."""
    return dataframe_to_timeframe(df=pl.DataFrame({column_name: values}), metadata={"column_name": column_name})


def create_method_config(
    data: Mapping[str, Sequence[float | None]],
    output_col: str,
) -> DataProcessingMethodConfig:
    """Create a test MethodConfig.

    Args:
        data: List of data objects needed for the calculation
        output_col: Name of the output column expected in the result
        argument: Dict of arguments to add to the config

    Returns:
        MethodConfig for testing
    """
    params: dict[str, Any] = {}
    if data:
        params = {
            column_name: dataframe_to_timeframe(
                df=pl.DataFrame({column_name: values}),
                metadata={"column_name": column_name},
            )
            for column_name, values in data.items()
        }
    params["output_col"] = output_col
    params["periodicity"] = "PT1H"
    params["resolution"] = "PT1H"
    params["time_anchor"] = "start"

    return DataProcessingMethodConfig(method="test", params=params)


class TestDerivationMethod:
    def test_run_simple_addition_calculation(self) -> None:
        """Test a simple addition derivation workflow"""
        method = SimpleAddition()
        config = create_method_config({"a": [10.0, 20.0, 30.0], "b": [5.0, 10.0, 15.0]}, "out")

        result = method.run(config)
        expected = dataframe_to_timeframe(pl.DataFrame({"out": [15.0, 30.0, 45.0]}), metadata={"column_name": "out"})
        assert result == expected

    def test_join_annotation_attributes_joins_time_variable_site_annotation(self) -> None:
        """Tests that a time-variable site annotation param is joined onto the calculation as a column."""
        method = AddAnnotationAttribute()
        config = create_method_config({"a": [1.0, 2.0, 3.0]}, "out")
        config.params["saturation"] = [(datetime(2025, 1, 1), None, 10.0)]

        result = method.run(config)
        expected = dataframe_to_timeframe(pl.DataFrame({"out": [11.0, 12.0, 13.0]}), metadata={"column_name": "out"})
        assert result == expected

    def test_join_deployment_attributes_joins_time_bound_deployment_value(self) -> None:
        """Tests that a deployment attribute param is joined onto the calculation as a column."""
        method = AddDeploymentAttribute()
        config = create_method_config({"a": [1.0, 2.0, 3.0]}, "out")
        config.params["sensor_height"] = {
            "sensor_height.source": "deployment",
            "sensor_height.value": [(datetime(2025, 1, 1), None, 2.0)],
        }

        result = method.run(config)
        expected = dataframe_to_timeframe(pl.DataFrame({"out": [3.0, 4.0, 5.0]}), metadata={"column_name": "out"})
        assert result == expected

    def test_result_keeps_only_the_output_column(self) -> None:
        """Tests that the input columns are dropped, leaving the time column and the output column."""
        method = SimpleAddition()
        config = create_method_config({"a": [10.0, 20.0], "b": [5.0, 10.0]}, "out")

        result = method.run(config)
        assert result.df.columns == ["time", "out"]
        assert result.metadata["column_name"] == "out"

    def test_result_takes_its_time_properties_from_the_config(self) -> None:
        """Tests that resolution, periodicity and time anchor on the result come from the config params."""
        method = SimpleAddition()
        config = create_method_config({"a": [10.0, 20.0], "b": [5.0, 10.0]}, "out")
        config.params["resolution"] = "PT30M"
        config.params["periodicity"] = "P1D"
        config.params["time_anchor"] = "end"

        result = method.run(config)
        assert result.resolution == Period.of_minutes(30)
        assert result.periodicity == Period.of_days(1)
        assert result.time_anchor == "end"

    def test_scalar_params_are_not_treated_as_input_data(self) -> None:
        """Tests that only the TimeFrame params are merged as inputs, so scalars are left out of the data."""
        method = SimpleAddition()
        config = create_method_config({"a": [10.0, 20.0], "b": [5.0, 10.0]}, "out")
        config.params["some_site_value"] = 42.0

        result = method.run(config)
        assert result.df.columns == ["time", "out"]

    def test_method_is_looked_up_by_its_registered_name(self) -> None:
        """Tests that the name in a processing config resolves to the matching derivation class."""
        assert isinstance(DerivationMethod.get("calculate_rn"), NetRadiation)

    def test_no_input_datasets_raises_error(self) -> None:
        """Tests that a derivation given no input datasets raises an error naming the method."""
        config = create_method_config({}, "out")

        with pytest.raises(ValueError, match="Derivation method 'add' was given no input datasets"):
            SimpleAddition().run(config)

    def test_named_inputs_sharing_a_column_name_are_kept_apart(self) -> None:
        """Tests that two named inputs whose datasets have the same column name are each used in the calculation."""
        config = create_method_config({}, "out")
        config.params["a"] = make_timeframe("G", [10.0, 20.0])
        config.params["b"] = make_timeframe("G", [5.0, 10.0])

        result = SimpleAddition().run(config)
        assert result.df["out"].to_list() == [15.0, 30.0]

    def test_only_the_data_column_of_each_input_is_merged(self) -> None:
        """Tests that columns other than an input's data column, such as flag columns, are left out of the merge."""
        config = create_method_config({}, "out")
        config.params["a"] = dataframe_to_timeframe(
            df=pl.DataFrame({"A": [10.0, 20.0], "A_FLAGS": [1, 2]}), metadata={"column_name": "A"}
        )
        config.params["b"] = dataframe_to_timeframe(
            df=pl.DataFrame({"B": [5.0, 10.0], "A_FLAGS": [3, 4]}), metadata={"column_name": "B"}
        )

        result = SimpleAddition().run(config)
        assert result.df["out"].to_list() == [15.0, 30.0]

    def test_input_list_datasets_sharing_a_column_name_are_kept_apart(self) -> None:
        """Tests that input_list datasets with the same column name are each used, in list order."""
        config = create_method_config({}, "out")
        config.params["input_list"] = [make_timeframe("TA", [10.0, 20.0]), make_timeframe("TA", [1.0, 2.0])]

        result = SubtractListed().run(config)
        assert result.df["out"].to_list() == [9.0, 18.0]

    def test_input_list_is_merged_with_named_inputs(self) -> None:
        """Tests that input_list datasets are merged alongside a named input with the same column name."""
        config = create_method_config({}, "out")
        config.params["a"] = make_timeframe("TA", [100.0, 200.0])
        config.params["input_list"] = [make_timeframe("TA", [10.0, 20.0]), make_timeframe("TA", [1.0, 2.0])]

        result = SubtractListed().run(config)
        assert result.df["out"].to_list() == [9.0, 18.0]


class TestSolarZenith:
    LATITUDE = 54.110665
    LOAD_START = datetime(2026, 1, 1)
    LOAD_END = datetime(2026, 1, 2)

    def create_config(self, data: Mapping[str, Sequence[float | None]] | None = None) -> DataProcessingMethodConfig:
        """Create a solar zenith config covering one day of hourly time steps, with no input datasets by default.

        Args:
            data: Input datasets to add to the config, if any.

        Returns:
            MethodConfig for testing
        """
        config = create_method_config(data or {}, "solar_zenith")
        config.params["lat"] = self.LATITUDE
        config.params["container"] = MagicMock(time_column_name="time")
        config.params["load_start_date"] = self.LOAD_START
        config.params["load_end_date"] = self.LOAD_END
        return config

    def test_time_steps_cover_the_load_window(self) -> None:
        """Tests that there is a time step for every hour from the start to the end of the load window, inclusive."""
        result = SolarZenith().run(self.create_config())

        expected_times = pl.datetime_range(self.LOAD_START, self.LOAD_END, interval="1h", eager=True)
        assert result.df["time"].to_list() == expected_times.to_list()

    def test_angles_match_hydrometlib(self) -> None:
        """Tests that the angle at each time step is the one hydrometlib calculates for that time and latitude."""
        result = SolarZenith().run(self.create_config())

        expected = solar.solar_zenith(time=result.df["time"], latitude=self.LATITUDE)
        assert result.df["solar_zenith"].to_list() == expected.to_list()
        assert result.df["solar_zenith"].null_count() == 0

    def test_input_datasets_are_ignored(self) -> None:
        """Tests that an input dataset (e.g. swin) does not change the time steps or the angles."""
        without_inputs = SolarZenith().run(self.create_config())
        with_swin = SolarZenith().run(self.create_config({"swin": [0.0] * 3}))

        assert_frame_equal(with_swin.df, without_inputs.df)


class TestVolumetricWaterContentWithSnow:
    def test_snow_period_counts_take_precedence_over_corrected_counts(self) -> None:
        """Tests that the snow count estimate is used where there is one, and the corrected counts elsewhere."""
        cts_mod_corr = [1000.0, 1300.0, 1500.0, 1800.0]
        cts_est = [None, 1500.0, None, 2000.0]
        site_annotations = {
            "n0_mod": 2710.16689,
            "ref_bulkdensity": 1.06,
            "ref_latticewater": 0.025,
            "ref_soc": 0.032,
            "n_min": 1204.50827,
            "n_max": 2281.33025,
        }

        config = create_method_config({"cts_mod_corr": cts_mod_corr, "cts_est": cts_est}, "vwc")
        config.params.update(site_annotations)
        result = VolumetricWaterContentWithSnow().run(config)

        # The same calculation, given the counts the fallback should have chosen.
        expected_counts = [est if est is not None else corr for est, corr in zip(cts_est, cts_mod_corr)]
        expected_config = create_method_config({"cts_mod_corr": expected_counts}, "vwc")
        expected_config.params.update(site_annotations)
        expected = VolumetricWaterContent().run(expected_config)

        assert_frame_equal(result.df, expected.df)


class TestGetSnowEstimatedCounts:
    def test_daily_snow_is_broadcast_onto_the_hourly_counts(self) -> None:
        """Tests that each day's snow flag is joined onto every hourly count row for that date."""
        snow_by_day = [True, False, True]
        params = {
            "cts_smo": dataframe_to_timeframe(
                df=pl.DataFrame({"CTS_SMO_CRNS": [1000.0] * 72}),
                metadata={"column_name": "CTS_SMO_CRNS"},
            ),
            "snow": dataframe_to_timeframe(
                df=pl.DataFrame({"SNOW": snow_by_day, "time": [datetime(2025, 1, day) for day in range(1, 4)]}),
                metadata={"column_name": "SNOW"},
                resolution="P1D",
            ),
        }
        config = DataProcessingMethodConfig(method="test", params=params)
        tf_map = {name: timeframe for name, timeframe in params.items()}
        columns = {name: pl.col(timeframe.metadata["column_name"]) for name, timeframe in tf_map.items()}

        columns, merged_tf = GetSnowEstimatedCounts().merge_inputs(config, tf_map, columns)

        assert merged_tf.df["SNOW"].to_list() == [flag for flag in snow_by_day for _ in range(24)]
        assert merged_tf.df.height == 72
        assert "time" in columns

    @pytest.mark.parametrize(
        ("cts_smo_resolution", "snow_resolution", "expected_message"),
        [
            ("P1D", "P1D", "Resolution of cts_smo must be hourly"),  # cts_smo should be hourly, not daily
            ("PT1H", "PT1H", "Resolution of snow must be daily"),  # snow should be daily, not hourly
        ],
    )
    def test_raises_when_periodicities_are_incorrect(
        self, cts_smo_resolution: str, snow_resolution: str, expected_message: str
    ) -> None:
        """Tests that a ValueError is raised if cts_smo is not hourly, or snow is not daily."""
        params = {
            "cts_smo": dataframe_to_timeframe(
                df=pl.DataFrame(
                    {
                        "CTS_SMO_CRNS": [995.0, 1000, 1002, 995],
                        "time": [datetime(2025, 1, i) for i in range(1, 5)],
                    }
                ),
                metadata={"column_name": "CTS_SMO_CRNS"},
                resolution=cts_smo_resolution,
            ),
            "snow": dataframe_to_timeframe(
                df=pl.DataFrame(
                    {
                        "SNOW": [True, False, False, True],
                        "time": [datetime(2025, 1, i) for i in range(1, 5)],
                    }
                ),
                metadata={"column_name": "SNOW"},
                resolution=snow_resolution,
            ),
            "output_col": "cts_est_crns",
            "periodicity": "PT1H",
            "resolution": "PT1H",
            "time_anchor": "start",
        }

        config = DataProcessingMethodConfig(method="test", params=params)

        with pytest.raises(ValueError, match=expected_message):
            GetSnowEstimatedCounts().run(config)


class TestMeanOfInputs:
    @staticmethod
    def run_mean(data: Mapping[str, Sequence[float | None]], output_col: str) -> pl.Series:
        """Run calc_mean_inputs with each column of `data` as a dataset in the `input_list` input."""
        config = create_method_config({}, output_col)
        config.params["input_list"] = [make_timeframe(name, values) for name, values in data.items()]
        return MeanOfInputs().run(config).df[output_col]

    def test_mean_of_every_input(self) -> None:
        """Tests that the mean is taken across every input, however many there are."""
        result = self.run_mean(
            {
                "A": [10.0, 20.0],
                "B": [20.0, 40.0],
                "C": [30.0, 60.0],
                "D": [40.0, 80.0],
            },
            "E",
        )
        assert list(result) == [25.0, 50.0]

    def test_one_input_is_unchanged(self) -> None:
        """Tests that the mean of a single input is that input."""
        assert list(self.run_mean({"A": [-2.5, 0.0]}, "B")) == [-2.5, 0.0]

    def test_inputs_sharing_a_column_name_are_all_used(self) -> None:
        """Tests that the mean uses every input, even when the datasets have the same column name."""
        config = create_method_config({}, "A")
        config.params["input_list"] = [make_timeframe("B", [10.0, 20.0]), make_timeframe("B", [30.0, 40.0])]

        result = MeanOfInputs().run(config).df["A"]
        assert list(result) == [20.0, 30.0]

    @pytest.mark.parametrize("missing", [None, float("nan")], ids=["null", "nan"])
    def test_missing_inputs_are_left_out(self, missing: float | None) -> None:
        """Tests that a null or NaN input is left out of the mean rather than making it missing or NaN."""
        result = self.run_mean({"A": [missing, 4.0], "B": [2.0, missing]}, "C")
        assert list(result) == [2.0, 4.0]

    def test_all_inputs_missing_is_null(self) -> None:
        """Tests that the mean is null, not NaN, when every input is missing."""
        result = self.run_mean({"A": [None, float("nan")], "B": [float("nan"), None]}, "C")
        assert result.null_count() == 2


class TestGetPrecipTipping:
    def test_consolidates_equal_values(self) -> None:
        """Tests that equal A and B values are consolidated to that same value."""
        config = create_method_config(
            {"precip_tipping_a": [0.2, 1.0], "precip_tipping_b": [0.2, 1.0]},
            "precip_tipping",
        )
        result = GetPrecipTipping().run(config)
        assert list(result.df["precip_tipping"]) == [0.2, 1.0]

    def test_consolidates_to_higher_value_when_not_equal(self) -> None:
        """Tests that the higher of A and B is picked when they differ."""
        config = create_method_config(
            {"precip_tipping_a": [0.2, 1.5], "precip_tipping_b": [0.6, 1.0]},
            "precip_tipping",
        )
        result = GetPrecipTipping().run(config)
        assert list(result.df["precip_tipping"]) == [0.6, 1.5]

    def test_null_in_one_gauge_returns_non_null_value(self) -> None:
        """Tests that a null in one gauge falls back to the non-null value from the other."""
        config = create_method_config(
            {"precip_tipping_a": [None, 0.4], "precip_tipping_b": [0.4, None]},
            "precip_tipping",
        )
        result = GetPrecipTipping().run(config)
        assert list(result.df["precip_tipping"]) == [0.4, 0.4]

    def test_null_in_both_gauges_returns_null(self) -> None:
        """Tests that a null in both gauges is treated as equivalent and returns null."""
        config = create_method_config(
            {"precip_tipping_a": [None], "precip_tipping_b": [None]},
            "precip_tipping",
        )
        result = GetPrecipTipping().run(config)
        assert result.df["precip_tipping"][0] is None


class TestDistanceToWaterLevel:
    def test_water_level_is_sensor_height_minus_distance(self) -> None:
        """Tests that the water level is the sensor height minus the measured distance to the water."""
        config = create_method_config({"dist_to_water": [1.5, 2.0, 3.0]}, "water_level")
        config.params["sensor_height"] = 5.0

        result = DistanceToWaterLevel().run(config)
        assert result.df["water_level"].to_list() == [3.5, 3.0, 2.0]


def _make_eddypro_config(
    container: MagicMock,
    dataset_repository: dict,
    start_date: datetime = datetime(2024, 1, 1),
    end_date: datetime = datetime(2024, 1, 31),
    site_metadata: dict | None = None,
    file_duration: int = 30,
) -> DataProcessingMethodConfig:
    return DataProcessingMethodConfig(
        method="eddypro-run",
        params={
            "container": container,
            "dataset_repository": dataset_repository,
            "processing_start_date": start_date,
            "processing_end_date": end_date,
            "site_metadata": site_metadata or {},
            "file_duration": file_duration,
        },
    )


class TestFluxDerivations:
    @pytest.mark.parametrize("method", [CalcFluxLeL1(), CalcFluxLeL2()], ids=["l1", "l2"])
    def test_latent_heat_flux_reads_named_inputs(self, method: DerivationMethod) -> None:
        """Tests that latent heat flux is calculated from the rn, g and h inputs."""
        config = create_method_config({"rn": [400.0, 350.0], "g": [20.0, 15.0], "h": [100.0, 120.0]}, "LE")

        result = method.run(config)

        expected = pl.DataFrame({"rn": [400.0, 350.0], "g": [20.0, 15.0], "h": [100.0, 120.0]}).select(
            evapotranspiration.latent_heat_flux(rn=pl.col("rn"), g=pl.col("g"), h=pl.col("h")).alias("LE")
        )
        assert result.df["LE"].to_list() == pytest.approx(expected["LE"].to_list())

    @pytest.mark.parametrize("method", [CalcFluxEtL1(), CalcFluxEtL2()], ids=["l1", "l2"])
    def test_evapotranspiration_reads_named_inputs(self, method: DerivationMethod) -> None:
        """Tests that evapotranspiration is calculated from the latent_heat_flux and ta inputs."""
        config = create_method_config({"latent_heat_flux": [280.0, 215.0], "ta": [15.0, 17.5]}, "ET")

        result = method.run(config)

        expected = pl.DataFrame({"le": [280.0, 215.0], "ta": [15.0, 17.5]}).select(
            evapotranspiration.evapotranspiration_from_latent_heat_flux(le=pl.col("le"), ta=pl.col("ta")).alias("ET")
        )
        assert result.df["ET"].to_list() == pytest.approx(expected["ET"].to_list())

    def test_mean_soil_heat_flux_reads_named_inputs(self) -> None:
        """Tests that the mean soil heat flux is calculated from the g1 and g2 inputs."""
        config = create_method_config({"g1": [10.0, 20.0], "g2": [30.0, 40.0]}, "SHF")

        result = CalcFluxMeanShf().run(config)

        expected = pl.DataFrame({"g1": [10.0, 20.0], "g2": [30.0, 40.0]}).select(
            meteorology.mean_soil_heat_flux(g1=pl.col("g1"), g2=pl.col("g2")).alias("SHF")
        )
        assert result.df["SHF"].to_list() == pytest.approx(expected["SHF"].to_list())


class TestEddyProRun:
    def test_raises_when_no_base_dependency(self) -> None:
        """Tests that a ValueError is raised when the container has no base dependency."""
        container = MagicMock()
        container.base_dependency = []

        config = _make_eddypro_config(container, {})

        with pytest.raises(ValueError):
            EddyProRun().run(config)

    def test_raises_when_multiple_base_dependencies(self) -> None:
        """Tests that a ValueError is raised when the container has more than one base dependency."""
        container = MagicMock()
        container.base_dependency = ["dep-1", "dep-2"]

        config = _make_eddypro_config(container, {"dep-1": MagicMock(), "dep-2": MagicMock()})

        with pytest.raises(ValueError):
            EddyProRun().run(config)

    def test_raises_when_staged_dir_is_none(self) -> None:
        """Tests that a ValueError is raised when the raw dependency has not been staged locally."""
        container = MagicMock()
        container.base_dependency = ["raw-dep"]
        raw_dep = MagicMock()
        raw_dep.staged_dir = None
        raw_dep.ts_id = "raw-dep"

        config = _make_eddypro_config(container, {"raw-dep": raw_dep})

        with pytest.raises(ValueError):
            EddyProRun().run(config)

    def test_calls_pipeline_with_staged_dir_and_date_range(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """Tests that EddyProPipeline.run is called with the raw staged directory and the date range."""
        container = MagicMock()
        container.base_dependency = ["raw-dep"]
        container.all_dependencies.return_value = ["raw-dep"]
        container.source_site = "flux-plynl"
        raw_dep = MagicMock()
        raw_dep.staged_dir = tmp_path
        raw_dep.ts_id = "raw-dep"

        start = datetime(2024, 1, 1)
        end = datetime(2024, 1, 31)

        mock_pipeline = MagicMock()
        mock_pipeline.run.return_value = pl.DataFrame({"time": []})
        monkeypatch.setattr(
            "dritimeseriesprocessor.operations.eddypro.eddypro_run_method.EddyProRunner",
            MagicMock,
        )
        monkeypatch.setattr(
            "dritimeseriesprocessor.operations.eddypro.eddypro_run_method.EddyProPipeline",
            lambda *args, **kwargs: mock_pipeline,
        )

        EddyProRun().run(_make_eddypro_config(container, {"raw-dep": raw_dep}, start_date=start, end_date=end))

        call_kwargs = mock_pipeline.run.call_args.kwargs
        assert call_kwargs["raw_data_dir"] == tmp_path
        assert call_kwargs["start_date"] == start
        assert call_kwargs["end_date"] == end

    def test_sets_container_resolution_from_file_duration(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """Tests that the container's resolution and periodicity are set from the file_duration param."""
        container = MagicMock()
        container.base_dependency = ["raw-dep"]
        container.all_dependencies.return_value = ["raw-dep"]
        container.source_site = "flux-plynl"
        raw_dep = MagicMock()
        raw_dep.staged_dir = tmp_path
        raw_dep.ts_id = "raw-dep"

        mock_pipeline = MagicMock()
        mock_pipeline.run.return_value = pl.DataFrame({"time": []})
        monkeypatch.setattr(
            "dritimeseriesprocessor.operations.eddypro.eddypro_run_method.EddyProRunner",
            MagicMock,
        )
        monkeypatch.setattr(
            "dritimeseriesprocessor.operations.eddypro.eddypro_run_method.EddyProPipeline",
            lambda *args, **kwargs: mock_pipeline,
        )

        EddyProRun().run(_make_eddypro_config(container, {"raw-dep": raw_dep}, file_duration=30))

        assert container.time_column_name == "time"
        assert container.resolution == "PT30M"
        assert container.periodicity == container.resolution

    def test_returns_container_data(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        """Tests that the method returns the container's data after init_timeframe is called."""
        container = MagicMock()
        container.base_dependency = ["raw-dep"]
        container.all_dependencies.return_value = ["raw-dep"]
        container.source_site = "flux-plynl"
        raw_dep = MagicMock()
        raw_dep.staged_dir = tmp_path
        raw_dep.ts_id = "raw-dep"

        mock_pipeline = MagicMock()
        mock_pipeline.run.return_value = pl.DataFrame({"time": []})
        monkeypatch.setattr(
            "dritimeseriesprocessor.operations.eddypro.eddypro_run_method.EddyProRunner",
            MagicMock,
        )
        monkeypatch.setattr(
            "dritimeseriesprocessor.operations.eddypro.eddypro_run_method.EddyProPipeline",
            lambda *args, **kwargs: mock_pipeline,
        )

        result = EddyProRun().run(_make_eddypro_config(container, {"raw-dep": raw_dep}))

        container.init_timeframe.assert_called_once()
        assert result == container.data
