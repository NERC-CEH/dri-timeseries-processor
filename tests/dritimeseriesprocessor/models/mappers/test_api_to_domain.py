from datetime import datetime
from unittest.mock import MagicMock

import pytest
from tests.utils.fixture_helpers import TEST_DATA_API_VALID, load_json_file
from tests.utils.validation_helpers import valid_parses

from dritimeseriesprocessor.models.api_models.annotation import HasAnnotationItem
from dritimeseriesprocessor.models.api_models.data_processing_configuration import DataProcessingConfiguration
from dritimeseriesprocessor.models.api_models.dataset_observation import ObservationDatasetItem
from dritimeseriesprocessor.models.api_models.dataset_timeseries import TimeSeriesDatasetItem, TimeSeriesDatasetResponse
from dritimeseriesprocessor.models.api_models.flags import FlagScheme
from dritimeseriesprocessor.models.api_models.shared import ArgumentItem, HasCurrentValue
from dritimeseriesprocessor.models.api_models.site import SiteItem
from dritimeseriesprocessor.models.domain_models.processing_config import (
    DataProcessingConfig,
    DataProcessingMethodConfig,
)
from dritimeseriesprocessor.models.domain_models.site_metadata import SiteMetadata
from dritimeseriesprocessor.models.domain_models.time_series_container import TimeSeriesContainer
from dritimeseriesprocessor.models.mappers.api_to_domain import (
    extract_annotations,
    extract_arguments,
    extract_input_list,
    extract_inputs,
    map_dataset_item,
    map_flag_column_roles,
    map_flag_scheme_role,
    map_processing_config_item,
    map_processing_method_config,
    map_site_metadata,
)
from dritimeseriesprocessor.utils.enums import ConfigurationType, DatasetType, FlagRole, ProcessingLevel

DATASET_URI = "http://fdri.ceh.ac.uk/id/dataset"
PARAMETER_URI = "http://fdri.ceh.ac.uk/ref/common/parameter"


def reference_argument(parameter: str, dataset_ids: list[str]) -> dict:
    """Build an API argument whose value references one or more datasets.

    Args:
        parameter: Name of the argument's parameter, e.g. "swin" or "dep_ts".
        dataset_ids: Ids of the datasets the argument references.

    Returns:
        The argument as it appears in the metadata API response.
    """
    return {
        "@id": f"argument.{parameter}",
        "hasValue": {
            "@id": f"argument.{parameter}.value",
            "valueReference": [{"@id": f"{DATASET_URI}/{dataset_id}"} for dataset_id in dataset_ids],
            "@type": [{"@id": "http://schema.org/PropertyValue"}],
        },
        "parameter": {"@id": f"{PARAMETER_URI}/{parameter}"},
        "@type": [{"@id": "http://fdri.ceh.ac.uk/vocab/metadata/ConfigurationArgument"}],
    }


def literal_argument(parameter: str, value: float) -> dict:
    """Build an API argument with a literal value.

    Args:
        parameter: Name of the argument's parameter, e.g. "lt".
        value: The argument's value.

    Returns:
        The argument as it appears in the metadata API response.
    """
    return {
        "@id": f"argument.{parameter}",
        "hasValue": {
            "@id": f"argument.{parameter}.value",
            "value": [value],
            "@type": [{"@id": "http://schema.org/PropertyValue"}],
        },
        "parameter": {"@id": f"{PARAMETER_URI}/{parameter}"},
        "@type": [{"@id": "http://fdri.ceh.ac.uk/vocab/metadata/ConfigurationArgument"}],
    }


def make_container() -> TimeSeriesContainer:
    """Create a TimeSeriesContainer to attach configs to."""
    return TimeSeriesContainer(
        ts_id="test_id",
        network="network",
        source_column="col",
        source_site="a-site",
        source_site_identifier="BUNNY",
        time_column_name="time",
        unit=None,
        resolution="PT30M",
        periodicity="PT30M",
        time_anchor="end",
        processing_level=ProcessingLevel.RAW,
    )


