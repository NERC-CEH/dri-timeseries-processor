import argparse
from collections import Counter
from datetime import date, datetime, timedelta

import pytest
from freezegun import freeze_time

from dritimeseriesprocessor.cli.cli import _parse_date_range, _parse_lookback, parse_args
from dritimeseriesprocessor.cli.selection import (
    DatasetIdSelection,
    DimensionSelection,
    HistoricRunConfig,
    HistoricSelection,
    ListSitesRunConfig,
    ListSitesSelection,
    RunConfig,
    StandardRunConfig,
)
from dritimeseriesprocessor.utils.urls import DATASET_URI, SITE_URI


def parse_standard_args(argv: list[str]) -> StandardRunConfig:
    """Parse CLI arguments for a standard mode, checking they give a StandardRunConfig."""
    run_config: RunConfig = parse_args(argv)
    assert isinstance(run_config, StandardRunConfig)
    return run_config


class TestParseHistoricArgs:
    def test_historic_with_sites(self) -> None:
        """Tests that historic mode gives a historic run config with the network and sites, and no dates."""
        run_config = parse_args(["historic", "--network", "a_network", "--sites", "SITE1", "SITE2"])

        assert run_config == HistoricRunConfig(
            HistoricSelection(network="a_network", sites=[f"{SITE_URI}/SITE1", f"{SITE_URI}/SITE2"])
        )

    def test_historic_sites_are_optional(self) -> None:
        """Tests that historic mode selects all sites in the network when no sites are given."""
        run_config = parse_args(["historic", "--network", "a_network"])

        assert run_config == HistoricRunConfig(HistoricSelection(network="a_network", sites=None))

    @pytest.mark.parametrize(
        "date_args", [["--start-date", "2024-01-01"], ["--end-date", "2024-06-30"], ["--lookback", "P1D"]]
    )
    def test_historic_rejects_date_options(self, date_args: list[str]) -> None:
        """Tests that historic mode refuses date options, as it works out each site's dates itself."""
        with pytest.raises(SystemExit):
            parse_args(["historic", "--network", "a_network", *date_args])


