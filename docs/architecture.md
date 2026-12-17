# Architecture Overview

The time series processor follows a metadata-driven, dependency-aware architecture with the several main components,
explained below.

## System Flow Chart


```mermaid
flowchart TD
Start([Command Line Interface]) --> Parse[Parse Arguments]
Parse --> LoadConfig[Load Environment<br />Configuration]

LoadConfig --> Plan[Plan date ranges<br/>one per calendar year if over a year]
Plan --> MetaAPI[(Metadata Store API)]
Plan --> StartRange{{For each date range}}
StartRange --> BuildDAG[Build Dependency Graph]
BuildDAG --> MetaAPI
MetaAPI --> BuildDAG
BuildDAG --> TopoSort[Topological Sort<br/>Determine execution order]

TopoSort --> BatchLoad[Batch load raw datasets]
BatchLoad --> S3Reader[(S3 Storage Reader)]

BatchLoad --> Pipeline[Processing Pipeline]
Pipeline --> StartLayer{{For each layer in DAG}}
StartLayer --> StartProc{{For each dataset in layer}}
StartProc --> StartStep{{For each step in the plan}}
StartStep --> CheckType{Dispatch on<br/>configuration type}

CheckType -->|LOAD| RunLoad[Copy dependency data or<br/>stage raw files to local temp dir]
RunLoad --> S3Reader
RunLoad --> NextStep

CheckType -->|CORRECTION| RunCorr[Run Corrections]
RunCorr --> NextStep

CheckType -->|QUALITY_CONTROL| RunQC[Run Quality Control Checks<br/>Remove failed data after last QC step]
RunQC --> NextStep

CheckType -->|INFILLING| RunInfill[Run Infilling]
RunInfill --> NextStep

CheckType -->|AGGREGATION| Resample[Temporal Resampling]
Resample --> NextStep

CheckType -->|DERIVATION| Compute[Compute derived variable]
Compute --> NextStep

NextStep([Next step])
NextStep -->|All steps done| NextDataset

NextDataset([Next dataset])
NextDataset -->|All datasets done| NextLayer

NextLayer([Next layer])
NextLayer -->|All layers done| SaveDatasets[Collect datasets and<br />write to S3]

SaveDatasets --> S3Writer[(S3 Storage Writer)]
SaveDatasets --> ExportMetrics[Export Metrics to<br />Prometheus]
ExportMetrics --> PrometheusGW[(Prometheus<br/>Pushgateway)]
ExportMetrics --> NextRange([Next date range])
NextRange -->|All date ranges done| Done([Processing Complete])

classDef setup fill:#A8D5E2,stroke:#7CA9B8,stroke-width:2px
classDef orchestration fill:#D4B5E8,stroke:#A78BBD,stroke-width:2px
classDef processing fill:#B8E6D5,stroke:#8BB8A8,stroke-width:2px
classDef storage fill:#C9C9C9,stroke:#9A9A9A,stroke-width:2px
classDef completion fill:#C8E6C9,stroke:#9AB89C,stroke-width:2px

class Start,Parse,LoadConfig setup
class Plan,StartRange,NextRange,BuildDAG,TopoSort orchestration
class Pipeline,CheckType,StartLayer,StartProc,StartStep,BatchLoad,RunLoad,RunCorr,RunQC,RunInfill,Resample,Compute,NextStep,NextDataset,NextLayer processing
class MetaAPI,S3Reader,S3Writer,PrometheusGW storage
class ExportMetrics,Done completion
```

## Core Components

### 1. Command line interface (CLI)

Command line interface supporting four processing modes and one utility command:

- **Explicit mode** (`from-selection`): Fine-grained control over specific site/variable/periodicity combinations
- **Cross-product mode** (`from-cross-product`): Bulk processing across dimensions
- **From-datasets mode** (`from-datasets`): Request datasets directly by metadata API ID - works for both
  `TimeSeriesDataset` and `ObservationDataset` records, and does not require a network argument
- **Historic mode** (`historic`): Process everything for a network's sites over each site's full operating dates, one
  calendar year at a time
- **List-sites**: Output active site IDs for a network as a JSON array

See [CLI Usage](cli_usage.md).

### 2. Environment configuration