class TestMapDatasetItem:
    def test_dataset_with_method(self) -> None:
        """Tests that a time series dataset with a processing plan is mapped to a container."""
        filename = TEST_DATA_API_VALID / "dataset_timeseries" / "cosmos_bunny_rn_1day_processed.json"
        api_model = valid_parses(load_json_file, filename, TimeSeriesDatasetResponse)

        site_metadata = MagicMock()
        site_metadata.alt_id = "BUNNY"
        site_metadata = {"http://fdri.ceh.ac.uk/id/site/cosmos-bunny": site_metadata}

        result = map_dataset_item(api_model.items[0], site_metadata, {}, {})  # type: ignore[arg-type]

        expected = TimeSeriesContainer(
            ts_id="http://fdri.ceh.ac.uk/id/dataset/cosmos-bunny-rn_1day_processed",
            network="cosmos",
            source_column="RN",
            source_site="cosmos-bunny",
            source_site_identifier="BUNNY",
            time_column_name="time",
            unit="http://fdri.ceh.ac.uk/ref/common/unit/mjm-2-d",
            resolution="P1D",
            periodicity="P1D",
            time_anchor="start",
            processing_level=ProcessingLevel.PROCESSED,
            dataset_type=DatasetType.TIMESERIES_DATASET,
            access_url="s3://ukceh-dri-staging-processed/network=COSMOS/collection=PROCESSED_1DAY/site=BUNNY",
            plan_order=["http://fdri.ceh.ac.uk/id/data-processing-configuration/cosmos-bunny-rn_1day-mean_rad"],
            data=None,
        )

        assert result == expected

    def test_dataset_no_method(self) -> None:
        """Tests that a time series dataset with no processing plan is mapped to a container."""
        filename = TEST_DATA_API_VALID / "dataset_timeseries" / "cosmos_bunny_ta_30min_raw.json"
        api_model = valid_parses(load_json_file, filename, TimeSeriesDatasetResponse)

        site_metadata = MagicMock()
        site_metadata.alt_id = "BUNNY"
        site_metadata = {"http://fdri.ceh.ac.uk/id/site/cosmos-bunny": site_metadata}

        result = map_dataset_item(api_model.items[0], site_metadata, {}, {})  # type: ignore[arg-type]

        expected = TimeSeriesContainer(
            ts_id="http://fdri.ceh.ac.uk/id/dataset/cosmos-bunny-ta_30min_raw",
            network="cosmos",
            source_column="TA",
            source_site="cosmos-bunny",
            source_site_identifier="BUNNY",
            time_column_name="time",
            unit="http://fdri.ceh.ac.uk/ref/common/unit/degc",
            resolution="PT30M",
            periodicity="PT30M",
            time_anchor="end",
            processing_level=ProcessingLevel.RAW,
            dataset_type=DatasetType.TIMESERIES_DATASET,
            access_url="s3://ukceh-dri-staging-ingested/network=COSMOS/collection=LIVE_SOILMET_30MIN/site=BUNNY",
            data=None,
        )

        assert result == expected

    def test_observation_dataset_item_source_fields_are_none(self) -> None:
        """Tests that an observation dataset is mapped with no access URL or source column."""
        item = ObservationDatasetItem.model_validate(
            {
                "@id": "http://fdri.ceh.ac.uk/id/dataset/flux-plynl-raw",
                "@type": [{"@id": "http://fdri.ceh.ac.uk/vocab/metadata/ObservationDataset"}],
                "processingLevel": {"@id": "http://fdri.ceh.ac.uk/ref/common/processing-level/raw"},
                "measure": [
                    {
                        "@id": "http://fdri.ceh.ac.uk/id/measure/flux-plynl-raw",
                        "variable": {"@id": "http://fdri.ceh.ac.uk/ref/common/variable/flux-plynl-raw"},
                        "hasUnit": {"@id": "http://fdri.ceh.ac.uk/ref/common/unit/not-applicable"},
                        "aggregation": {
                            "@id": "http://fdri.ceh.ac.uk/ref/common/aggregation/flux-plynl-raw",
                        },
                        "periodicity": "PT30M",
                        "resolution": "PT30M",
                        "valueTimeAnchor": {"@id": "http://fdri.ceh.ac.uk/ref/common/time-anchor/inst"},
                    }
                ],
                "originatingSite": [{"@id": "http://fdri.ceh.ac.uk/id/site/flux-plynl"}],
                "originatingProgramme": [{"@id": "http://fdri.ceh.ac.uk/id/programme/fdri"}],
            }
        )
        site_metadata = MagicMock()
        site_metadata.alt_id = "flux-plynl"
        all_site_metadata = {"http://fdri.ceh.ac.uk/id/site/flux-plynl": site_metadata}

        result = map_dataset_item(item, all_site_metadata, {}, {})  # type: ignore[arg-type]

        assert result.source_column is None
        assert result.time_column_name is None
        assert result.access_url is None

    def test_observation_dataset_populates_dataset_type_and_access_url(self) -> None:
        """Tests that an observation dataset gets its dataset type, and its access URL without the trailing slash."""
        item = TimeSeriesDatasetItem.model_validate(
            {
                "@id": "http://fdri.ceh.ac.uk/id/dataset/flux-plynl-raw",
                "@type": [{"@id": "http://fdri.ceh.ac.uk/vocab/metadata/ObservationDataset"}],
                "processingLevel": {"@id": "http://fdri.ceh.ac.uk/ref/common/processing-level/raw"},
                "measure": [
                    {
                        "@id": "http://fdri.ceh.ac.uk/id/measure/flux-plynl-raw",
                        "variable": {"@id": "http://fdri.ceh.ac.uk/ref/common/variable/flux-plynl-raw"},
                        "hasUnit": {"@id": "http://fdri.ceh.ac.uk/ref/common/unit/not-applicable"},
                        "aggregation": {
                            "@id": "http://fdri.ceh.ac.uk/ref/common/aggregation/flux-plynl-raw",
                        },
                        "periodicity": "PT30M",
                        "resolution": "PT30M",
                        "valueTimeAnchor": {"@id": "http://fdri.ceh.ac.uk/ref/common/time-anchor/inst"},
                    }
                ],
                "distribution": [
                    {
                        "@id": "http://fdri.ceh.ac.uk/id/distribution/flux-plynl-raw",
                        "accessUrl": ["s3://ukceh-dri-staging-ingested/Flux/"],
                    }
                ],
                "originatingSite": [{"@id": "http://fdri.ceh.ac.uk/id/site/flux-plynl"}],
                "originatingProgramme": [{"@id": "http://fdri.ceh.ac.uk/id/programme/fdri"}],
            }
        )
        site_metadata = MagicMock()
        site_metadata.alt_id = "flux-plynl"
        all_site_metadata = {"http://fdri.ceh.ac.uk/id/site/flux-plynl": site_metadata}

        result = map_dataset_item(item, all_site_metadata, {}, {})  # type: ignore[arg-type]

        assert result.dataset_type == DatasetType.OBSERVATION_DATASET
        assert result.access_url == "s3://ukceh-dri-staging-ingested/Flux"

    def test_all_dependencies(self) -> None:
        """Test that the all_dependencies method returns a valid list from a single attached config."""

        config = DataProcessingConfig(
            ts_id="test_id",
            site_id="test_id_site",
            config_id="cfg",
            config_type=ConfigurationType.DERIVATION,
            method_configs=[DataProcessingMethodConfig(method="m", params={"dep_ts": ["dep1", "dep2", "dep3"]})],
            annotations={},
        )

        item = TimeSeriesContainer(
            ts_id="test_id",
            network="network",
            source_column="col",
            source_site="a-site",
            source_site_identifier="BUNNY",
            time_column_name="time",
            unit=None,
            resolution="PT30M",
            periodicity="PT30M",
            time_anchor="end",
            processing_level=ProcessingLevel.RAW,
        )
        item.attach_configs([config])
        assert item.all_dependencies() == ["dep1", "dep2", "dep3"]

    def test_all_dependencies_with_configs(self) -> None:
        """Test that all_dependencies aggregates and deduplicates dep_ts across multiple attached configs."""

        method_config = DataProcessingConfig(
            ts_id="test_id",
            site_id="test_id_site",
            config_id="method_cfg",
            config_type=ConfigurationType.DERIVATION,
            method_configs=[DataProcessingMethodConfig(method="m", params={"dep_ts": ["dep1", "dep2", "dep3"]})],
            annotations={},
        )
        qc_config = DataProcessingConfig(
            ts_id="test_id",
            site_id="test_id_site",
            config_id="qc_cfg",
            config_type=ConfigurationType.QUALITY_CONTROL,
            method_configs=[DataProcessingMethodConfig(method="m", params={"dep_ts": ["dep1", "dep4"]})],
            annotations={},
        )
        correction_config = DataProcessingConfig(
            ts_id="test_id",
            site_id="test_id_site",
            config_id="correction_cfg",
            config_type=ConfigurationType.CORRECTION,
            method_configs=[DataProcessingMethodConfig(method="m", params={"dep_ts": ["dep4", "dep5"]})],
            annotations={},
        )
        infill_config = DataProcessingConfig(
            ts_id="test_id",
            site_id="test_id_site",
            config_id="infill_cfg",
            config_type=ConfigurationType.INFILLING,
            method_configs=[DataProcessingMethodConfig(method="m", params={})],
            annotations={},
        )

        item = TimeSeriesContainer(
            ts_id="test_id",
            network="network",
            source_column="col",
            source_site="a-site",
            source_site_identifier="BUNNY",
            time_column_name="time",
            unit=None,
            resolution="PT30M",
            periodicity="PT30M",
            time_anchor="end",
            processing_level=ProcessingLevel.RAW,
        )
        item.attach_configs([method_config, qc_config, correction_config, infill_config])
        assert item.all_dependencies() == ["dep1", "dep2", "dep3", "dep4", "dep5"]

    def test_all_dependencies_includes_named_inputs(self) -> None:
        """Tests that all_dependencies includes named inputs alongside dep_ts and load_dep_ts references."""
        derivation_config = DataProcessingConfig(
            ts_id="test_id",
            site_id="test_id_site",
            config_id="derivation_cfg",
            config_type=ConfigurationType.DERIVATION,
            method_configs=[
                DataProcessingMethodConfig(method="m", params={"load_dep_ts": "dep1"}, inputs={"swin": "dep2"})
            ],
            annotations={},
        )
        qc_config = DataProcessingConfig(
            ts_id="test_id",
            site_id="test_id_site",
            config_id="qc_cfg",
            config_type=ConfigurationType.QUALITY_CONTROL,
            method_configs=[DataProcessingMethodConfig(method="m", inputs={"battv": "dep3"})],
            annotations={},
        )
        aggregation_config = DataProcessingConfig(
            ts_id="test_id",
            site_id="test_id_site",
            config_id="aggregation_cfg",
            config_type=ConfigurationType.AGGREGATION,
            method_configs=[DataProcessingMethodConfig(method="m", params={"dep_ts": "dep2"})],
            annotations={},
        )

        item = make_container()
        item.attach_configs([derivation_config, qc_config, aggregation_config])

        assert item.all_dependencies() == ["dep1", "dep2", "dep3"]
        assert item.load_only_dependencies() == ["dep1"]

    def test_all_dependencies_after_inputs_are_injected(self) -> None:
        """Tests that all_dependencies still returns dataset ids once input data has been put into the params."""
        method_config = DataProcessingMethodConfig(method="m", inputs={"swin": "dep1"})
        config = DataProcessingConfig(
            ts_id="test_id",
            site_id="test_id_site",
            config_id="derivation_cfg",
            config_type=ConfigurationType.DERIVATION,
            method_configs=[method_config],
            annotations={},
        )
        item = make_container()
        item.attach_configs([config])

        method_config.params["swin"] = MagicMock()

        assert item.all_dependencies() == ["dep1"]