class TestParseArgs:
    @pytest.mark.parametrize(
        "selections, expected_queries",
        [
            (
                [["SITE1", "TA", "P1D"]],
                [
                    DimensionSelection(
                        network="a_network", sites=[f"{SITE_URI}/SITE1"], variables=["TA"], periodicities=["P1D"]
                    )
                ],
            ),
            (
                [["SITE1", "TA", "P1D"], ["SITE2", "RH", "PT30M"]],
                [
                    DimensionSelection(
                        network="a_network", sites=[f"{SITE_URI}/SITE1"], variables=["TA"], periodicities=["P1D"]
                    ),
                    DimensionSelection(
                        network="a_network", sites=[f"{SITE_URI}/SITE2"], variables=["RH"], periodicities=["PT30M"]
                    ),
                ],
            ),
        ],
    )
    def test_explicit_selection(self, selections: list, expected_queries: list) -> None:
        """Tests that each explicit selection becomes a dimension selection for its site, variable and periodicity."""
        args = ["from-selection", "--network", "a_network"]
        for site_id, variable, periodicity in selections:
            args.extend(["--selection", site_id, variable, periodicity])

        cfg = parse_standard_args(args)

        queries = cfg.selection
        assert Counter(queries) == Counter(expected_queries)

    @pytest.mark.parametrize(
        "selection",
        [
            "TA P1D",
            "SITE1 P1D",
            "SITE1 TA",
        ],
    )
    def test_explicit_selection_error(self, selection: str) -> None:
        """Test that not providing a dimension in an explicit selection raises an error"""
        args = ["--network", "a_network", "--selection"]
        args.extend(selection.split(" "))
        with pytest.raises(SystemExit):
            parse_args(args)

    @pytest.mark.parametrize(
        "selection",
        [
            "TA P1D",
            "SITE1 P1D",
            "SITE1 TA",
        ],
    )
    def test_explicit_selection_error_additional_args(self, selection: str) -> None:
        """Test that not providing a dimension in an explicit selection raises an error, even when followed by
        further args. This is to test that additional args aren't stolen as the 3rd argument."""
        args = ["--network", "a_network", "--selection"]
        args.extend(selection.split(" "))
        args.extend(["--end-date", "2025-01-01"])

        with pytest.raises(SystemExit):
            parse_args(args)

    def test_cross_product_all_specified(self) -> None:
        """Test that a cross product selection is created, when all dimensions are specified"""
        cfg = parse_standard_args(
            [
                "from-cross-product",
                "--network",
                "a_network",
                "--sites",
                "SITE1",
                "SITE2",
                "--variables",
                "TA",
                "RH",
                "--periodicities",
                "P1D",
            ]
        )

        expected_queries = [
            DimensionSelection(
                network="a_network",
                sites=[f"{SITE_URI}/SITE1", f"{SITE_URI}/SITE2"],
                variables=["TA", "RH"],
                periodicities=["P1D"],
            )
        ]
        assert cfg.selection == expected_queries

    @pytest.mark.parametrize(
        "args, expected_queries",
        [
            (
                ["--variables", "TA"],
                [DimensionSelection(network="a_network", sites=None, variables=["TA"], periodicities=None)],
            ),
            (
                ["--sites", "SITE1"],
                [
                    DimensionSelection(
                        network="a_network", sites=[f"{SITE_URI}/SITE1"], variables=None, periodicities=None
                    )
                ],
            ),
            (
                ["--periodicities", "P1D"],
                [DimensionSelection(network="a_network", sites=None, variables=None, periodicities=["P1D"])],
            ),
        ],
    )
    def test_cross_product_with_missing_dimensions(self, args: list, expected_queries: list) -> None:
        """Tests that dimensions left out of a cross product selection are None, meaning all of them."""
        cfg = parse_standard_args(["from-cross-product", "--network", "a_network"] + args)
        assert cfg.selection == expected_queries

    def test_no_network_error(self) -> None:
        """Test that not providing a network raises an error"""
        with pytest.raises(SystemExit):
            parse_args(["--selection", "SITE1", "TA", "P1D"])

    @freeze_time("2025-01-01")
    def test_lookback_from_default(self) -> None:
        """Test that lookback works from the default end date"""
        cfg = parse_standard_args(["from-cross-product", "--network", "a_network", "--lookback", "P2D"])
        assert cfg.end_date == datetime(2025, 1, 1)
        assert cfg.start_date == datetime(2024, 12, 30)

    @freeze_time("2025-01-01")
    def test_lookback_from_specified(self) -> None:
        """Test that lookback works from a specified end date"""
        cfg = parse_standard_args(
            ["from-cross-product", "--network", "a_network", "--end-date", "2025-03-31", "--lookback", "P2D"]
        )
        assert cfg.end_date == datetime(2025, 3, 31)
        assert cfg.start_date == datetime(2025, 3, 29)

    def test_lookback_with_time_component_error(self) -> None:
        with pytest.raises(SystemExit):
            parse_args(["--network", "a_network", "--lookback", "PT6H"])

    @pytest.mark.parametrize(
        "end_date_wrong",
        [
            "2025_03_31",
            "2025-3-31",
            "31st March 2025",
        ],
    )
    def test_end_date_incorrect_format(self, end_date_wrong: str) -> None:
        with pytest.raises(SystemExit):
            parse_args(["--network", "a_network", "--end-date", end_date_wrong])


STANDARD_MODE_ARGS = [
    ["from-selection", "--network", "a_network", "--selection", "SITE1", "TA", "P1D"],
    ["from-cross-product", "--network", "a_network"],
    ["from-datasets", "--datasets", "ds-1"],
]


class TestWholeRange:
    @pytest.mark.parametrize("mode_args", STANDARD_MODE_ARGS)
    def test_whole_range_flag_is_set_on_the_run_config(self, mode_args: list[str]) -> None:
        """Tests that --whole-range sets whole_range on the run config of each date-range mode."""
        assert parse_standard_args([*mode_args, "--whole-range"]).whole_range is True

    @pytest.mark.parametrize("mode_args", STANDARD_MODE_ARGS)
    def test_whole_range_defaults_to_off(self, mode_args: list[str]) -> None:
        """Tests that whole_range is off when --whole-range is not given, so ranges are split into years as before."""
        assert parse_standard_args(mode_args).whole_range is False

    def test_whole_range_flag_is_set_on_the_historic_run_config(self) -> None:
        """Tests that --whole-range sets whole_range on the historic run config."""
        run_config = parse_args(["historic", "--network", "a_network", "--whole-range"])

        assert run_config == HistoricRunConfig(HistoricSelection(network="a_network", sites=None), whole_range=True)

    def test_whole_range_is_refused_by_list_sites(self) -> None:
        """Tests that list-sites mode refuses --whole-range, as it does not process anything."""
        with pytest.raises(SystemExit):
            parse_args(["list-sites", "--network", "a_network", "--whole-range"])


