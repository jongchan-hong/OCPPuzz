# Install OCPPuzz

Use the repository root as your working directory. The reference environment is Ubuntu 22.04 LTS with Python 3.13, Git LFS, Docker and the Compose v2 plugin. The [dataset preview](README.md#example-output) runs without Docker or third-party Python dependencies.

## Prepare the environment

```bash
git lfs install --local
git lfs pull
gzip -t dataset/mysql_initdb/init.sql.gz
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip check
python -m dataset.summary
```

If the gzip check fails, verify that Git LFS downloaded the SQL archive before starting MySQL. The container runs initialization scripts only for an empty database directory.

## Target prerequisites

- **OCPP.Core** uses Microsoft ODBC Driver 17 for SQL Server on the host. The Python dependency `pyodbc` is installed separately by pip.
- **MaEVe** requires local certificates. Its [setup](open-source/maeve-csms/README.md#getting-started) uses Make, Bash, OpenSSL, curl and jq, with network access for CA certificates. Prepare them before starting MaEVe or all four implementations.

```bash
chmod +x open-source/maeve-csms/scripts/get-ca-cert.sh
make -C open-source/maeve-csms/config/certificates
```

## Verify Compose configuration

These commands validate the files without building images or starting containers.

```bash
docker compose -p ocppuzz -f docker-compose.yml config --quiet
./csms-docker-compose.sh --check
```

## Start the infrastructure

The Compose files publish host ports and use development credentials. Use an isolated local environment.

```bash
docker compose -p ocppuzz -f docker-compose.yml up -d
docker compose -p ocppuzz -f docker-compose.yml ps
docker compose -p ocppuzz -f docker-compose.yml logs db
```

Wait for MySQL to finish initialization and accept connections. The host ports are 4000 for MySQL, 9092 for Kafka and 2181 for ZooKeeper.

## Start a local CSMS

Run the command for your chosen implementation.

```bash
# CitrineOS
docker compose -p citrine -f open-source/citrineos-core/Server/docker-compose-directus.yml up -d

# OCPP.Core
docker compose -p ocpp-core -f docker-compose-ocpp-core.yml up -d

# ocpp-go
docker compose -p ocpp-go -f docker-compose-ocpp-go.yml up -d

# MaEVe
env UID="$(id -u)" GID="$(id -g)" docker compose -p maeve -f open-source/maeve-csms/docker-compose.yml up -d
```

To start all four implementations after preparing their prerequisites, run `./csms-docker-compose.sh`.

Use `docker compose ls` to check the running projects. Continue with [controller selection](README.md#3-select-the-matching-controller).

## Collector settings

The bundled data is sufficient for the controller. Only configure credentials if you intend to collect new data. Collection makes external API calls and may incur charges.

| Script | Required settings |
| --- | --- |
| `message_direction_collector.py` | `OPENAI_API_KEY` |
| `rule_collector.py`, `scenario_collector.py` | `OPENAI_API_KEY`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_REGION`, `S3_BUCKET` |

Set the variables in your environment or copy [`.env.example`](.env.example) to a local `.env` file. Environment variables take precedence. The collectors prompt for missing values and hide key input in an interactive terminal. Keep credentials out of version control.

The collectors currently request `gpt-4o`. The rule and scenario collectors check and upload specification page images in S3 and pass object URLs to the model. Those URLs must be readable by the model provider. Only upload pages you are authorized to share.
