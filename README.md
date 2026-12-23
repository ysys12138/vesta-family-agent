# Vesta · 维斯塔

**简体中文**　|　[English](README.en.md)

一个可以自托管的家庭智能体。用手机交代一件事，回到电脑前，可以查看它查了什么、做了什么、还有哪些问题需要你决定。

> **试试这样说**
>
> 主智能体，帮我比较两种家庭存储方案。先列出还需要我提供的信息，再分别估算三年的费用。把计算过程留在任务记录里，最后只告诉我什么条件下值得选哪一种。

对话代理可以先问清硬盘数量和使用时间。主智能体决定是否拆分任务，让研究成员查公开资料、执行成员跑计算，必要时请另一名成员复核。你可以继续对话，也可以稍后到观测页查看结果。

[快速开始](#start) · [接入模型](#models) · [切换逻辑](#routing) · [常用指令](#commands) · [部署说明](deploy/README.md) · [权限与隐私](SECURITY.md)

## 这个版本能做什么

| 你要做的事 | Vesta 如何处理 |
| --- | --- |
| 在外用手机提问 | iPhone 快捷指令把听写文字通过 HTTPS 发给网关。网页管理员也可以直接对话。 |
| 交给它一个需要时间的任务 | 目标、分工、进度和执行回执写入 SQLite。后台按轮次推进，主智能体决定何时交付结果。 |
| 回忆之前的决定 | 组合近期对话、滚动摘要和按需检索。主智能体可为不同成员选择不同的历史记录。 |
| 做计算或实验 | 云端运行受限 Python 任务，也可将计算交给在线的 Windows Docker 节点。 |
| 看它正在做什么 | 中文观测页展示主智能体、成员活动、项目进度和历史。公开状态、只读观测、管理员会话各有入口。 |
| 自助排查异常 | 管理员可查询线路、资源和用量。涉及主机命令时，Windows 会显示待执行命令并请求单次批准。 |

**项目状态**　这是供开发者自托管的多服务实验项目。当前仓库提供智能体、工具和调度层。家电驱动、摄像头感知、车辆控制和独立手机 App 尚未包含在内。

<a id="start"></a>
## 快速开始

先在 Linux 上验证代码。需要 Python 3.10+，网页测试使用 Node.js 18+。默认测试使用临时数据库和模拟响应，不需要模型密钥或家庭数据。

```sh
git clone https://github.com/ysys12138/vesta-family-agent.git
cd vesta-family-agent
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -B tools/check.py
node tests/test_wait.js
```

如果 PATH 中有 `vesta-codex`，测试会额外验证两个本机回环接口。缺少 CLI 时这两项会跳过。测试通过后，按 [部署说明](deploy/README.md) 创建自己的身份、配置服务并启用网页。

已有实例升级前请先看 [旧版本迁移](deploy/README.md#upgrade)。新版只需要主机能直接访问模型服务。

<a id="models"></a>
## 接入模型

下面是仓库中实际配置的四个模型 ID。可用性取决于部署者的账号、API 权限和 CLI 版本。表中列的是 Vesta 的调用规则，不代表厂商对所有用户的可用性承诺。

| 提供方 | 模型 ID | 在 Vesta 中的用途 | 如何选择 |
| --- | --- | --- | --- |
| OpenAI | `gpt-6.3-astra` | 默认主模型。新建的对话、执行、研究、复核成员默认使用它。账号联网检索也使用它。 | 默认，或发送 `主模型设为gpt-6.3-astra` |
| OpenAI | `gpt-6.2-sol` | 可选主模型，也可只给某个成员或某次任务使用。 | `主模型设为gpt-6.2-sol` |
| OpenAI | `gpt-6.1-terra` | 可选主模型，同样支持按成员或任务指定。 | `主模型设为gpt-6.1-terra` |
| 阿里云百炼 · DeepSeek | `deepseek-v4.1-flash-1214` | 主线路网络异常时的备用模型，使用北京地域兼容接口，推理档位固定为 `max`。 | 配置备用密钥后自动切换 |

### 模型、账号和计算节点分别决定什么

- **模型**决定谁来推理。修改主模型会影响主智能体和后续滚动摘要。已有成员保留自己的模型设置。Sol 和 Terra 不会按表格顺序自动轮换。
- **调用方式**决定使用哪套凭据。OpenAI 模型可以通过已登录 ChatGPT 的 Codex app-server 或 OpenAI Responses API 调用。API 调用可能单独计费。备用模型使用百炼的独立密钥。
- **计算节点**决定脚本在哪里运行。使用 Windows 上的 Codex 登录会话时，模型推理仍由服务商提供。要让脚本在电脑上计算，需要另行选择 `compute(node="pc")`。
- **推理档位**可以设为 `light`、`medium`、`high`、`xhigh` 或 `max`。`light` 会映射成接口的 `low`。主智能体默认按请求调整，成员可以单独配置。提高推理档位不会自动把任务移到电脑上。

### 接口和配置位置

| 线路 | 地址或进程 | 凭据 |
| --- | --- | --- |
| 云端 Codex 账号 | [独立账号进程](account/account_worker.py) | 由部署者在云端单独登录 |
| Windows Codex 账号 | [桌面账号进程](windows/account/pc_login.py) | 保留在电脑上的登录会话 |
| OpenAI API | `https://api.openai.com/v1/responses` | `/etc/vesta-net/api` |
| 阿里云百炼 | `https://dashscope.aliyuncs.com/compatible-mode/v1/responses` | `/etc/vesta-net/aliyun` |

API 路径配置的上下文窗口为 OpenAI 1,050,000、DeepSeek 1,000,000 tokens，自动压缩阈值为对应窗口的 90%。这些是代码配置值，部署前需按实际模型调整。账号模式通过 CLI 管理上下文。记忆加载预算另见 [分层记忆](cloud/layered.py)。

修改模型清单时，同步检查 [云端](cloud/engines.py)、[账号进程](account/engines.py) 和 [Windows](windows/account/engines.py) 的模型校验，以及 [API 桥接](cloud/codex_bridge.py)、[对话工作进程](cloud/worker.py) 和网页状态名称。

<a id="routing"></a>
## 网络检查与故障切换

```mermaid
flowchart TD
    A[新请求] --> B{主线路可达或未配置备用密钥?}
    B -->|否| D[百炼 DeepSeek]
    B -->|是| C{需要本机资源且电脑在线?}
    C -->|是| P[Windows Codex 账号]
    C -->|否| H[云端 Codex 账号]
    P -->|接单失败且可以安全切换| H
    H -->|账号不可用或用量受限| O[OpenAI API]
```

1. **检查主线路。** `vesta-net-watch.timer` 约每 15 秒向 `api.openai.com/v1/models` 发起不带凭据的 HTTPS GET。探测不包含对话，也不调用模型生成。首次失败会再试一次。
2. **识别网络问题。** 200、401 和 429 表示接口可达。匿名探测收到 401 很常见。DNS、TLS、连接超时、403 或服务端错误等连续两次失败时，检查器记录主线路不可用。单次业务请求遇到密钥失效或限流不直接触发跨供应商切换。
3. **切换并恢复。** 配置了非空百炼密钥时，后续新请求改用 DeepSeek。主线路恢复后，新会话自动切回。网络检测记录超过 45 秒或不可用时，工作进程自行探测并短暂缓存结果。
4. **保护已执行的操作。** 如果工具已经执行，或者连接中断导致结果未知，Vesta 不会直接把同一操作重发给另一条线路。备用线路不提供 OpenAI 联网搜索，原声音频支持也可能不同。

如果整台服务器断网，两条线路都可能不可用。启用备用供应商前，请确认你愿意让它处理故障期间的请求及相关上下文。

<a id="commands"></a>
## 部署后可以直接试的指令

| 指令 | 结果 |
| --- | --- |
| `查看线路` | 查看账号、API 和电脑节点状态 |
| `模型列表` | 查看主模型和推理配置 |
| `主推理设为high` / `主推理设为自动` | 固定或恢复自动推理档位 |
| `智能体列表` | 查看团队及成员配置 |
| `任务列表` / `任务进度3` / `任务结果3` | 找到任务并读取进展。把 3 换成实际编号。 |
| `主机诊断` / `查看用量` | 管理员查询资源和近期采样，统计不等同于供应商账单 |
| `重新检测网络` | 管理员主动触发一次网络检查，稍后用 `查看线路` 核对 |

## 从哪里读代码

| 主题 | 入口 |
| --- | --- |
| 手机、网页和身份校验 | [gateway](gateway/gateway.py) · [webadmin](gateway/webadmin.py) |
| 主智能体、成员分工和任务推进 | [mind](cloud/mind.py) · [supervision](cloud/supervision.py) · [fleet](cloud/fleet.py) · [background](cloud/background.py) |
| 记忆和历史检索 | [layered](cloud/layered.py) · [recall](cloud/recall.py) |
| 连通性、路由、缓存和恢复 | [net_watch](cloud/net_watch.py) · [route](cloud/vesta_mod_route.py) · [cache](cloud/vesta_mod_cache.py) · [recovery](cloud/vesta_mod_recovery.py) |
| 观测页和运行状态 | [web](web/) · [observatory](cloud/observatory.py) |
| 回归测试和部署 | [tests](tests/) · [deploy](deploy/) |

## 数据与权限

仓库不含运行中的密钥、登录会话、聊天历史、用户数据库或第三方二进制文件。自托管实例会保存任务和历史记录。开启自动发布前，请特别检查谁能修改网页、后台源码和凭据。详见 [权限与隐私](SECURITY.md)。

[MIT 许可证](LICENSE) · 第三方模型、CLI 和服务适用各自条款。