class TestFromDatasetsMode:
    def test_single_dataset_id_produces_dataset_id_selection(self) -> None:
        """Tests that a single dataset ID is parsed into a DatasetIdSelection."""
        cfg = parse_standard_args(["from-datasets", "--datasets", "flux-plynl-processed"])
        assert cfg.selection == [DatasetIdSelection(dataset_ids=[f"{DATASET_URI}/flux-plynl-processed"])]

    def test_multiple_dataset_ids_included_in_one_selection(self) -> None:
        """Tests that multiple dataset IDs are all included in a single DatasetIdSelection."""
        cfg = parse_standard_args(["from-datasets", "--datasets", "ds-1", "ds-2", "ds-3"])
        assert cfg.selection == [
            DatasetIdSelection(
                dataset_ids=[
                    f"{DATASET_URI}/ds-1",
                    f"{DATASET_URI}/ds-2",
                    f"{DATASET_URI}/ds-3",
                ]
            )
        ]

    def test_qualifies_ids_with_dataset_uri(self) -> None:
        """Tests that short dataset IDs are prefixed with the full dataset base URI."""
        cfg = parse_standard_args(["from-datasets", "--datasets", "my-dataset"])
        assert isinstance(cfg.selection[0], DatasetIdSelection)
        assert cfg.selection[0].dataset_ids[0] == f"{DATASET_URI}/my-dataset"

    def test_missing_datasets_arg_raises_error(self) -> None:
        """Tests that omitting --datasets raises a SystemExit."""
        with pytest.raises(SystemExit):
            parse_args(["from-datasets"])

    def test_does_not_require_network(self) -> None:
        """Tests that from-datasets mode succeeds without a --network argument."""
        cfg = parse_standard_args(["from-datasets", "--datasets", "ds-1"])
        assert isinstance(cfg.selection[0], DatasetIdSelection)


class TestListSitesMode:
    def test_produces_list_sites_selection(self) -> None:
        """Tests that list-sites mode gives a list-sites run config with a selection for the given network."""
        cfg = parse_args(["list-sites", "--network", "cosmos"])
        assert isinstance(cfg, ListSitesRunConfig)
        assert cfg.selection == ListSitesSelection(network="cosmos")

    def test_dates_are_parsed(self) -> None:
        """Tests that list-sites mode gives a run config with the parsed start and end dates."""
        cfg = parse_args(
            ["list-sites", "--network", "cosmos", "--start-date", "2024-01-01", "--end-date", "2024-01-05"]
        )
        assert isinstance(cfg, ListSitesRunConfig)
        assert (cfg.start_date, cfg.end_date) == (datetime(2024, 1, 1), datetime(2024, 1, 5))

    def test_requires_network(self) -> None:
        """Tests that list-sites raises a SystemExit when --network is missing."""
        with pytest.raises(SystemExit):
            parse_args(["list-sites"])

    def test_produces_list_sites_selection_with_sites(self) -> None:
        """Tests that list-sites mode produces a ListSitesSelection with the given network and site IDs."""
        cfg = parse_args(["list-sites", "--network", "cosmos", "--sites", "cosmos-alic1", "cosmos-bunny"])
        assert isinstance(cfg, ListSitesRunConfig)
        assert cfg.selection == ListSitesSelection(
            network="cosmos", sites=[f"{SITE_URI}/cosmos-alic1", f"{SITE_URI}/cosmos-bunny"]
        )

    def test_omitting_sites_defaults_to_none(self) -> None:
        """Tests that omitting --sites leaves ListSitesSelection.sites as None."""
        cfg = parse_args(["list-sites", "--network", "cosmos"])
        assert isinstance(cfg, ListSitesRunConfig)
        assert cfg.selection.sites is None

    @freeze_time("2025-01-01")
    def test_no_date_arguments_defaults_to_two_day_lookback(self) -> None:
        """Tests that list-sites without --historic or any date arguments uses a two day lookback ending today."""
        cfg = parse_args(["list-sites", "--network", "cosmos"])
        assert isinstance(cfg, ListSitesRunConfig)
        assert (cfg.start_date, cfg.end_date) == (datetime(2024, 12, 30), datetime(2025, 1, 1))

    def test_historic_has_no_dates(self) -> None:
        """Tests that list-sites with --historic gives a run config with no start or end date."""
        cfg = parse_args(["list-sites", "--network", "cosmos", "--historic"])
        assert isinstance(cfg, ListSitesRunConfig)
        assert (cfg.start_date, cfg.end_date) == (None, None)

    @pytest.mark.parametrize(
        "date_args",
        [
            ["--lookback", "P7D"],
            ["--start-date", "2024-01-01"],
            ["--end-date", "2024-01-05"],
            ["--start-date", "2024-01-01", "--end-date", "2024-01-05"],
        ],
    )
    def test_historic_with_date_arguments_raises(self, date_args: list[str]) -> None:
        """Tests that list-sites raises a SystemExit when --historic is given with any date argument."""
        with pytest.raises(SystemExit):
            parse_args(["list-sites", "--network", "cosmos", "--historic", *date_args])

    def test_historic_keeps_network_and_sites(self) -> None:
        """Tests that --historic still gives a selection with the given network and site IDs."""
        cfg = parse_args(["list-sites", "--network", "cosmos", "--historic", "--sites", "cosmos-alic1"])
        assert isinstance(cfg, ListSitesRunConfig)
        assert cfg.selection == ListSitesSelection(network="cosmos", sites=[f"{SITE_URI}/cosmos-alic1"])

    def test_historic_is_only_accepted_by_list_sites(self) -> None:
        """Tests that a processing mode raises a SystemExit when given --historic."""
        with pytest.raises(SystemExit):
            parse_args(["from-cross-product", "--network", "cosmos", "--historic"])


