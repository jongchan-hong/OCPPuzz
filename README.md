# OCPPuzz

OCPPuzz is an open-source testing framework for Charging Station Management Systems (CSMS).
It combines OCPP schemas with rules and scenarios extracted from the specification using GPT.
The repository includes the collected data, so you can inspect it and run the local workflow without an API key.

[MIT license](LICENSE) · [Paper DOI 10.1145/3797091](https://doi.org/10.1145/3797091) · [Installation](INSTALL.md) · [Example output](#example-output) · [Usage](#usage)

## Paper

Jongchan Hong, Jaewon Kim, and Sungjae Hwang.
[OCPPuzz: Specification-Driven Fuzzing of Charging Station Management Systems with Large Language Model](https://doi.org/10.1145/3797091).
*Proceedings of the ACM on Software Engineering*, 3 (FSE), 1404–1423, 2026.

## Example output

From the repository root, preview the bundled OCPP 2.0.1 data using only the Python standard library.

```bash
python3 -m dataset.summary
```

```text
Message directions    128
Descriptive rules     453
Scenarios             146
Scenario steps        708

HeartbeatRequest     Charging Station -> CSMS
HeartbeatResponse    CSMS -> Charging Station
```

These counts describe the [collected data](dataset/). Each scenario contains one or more message steps.
The last two lines show who sends each message in a heartbeat exchange.

![OCPPuzz workflow](docs/images/overview.png)

## Prerequisites

| Task | Requirements |
| --- | --- |
| Preview the dataset | Python 3.13 recommended. No services or credentials required. |
| Run the local workflow | Python 3.13, Git LFS, Docker with Compose v2, and the [target-specific prerequisites](INSTALL.md#target-prerequisites). Ubuntu 22.04 LTS is the reference environment. |
| Collect message directions | Local database and an OpenAI API key with access to the configured GPT model. |
| Collect rules or scenarios | The same OpenAI access plus an AWS S3 bucket, region and credentials for uploading and reading page images. See [collector settings](INSTALL.md#collector-settings). |

## Usage

Use a local, isolated test environment. Run commands from the repository root.

### 1. Install dependencies

```bash
git lfs pull
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

You can run the regression suite offline after installation. It uses the bundled
OCPP 2.0.1 PDFs, JSON schemas and descriptive rules. No database or CSMS is needed.

```bash
python -m unittest discover -s tests
```

The suite validates generated JSON in two rule orders and checks individual rule
inversions. To run only the faster value and format checks while editing a rule,
use `python -m unittest discover -s tests -p "test_value*.py"`.

### 2. Start the infrastructure and a local CSMS

```bash
docker compose -p ocppuzz -f docker-compose.yml up -d
docker compose -p ocppuzz -f docker-compose.yml ps
```

Wait for MySQL to finish importing the bundled dataset. Follow the [target setup instructions](INSTALL.md#start-a-local-csms) for the implementation you plan to use.

### 3. Select the matching controller

In [`get_project_event_controller_list()`](ocppuzz/controllers/manager.py), uncomment the entry in `project_list` that matches the running CSMS. All entries are disabled by default.

| Implementation | Controller | Upstream license |
| --- | --- | --- |
| [CitrineOS](open-source/citrineos-core/) | `CitrineEventController` | [Apache-2.0](open-source/citrineos-core/LICENSE) |
| [MaEVe](open-source/maeve-csms/) | `MaeveCsmsEventController` | [Apache-2.0](open-source/maeve-csms/LICENSE) |
| [OCPP.Core](open-source/OCPP.Core/) | `OCPPCoreEventController` | [GPL-3.0](open-source/OCPP.Core/LICENSE) |
| [ocpp-go](open-source/ocpp-go/) | `OCPPGoEventController` | [MIT](open-source/ocpp-go/LICENSE) |

### 4. Run the controller and review results

```bash
python test_controller.py
```

Check that the selected project connects and the Kafka listener starts. In a second terminal, activate the same environment and submit the scenario command.

```bash
source .venv/bin/activate
python -m command.scenario_generation_cmd
```

Once the run finishes, use the corresponding IDs from the `test` table when prompted by the validator.

```bash
python validator.py
```

The validator prints mismatch tables and writes Excel reports under `results/<timestamp>/` when matching rows are available.

## Structure

See the [module path guide](docs/module-paths.md) to update imports in local scripts and notebooks.

| Path | Contents |
| --- | --- |
| [`open-source/`](open-source/) | Four bundled CSMS implementations, each with its own license |
| [`documents/`](documents/), [`version_conf/`](version_conf/) | OCPP specifications, JSON schemas and parser settings |
| [`dataset/`](dataset/) | Collected JSON, readers, offline preview and MySQL seed data |
| [`ocppuzz/parsing/`](ocppuzz/parsing/) | Specification, appendices and JSON schema parsers |
| [`ocppuzz/collection/`](ocppuzz/collection/), [`ocppuzz/llm/`](ocppuzz/llm/) | Rule and scenario collection, model clients and prompts |
| [`ocppuzz/generation/`](ocppuzz/generation/) | Payload generation, constraints, formats and value configuration |
| [`ocppuzz/controllers/`](ocppuzz/controllers/), [`ocppuzz/messaging/`](ocppuzz/messaging/), [`command/`](command/) | Project controllers, Kafka listener and command entry points |
| [`ocppuzz/storage/`](ocppuzz/storage/), [`ocppuzz/dto/`](ocppuzz/dto/) | Database models, data transfer objects and S3 access |
| [`ocppuzz/constants/`](ocppuzz/constants/), [`ocppuzz/exceptions/`](ocppuzz/exceptions/), [`util/`](util/) | Shared definitions and utilities |
| [`ocppuzz/validation/`](ocppuzz/validation/), [`validator.py`](validator.py) | Validation statistics and Excel reports |
| [`scripts/`](scripts/README.md) | Data exports, migrations, analysis and maintenance jobs |
| [`tests/`](tests/) | Offline regression tests |

## Data structure

![OCPPuzz entity relationship diagram](docs/images/ocppuzz_erd.png)

## License

OCPPuzz is distributed under the [MIT License](LICENSE). The bundled implementations retain their [upstream licenses](#3-select-the-matching-controller). The OCPP documents remain subject to their original terms.