def make_flag_scheme(flag_type: str) -> FlagScheme:
    """Build a flag scheme API model with the given flag type."""
    return FlagScheme.model_validate(
        {
            "@id": "http://fdri.ceh.ac.uk/ref/common/fdri_quality_control_flag_scheme",
            "title": ["FDRI Quality Control Flag Scheme"],
            "hasTopConcept": [],
            "flagType": {"@id": f"http://fdri.ceh.ac.uk/ref/common/flag_type/{flag_type}"},
        }
    )


class TestMapFlagSchemeRole:
    @pytest.mark.parametrize(
        "flag_type,expected",
        [
            ("core_flags", FlagRole.CORE),
            ("quality_control_flags", FlagRole.QUALITY_CONTROL),
            ("correction_flags", FlagRole.CORRECTION),
            ("infill_flags", FlagRole.INFILL),
        ],
    )
    def test_known_flag_type(self, flag_type: str, expected: FlagRole) -> None:
        """Tests that each flag type in the metadata vocabulary maps to its role."""
        assert map_flag_scheme_role(make_flag_scheme(flag_type)) == expected

    def test_unknown_flag_type_raises(self) -> None:
        """Tests that a flag type the processor doesn't know about raises an error naming the scheme."""
        with pytest.raises(ValueError, match="fdri_quality_control_flag_scheme has an unknown flag type: mystery"):
            map_flag_scheme_role(make_flag_scheme("mystery"))


