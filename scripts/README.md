# Supporting scripts

Run a job from the repository root with `python -m` followed by the module name in the right column.
Review the database settings and job parameters first. Some jobs query or update a database, write files or call a model as soon as Python loads the module.
Use `python -m dataset.summary` to preview the bundled data offline.

The root commands `python message_direction_collector.py`, `python rule_collector.py` and `python scenario_collector.py`
run the jobs in [collect/](collect/). See [collector settings](../INSTALL.md#collector-settings) before running them.

| Previous module | Current module |
| --- | --- |
| `convenience_scripts.ocpp_core_auth_maker` | `scripts.maintenance.ocpp_core_auth_maker` |
| `extract_scripts.extract_descriptive_rule` | `scripts.export.descriptive_rules` |
| `extract_scripts.extract_message_direction` | `scripts.export.message_directions` |
| `extract_scripts.extract_scenario` | `scripts.export.scenarios` |
| `llm_modules.scripts.ocpp_llm_knowledge_collector` | `scripts.knowledge.collect` |
| `llm_modules.scripts.ocpp_llm_knowledge_report` | `scripts.knowledge.report` |
| `llm_modules.scripts.ocpp_llm_knowledge_report_v2` | `scripts.knowledge.report_v2` |
| `migration_scripts.migration_rule_collect_instruction_message` | `scripts.migrations.rule_instructions` |
| `migration_scripts.migration_scenario_collect_instruction_message` | `scripts.migrations.scenario_instructions` |
| `paper_scripts.constraint_collect_analysis` | `scripts.analysis.constraints` |
| `paper_scripts.coverage_graph` | `scripts.analysis.coverage_graph` |
| `paper_scripts.rule_collect_analysis` | `scripts.analysis.rules` |
| `paper_scripts.rule_increase_rate` | `scripts.analysis.rule_increase_rate` |
