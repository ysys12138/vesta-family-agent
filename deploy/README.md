# 自托管指南

**简体中文**　|　[English](README.en.md)　·　[返回项目首页](../README.md)

本目录提供 systemd、Nginx 和临时目录模板。建议先在独立的 Linux 测试机上试运行。示例针对 x86-64、systemd、Python 3.10 和 Nginx。使用其他发行版时，先检查动态链接器路径、Python 目录和 Nginx 用户。

## 1. 生成自己的身份

在受信任的 Linux 机器上，从仓库根目录运行。目标目录必须尚不存在，且位于仓库外。

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python tools/init_identity.py "$HOME/vesta-private"
```

客户端文件留在受信任设备，服务端文件按需安全传输。脚本不会生成模型 API 密钥，也不会覆盖已有目录。

| 生成的文件 | 用途 |
| --- | --- |
| `server/vesta-voice-auth` | 服务器 `/etc/vesta-voice-auth`，供网关验证普通手机和工作进程 |
| `server/vesta-net/*` | 服务器 `/etc/vesta-net/`，供 systemd 的 `LoadCredential` 使用 |
| `client/web-admin.txt` | 网页管理员登录，私钥在浏览器内签署一次性挑战 |
| `client/iphone-admin.txt` | 管理员快捷指令的 `token`，服务器仅保存校验值 |
| `client/phone.txt` | 普通快捷指令的 `token` |
| `client/pc-token.txt` | Windows 工作进程读取的 `%LOCALAPPDATA%\Vesta\pc-token.txt` |

服务器凭据目录仅限管理员，文件权限使用 `0600`。应用服务通过 systemd 凭据目录读取。不要把客户端文件放到网站目录。

## 2. 核对运行路径

| 仓库路径 | 实例路径 |
| --- | --- |
| `cloud/` | `/opt/vesta-cloud/` |
| `gateway/` | `/opt/vesta-echo/` |
| `web/` | `/var/lib/vesta-public/vesta/` |
| `account/` | `/usr/local/lib/vesta-account/` |
| `services/*.py` | `/usr/local/lib/` |
| `deploy/bin/vesta-account-login` | `/usr/local/bin/vesta-account-login`，仅管理员可执行 |
| `deploy/tmpfiles/*.conf` | `/etc/tmpfiles.d/` |
| `deploy/systemd/` | `/etc/systemd/system/`，保留各服务的覆盖目录 |
| `deploy/vesta.env.example` | 复制为 `/etc/vesta.env`，填写无尾斜杠的 HTTPS 来源 |

- 对照单元创建专用账户和组。`vesta-codex`、`vesta-link`、`vesta-files`、`vesta-observe` 使用独立系统账户。`vesta-run` 是套接字访问组。带 `DynamicUser=yes` 的服务由 systemd 管理。应用代码默认由管理员维护。
- 准备账号主目录 `/var/lib/vesta-codex`、空沙箱根 `/var/lib/vesta-empty`、工作区 `/srv/vesta-work`、发布备份目录 `/var/lib/vesta-releases`。按启用的功能分配最小读写权限。检查 `cloud/vesta-files.deny`，加入本实例特有的禁止路径。
- 单元按绝对路径调用系统 Python。确保系统解释器能导入 `cryptography`。仅在开发虚拟环境安装依赖不会改变系统解释器。
- 在 `gateway/show.conf` 中把 `vesta.example.invalid` 替换为自己的站点主机名。Nginx 的 `http` 块需要定义 `limit_req_zone $binary_remote_addr zone=vesta_echo:10m rate=10r/s;`。在对应的 TLS `server` 块内引入 `/opt/vesta-echo/route.conf`。先用 `nginx -t` 检查。

## 3. 模型与网络

先核对[模型清单、调用方式与推理档位](../README.md#models)。服务器必须能直接访问相应的模型服务。CLI 参考版本为 0.179.0，Linux 模板使用 `/usr/local/bin/vesta-codex`，包括 API 模式所用的 app-server。

- **云端账号**　以管理员身份运行 `/usr/local/bin/vesta-account-login`，为专用的 `vesta-codex` 用户单独完成设备授权。不要从个人电脑复制登录缓存。
- **OpenAI API**　把自己的 API 密钥单独写入 `/etc/vesta-net/api`。默认的云端和主智能体单元都会加载它。`VESTA_KEY_ISSUED_AT` 可填签发时间的 Unix 秒数，仅用于估算 30 天轮换提醒。
- **备用模型**　如需在主线路不可达时自动使用百炼 DeepSeek，单独创建 `/etc/vesta-net/aliyun` 并写入百炼密钥。两个密钥文件均由管理员保管，权限为 `0600`。不启用备用模型时，部署时跳过 `vesta-cloud.service.d/backup.conf` 和 `vesta-mind.service.d/backup.conf`，避免 systemd 加载不存在的凭据。
- **连通性检查**　安装 `net_watch.py` 和配套单元后，以管理员身份执行以下命令。

```sh
systemctl daemon-reload
systemctl enable --now vesta-net-watch.timer
systemctl start vesta-net-watch.service
cat /run/vesta-route/provider
```

`openai` 表示主线路可达。`aliyun` 表示主线路两次检查都失败。这个文件只记录网络判断，无法证明模型授权有效或备用线路可用。实际切换还需要非空的备用密钥。主线路恢复后，新请求会自动切回。详情见[切换逻辑](../README.md#routing)。

## 4. 按需启用

先检查 systemd 的单元和覆盖文件，执行 `systemd-tmpfiles --create`、`systemctl daemon-reload`。核心入口为 `vesta-mind.socket` 和 `vesta-echo.socket`，使用账号时启动 `vesta-account.service`，然后启动 `vesta-mind.service` 和 `vesta-cloud.service`。按需启用计算、诊断、工作区和发布套接字。不要直接启用所有单元。

Windows 计算节点可选。使用 Python 3.11+、Docker Desktop 和 OpenSSH，在 `windows/` 目录运行 `pc_worker.py`。提前准备 `pc_compute.py` 指定的镜像。用环境变量 `VESTA_ORIGIN` 指定 HTTPS 站点，`VESTA_SSH_HOST` 指向已核对指纹的 SSH 配置别名。需要本机 Codex 时，另行登录并运行 `windows/account/pc_login.py`。检查受限的 `vesta-link` 连接命令，避免给工作进程通用 sudo 权限。

## 5. 验收

1. 打开 `/vesta/show/status`，检查网关和主智能体状态。公开接口不应返回对话原文。
2. 在 `/vesta/show` 用自己的网页管理员文件登录，发送「查看线路」。
3. iPhone 快捷指令使用「听写文本」和「获取 URL 内容」，向 `/vesta-api/v1/ask` 发送 POST JSON。字段 `token` 取对应访问码，`text` 取听写结果。
4. 使用普通访问码和管理员访问码分别发送「管理员身份」，核对权限隔离。用管理员发送「查看用量」检查采样。未采样时应显示暂无数据。
5. 开放外部访问前，验证错误凭据被拒绝、主机命令拒绝后未执行、备份能恢复。

<a id="upgrade"></a>
## 从旧版本升级

1. 等当前任务结束，备份实例配置和数据库。先确认服务器能直接访问模型服务。
2. 暂停 `vesta-net-watch.timer`。确认 `vesta-net.service` 只服务于旧版 Vesta 后，停用并移除这个旧单元。保留 `/etc/vesta-net/` 中的身份文件和模型密钥。
3. 在 `/etc/systemd/system/` 下移除旧的 `vesta-net-watch.service.d/transport.conf` 和 `vesta-net-watch.timer.d/transport.conf`。检查自定义服务覆盖文件，去掉指向旧本地出口的环境变量。旧脚本 `/usr/local/lib/vesta-transport.py` 已不再使用。
4. 同步新版应用、登录脚本、单元和定时器。按第 3 节重新加载并检查网络。用 `systemctl cat vesta-net-watch.service` 确认生效的脚本是 `/opt/vesta-cloud/net_watch.py`。
5. 重启已启用的 `vesta-account`、`vesta-cloud`、`vesta-mind` 和 `vesta-echo` 服务。若有 Windows 节点，同步更新并重启其工作进程。按第 5 节重新验收。