The processor is designed to run in multiple execution environments (e.g. local, staging, production), each with
different requirements for specifying credentials, storage paths, and access control. Environment configuration
provides a single abstraction layer that supplies these values to the rest of the system.

The runtime environment is determined from the `environment` environment variable. If omitted, the default is
`LOCAL`.

#### Local Development

- `environment = LOCAL`
- Reads from `__assets__/env.cfg`
- Uses LocalStack for S3 (`endpoint_url` configured)
- Sample data preloaded for testing
- Prometheus metrics pushed locally

#### Staging/Production

- `environment = PRODUCTION, STAGING`
- Reads from environment variables
- Uses AWS S3 directly
- Full dataset access
- Prometheus metrics pushed to gateway

#### Configuration Keys

| Key                   | Purpose                                       | Environments       |
|-----------------------|-----------------------------------------------|--------------------|
| AWS_DEFAULT_REGION    | AWS region for S3 access                      | All                |
| AWS_ACCESS_KEY_ID     | AWS access key (local only uses dummy values) | All                |
| AWS_SECRET_ACCESS_KEY | AWS secret key (local only uses dummy values) | All                |
| metadata_api_url      | FDRI metadata API endpoint                    | All                |
| endpoint_url          | S3 endpoint override (LocalStack)             | Local only         |
| pushgateway_url       | Prometheus Pushgateway for metrics            | Staging/Production |
| pushgateway_job_name  | Pushgateway job name, distinct per deployment | All                |

#### Environment Specific Behavior

Different behaviors based on environment:

| Aspect        | Local                        | Staging                 | Production              |
|---------------|------------------------------|-------------------------|-------------------------|
| S3 Access     | LocalStack (localhost:4566)  | AWS S3                  | AWS S3                  |
| Credentials   | Dummy values (test/test)     | IAM role or K8s secrets | IAM role or K8s secrets |
| Data Volume   | Small test dataset           | Full staging data       | Full production data    |
| Metrics       | Local Pushgateway (optional) | Staging Pushgateway     | Production Pushgateway  |
| DuckDB Config | Path-style URLs, no SSL      | Standard AWS config     | Standard AWS config     |

### 3. Metadata Store

All processing decisions are driven by metadata fetched from the FDRI metadata API:

- Dataset definitions and relationships
- A processing **plan** for each dataset - an ordered list of data processing configurations (corrections, QC,
  infilling, aggregation, derivation, load)
- Site metadata (coordinates, altitude, operating periods)
- Dependency chains between datasets

#### API Endpoints Used

```text
 /id/dataset?_view=timeseries
     - Fetch dataset metadata with processing specifications

 /id/data-processing-configuration
     - Fetch correction, QC, infilling, derivation, aggregation configurations

 /id/site/{site_id}
     - Fetch site metadata (location, altitude, etc.)

 /id/site?utilisedBy={programme_uri}/{network}
     - Fetch all sites for a given network

 /id/network/{network_id}
     - Fetch network metadata

```

#### API vs Domain Models

The metadata store returns graph-oriented JSON optimised for semantic relationships and flexible metadata discovery.
The metadata is retrieved from the API into "api models", then is transformed into "domain models" (that reflect
internal processing needs rather than API structure) before it is consumed by the pipeline.

##### API Models

The API models are Pydantic models, designed to extract all the required fields out of the metadata response and
perform validation on types and formats.

##### Domain Models

The API models don't provide "nice" objects to work with in the downstream processes. Field names, datatypes,
and nested structures often need to be resolved and normalised.

Domain models provide a strongly typed internal representation of metadata. These models are designed around the
processor use case, not the API schema. All API models are transformed into a domain model using mapping functions.

### 4. Dependency Graph Builder

The result is a directed acyclic graph (DAG) describing the dependency
relationships between datasets, including raw inputs, intermediate products,
and derived outputs.

Constructs a complete directed acyclic graph (DAG) of dataset dependencies by:

1. Fetching the root (target) datasets. How they are fetched depends on the selection mode:
   - **Dimension-based modes** (`from-selection`, `from-cross-product`): query the metadata API by site,
     variable, and periodicity. If no sites are specified, all sites for the network are fetched first.
     Sites whose operating period does not overlap the requested date window are excluded.
   - **`from-datasets` mode**: fetch datasets directly by ID, with no site pre-filtering.
   - **`historic` mode**: finds each site's operating dates from its metadata, then runs one calendar year at a time.
     A new graph is built for each year, for a single site and with all variables and periodicities.
