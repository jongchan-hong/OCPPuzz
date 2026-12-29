# Python module paths

The [documented commands](../README.md#usage) still run from the repository root. The dataset files, specification documents, version settings and Compose files keep their original paths.

## Updating local code

If you imported implementation modules from a notebook or a local script, replace the longest matching prefix in the table. Keep any remaining parts of the import. For example, `from generator_modules.payload_generator import PayloadGenerator` becomes `from ocppuzz.generation.payload_generator import PayloadGenerator`.

| Previous module or package | Current module or package |
| --- | --- |
| `constants` | `ocppuzz.constants` |
| `dto` | `ocppuzz.dto` |
| `exception` | `ocppuzz.exceptions` |
| `generator_modules` | `ocppuzz.generation` |
| `generator_modules.constraint` | `ocppuzz.generation.constraints` |
| `generator_modules.format` | `ocppuzz.generation.formats` |
| `generator_modules.value_config` | `ocppuzz.generation.value_config` |
| `kafka_modules` | `ocppuzz.messaging` |
| `llm_modules` | `ocppuzz.llm` |
| `llm_modules.instruction_configs` | `ocppuzz.llm.instructions` |
| `parser_modules` | `ocppuzz.parsing` |
| `parser_modules.appendices.appendices_pages` | `ocppuzz.parsing.appendices.pages` |
| `parser_modules.json.json_schema` | `ocppuzz.parsing.json_schema` |
| `rule_collector_modules` | `ocppuzz.collection.rules` |
| `scenario_collector_modules` | `ocppuzz.collection.scenarios` |
| `storage` | `ocppuzz.storage` |
| `storage.entity` | `ocppuzz.storage.entities` |
| `storage.loader.model_loader` | `ocppuzz.storage.model_loader` |
| `test_controller_modules.test_controller_manager` | `ocppuzz.controllers.manager` |
| `test_controller_modules.test_project_controller` | `ocppuzz.controllers.projects` |
| `test_controller_modules.test_project_controller.citrine_event_controller` | `ocppuzz.controllers.projects.citrine` |
| `test_controller_modules.test_project_controller.everest_event_controller` | `ocppuzz.controllers.projects.everest` |
| `test_controller_modules.test_project_controller.maeve_csms_event_controller` | `ocppuzz.controllers.projects.maeve_csms` |
| `test_controller_modules.test_project_controller.ocpp_core_event_controller` | `ocppuzz.controllers.projects.ocpp_core` |
| `test_controller_modules.test_project_controller.ocpp_go_event_controller` | `ocppuzz.controllers.projects.ocpp_go` |
| `test_controller_modules.test_project_controller.project_event_controller` | `ocppuzz.controllers.projects.base` |
| `validator_modules` | `ocppuzz.validation` |

The database loader now takes `"ocppuzz.storage.entities"`. The database tables and column names are unchanged.

## Running jobs

The root validator and collector files remain entry points. The collector entry points now defer external work until execution. To run one of the supporting scripts directly, use the [script module table](../scripts/README.md) with `python -m` from the repository root.

| Root module | Implementation |
| --- | --- |
| `rule_collector` | `scripts.collect.rules` |
| `scenario_collector` | `scripts.collect.scenarios` |
| `message_direction_collector` | `scripts.collect.message_directions` |
| `validator` | `ocppuzz.validation.validator` |