class TestParseLookback:
    def test_valid_days(self) -> None:
        result = _parse_lookback("P2D")
        assert isinstance(result, timedelta)
        assert result == timedelta(days=2)

    def test_valid_weeks(self) -> None:
        result = _parse_lookback("P1W")
        assert result == timedelta(weeks=1)

    def test_rejects_time_component(self) -> None:
        with pytest.raises(argparse.ArgumentTypeError):
            _parse_lookback("PT6H")

    def test_rejects_invalid_iso_string(self) -> None:
        with pytest.raises(argparse.ArgumentTypeError):
            _parse_lookback("not-a-duration")


class TestParseDateRange:
    @freeze_time("2025-01-01")
    def test_no_arguments_defaults_to_two_day_lookback_ending_today(self) -> None:
        """Tests that with no start date, lookback or end date, the range is the two days up to today."""
        assert _parse_date_range(None, None, None) == (datetime(2024, 12, 30), datetime(2025, 1, 1))

    @freeze_time("2025-01-01")
    def test_lookback_with_no_end_date_ends_today(self) -> None:
        """Tests that a lookback with no end date counts back from today."""
        assert _parse_date_range(None, timedelta(days=5), None) == (datetime(2024, 12, 27), datetime(2025, 1, 1))

    def test_end_date_with_no_lookback_uses_two_day_lookback(self) -> None:
        """Tests that an end date with no start date or lookback uses a two day lookback from that end date."""
        assert _parse_date_range(None, None, date(2024, 3, 10)) == (datetime(2024, 3, 8), datetime(2024, 3, 10))

    def test_date_range_computation_with_lookback(self) -> None:
        """Test that the lookback option generates expected date range"""
        end_date = date(2024, 3, 10)
        lookback = timedelta(days=5)

        start_date, result_end = _parse_date_range(None, lookback, end_date)

        assert result_end == datetime(2024, 3, 10)
        assert start_date == datetime(2024, 3, 5)

    def test_zero_lookback(self) -> None:
        end_date = date(2024, 3, 10)
        lookback = timedelta(days=0)

        start_date, _ = _parse_date_range(None, lookback, end_date)
        assert start_date == datetime(2024, 3, 10)

    def test_date_range_computation_with_start_date(self) -> None:
        """Test that the start date option generates expected date range"""
        end_date = date(2024, 3, 10)
        start_date = date(2024, 3, 1)

        start_date, result_end = _parse_date_range(start_date, None, end_date)

        assert result_end == datetime(2024, 3, 10)
        assert start_date == datetime(2024, 3, 1)

    def test_start_date_equals_end_date(self) -> None:
        """Test that start date == end date is valid (processes a single day)."""
        end_date = date(2024, 3, 10)
        start_date = date(2024, 3, 10)

        result_start, result_end = _parse_date_range(start_date, None, end_date)

        assert result_start == datetime(2024, 3, 10)
        assert result_end == datetime(2024, 3, 10)

    def test_start_date_after_end_date(self) -> None:
        """Test that the error raised if start date > end date"""
        end_date = date(2024, 3, 10)
        start_date = date(2025, 3, 10)

        with pytest.raises(argparse.ArgumentTypeError):
            _parse_date_range(start_date, None, end_date)