2. Fetching all relevant data processing configurations (QC, Infill, Correction, Aggregation, Derivation).
3. Resolving dependencies of these data processing configurations.
4. Repeating for any new datasets introduced by these dependencies.

This process produces a complete graph of the state of dependencies, where each node represents a dataset, and
each edge represents a dependency.

The resolver guarantees that the graph is acyclic. If a cycle is detected (e.g., dataset A depends on dataset B which
depends on dataset A), the resolver will fail.

The graph is topologically sorted to ensure dependencies are processed before dependents.

Example visualised for RN:

```mermaid
graph LR
%% --- Derived Variable ---
RN_PROC["RN_30MIN_PROCESSED"]

LWIN_PROC["LWIN_30MIN_PROCESSED"]
LWOUT_PROC["LWOUT_30MIN_PROCESSED"]
SWIN_PROC["SWIN_30MIN_PROCESSED"]
SWOUT_PROC["SWOUT_30MIN_PROCESSED"]

LWIN_RAW["LWIN_30MIN_RAW"]
LWOUT_RAW["LWOUT_30MIN_RAW"]
SWIN_RAW["SWIN_30MIN_RAW"]
SWOUT_RAW["SWOUT_30MIN_RAW"]

BATTV_RAW["BATTV_30MIN_RAW"]
SCANS_RAW["SCANS_30MIN_RAW"]
TA_RAW["TA_30MIN_RAW"]
TNR01C_RAW["TNR01C_30MIN_RAW"]
LWIN_UNC_RAW["LWIN_UNC_30MIN_RAW"]
LWOUT_UNC_RAW["LWOUT_UNC_30MIN_RAW"]

RN_PROC --> LWIN_PROC
RN_PROC --> LWOUT_PROC
RN_PROC --> SWIN_PROC
RN_PROC --> SWOUT_PROC

LWIN_PROC --> LWIN_RAW
LWOUT_PROC --> LWOUT_RAW
SWIN_PROC --> SWIN_RAW
SWOUT_PROC --> SWOUT_RAW

LWIN_RAW --> BATTV_RAW
LWIN_RAW --> LWIN_UNC_RAW
LWIN_RAW --> SCANS_RAW
LWIN_RAW --> TA_RAW
LWIN_RAW --> TNR01C_RAW

LWOUT_RAW --> BATTV_RAW
LWOUT_RAW --> LWOUT_UNC_RAW
LWOUT_RAW --> SCANS_RAW
LWOUT_RAW --> TA_RAW
LWOUT_RAW --> TNR01C_RAW

SWIN_RAW --> BATTV_RAW
SWIN_RAW --> SCANS_RAW

SWOUT_RAW --> BATTV_RAW
SWOUT_RAW --> SCANS_RAW

%% === Styling ===
classDef base fill:#dcfce7,stroke:#15803d,stroke-width:1px,color:#000,font-size:11px;
classDef raw fill:#fef3c7,stroke:#92400e,stroke-width:1px,color:#000,font-size:11px;
classDef processed fill:#dbeafe,stroke:#1e3a8a,stroke-width:1px,color:#000,font-size:11px;
classDef derived fill:#c7d2fe,stroke:#3730a3,stroke-width:2px,color:#000,font-weight:bold,font-size:12px;

class BATTV_RAW,SCANS_RAW,TA_RAW,TNR01C_RAW,LWIN_UNC_RAW,LWOUT_UNC_RAW base;
class LWIN_RAW,LWOUT_RAW,SWIN_RAW,SWOUT_RAW raw;
class LWIN_PROC,LWOUT_PROC,SWIN_PROC,SWOUT_PROC processed;
class RN_PROC derived;

```

### 5. Processing Pipeline

The processing pipeline is the core execution engine responsible for transforming raw data into processed data.

The pipeline takes in a dependency graph, representing the datasets to be produced, along with their dependent datasets.
Each dataset is provided as a `TimeSeriesContainer`, which encapsulates:

- dataset loading metadata (e.g. access URL, column names, etc.)
- its processing **plan** - an ordered list of data processing configurations to apply
- A `TimeFrame` object that holds the actual data for the dataset

