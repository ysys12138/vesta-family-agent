# 自托管指南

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
- 单元按绝对路径调用系统 Python。确保系统解释器能导入 `cryptography` 和 `yaml`。仅在开发虚拟环境安装依赖不会改变系统解释器。
- 在 `gateway/show.conf` 中把 `vesta.example.invalid` 替换为自己的站点主机名。Nginx 的 `http` 块需要定义 `limit_req_zone $binary_remote_addr zone=vesta_echo:10m rate=10r/s;`。在对应的 TLS `server` 块内引入 `/opt/vesta-echo/route.conf`。先用 `nginx -t` 检查。

## 3. 模型与网络

应用通过 Codex app-server 工作。将兼容的 CLI 放在 PATH 中，Linux 名称为 `vesta-codex`。参考运行环境使用 CLI 0.179.0。按账号实际可用模型核对各组件的 `engines.py`、`codex_bridge.py`、`worker.py` 和相关测试。模型名与上下文窗口是部署时的设定，不代表所有账号都支持。

- 账号线路使用独立的 `vesta-codex` 用户完成官方设备授权。请勿从个人电脑复制登录缓存。
- API 线路读取 `/etc/vesta-net/api`，备用线路读取 `/etc/vesta-net/aliyun`。若停用备用供应商，同时移除云端与主智能体的 `backup.conf` 引用。保留 API 健康检查时需配置可用的 API 密钥。
- 模板预期本机回环地址上有受限 HTTP 出口。可使用自有出口并相应调整相关单元及登录脚本。内置的可选传输模块需要额外的运行程序和私有网络配置，包括 `config.json` 和 `clash.url`。这些文件均不随源码分发。无需这部分时，移除对应服务依赖与定时器，确保各调用方仍能连接模型服务。
- `VESTA_KEY_ISSUED_AT` 可选，填密钥签发时间的 Unix 秒数，仅用于估算 30 天轮换提醒，不会查询或延长密钥有效期。

## 4. 按需启用

先检查 systemd 的单元和覆盖文件，执行 `systemd-tmpfiles --create`、`systemctl daemon-reload`。核心入口为 `vesta-mind.socket` 和 `vesta-echo.socket`，使用账号时启动 `vesta-account.service`，然后启动 `vesta-mind.service` 和 `vesta-cloud.service`。按需启用计算、诊断、工作区和发布套接字。不要直接启用所有单元。

Windows 计算节点可选。使用 Python 3.11+、Docker Desktop 和 OpenSSH，在 `windows/` 目录运行 `pc_worker.py`。提前准备 `pc_compute.py` 指定的镜像。用环境变量 `VESTA_ORIGIN` 指定 HTTPS 站点，`VESTA_SSH_HOST` 指向已核对指纹的 SSH 配置别名。需要本机 Codex 时，另行登录并运行 `windows/account/pc_login.py`。检查受限的 `vesta-link` 连接命令，避免给工作进程通用 sudo 权限。

## 5. 验收

1. 打开 `/vesta/show/status`，检查网关和主智能体状态。公开接口不应返回对话原文。
2. 在 `/vesta/show` 用自己的网页管理员文件登录，发送「查看线路」。
3. iPhone 快捷指令使用「听写文本」和「获取 URL 内容」，向 `/vesta-api/v1/ask` 发送 POST JSON。字段 `token` 取对应访问码，`text` 取听写结果。
4. 使用普通访问码和管理员访问码分别发送「管理员身份」，核对权限隔离。用管理员发送「查看用量」检查采样。未采样时应显示暂无数据。
5. 开放外部访问前，验证错误凭据被拒绝、主机命令拒绝后未执行、备份能恢复。