class TestMapFlagColumnRoles:
    FLAG_SYSTEM_ROLES = {
        "core_flag_scheme": FlagRole.CORE,
        "fdri_quality_control_flag_scheme": FlagRole.QUALITY_CONTROL,
        "cosmos_quality_control_flag_scheme": FlagRole.QUALITY_CONTROL,
        "fdri_infill_flag_scheme": FlagRole.INFILL,
    }

    def test_flag_columns_keyed_by_role(self) -> None:
        """Tests that each declared flag column is keyed by its scheme's role, whatever the column is called."""
        flag_column_schemes = {
            "Stage_Avg_CORE_FLAG": "core_flag_scheme",
            "Stage_Avg_QC_FLAG": "fdri_quality_control_flag_scheme",
            "Stage_Avg_INFILL_FLAG": "fdri_infill_flag_scheme",
        }

        result = map_flag_column_roles("dataset", flag_column_schemes, self.FLAG_SYSTEM_ROLES)

        assert result == {
            FlagRole.CORE: "Stage_Avg_CORE_FLAG",
            FlagRole.QUALITY_CONTROL: "Stage_Avg_QC_FLAG",
            FlagRole.INFILL: "Stage_Avg_INFILL_FLAG",
        }

    def test_no_flag_columns(self) -> None:
        """Tests that a dataset with no flag columns gets no roles."""
        assert map_flag_column_roles("dataset", {}, self.FLAG_SYSTEM_ROLES) == {}

    def test_two_columns_with_the_same_role_raises(self) -> None:
        """Tests that a dataset with two flag columns of the same role raises an error naming both columns."""
        flag_column_schemes = {
            "TA_CORE_FLAG": "core_flag_scheme",
            "TA_QC_FLAG": "fdri_quality_control_flag_scheme",
            "TA_OTHER_QC_FLAG": "cosmos_quality_control_flag_scheme",
        }

        with pytest.raises(ValueError, match="dataset has more than one .* TA_QC_FLAG, TA_OTHER_QC_FLAG"):
            map_flag_column_roles("dataset", flag_column_schemes, self.FLAG_SYSTEM_ROLES)