The pipeline iterates over all the nodes (datasets) in topological order, ensuring each dataset is processed only
after all its upstream dependencies have been completed and are available in memory.

#### Date range and yearly chunks

A date range longer than a year is split into calendar years and run oldest first, so that less data is loaded and
held in memory at once. Shorter ranges, such as the default two day lookback, are run in one go. The `--whole-range`
option runs a long range in one go too (in historic mode, each site's full operating dates), for processing that needs
the full record at once (e.g. NRFA water years).

Each year gets its own dependency graph and pipeline, built with that year's dates. The graph leaves out sites that
were not open during the year, and a year in which none of the selected sites were open is skipped. A failed year does
not stop the later ones - all failures are reported once the run has finished, and the run exits with an error.

For selections made by site (`from-selection`, `from-cross-product`), the start date is first moved forward to when the
earliest of the selected sites opened. `from-datasets` runs are split by year but their start date is not moved, as
their sites are only known once the datasets have been fetched.

#### The processing plan

Each dataset carries its own processing plan, built when the dependency graph is constructed. The plan has two parts
on the `TimeSeriesContainer`:

- `plan_order`: an ordered list of configuration IDs, defining the exact sequence steps must run in. The order comes
  from the `index` of each step in the metadata.
- `data_processing_configs`: a dictionary mapping each configuration ID to its `DataProcessingConfig`.

Each `DataProcessingConfig` has a `config_type` (a `ConfigurationType`) that tells the pipeline which operation to run.
The possible types are:

- **LOAD**: Load data into this dataset's container
- **CORRECTION**: Adjust values for known systematic errors
- **QUALITY_CONTROL**: Flag invalid or erroneous values
- **INFILLING**: Fill gaps in the data
- **AGGREGATION**: Resample to a new temporal resolution (e.g. 30 minute to daily)
- **DERIVATION**: Compute a new variable from other datasets (e.g. net radiation from its measured components)

#### Loading data

Before the plan iteration begins, the pipeline loads data for every "load" dataset in one up-front batch
(`_batch_load`). A dataset is treated as a load dataset when it has **no** processing configurations attached -
`TimeSeriesContainer.is_load()` returns `True`. These are the raw inputs at the "leaves" of the dependency graph.

Load datasets are grouped by network, site, resolution and source dataset, so a single query can read all the columns
for a group in one go. Each loaded column is wrapped in a `TimeFrame` and given its initial **core flags**.
Load datasets that are only needed as inputs and are never saved are marked `load_only`.

A `LOAD` step can also appear *inside* a plan, handled by the `LoadPipeline`. This covers two cases:

- `load`: copy a dependency dataset's already-loaded data into this container.
- `load-local-copy`: download raw files to a local temporary directory (used by EddyPro - see
  [Flux / EddyPro](flux_eddypro.md)). The local path is recorded on the container's `staged_dir`.

#### Iterating the plan

For each dataset that is not a load dataset, the pipeline walks `plan_order` in sequence. For each step it looks up the
configuration, then calls the matching operation pipeline based on the configuration type. The output
`TimeFrame` of one step becomes the input to the next, so the data flows through the plan in order.

If any of a dataset's dependencies have failed, the dataset is marked as failed and skipped before any step runs.

#### Quality control data removal

QC operations only **flag** bad values - they do not remove them. The actual removal (setting flagged values to null)
happens once, after the **last** QC step in a contiguous run of QC steps.

The pipeline detects this by looking ahead: after running a QC step it checks the type of the next step in the plan. If
the next step is also QC, removal is deferred; if it is anything else (or the plan has ended), the removal runs. This
means a run of consecutive QC checks all contribute their flags first, and the data is only cut once at the end of that
run - rather than removing data between each individual check.

#### Flag columns

Every saved dataset has every flag column defined in its metadata (`flag_column_schemes`), whatever steps its plan
contains. A derived dataset whose plan has no infill step, for example, still gets an infill flag column if it is
defined in that dataset's metadata.

The `LOAD` step creates the declared flag columns on the raw data (`initialise_flag_systems`). Generative operations
(aggregation, derivation) build a fresh `TimeFrame` with no flag columns, so `OperationPipeline._init_flag_columns`
creates every declared flag column on each operation's result as well. Flag columns that already exist are left
untouched, so flags written by earlier steps are kept.

Flag column names come from the metadata. Each flag column's role (`FlagRole`: core, quality control, correction or
infill) is the `flagType` of its flag scheme (e.g. `http://fdri.ceh.ac.uk/ref/common/flag_type/quality_control_flags`).
The roles are stored on the container as `flag_column_roles`, and each operation looks up the column it writes, and
the core flag column, by role.

