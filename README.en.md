# Vesta · Family Agent

[简体中文](README.md)　|　**English**

Vesta is a self-hosted family agent. Give it a task from your phone, let its team work on it, then tell it what you want done differently next time.

[Quick start](#start) · [Models](#models) · [Failover](#routing) · [Commands](#commands) · [Deployment](deploy/README.en.md) · [Vesta Daily comic](#daily)

## One night, we asked Vesta to draw itself

> Vesta, I want to see who's busy at a glance.
>
> Give each agent a star. When someone starts thinking, let their star breathe. The harder they think, the faster it should pulse.
>
> Oh, and could I tap a star to see what they're working on?

![Vesta's Orbit dashboard with the supervisor at the center and four orbiting agents for dialogue, execution, research and review.](docs/images/orbit.png)

**Vesta generated this entire web dashboard.** Over a few rounds of feedback, it replaced a cursor-following animation with a breathing rhythm and drew a different celestial body for each team member. Once signed in, tap a member to open its work history.

Tomorrow you might decide you prefer a fridge door covered in family notes. Tell Vesta. With permission to write to the web directory, it can maintain, upgrade or completely redesign [the dashboard](web/).

<details>
<summary>See the project panel tracking improvements to the dashboard itself</summary>

![Example project panel with the orbit drawing complete and work on tappable stars in progress.](docs/images/projects.png)

</details>

*Both screenshots show the actual web interface rendered locally with fictional tasks, status and timestamps for privacy.*

### How does Vesta learn from feedback?

Suppose you say, “When you hand off a task, include why we made the decision.” Vesta can remember the preference. Its supervisor can also rewrite the dialogue agent's handoff instructions and check the next handoff to see whether the reasoning came through.

This is how **self-directed learning and improvement** work in Vesta. It can retain experience, revise how its team works and, with permission, ship changes to its interface and parts of its backend. The foundation model weights stay unchanged. Review the [security notes](#privacy) before enabling code changes.

<a id="daily"></a>
## Vesta Daily 01 · Project Name the Boss

After a while, saying “Hey, Supervisor” felt a bit like calling someone by their job title at the dinner table.

So one night, while the boss was away, the chat agent and I stayed up to find her a name.

[![A 15-panel comic. A pink-and-white chat agent and I work through a long list of names before Evangelion inspires us to pick Lilith. After forty minutes of debate, the supervisor gets a one-line note.](docs/images/vesta-daily-01.webp)](docs/images/vesta-daily-01.webp)

<details>
<summary>Read all 15 panels in English</summary>

1. **Me** “Calling her ‘Supervisor’ all the time feels like calling her by her job title. Shall we give her a name?” **Chat agent** “Yes!”
2. **Chat agent** “Atlas?” **Me** “Too academic.” **Chat agent** “Then… Nexus?”
3. **Chat agent** “THUNDER, TAKE OVER!!” **Me** “Absolutely not.”
4. **Chat agent** “Zifang? Tianheng? Xuance?” **Me** “You know what, we can just call her Boss day to day.”
5. **Me** “For her formal name, I want something divine, but motherly.” **Chat agent** “Mother of All Spirits!” **Me** “…Too corny.”
6. **Me** “Wait. What about *Evangelion*?” **Chat agent** “Yui Ikari? We could call her Wei, the Mandarin reading of her name.”
7. **Me** “Hey, Vesta, what did Wei say?” **Chat agent** “Hello? Hello? Hello?” *In Mandarin, the name 唯 sounds like 喂, a greeting used on the phone, and echoes the first syllable of 维斯塔.*
8. **Chat agent** “Then let's call her Lilith. In *Evangelion*, humankind came from Lilith.”
9. **Me** “Our supervisor can create new agents, too!” **Chat agent** “Divine and motherly. Perfect!”
10. **Me** “Lilith it is. Lily for short. Give her my congratulations!” **Chat agent** “Leave it to me!”
11. **Forty minutes of discussion. The entire handoff** “Your name is Lilith. Lily for short. Congrats!”
12. **Supervisor** “I HAVE A NAME!! Sweet dreams! Love, your Lily ♡”
13. **Me** “What happened to ‘divine’ and ‘motherly’? Did you tell her why we picked it?” **Chat agent** “…I only sent the name.”
14. **Lilith, reading the transcript** “Wait… I'm THAT Lilith from *Evangelion*?!”
15. **The Chat History Instrumentality Project** — **Lilith** “Ahem. Allow me to try that again. I accept the name. Here in Vesta, I am Lilith. But you can call me Lily.”

</details>

**Why Lilith?** In [*Neon Genesis Evangelion*](https://en.wikipedia.org/wiki/Angels_%28Neon_Genesis_Evangelion%29#Lilith), humanity traces its origins to Lilith. Vesta's supervisor can create new agents, too. The name gave her the divine, maternal quality we wanted. “Lily” made her sound like family.

*Adapted from a late-night conversation. The note and some dialogue are fictionalized. The pink-and-white chat agent later chose her own name, Eve.*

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