class TestExtractArguments:
    def test_extract_arguments(self) -> None:
        """Test that arguments are extracted correctly from the configuration item api model."""
        data = [
            {
                "@id": "arg1_id",
                "hasValue": {
                    "@id": "value1_id",
                    "valueReference": [{"@id": "http://fdri.ceh.ac.uk/id/dataset/dependent-dataset_id"}],
                    "@type": [{"@id": "http://schema.org/PropertyValue"}],
                },
                "parameter": {"@id": "http://fdri.ceh.ac.uk/ref/common/parameter/dep_ts"},
                "@type": [{"@id": "http://fdri.ceh.ac.uk/vocab/metadata/ConfigurationArgument"}],
            },
            {
                "@id": "arg2_id",
                "hasValue": {
                    "@id": "value2_id",
                    "value": [10.5],
                    "@type": [{"@id": "http://schema.org/PropertyValue"}],
                },
                "parameter": {"@id": "http://fdri.ceh.ac.uk/ref/common/parameter/lt"},
                "@type": [{"@id": "http://fdri.ceh.ac.uk/vocab/metadata/ConfigurationArgument"}],
            },
            {
                "@id": "arg2_id",
                "hasStructuredValue": {
                    "@id": "arg2_id_structured_value",
                    "argument": [
                        {
                            "@id": "nested_arg1_id",
                            "hasValue": {
                                "@id": "nested_value1_id",
                                "valueReference": [{"@id": "http://fdri.ceh.ac.uk/id/dataset/dependent-dataset_id2"}],
                                "@type": [{"@id": "http://schema.org/PropertyValue"}],
                            },
                            "parameter": {"@id": "http://fdri.ceh.ac.uk/ref/common/parameter/dep_ts"},
                            "@type": [{"@id": "http://fdri.ceh.ac.uk/vocab/metadata/ConfigurationArgument"}],
                        },
                        {
                            "@id": "nested_arg2_id",
                            "hasValue": {
                                "@id": "nested_value2_id",
                                "value": [-999],
                                "@type": [{"@id": "http://schema.org/PropertyValue"}],
                            },
                            "parameter": {"@id": "http://fdri.ceh.ac.uk/ref/common/parameter/some_value.number"},
                            "@type": [{"@id": "http://fdri.ceh.ac.uk/vocab/metadata/ConfigurationArgument"}],
                        },
                    ],
                },
                "parameter": {"@id": "http://fdri.ceh.ac.uk/ref/common/parameter/some_value"},
                "@type": [{"@id": "http://fdri.ceh.ac.uk/vocab/metadata/ConfigurationArgument"}],
            },
        ]

        api_model = [ArgumentItem.model_validate(arg) for arg in data]
        result = extract_arguments(api_model, MagicMock())
        expected = {
            "dep_ts": "http://fdri.ceh.ac.uk/id/dataset/dependent-dataset_id",
            "lt": 10.5,
            "some_value": {
                "dep_ts": "http://fdri.ceh.ac.uk/id/dataset/dependent-dataset_id2",
                "some_value.number": -999,
            },
        }
        assert result == expected

    def test_extract_argument_hyphen_replace(self) -> None:
        """Test that arguments that have hyphens in the parameter name are replaced with an underscore."""
        data = [
            {
                "@id": "arg1_id",
                "hasValue": {
                    "@id": "value1_id",
                    "value": ["string value"],
                    "@type": [{"@id": "http://schema.org/PropertyValue"}],
                },
                "parameter": {"@id": "http://fdri.ceh.ac.uk/ref/common/parameter/a-string-value"},
                "@type": [{"@id": "http://fdri.ceh.ac.uk/vocab/metadata/ConfigurationArgument"}],
            },
        ]

        api_model = [ArgumentItem.model_validate(arg) for arg in data]
        result = extract_arguments(api_model, MagicMock())
        expected = {
            "a_string_value": "string value",
        }
        assert result == expected

    def test_extract_argument_site_attribute(self) -> None:
        """Test that site_attribute values are looked up in the site metadata, one entry per attribute."""
        data = [
            {
                "@id": "arg1_id",
                "hasValue": {
                    "@id": "value1_id",
                    "value": ["LAT", "LON"],
                    "@type": [{"@id": "http://schema.org/PropertyValue"}],
                },
                "parameter": {"@id": "http://fdri.ceh.ac.uk/ref/common/parameter/site_attribute"},
                "@type": [{"@id": "http://fdri.ceh.ac.uk/vocab/metadata/ConfigurationArgument"}],
            },
        ]

        api_model = [ArgumentItem.model_validate(arg) for arg in data]
        site = SiteMetadata(site_id="site", network="net", lat=55.8, lon=-3.2)
        result = extract_arguments(api_model, site)
        assert result == {"lat": 55.8, "lon": -3.2}

    def test_extract_argument_single_site_attribute(self) -> None:
        """Test that a single site_attribute, given as a string or a one item list, still resolves to its value."""
        for value in ("LAT", ["LAT"]):
            data = [
                {
                    "@id": "arg1_id",
                    "hasValue": {
                        "@id": "value1_id",
                        "value": value,
                        "@type": [{"@id": "http://schema.org/PropertyValue"}],
                    },
                    "parameter": {"@id": "http://fdri.ceh.ac.uk/ref/common/parameter/site_attribute"},
                    "@type": [{"@id": "http://fdri.ceh.ac.uk/vocab/metadata/ConfigurationArgument"}],
                },
            ]

            api_model = [ArgumentItem.model_validate(arg) for arg in data]
            site = SiteMetadata(site_id="site", network="net", lat=55.8, lon=-3.2)
            assert extract_arguments(api_model, site) == {"lat": 55.8}

    def test_extract_argument_site_attribute_not_string(self) -> None:
        """Test that a site_attribute key that is not a string raises an error."""
        data = [
            {
                "@id": "arg1_id",
                "hasValue": {
                    "@id": "value1_id",
                    "value": ["LAT", 5],
                    "@type": [{"@id": "http://schema.org/PropertyValue"}],
                },
                "parameter": {"@id": "http://fdri.ceh.ac.uk/ref/common/parameter/site_attribute"},
                "@type": [{"@id": "http://fdri.ceh.ac.uk/vocab/metadata/ConfigurationArgument"}],
            },
        ]

        api_model = [ArgumentItem.model_validate(arg) for arg in data]
        site = SiteMetadata(site_id="site", network="net", lat=55.8, lon=-3.2)
        with pytest.raises(ValueError, match="Expected string site_attribute key"):
            extract_arguments(api_model, site)

    def test_extract_argument_multiple_values(self) -> None:
        """Test that arguments with the same parameter name extract into a list."""
        data = [
            {
                "@id": "arg1_id",
                "hasValue": {
                    "@id": "value1_id",
                    "value": [1],
                    "@type": [{"@id": "http://schema.org/PropertyValue"}],
                },
                "parameter": {"@id": "http://fdri.ceh.ac.uk/ref/common/parameter/same_name_value"},
                "@type": [{"@id": "http://fdri.ceh.ac.uk/vocab/metadata/ConfigurationArgument"}],
            },
            {
                "@id": "arg2_id",
                "hasValue": {
                    "@id": "value2_id",
                    "value": [2],
                    "@type": [{"@id": "http://schema.org/PropertyValue"}],
                },
                "parameter": {"@id": "http://fdri.ceh.ac.uk/ref/common/parameter/same_name_value"},
                "@type": [{"@id": "http://fdri.ceh.ac.uk/vocab/metadata/ConfigurationArgument"}],
            },
            {
                "@id": "arg3_id",
                "hasValue": {
                    "@id": "value3_id",
                    "value": [3],
                    "@type": [{"@id": "http://schema.org/PropertyValue"}],
                },
                "parameter": {"@id": "http://fdri.ceh.ac.uk/ref/common/parameter/same_name_value"},
                "@type": [{"@id": "http://fdri.ceh.ac.uk/vocab/metadata/ConfigurationArgument"}],
            },
        ]

        api_model = [ArgumentItem.model_validate(arg) for arg in data]
        result = extract_arguments(api_model, MagicMock())
        expected = {
            "same_name_value": [1, 2, 3],
        }
        assert result == expected

    def test_extract_argument_value_list_is_kept(self) -> None:
        """Test that a parameter given several values in one argument keeps them all."""
        data = [
            {
                "@id": "arg1_id",
                "hasValue": {
                    "@id": "value1_id",
                    "value": [7999.0, 8999.0],
                    "@type": [{"@id": "http://schema.org/PropertyValue"}],
                },
                "parameter": {"@id": "http://fdri.ceh.ac.uk/ref/common/parameter/value"},
                "@type": [{"@id": "http://fdri.ceh.ac.uk/vocab/metadata/ConfigurationArgument"}],
            },
        ]

        api_model = [ArgumentItem.model_validate(arg) for arg in data]
        result = extract_arguments(api_model, MagicMock())
        assert result == {"value": [7999.0, 8999.0]}

    def test_extract_argument_annotation_time_variable_series(self) -> None:
        """Tests that an annotation argument resolving to a time-variable series"""
        data = [
            {
                "@id": "arg1_id",
                "hasValue": {
                    "@id": "value1_id",
                    "value": ["SATURATION"],
                    "@type": [{"@id": "http://schema.org/PropertyValue"}],
                },
                "parameter": {"@id": "http://fdri.ceh.ac.uk/ref/common/parameter/annotation"},
                "@type": [{"@id": "http://fdri.ceh.ac.uk/vocab/metadata/ConfigurationArgument"}],
            }
        ]

        series = [(datetime(2013, 1, 1), None, 54.0)]
        site_metadata = SiteMetadata(site_id="site1", network="cosmos", annotations={"saturation": series})

        api_model = [ArgumentItem.model_validate(arg) for arg in data]
        result = extract_arguments(api_model, site_metadata)

        assert result == {"saturation": series}

    def test_named_inputs_are_left_out(self) -> None:
        """Tests that named inputs are not extracted as params, while dep_ts and load_dep_ts still are."""
        data = [
            reference_argument("swin", ["swin-dataset"]),
            reference_argument("dep_ts", ["dep-dataset"]),
            reference_argument("load_dep_ts", ["load-dataset"]),
            literal_argument("round", 3),
        ]

        api_model = [ArgumentItem.model_validate(arg) for arg in data]
        result = extract_arguments(api_model, MagicMock())

        assert result == {
            "dep_ts": f"{DATASET_URI}/dep-dataset",
            "load_dep_ts": f"{DATASET_URI}/load-dataset",
            "round": 3,
        }


