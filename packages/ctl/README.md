# onvizitctl (RB-12)

One command-line tool for the pod: Linux x86-64, PostgreSQL already there, no Docker, no internet.
It needs no service manager; where the operator has systemd it can hand the processes to it instead.

```sh
export ONVIZIT_CONFIG_FILE=/opt/onvizit/etc/onvizit.toml   # or --config, or run from the prefix
onvizitctl config check
onvizitctl keys init                                       # key files and internal tokens, made here
onvizitctl secrets set ONVIZIT_DATABASE_PASSWORD           # typed at a prompt, or --from-file
onvizitctl migrate
onvizitctl verify
onvizitctl run                                             # foreground; Ctrl-C or `onvizitctl stop` ends it
onvizitctl health
```

## What it reads

- `etc/onvizit.toml`, the bootstrap file: paths, ports, the database address, key files. The example is
  `config/onvizit.example.toml`; every address in it is a loopback one. The database is the connection
  string the operator provides. No database server is bundled or started.
- `etc/secrets.env` (mode 0600, owner-only): the database password, the two internal tokens, and the
  endpoint keys when an endpoint needs one. Nothing else is accepted in it.

A secret is never a command-line argument. `secrets set` and `keys export` read from a prompt or a file,
and no command prints a secret: `onvizitctl env <process>` shows `<set>` in its place.

## Processes

`processes.py` is the one table. The supervisor, the systemd units and the health check are built from it.

| Name | Listens on | Starts after |
| --- | --- | --- |
| `api` | loopback, `services.api` | stand-in servers, if any |
| `inference` | loopback, `services.inference` | `api` |
| `gateway-booth` | `access.booth_port` | `api`, `inference` |
| `gateway-admin` | `access.admin_port` | `api`, `inference` |

`onvizitctl env <process>` prints the `ONVIZIT_*` variables a process gets. The services read the same
variables they read today; this tool is the only place that turns the bootstrap file into them.

## Running without a service manager

`onvizitctl run` stays in the foreground and:

- starts the processes in order, each once the ones before it answer on their readiness address;
- restarts a process that exits, waiting 1 s, 2 s, 4 s and so on up to 30 s between tries, and starting
  from 1 s again once a process has stayed up for a minute;
- passes SIGTERM and SIGINT on to the children, last started first, and kills what is still there after
  15 s;
- gives each child only the rendered environment (plus `PATH`, `HOME`, the locale and `TZ`);
- writes `var/run/<name>.pid`, `var/run/supervisor.json` and one owner-only log per process under
  `var/log`, rotated at 10 MB with three older files kept;
- switches core dumps off for itself and every child.

`onvizitctl status`, `stop` and `restart [process]` talk to it. `restart <process>` is what the settings
store calls after a change that needs one (a new port, a new database address).

Start it from whatever the pod offers: a container entrypoint, `nohup`, an `@reboot` line.

## Running under systemd

```sh
onvizitctl systemd render --out /tmp/units --service-user onvizit    # or --user, without root
```

It writes one unit per process and `onvizit.target`, and prints the two commands that install them. A
unit holds no setting and no secret: it runs `onvizitctl exec <process>`, which renders the environment
at start. `config/systemd/` holds the same units as templates. With no supervisor running, `status`,
`stop` and `restart` call `systemctl`.

## Commissioning and production

`deployment.phase` in the bootstrap file.

| | `commissioning` | `production` |
| --- | --- | --- |
| Endpoint on the `fake` adapter, or served by a stand-in server | warning | failure |
| Endpoint not set, or not answering | warning | failure |
| `commissioning.stubs` (stand-in servers started by `run`) | started, with a warning line | the file is refused |
| Knowledge without field map, code tables, evals or prompt index | warning | failure |
| Knowledge without packs, lexicons or the clip manifest | failure | failure |

The pod starts in `commissioning` because the hospital's speech and appointment services are not
handed over yet. It is switched to `production` by editing the file once the real endpoints are set.

## Health

`onvizitctl health [--json]` exits 0 unless a required check fails. The JSON form follows
`src/onvizit_ctl/health_report.schema.json`.

| Check | Required | What it asks |
| --- | --- | --- |
| `secrets` | yes | the secrets file can be read and is owner-only |
| `process.<name>` | yes | `GET /readyz` answers 200 |
| `database` | yes | reachable; migrated; the revision is the one in `BUNDLE.json` when that file is there |
| `keys` | yes | both key files are regular files, owned by this user, mode 0400 or 0600 |
| `knowledge` | yes | `onvizitctl verify` |
| `endpoint.model`, `.stt`, `.tts`, `.appointments` | yes | see the table above |
| `tls` | advisory | the certificate is valid for more than 14 days |
| `disk` | advisory | more than 10 % free under the storage folder |

A report holds names, codes, ports and counts. It never holds an address, a path, a secret or anything a
patient said; a probe is a `GET` with no body.

## Knowledge check

`onvizitctl verify [--json]` checks `paths.knowledge` against its `KNOWLEDGE.json`: every listed file is
there with the same size and SHA-256, nothing is there that is not listed, the directory's hash is the
one recorded (and the one in the folder's name when it is installed as `knowledge/<hash>/`), every clip
of the clip manifest is in `paths.clips` with the recorded audio hash, and the prompt index matches the
prompt files of the installed inference package. One changed byte in a pack fails it, and so does one
missing clip. Findings are a code and a relative path.

`onvizitctl knowledge manifest <dir>` writes the index on the build machine.

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | fine |
| 1 | a check failed (`health`, `verify`, `selfcheck`, `keys check`) |
| 2 | a setting or the command line is wrong; the line names the key |
| 3 | nothing is running, or a supervisor already is |

## Ports and access links

`onvizitctl ports assign [--booth-port N] [--admin-port N] [--scheme https|http] [--public-host H]` picks a
port for each of the four listeners by binding it: the two panels on the network address (preferred 8443
and 8444), the API and the inference service on loopback (8000 and 8001). A listener keeps the port the
bootstrap file names when it is free or answers `/readyz` (our own process), so a second run changes
nothing; otherwise the next free port above the preferred one is taken. A forced port that another
program holds exits 2 with the setting's name. The result is written into the bootstrap file
(`[access]`, `[services]`, `[api] inference_url`, `[gateway] api_url`), keeping its comments.

`onvizitctl access links [--write] [--json]` prints the two links for `access.public_host`, or for every
interface address (read with an `ioctl`, no packet sent), and the Chrome kiosk command line
(`--kiosk --autoplay-policy=no-user-gesture-required`, plus the secure-origin flag over plain HTTP).
`--write` also writes `var/access-links.txt` and `var/access-links.json` (contract section 2).

The installer (`scripts/bundle/install.sh`, `docs/ops/install.md`) runs both.

## Not here yet

- `knowledge install` (a knowledge directory replaced on its own, without a new release).
- `selfcheck` reports the per-lane model evaluation as `not_run`; the lanes and thresholds are RB-40.
- `verify` does not re-run the clinical sign-off check of the packs, and `health` does not open a sealed
  database value with the key file. The API does both for itself at start.
- Endpoints are read from the bootstrap file's first-start values. Once the settings store is in, the
  health check should ask the API for the values in use.

## Tests

`cd packages/ctl && uv run pytest`. With `ONVIZIT_TEST_PG` set, `tests/test_stack.py` also brings the four
real processes and the four stand-in servers up from a temporary tree and checks that `health` exits 0.
