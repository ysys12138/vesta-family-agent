# Self-hosting Vesta

[简体中文](README.md)　|　**English**　·　[Project overview](../README.en.md)

Test on an isolated Linux host first. The templates target x86-64 Linux with systemd, Python 3.10 and Nginx. Check the dynamic loader, Python paths and Nginx user for your distribution.

## 1. Generate identities

Run these commands from the repository root on a trusted Linux machine. Choose a new directory outside the repository.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python tools/init_identity.py "$HOME/vesta-private"
```

Keep client files on trusted devices. Transfer only the required server files securely. The script refuses to overwrite an existing directory. You supply model API keys separately.

| Generated file | Where it goes |
| --- | --- |
| `server/vesta-voice-auth` | `/etc/vesta-voice-auth` for gateway verification of regular phones and workers |
| `server/vesta-net/*` | `/etc/vesta-net/` for systemd `LoadCredential` |
| `client/web-admin.txt` | Web administrator login. The browser uses the private key to sign a single-use challenge. |
| `client/iphone-admin.txt` | Administrator Shortcut `token`. Only the verification digest is stored on the server. |
| `client/phone.txt` | Regular Shortcut `token` |
| `client/pc-token.txt` | `%LOCALAPPDATA%\Vesta\pc-token.txt` on the Windows worker |

Restrict server credentials to administrators and set file permissions to `0600`. Services read their assigned files through systemd. Keep all client files outside the web root.

## 2. Check installation paths

| Repository | Destination |
| --- | --- |
| `cloud/` | `/opt/vesta-cloud/` |
| `gateway/` | `/opt/vesta-echo/` |
| `web/` | `/var/lib/vesta-public/vesta/` |
| `account/` | `/usr/local/lib/vesta-account/` |
| `services/*.py` | `/usr/local/lib/` |
| `deploy/bin/vesta-account-login` | `/usr/local/bin/vesta-account-login`, executable only by administrators |
| `deploy/tmpfiles/*.conf` | `/etc/tmpfiles.d/` |
| `deploy/systemd/` | `/etc/systemd/system/`, preserving applicable service drop-ins |
| `deploy/vesta.env.example` | Copy to `/etc/vesta.env` and enter your HTTPS origin without a trailing slash. |

- Create the dedicated system accounts `vesta-codex`, `vesta-link`, `vesta-files` and `vesta-observe` and the socket access group `vesta-run` according to the units. systemd manages services with `DynamicUser=yes`. Keep application code under administrator control.
- Prepare the account home `/var/lib/vesta-codex`, empty sandbox root `/var/lib/vesta-empty`, workspace `/srv/vesta-work` and release backups `/var/lib/vesta-releases`. Grant only the necessary access. Add installation-specific exclusions to `cloud/vesta-files.deny`.
- The units invoke system Python by absolute path. Ensure it can import `cryptography` even if the development virtual environment is inactive.
- Replace `vesta.example.invalid` in `gateway/show.conf` with your hostname. Define `limit_req_zone $binary_remote_addr zone=vesta_echo:10m rate=10r/s;` in the Nginx `http` block. Include `/opt/vesta-echo/route.conf` in the TLS `server` block and validate with `nginx -t`.

## 3. Configure models and connectivity

Check the [models and reasoning settings](../README.en.md#models) and confirm direct access to your chosen services. The reference CLI version is 0.179.0. The Linux templates expect `/usr/local/bin/vesta-codex`, including for the app-server used in API mode.

- **Server account**　Run `/usr/local/bin/vesta-account-login` as an administrator to authorize the dedicated `vesta-codex` user. Keep personal login caches on the original device.
- **OpenAI API**　Write the API key alone to `/etc/vesta-net/api`. Both the cloud worker and supervisor load it by default. Optionally set `VESTA_KEY_ISSUED_AT` to the Unix issuance time in seconds for an estimated 30-day rotation reminder.
- **Backup model**　To use DeepSeek when the primary route fails, place a separate Model Studio key in `/etc/vesta-net/aliyun`. Restrict both key files to administrators with mode `0600`. For a primary-only installation, omit `vesta-cloud.service.d/backup.conf` and `vesta-mind.service.d/backup.conf` so systemd does not require a missing credential.
- **Connectivity**　After installing `net_watch.py` and its units, run the following as an administrator.

```sh
systemctl daemon-reload
systemctl enable --now vesta-net-watch.timer
systemctl start vesta-net-watch.service
cat /run/vesta-route/provider
```

`openai` indicates a reachable primary endpoint. `aliyun` means both primary probes failed. This record alone cannot confirm model authorization or backup availability. Failover requires a nonempty backup key. New requests return to the primary route after recovery. See [connectivity and failover](../README.en.md#routing).

## 4. Start the services you need

Review units and drop-ins, then run `systemd-tmpfiles --create` and `systemctl daemon-reload`. Start `vesta-mind.socket` and `vesta-echo.socket`. If using a server account, start `vesta-account.service` before `vesta-mind.service` and `vesta-cloud.service`. Enable the compute, diagnostic, workspace and publishing sockets individually as needed.

The optional Windows node uses Python 3.11+, Docker Desktop and OpenSSH. Prepare the image specified in `windows/pc_compute.py`, set `VESTA_ORIGIN` to the HTTPS origin and set `VESTA_SSH_HOST` to an SSH alias with a verified host fingerprint. Run `pc_worker.py` from `windows/`. For desktop Codex access, log in separately and run `windows/account/pc_login.py`. Review the restricted `vesta-link` connection command and avoid granting general sudo access.

## 5. Verify the installation

1. Check gateway and supervisor status at `/vesta/show/status`. Confirm the public response excludes conversation text.
2. Use your web administrator file at `/vesta/show` and send `查看线路`.
3. In iPhone Shortcuts, use Dictate Text and Get Contents of URL. POST JSON to `/vesta-api/v1/ask` with the access code as `token` and dictated text as `text`.
4. Send `管理员身份` with both regular and administrator credentials to verify separation. As administrator, try `查看用量`. An empty sample history should be reported as such.
5. Before exposing the site, confirm that invalid credentials fail, denied host commands do not run and backups can be restored.

<a id="upgrade"></a>
## Upgrade an existing installation

1. Wait for active work to finish. Back up configuration and databases and verify direct connectivity to the model services.
2. Stop `vesta-net-watch.timer`. Once you confirm the old `vesta-net.service` is exclusive to this Vesta installation, disable, stop and remove that legacy unit. Preserve the identity files and API keys under `/etc/vesta-net/`.
3. Under `/etc/systemd/system/`, remove the old `vesta-net-watch.service.d/transport.conf` and `vesta-net-watch.timer.d/transport.conf`. Remove custom service environment overrides pointing to the old local gateway. The old `/usr/local/lib/vesta-transport.py` script is no longer used.
4. Install the updated application, login script, units and timer. Run the commands in section 3. Verify that `systemctl cat vesta-net-watch.service` selects `/opt/vesta-cloud/net_watch.py`.
5. Restart the enabled `vesta-account`, `vesta-cloud`, `vesta-mind` and `vesta-echo` services. Update and restart Windows workers if present. Repeat the checks in section 5.