class TestExtractInputs:
    def test_extracts_named_inputs(self) -> None:
        """Tests that each named input maps its input name to the dataset it references."""
        data = [
            reference_argument("swin", ["swin-dataset"]),
            reference_argument("swout", ["swout-dataset"]),
            literal_argument("round", 3),
        ]

        api_model = [ArgumentItem.model_validate(arg) for arg in data]
        result = extract_inputs(api_model)

        assert result == {"swin": f"{DATASET_URI}/swin-dataset", "swout": f"{DATASET_URI}/swout-dataset"}

    def test_dependency_params_are_not_inputs(self) -> None:
        """Tests that dep_ts and load_dep_ts references are not treated as named inputs."""
        data = [
            reference_argument("dep_ts", ["dep-dataset"]),
            reference_argument("load_dep_ts", ["load-dataset"]),
        ]

        api_model = [ArgumentItem.model_validate(arg) for arg in data]

        assert extract_inputs(api_model) == {}

    def test_input_name_hyphens_are_replaced(self) -> None:
        """Tests that hyphens in an input name are replaced with underscores, as for other params."""
        api_model = [ArgumentItem.model_validate(reference_argument("cts-smo", ["cts-dataset"]))]

        assert extract_inputs(api_model) == {"cts_smo": f"{DATASET_URI}/cts-dataset"}

    def test_input_list_is_not_a_named_input(self) -> None:
        """Tests that the input_list input is left out of the named inputs."""
        data = [
            reference_argument("input_list", ["first", "second"]),
            reference_argument("swin", ["swin-dataset"]),
        ]

        api_model = [ArgumentItem.model_validate(arg) for arg in data]

        assert extract_inputs(api_model) == {"swin": f"{DATASET_URI}/swin-dataset"}

    def test_named_input_referencing_several_datasets_raises(self) -> None:
        """Tests that a named input other than input_list referencing several datasets raises a ValueError."""
        api_model = [ArgumentItem.model_validate(reference_argument("swin", ["first", "second"]))]

        with pytest.raises(ValueError, match="exactly one dataset"):
            extract_inputs(api_model)

    def test_repeated_input_name_raises(self) -> None:
        """Tests that the same input name appearing twice raises a ValueError."""
        data = [reference_argument("swin", ["first"]), reference_argument("swin", ["second"])]

        api_model = [ArgumentItem.model_validate(arg) for arg in data]

        with pytest.raises(ValueError, match="more than once"):
            extract_inputs(api_model)


class TestExtractInputList:
    def test_extracts_every_dataset_in_order(self) -> None:
        """Tests that every dataset referenced by the input_list input is returned, in the order given."""
        data = [
            reference_argument("input_list", ["first", "second", "third"]),
            reference_argument("swin", ["swin-dataset"]),
        ]

        api_model = [ArgumentItem.model_validate(arg) for arg in data]

        assert extract_input_list(api_model) == [
            f"{DATASET_URI}/first",
            f"{DATASET_URI}/second",
            f"{DATASET_URI}/third",
        ]

    def test_single_dataset_is_a_list(self) -> None:
        """Tests that an input_list referencing one dataset still gives a list."""
        api_model = [ArgumentItem.model_validate(reference_argument("input_list", ["only"]))]

        assert extract_input_list(api_model) == [f"{DATASET_URI}/only"]

    def test_no_input_list_gives_empty_list(self) -> None:
        """Tests that an empty list is returned when there is no input_list input."""
        api_model = [ArgumentItem.model_validate(reference_argument("swin", ["swin-dataset"]))]

        assert extract_input_list(api_model) == []

    def test_repeated_input_list_raises(self) -> None:
        """Tests that the input_list input appearing twice raises a ValueError."""
        data = [reference_argument("input_list", ["first"]), reference_argument("input_list", ["second"])]

        api_model = [ArgumentItem.model_validate(arg) for arg in data]

        with pytest.raises(ValueError):
            extract_input_list(api_model)


class TestMapProcessingMethodConfig:
    def test_simple_method_config(self) -> None:
        data = {
            "@id": "top_level_id",
            "argument": [
                {
                    "@id": "arg1_id",
                    "hasValue": {
                        "@id": "value1_id",
                        "value": [0.98787],
                    },
                    "parameter": {"@id": "http://fdri.ceh.ac.uk/ref/common/parameter/correction_factor"},
                    "@type": [{"@id": "http://fdri.ceh.ac.uk/vocab/metadata/ConfigurationArgument"}],
                }
            ],
            "method": {"@id": "http://fdri.ceh.ac.uk/ref/common/method/method_function_name"},
            "@type": [{"@id": "http://fdri.ceh.ac.uk/vocab/metadata/ConfigurationItem"}],
        }

        api_model = HasCurrentValue.model_validate(data)
        result = map_processing_method_config(api_model, MagicMock())

        expected = DataProcessingMethodConfig(
            method="method_function_name",
            params={
                "correction_factor": 0.98787,
            },
        )
        assert result == expected

    def test_method_config_with_obs_interval(self) -> None:
        data = {
            "@id": "top_level_id",
            "argument": [
                {
                    "@id": "arg1_id",
                    "hasValue": {
                        "@id": "value1_id",
                        "value": [0.98787],
                    },
                    "parameter": {"@id": "http://fdri.ceh.ac.uk/ref/common/parameter/correction_factor"},
                    "@type": [{"@id": "http://fdri.ceh.ac.uk/vocab/metadata/ConfigurationArgument"}],
                }
            ],
            "method": {"@id": "http://fdri.ceh.ac.uk/ref/common/method/method_function_name"},
            "observationInterval": {
                "@id": "http://fdri.ceh.ac.uk/id/observation-interval/id",
                "@type": [{"@id": "http://purl.org/dc/terms/PeriodOfTime"}],
                "endDate": "2020-08-17T15:00:00",
                "startDate": "2020-08-10T09:30:00",
            },
            "@type": [{"@id": "http://fdri.ceh.ac.uk/vocab/metadata/ConfigurationItem"}],
        }

        api_model = HasCurrentValue.model_validate(data)
        result = map_processing_method_config(api_model, MagicMock())

        expected = DataProcessingMethodConfig(
            method="method_function_name",
            params={
                "correction_factor": 0.98787,
            },
            start_date=datetime(2020, 8, 10, 9, 30, 0),
            end_date=datetime(2020, 8, 17, 15, 0, 0),
        )
        assert result == expected

    def test_infill_method_config(self) -> None:
        data = {
            "@id": "infill_id",
            "argument": [
                {
                    "@id": "arg1_id",
                    "hasValue": {
                        "@id": "value1_id",
                        "value": [1],
                        "@type": [{"@id": "http://schema.org/PropertyValue"}],
                    },
                    "parameter": {"@id": "http://fdri.ceh.ac.uk/ref/common/parameter/window"},
                    "@type": [{"@id": "http://fdri.ceh.ac.uk/vocab/metadata/Argument"}],
                },
                {
                    "@id": "arg2_id",
                    "hasValue": {
                        "@id": "value2_id",
                        "value": [6],
                        "@type": [{"@id": "http://schema.org/PropertyValue"}],
                    },
                    "parameter": {"@id": "http://fdri.ceh.ac.uk/ref/common/parameter/max-gap-size"},
                    "@type": [{"@id": "http://fdri.ceh.ac.uk/vocab/metadata/Argument"}],
                },
            ],
            "method": {"@id": "http://fdri.ceh.ac.uk/ref/common/method/linear_linear"},
            "observationInterval": {
                "@id": "obs_interval_id",
                "@type": [{"@id": "http://purl.org/dc/terms/PeriodOfTime"}],
                "startDate": "2013-01-01T00:30:00",
            },
            "@type": [{"@id": "http://fdri.ceh.ac.uk/vocab/metadata/ConfigurationItem"}],
        }

        api_model = HasCurrentValue.model_validate(data)
        result = map_processing_method_config(api_model, MagicMock())

        expected = DataProcessingMethodConfig(
            method="linear_linear",
            params={"window": 1, "max_gap_size": 6},
            start_date=datetime(2013, 1, 1, 0, 30, 0),
            end_date=None,
        )
        assert result == expected