These checks run when the dependency graph is built (`map_flag_scheme_role`, `map_flag_column_roles`), and stop the
run if they fail:

- every flag scheme has a known `flagType`
- a dataset has at most one flag column per role

A dataset doesn't have to declare a core flag column. Without one, operations still write their own flag columns
(e.g. QC still flags and removes data), but no core flags are set.

#### Saving strategy - pooling and concurrent saves

To improve performance while processing multiple datasets, instead of saving each dataset individually after it's
processing stage is completed, we instead wait until all datasets have been processed. Then, we can pool together
datasets that we know are going to be saved to the same output parquet file in S3 - i.e. a group of datasets
that have the same network, site ID and resolution. If we imagine we have 20 datasets in a group, this reduces the
number of save actions from 20 down to 1.

Additionally, we have a threading strategy that allows us to run multiple save actions concurrently. This is used
because we save datasets in "per day" parquet files. Imagine a processing run that is processing data for 1 week -
i.e. 7 days, so 7 individual save actions. We know these are being saved to separate locations in S3, so it is
safe to run the save actions concurrently. The mechanism for concurrency is using multiple "threads" rather
than multiple processes. This should work as the save actions are I/O bound rather than CPU bound, so we can kick off
multiple threads within the same shared process.

### 6. I/O Backend

The I/O backend provides a unified interface for reading and writing datasets, isolating the pipeline from
storage formats, storage locations, credential handling, and access protocols. All interaction with object storage
passes through this layer.

A dataset's location is the distribution access URL in its metadata, e.g.
`s3://<bucket>/network=<NETWORK>/collection=<COLLECTION>/site=<SITE>/`, with any trailing slash removed. Datasets with
the same access URL are stored in the same files, one per day, at `<access URL>/date=YYYY-MM-DD/data.parquet`. Every
read and write works with these full URLs - only the S3 storage client splits them into a bucket and key.

#### Reader

The reader component loads dataset data from storage into memory. There are two reader types:

- **`DuckDBParquetReader`**: reads parquet data for a time series dataset with DuckDB. Used for batch loading and
  for `load` steps.
  - Datasets are loaded in groups that share an access URL, so all their columns come from one query. A group with no
    access URL is marked as failed.
  - The data router first lists the daily `data.parquet` files in the date range, from the `date=` folders directly
    under the access URL, and DuckDB is given that exact list, so only those files are opened.
  - Columns are matched by name, so files whose columns differ (e.g. a variable added partway through) are read
    together, with nulls where a file doesn't have a column.
  - One DuckDB connection is reused for every read in a run, and closed when the run finishes.
- **`RawFileReader`**: downloads raw files (e.g. `.dat` files) from the `date=` folders under a dataset's access URL
  into a local temporary directory. Used for `load-local-copy` steps, where a subsequent derivation step (such as
  `EddyProRun`) needs the files on disk.

Both readers are environment-aware. Credentials and the S3 endpoint come from the configuration layer.

#### Writer

The writer component saves completed `TimeFrame` objects back to storage:

- grouping processed datasets that share an access URL, and merging them into one file per day
- marking a group as failed, while still saving the others, if it has no access URL or its datasets can't be merged
  (e.g. different resolutions)
- merging new results with existing data when appropriate
- writing parquet files

### 7. Prometheus Metrics

The processor exports metrics to a Pushgateway:

- **Pipeline timing**: Total runtime, per-operation timings
- **Success/failure counts**: Datasets processed successfully or failed
- **Data availability**: Datasets with no data available

When a run is split into calendar years (see [Date range and yearly chunks](#date-range-and-yearly-chunks)), each year
is pushed under its own job name (the configured job name with `-<year>` added), so that one year's metrics do not
overwrite another's.

Locally accessible at `http://localhost:9091`
