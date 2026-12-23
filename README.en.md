# Vesta · Family Agent

[简体中文](README.md)　|　**English**

A self-hosted family agent. Start a request on your phone, then open the dashboard on your computer to see what the agent checked, which steps ran, and which decisions still need you.

> **Try a task like this**
>
> Compare two options for storing our family photos. Ask me for the missing details first. Estimate three years of costs for each option, keep the calculations in the task history, and tell me when each option makes sense.

The dialogue agent can ask how many drives you need and how long they will run each day. The supervisor can assign public research and calculations to different agents, then request a review if needed. You can keep chatting or come back later to inspect the results.

[Quick start](#start) · [Models](#models) · [Failover](#routing) · [Commands](#commands) · [Deployment](deploy/README.en.md) · [Security](#privacy)

## What works today

| Goal | How Vesta handles it |
| --- | --- |
| Ask a question away from home | An iPhone Shortcut sends dictated text to the HTTPS gateway. Web administrators can also chat directly. |
| Leave a task running | SQLite stores goals, assignments, progress and tool receipts. The supervisor reviews background work and decides when to report. |
| Recall a decision | Vesta combines recent turns, a rolling summary and on-demand retrieval. The supervisor can select which records each member receives. |
| Run an experiment | Use a restricted Python environment on the server or delegate computation to an online Windows Docker worker. |
| Follow the work | The Chinese dashboard shows the supervisor, active agents, projects and history. Public status, observer access and administrator sessions are separate. |
| Diagnose a problem | Administrators can inspect routes, resources and usage. General host commands require a one-time approval on the Windows desktop. |

**Project status**　This is an experimental, multi-service project for developers. The repository covers agent orchestration and tools. Appliance drivers, camera perception, vehicle control and a standalone mobile app are outside the current release.

<a id="start"></a>
## Quick start

Use Linux with Python 3.10+ and Node.js 18+ for the web test. The suite uses temporary databases and simulated responses. It requires no provider credentials or household data.

```sh
git clone https://github.com/ysys12138/vesta-family-agent.git
cd vesta-family-agent
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -B tools/check.py
node tests/test_wait.js
```

Two additional loopback integration tests run when `vesta-codex` is on PATH. They are skipped when the CLI is missing. After testing, follow the [deployment guide](deploy/README.en.md) to create fresh credentials, configure the services and enable the dashboard.

Upgrading an existing installation? Read the [migration notes](deploy/README.en.md#upgrade) first. The host now connects directly to the model services.

<a id="models"></a>
## Model integrations

These are the four model IDs configured in the repository. Availability depends on your account, API permissions and CLI version. The table describes Vesta's routing choices. Verify access with your own credentials before deploying.

| Provider | Model ID | Role in Vesta | Selection |
| --- | --- | --- | --- |
| OpenAI | `gpt-6.3-astra` | Default supervisor model and initial model for dialogue, execution, research and review. Account-based web search also uses it. | Default or `主模型设为gpt-6.3-astra` |
| OpenAI | `gpt-6.2-sol` | Optional supervisor model. Can also be assigned to one member or one task. | `主模型设为gpt-6.2-sol` |
| OpenAI | `gpt-6.1-terra` | Optional supervisor model with the same per-member and per-task controls. | `主模型设为gpt-6.1-terra` |
| Alibaba Cloud Model Studio · DeepSeek | `deepseek-v4.1-flash-1214` | Network fallback using the Beijing compatibility endpoint. Reasoning effort is fixed at `max`. | Automatic when a backup key is configured and the primary route fails |

### Model, account and compute placement

- **Model selection** determines which model handles reasoning. Changing the supervisor model also affects subsequent rolling summaries. Existing members keep their own settings. Select Sol and Terra explicitly. Vesta never cycles through them automatically.
- **Authentication** determines which credentials a request uses. OpenAI models can run through a ChatGPT-authenticated Codex app-server session or the OpenAI Responses API. API requests may be billed separately. The backup uses its own Model Studio key.
- **Compute placement** determines where a script runs. A Codex session hosted on Windows still uses provider-hosted model inference. Select `compute(node="pc")` separately to run a computation on the PC.
- **Reasoning effort** accepts `light`, `medium`, `high`, `xhigh` and `max`. Vesta maps `light` to the wire value `low`. The supervisor adjusts effort automatically by default. Members can have individual settings. A higher effort alone does not move a task to Windows.

### Endpoints and configuration

| Route | Endpoint or process | Credentials |
| --- | --- | --- |
| Server Codex account | [Isolated account worker](account/account_worker.py) | Log in separately on the server |
| Windows Codex account | [Desktop account worker](windows/account/pc_login.py) | Session stays on the PC |
| OpenAI API | `https://api.openai.com/v1/responses` | `/etc/vesta-net/api` |
| Alibaba Cloud Model Studio | `https://dashscope.aliyuncs.com/compatible-mode/v1/responses` | `/etc/vesta-net/aliyun` |

The API bridge configures a 1,050,000-token context window for OpenAI and 1,000,000 for DeepSeek. Automatic compaction starts at 90% of the configured window. Check these settings against the limits of your actual models. Account sessions use CLI context management. [Memory loading](cloud/layered.py) has its own budget.

When changing the model list, check the validators for the [server](cloud/engines.py), [account worker](account/engines.py) and [Windows](windows/account/engines.py), along with the [API bridge](cloud/codex_bridge.py), [dialogue worker](cloud/worker.py) and dashboard labels.

<a id="routing"></a>
## Connectivity and failover

```mermaid
flowchart TD
    A[New request] --> B{Primary reachable or no backup key?}
    B -->|No| D[Model Studio DeepSeek]
    B -->|Yes| C{PC resources needed and available?}
    C -->|Yes| P[Windows Codex account]
    C -->|No| H[Server Codex account]
    P -->|Safe to reassign| H
    H -->|Account unavailable or limited| O[OpenAI API]
```

1. **Check the primary API.** About every 15 seconds, `vesta-net-watch.timer` triggers an unauthenticated HTTPS GET to `api.openai.com/v1/models`. The probe carries no conversation and requests no generation. A failed probe gets one retry.
2. **Interpret the response.** HTTP 200, 401 and 429 indicate connectivity. An unauthenticated request commonly returns 401. Two consecutive failures, including DNS or TLS errors, timeouts, 403 or server errors, mark the primary route unavailable. An authentication error or rate limit on a single model request does not by itself switch providers.
3. **Switch and recover.** With a nonempty Model Studio key, subsequent requests use DeepSeek while the primary route is down. New sessions return to the primary route after recovery. If the health record is absent or older than 45 seconds, workers probe directly and briefly cache their result.
4. **Avoid repeating actions.** Vesta does not blindly replay work after a tool has run or a connection has dropped with an unknown outcome. The backup does not provide OpenAI web search. Raw audio support may also differ.

A server with no internet connectivity can lose both routes. Before enabling fallback, decide whether requests and their context may be sent to the second provider.

<a id="commands"></a>
## Commands to try

The built-in command parser uses Chinese. Copy these strings exactly into the administrator chat.

| Command | Result |
| --- | --- |
| `查看线路` | Check account, API and desktop connectivity |
| `模型列表` | Inspect the supervisor model and reasoning settings |
| `主推理设为high` / `主推理设为自动` | Set a fixed effort or restore automatic selection |
| `智能体列表` | List team members and their settings |
| `任务列表` / `任务进度3` / `任务结果3` | Find a task and inspect its progress or result. Replace 3 with the task ID. |
| `主机诊断` / `查看用量` | Read host diagnostics or recent usage samples as an administrator. Samples are not billing records. |
| `重新检测网络` | Trigger an administrator network check. Use `查看线路` shortly afterwards. |

## Code map

| Area | Entry points |
| --- | --- |
| Phone, web and authentication | [gateway](gateway/gateway.py) · [webadmin](gateway/webadmin.py) |
| Supervisor, delegation and jobs | [mind](cloud/mind.py) · [supervision](cloud/supervision.py) · [fleet](cloud/fleet.py) · [background](cloud/background.py) |
| Memory and retrieval | [layered](cloud/layered.py) · [recall](cloud/recall.py) |
| Connectivity, routing, caching and recovery | [net_watch](cloud/net_watch.py) · [route](cloud/vesta_mod_route.py) · [cache](cloud/vesta_mod_cache.py) · [recovery](cloud/vesta_mod_recovery.py) |
| Dashboard and runtime state | [web](web/) · [observatory](cloud/observatory.py) |
| Tests and service templates | [tests](tests/) · [deploy](deploy/) |

<a id="privacy"></a>
## Data and permissions

The distribution excludes live credentials, login sessions, chat history, user databases and third-party binaries. A running instance stores tasks and conversation history. Before enabling automatic publishing, review who can change the web interface, backend source and credentials. See the [security notes in Chinese](SECURITY.md).

[MIT license](LICENSE) · Third-party models, CLIs and services have their own terms.
