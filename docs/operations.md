# Operations

Operations are the core execution units that perform data transformations during processing. Each operation implements
one specific functional behaviour, applied to a `TimeFrame`.

## How operations are run

Operations are not run in a fixed order. Each dataset has a **plan** - an ordered list of data processing
configurations - and the pipeline runs the operations in the order the plan defines. See
[Architecture: The processing plan](architecture.md#the-processing-plan) for how the plan is built and iterated.

Each configuration has a type (`ConfigurationType`) that selects the operation to run: `CORRECTION`,
`QUALITY_CONTROL`, `INFILLING`, `AGGREGATION`, `DERIVATION` or `LOAD`. A type can appear more than once in a plan.

Most operations share a common workflow defined in `OperationPipeline`: initialise the flag system and flag column if
needed, apply each method in the configuration, then update the core flags. The exception is `LoadPipeline`, which
loads data into the container rather than transforming an existing `TimeFrame`.

## The method base class

Every method is an `OperationMethod`, defined in `operations/operation_method.py`, which a pipeline looks up by name
and runs. There are two shapes, depending on whether the method works on existing data or builds new data:

- a `TransformMethod` is run as `method.run(tf, config)`
- a `GenerativeMethod` is run as `method.run(config)`, and gets everything it needs, including its input datasets,
  from the configuration

| Method type     | Shape              | Returns                                |
|-----------------|--------------------|----------------------------------------|
| Correction      | `TransformMethod`  | `TimeFrame`                            |
| Quality control | `TransformMethod`  | `pl.Series` - a boolean pass/fail mask |
| Infilling       | `TransformMethod`  | `TimeFrame`                            |
| Aggregation     | `TransformMethod`  | `TimeFrame`                            |
| Derivation      | `GenerativeMethod` | `TimeFrame`                            |

## Corrections

Corrections adjust raw measurements for known systematic errors such as incorrect calibration, sensor drift, or
installation issues.

Correction behaviour is defined by metadata, which specifies:

- the correction method name (e.g., `add`, `scalar`, `power`)
- optional method parameters (e.g., numeric constants)
- valid date ranges for application
- dependent datasets (e.g., `UX` and `UY` for wind direction)
- required site attributes (e.g., altitude, latitude)

### Correction Methods

All correction methods are registered in `operations/correction/correction_methods.py`.

```python
 @CorrectionMethod.register
class MyCorrection(CorrectionMethod):
    name = "my_correction"
    flag_value = 64  # Next power of 2

    def run(self, tf: ts.TimeFrame, config: ProcessingMethodConfig) -> ts.TimeFrame:
        # Implement correction logic
        correction_factor = config.params["correction_factor"]
        # ... apply correction
        return tf
```

## Quality Control (QC)

Quality control tests identify values that are invalid or erroneous. QC does not change values - it flags them.

QC behaviour is defined by metadata, which specifies:

- the QC method name (e.g., `range`, `spike`, `comparison`)
- parameters such as thresholds or comparison types
- optional time filters (e.g., only apply at night)
- optional dependent datasets (e.g., battery voltage checks)
- optional site attributes or static constants

### QC Methods

All QC methods are registered in `operations/quality_control/qc_methods.py`.

```python
 @QcMethod.register
class MyCheck(QcMethod):
    name = "my_check"
    flag_value = 1024  # Next power of 2

    def run(self, tf: ts.TimeFrame, config: MethodConfig) -> pl.Series:
        return tf.qc_check(
            "range",
            max_value=config.params["max"],
            min_value=config.params["min"],
            column_name=tf.metadata["column_name"],
        )
```

### Manual flagging

Most QC methods take their thresholds from metadata. The `manual_removal` check is different - the data points it
flags come from `__assets__/manual_flagging/<network>/manual_flags.csv`, a hand-maintained list of site, variable
and date range for points that have been checked by a person and found to be bad. Each network has its own file,
and COSMOS is the only one with a list so far.

The check needs the network and the short site code (e.g. `ALIC1`) to look a data point up. `QCPipeline` puts both
into every method config before the checks run, taken from the container, so the metadata configuration needs no
arguments. The file is read by the `ManualRemoval` class itself, where a variable of `ALL` means every variable at
that site and an empty end date means the period runs to the end of the data.

## Infilling

Infilling replaces missing or removed data values to produce a complete time series. Infilling may reference
properties within the same dataset or draw values from related datasets.

Infilling behaviour is defined by metadata, which specifies:

- the infilling method name (e.g., `linear`, `alt_data`)
- optional gap constraints (e.g., max gap length)
- optional priority rules for multiple infill strategies
- optional dependent datasets (e.g., use another sensor’s value)

### Infilling Methods

All infilling methods are registered in `operations/infill/infill_methods.py`.

```python
 @InfillingMethod.register
class MyInterpolation(InfillingMethod):
    name = "my_infill"
    flag_value = 8  # Next power of 2

    def run(self, tf: ts.TimeFrame, config: ProcessingMethodConfig) -> ts.TimeFrame:
        # Implement interpolation logic
        # ... insert values for missing data
        return tf
```

`fill_night_time` fills missing values with a constant when the sun is down, for variables that cannot be above zero at
night, e.g. radiation, PPFD and NDVI. The constant is the `value` parameter, 0 if not given. Measured values and missing
values in daylight are not changed. The site's latitude and longitude come from `site_attribute: ["LAT", "LON"]`. Night
is worked out by `hydrometlib.meteorology.is_daylight`, which matches R's `openair::cutData(type = "daylight")` used by
the legacy Auchencorth pipeline (the sun's centre more than 0.833 degrees below the horizon). Times are taken as UTC.
The method works out the night timestamps and `time-stream` does the filling, so the config's date range and maximum gap
size apply as for the other infill methods.

Example processing configuration and plan for `fill_night_time`, for a radiation variable at Auchencorth (the latitude and
longitude are looked up from the site metadata):

```json
{
  "id": "ncuk-uk-amo-rg_4_1_0-swi_30min-fill_night_time",
  "type": "infill",
  "method": "fill_night_time",
  "site": "UK-AMO",
  "parameters": [
    {"param": "site_attribute", "value": ["LAT", "LON"]},
    {"param": "value", "value": 0}
  ]
}
```

```json
{
  "id": "ncuk-uk-amo-rg_4_1_0-swi_30min-plan",
  "output": "ncuk-uk-amo-rg_4_1_0-swi_30min_processed",
  "steps": [
    "ncuk-uk-amo-rg_4_1_0-swi_30min-load_raw",
    "ncuk-uk-amo-rg_4_1_0-swi_30min-range",
    "ncuk-uk-amo-rg_4_1_0-swi_30min-fill_night_time"
  ],
  "site": "UK-AMO",
  "input": "ncuk-uk-amo-rg_4_1_0-swi_30min_raw"
}
```

## Aggregation

Aggregation resamples data into new temporal resolutions (e.g., 30-minute to daily) by combining multiple values
with a method such as a sum or mean.

Aggregation behaviour is defined by metadata, which specifies:

- the aggregation method name (e.g., `sum`, `mean`, `min`, `max`)
- the input dataset to aggregate
- the output resolution to compute

### Aggregation Methods

All aggregation methods are registered in `operations/aggregation/aggregation_methods.py`.
These typically use built-in `time-stream` aggregation functions.

```python
 @AggregationMethod.register
class MyAggregation(AggregationMethod):
    name = "my_agg"

    def run(self, tf: ts.TimeFrame, config: ProcessingMethodConfig) -> ts.TimeFrame:
        # Implement aggregation logic
        # ... convert values to target resolution
        return tf
```

## Derivation

Derivation calculates new data values using existing datasets. Derived values represent measurements that are not
directly recorded.

Derivation behaviour is defined by metadata, which specifies:

- the derivation method name (e.g., `calculate_rn`, `calculate_pe`)
- required input datasets (e.g., SWIN, SWOUT, LWIN, LWOUT)
- optional site attributes or physical constants
- optional dependent parameters

### Derivation Methods

The calculations themselves come from [`hydrometlib`](https://NERC-CEH.github.io/hydrometlib/), a separate package of
hydrometeorological calculations grouped into `meteorology`, `evapotranspiration`, `cosmos` and `flux`. Each function
takes Polars expressions and plain numbers, and returns a Polars expression.

All derivation methods are registered in `operations/derivation/derivation_methods.py`. Each one maps the input
datasets and site attributes the pipeline provides onto the matching `hydrometlib` function.

```python
 @DerivationMethod.register
class MyDerivation(DerivationMethod):
    name = "calculate-my_variable"
    inputs = ("swin", "swout", "zenith")  # Required input TimeFrames

    def expr(self, columns: dict[str, pl.Expr]) -> pl.Expr:
        return meteorology.albedo(swin=columns["swin"], swout=columns["swout"], solar_zenith_angle=columns["zenith"])
```

A calculation that is specific to this service, rather than one of general use, is written directly in the method's
`expr` instead of being added to `hydrometlib` (e.g. tipping bucket averaging).

A derivation that only depends on the time, such as `SolarZenith`, takes no input datasets. It overrides
`merge_inputs` to build its own time steps instead of merging inputs. The time steps cover the window data is loaded
for (`load_start_date` to `load_end_date`).

`EddyProRun` is registered in `operations/eddypro/eddypro_run_method.py`, as it runs the EddyPro flux pipeline rather
than a calculation. See [EddyPro flux processing](flux_eddypro.md).