class TestExtractAnnotations:
    def test_single_annotation(self) -> None:
        data = [
            {
                "@id": "top_level_id",
                "hasValue": {"@id": "value1_id", "value": [1], "@type": [{"@id": "http://schema.org/PropertyValue"}]},
                "property": {"@id": "http://fdri.ceh.ac.uk/ref/common/cop/data-processing-configuration-priority"},
                "@type": [{"@id": "http://fdri.ceh.ac.uk/vocab/metadata/Annotation"}],
            }
        ]

        api_model = [HasAnnotationItem.model_validate(ann) for ann in data]
        result = extract_annotations(api_model)
        expected = {"data_processing_configuration_priority": 1}
        assert result == expected

    def test_multiple_annotations(self) -> None:
        data = [
            {
                "@id": "top_level_id1",
                "hasValue": {"@id": "value1_id", "value": [1], "@type": [{"@id": "http://schema.org/PropertyValue"}]},
                "property": {"@id": "http://fdri.ceh.ac.uk/ref/common/cop/data-processing-configuration-priority"},
                "@type": [{"@id": "http://fdri.ceh.ac.uk/vocab/metadata/Annotation"}],
            },
            {
                "@id": "top_level_id2",
                "hasValue": {
                    "@id": "value2_id",
                    "value": ["abc"],
                    "@type": [{"@id": "http://schema.org/PropertyValue"}],
                },
                "property": {"@id": "http://fdri.ceh.ac.uk/ref/common/cop/another-annotation"},
                "@type": [{"@id": "http://fdri.ceh.ac.uk/vocab/metadata/Annotation"}],
            },
        ]

        api_model = [HasAnnotationItem.model_validate(ann) for ann in data]
        result = extract_annotations(api_model)
        expected = {"data_processing_configuration_priority": 1, "another_annotation": "abc"}
        assert result == expected

    def test_value_series_annotation_with_direct_values(self) -> None:
        """Tests that a hasValueSeries annotation with direct scalar values resolves to (start, end, value) tuples."""
        data = [
            {
                "@id": "top_level_id",
                "hasValueSeries": {
                    "@id": "series_id",
                    "hasCurrentValue": [
                        {
                            "@id": "value1_id",
                            "interval": {"startDate": "2013-01-01T00:00:00", "endDate": "2018-01-01T00:00:00"},
                            "value": [54.0],
                            "@type": [{"@id": "http://fdri.ceh.ac.uk/vocab/metadata/TimeBoundPropertyValue"}],
                        },
                        {
                            "@id": "value2_id",
                            "interval": {"startDate": "2018-01-01T00:00:00"},
                            "value": [60.0],
                            "@type": [{"@id": "http://fdri.ceh.ac.uk/vocab/metadata/TimeBoundPropertyValue"}],
                        },
                    ],
                },
                "property": {"@id": "http://fdri.ceh.ac.uk/ref/common/annotation-property/vwc_saturation"},
                "@type": [{"@id": "http://fdri.ceh.ac.uk/vocab/metadata/Annotation"}],
            }
        ]

        api_model = [HasAnnotationItem.model_validate(ann) for ann in data]
        result = extract_annotations(api_model)
        expected = {
            "vwc_saturation": [
                (datetime(2013, 1, 1), datetime(2018, 1, 1), 54.0),
                (datetime(2018, 1, 1), None, 60.0),
            ]
        }
        assert result == expected

    def test_value_series_annotation_without_direct_values(self) -> None:
        """Tests that a hasValueSeries annotation with no direct value keeps the raw item list."""
        data = [
            {
                "@id": "top_level_id",
                "hasValueSeries": {
                    "@id": "series_id",
                    "hasCurrentValue": [
                        {
                            "@id": "value1_id",
                            "interval": {"startDate": "2013-01-01T00:00:00"},
                            "@type": [{"@id": "http://fdri.ceh.ac.uk/vocab/metadata/TimeBoundPropertyValue"}],
                        },
                    ],
                },
                "property": {"@id": "http://fdri.ceh.ac.uk/ref/common/annotation-property/observed-land-cover"},
                "@type": [{"@id": "http://fdri.ceh.ac.uk/vocab/metadata/Annotation"}],
            }
        ]

        api_model = [HasAnnotationItem.model_validate(ann) for ann in data]
        result = extract_annotations(api_model)
        assert result is not None
        assert result["observed_land_cover"] == api_model[0].has_value_series.has_current_value  # type: ignore[union-attr]


