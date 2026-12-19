# On-prem profile (api)

`ONVIZIT_DEPLOYMENT=onprem` (or `mode = "onprem"` in the bootstrap file) runs `services/api` on one
machine with PostgreSQL and nothing else. The cloud profile (`cloud`, the default) is unchanged.

| Cloud profile | On-prem profile |
| --- | --- |
| OpenBao transit keys | key files on disk, through the local key provider |
| S3 object store | a folder of sealed files (`EncryptedFilesystemStorage`) |
| Keycloak admin API for the credential id | the token's own claim (`cred_id` unless set) |
| `ONVIZIT_*` variables from the orchestrator | one file, `ONVIZIT_CONFIG_FILE` (TOML, or `ONVIZIT_*=value` lines) |

## Configuration

`config/onvizit.example.toml` is the full bootstrap file of the pod and `onvizitctl` (`packages/ctl`) is the
tool that reads it. `onvizit.example.toml` in this folder is the part the api and the gateways read (the
`[access]`, `[gateway]` and `[tls]` sections are for the two gateways, see `services/gateway/README.md`).
Environment variables win over the file. Keep the database
password (`ONVIZIT_DATABASE_PASSWORD`) and the internal tokens in a separate owner-only environment file.

## Key files

Outside `test`/`dev` the on-prem profile starts only with key files, never with keys in the environment:

```sh
install -d -m 0700 etc/keys
(umask 077 && head -c 32 /dev/urandom > etc/keys/kek.bin)
(umask 077 && openssl genpkey -algorithm ed25519 -out etc/keys/signing.pem)
chmod 0400 etc/keys/kek.bin etc/keys/signing.pem
```

Each file must be a regular file (not a symbolic link), owned by the user the service runs as, with mode
0400 or 0600; otherwise the service refuses to start. Losing `kek.bin` makes every stored recording and
every sealed database value unreadable: keep an offline copy.

## Stored files

Each object is `<key>` (AES-256-GCM ciphertext under its own data key) plus `<key>.envelope.json` (nonce
and the data key wrapped by the key file). The object key is bound into the seal. A file that was changed,
moved or paired with the wrong envelope fails with `storage_integrity`; it never opens as something else.

## Health

`GET /healthz/profile` reports the profile, where keys come from, the storage kind and
`data_dir_encryption` (`encrypted`, `not_encrypted` or `unknown`): whether the storage folder sits on a
dm-crypt/LUKS volume, as the kernel reports it. The pre-visit row is kept in plain database columns by
the owner's decision, so disk encryption on the machine is part of the protection; `not_encrypted` is a
finding to fix, not a start-up failure. `/readyz` checks the database only in this profile.