class TestMapProcessingConfigItem:
    def test_qc_processing_config(self) -> None:
        """Tests that a QC configuration item maps to a DataProcessingConfig with its method and parameters."""
        filename = TEST_DATA_API_VALID / "data_processing_configuration" / "cosmos_bunny_swin_30min_qc.json"
        api_model = valid_parses(load_json_file, filename, DataProcessingConfiguration)
        item = next(item for item in api_model.items if item.id.endswith("-range"))

        result = map_processing_config_item(item, item.applies_to_dataset[0], MagicMock())

        expected = DataProcessingConfig(
            ts_id="http://fdri.ceh.ac.uk/id/dataset/cosmos-bunny-swin_30min_processed",
            site_id="http://fdri.ceh.ac.uk/id/site/cosmos-bunny",
            config_id="http://fdri.ceh.ac.uk/id/data-processing-configuration/cosmos-bunny-swin_30min-range",
            config_type=ConfigurationType.QUALITY_CONTROL,
            method_configs=[
                DataProcessingMethodConfig(
                    method="range",
                    params={"lt": -10.0, "gt": 1200.0},
                )
            ],
            annotations={},
        )

        assert result == expected

    def test_infill_processing_config(self) -> None:
        """Tests that an infill configuration item maps to a DataProcessingConfig with its method and parameters."""
        filename = TEST_DATA_API_VALID / "data_processing_configuration" / "cosmos_bunny_swin_30min_infill.json"
        api_model = valid_parses(load_json_file, filename, DataProcessingConfiguration)
        item = api_model.items[0]

        result = map_processing_config_item(item, item.applies_to_dataset[0], MagicMock())

        expected = DataProcessingConfig(
            ts_id="http://fdri.ceh.ac.uk/id/dataset/cosmos-bunny-swin_30min_processed",
            site_id="http://fdri.ceh.ac.uk/id/site/cosmos-bunny",
            config_id="http://fdri.ceh.ac.uk/id/data-processing-configuration/cosmos-bunny-swin_30min-infill",
            config_type=ConfigurationType.INFILLING,
            method_configs=[
                DataProcessingMethodConfig(
                    method="linear_interp",
                    params={"max_gap_size": 6, "window": 1},
                )
            ],
            annotations={},
        )

        assert result == expected

    def test_correction_processing_config(self) -> None:
        """Tests that a correction configuration item maps to a DataProcessingConfig with its observation interval."""
        filename = TEST_DATA_API_VALID / "data_processing_configuration" / "cosmos_bunny_swin_30min_correction.json"
        api_model = valid_parses(load_json_file, filename, DataProcessingConfiguration)
        item = api_model.items[0]

        result = map_processing_config_item(item, item.applies_to_dataset[0], MagicMock())

        expected = DataProcessingConfig(
            ts_id="http://fdri.ceh.ac.uk/id/dataset/cosmos-bunny-swin_30min_processed",
            site_id="http://fdri.ceh.ac.uk/id/site/cosmos-bunny",
            config_id="http://fdri.ceh.ac.uk/id/data-processing-configuration/cosmos-bunny-swin_30min-correction-scalar",
            config_type=ConfigurationType.CORRECTION,
            method_configs=[
                DataProcessingMethodConfig(
                    method="scalar",
                    params={"correction_factor": 0.98787},
                    start_date=datetime(2020, 8, 10, 9, 30, 0),
                    end_date=datetime(2020, 8, 17, 15, 0, 0),
                )
            ],
            annotations={},
        )

        assert result == expected


class TestMapProcessingConfigItemInputs:
    def test_qc_config_with_named_input(self) -> None:
        """Tests that a QC check on another dataset maps that dataset to its named input, not to a param."""
        filename = TEST_DATA_API_VALID / "data_processing_configuration" / "cosmos_bunny_swin_30min_qc.json"
        api_model = valid_parses(load_json_file, filename, DataProcessingConfiguration)
        item = next(item for item in api_model.items if item.id.endswith("-battery_v"))

        result = map_processing_config_item(item, item.applies_to_dataset[0], MagicMock())

        assert result.method_configs == [
            DataProcessingMethodConfig(
                method="battery_v",
                params={"lt": 10.5},
                inputs={"battv": f"{DATASET_URI}/cosmos-bunny-battv_30min_raw"},
            )
        ]

    def test_correction_config_with_named_inputs(self) -> None:
        """Tests that a correction with several input datasets maps each one to its named input."""
        filename = TEST_DATA_API_VALID / "data_processing_configuration" / "cosmos_bunny_lwin_30min_correction.json"
        api_model = valid_parses(load_json_file, filename, DataProcessingConfiguration)
        item = api_model.items[0]

        result = map_processing_config_item(item, item.applies_to_dataset[0], MagicMock())

        assert result.method_configs[0].method == "lw_corr"
        assert result.method_configs[0].params == {"correction_factor": 1.00924}
        assert result.method_configs[0].inputs == {
            "lw_unc": f"{DATASET_URI}/cosmos-bunny-lwin_unc_30min_raw",
            "ta": f"{DATASET_URI}/cosmos-bunny-ta_30min_processed",
        }


class TestMapSiteMetadata:
    def test_simple_site_metadata(self) -> None:
        data = {
            "@id": "top_level_id",
            "easting": "1234.0",
            "northing": "5678.0",
            "lat": "0.1234",
            "long": "-0.5678",
            "altitude": 999,
            "operatingPeriod": {"@id": "operating_period_id", "startDate": "2000-01-01", "endDate": "2099-12-31"},
            "utilisedBy": [{"@id": "utilised_by_id", "label": ["programme name"]}],
        }

        api_model = SiteItem.model_validate(data)
        result = map_site_metadata(api_model)

        expected = SiteMetadata(
            site_id="top_level_id",
            easting=1234.0,
            northing=5678.0,
            lat=0.1234,
            lon=-0.5678,
            altitude=999.0,
            start_date=datetime(2000, 1, 1),
            end_date=datetime(2099, 12, 31),
            network="utilised_by_id",
        )
        assert result == expected
