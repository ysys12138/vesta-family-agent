# Vesta · 维斯塔

**简体中文**　|　[English](README.en.md)

Vesta 是一个可以自托管的家庭智能体。你可以在手机上交代一件事，让它和团队一起做。你还可以告诉它，下次怎样做得更好。

[快速开始](#start) · [接入模型](#models) · [切换逻辑](#routing) · [常用指令](#commands) · [部署说明](deploy/README.md) · [维斯塔日常漫画](#daily)

## 有一天，我们让维斯塔把自己画出来

> 维斯塔，我想一眼看出来你们谁在忙。
>
> 给每个智能体画一颗星吧。谁在思考，谁的星星就开始呼吸。想得越用力，呼吸就越快。
>
> 对了，能不能让我点一下那颗星，看看它到底在忙什么？

![维斯塔的星轨观测站。主智能体居中，对话、执行、研究和复核四位成员各有一条星轨。](docs/images/orbit.png)

**这整个 Web 观测页都由 Vesta 自己生成。** 我们提了几轮意见，它就把跟着鼠标走的动画改成了有节奏的呼吸，又给每位成员画了不同的天体。现在，登录后点一下星轨上的成员，就能打开它的工作记录。

如果明天你觉得星星太花哨，想把整个页面换成一张贴在冰箱上的家庭便签，也可以直接跟它说。授予网页写入权限后，Vesta 能继续维护、升级，甚至重新设计[这个页面](web/)。

<details>
<summary>展开看项目面板，里面的任务正是改进这个页面</summary>

![项目面板示例。星轨绘制已完成，点按成员查看详情的功能正在复核。](docs/images/projects.png)

</details>

*两张截图都来自仓库中的 Web 界面。为保护隐私，截图在本地使用虚构的任务、状态和时间生成。*

### 它怎样学会下次做得更好？

假如你说「以后交接任务，别光说结论，也得告诉对方我们为什么这么选」，Vesta 可以把这个偏好记下来。主智能体还能修改对话成员的交接规则，再翻看下一次交接，检查它有没有把原因一起带上。

这就是 Vesta 目前的**自我学习、自我改进和迭代升级**。记忆保存经验，成员的工作方式可以调整，获授权的界面和部分后台代码也能更新。整个过程无需重新训练基础模型。开启代码写入前，请阅读[权限与隐私](SECURITY.md)。

<a id="daily"></a>
## 维斯塔日常 01 · 主脑取名计划

「主智能体」喊久了，总觉得自己每次开口都在叫人家的职称。

于是有天半夜，我和负责陪我聊天的那位智能体商量，趁主脑不在，给她取个名字。

[![十五格长漫画。粉白色的对话智能体和我从阿特拉斯一路试到万灵之母，最后在《EVA》里找到了莉莉丝。四十分钟的取名讨论被压缩成一句恭喜，主脑只好启动聊天记录补完计划。](docs/images/vesta-daily-01.webp)](docs/images/vesta-daily-01.webp)

**为什么是莉莉丝？** 在[《新世纪福音战士》的故事里](https://en.wikipedia.org/wiki/Angels_%28Neon_Genesis_Evangelion%29#Lilith)，莉莉丝是人类的起源。维斯塔的主脑也能创造新的智能体。这个名字给了她一点神性和母性，叫一声「莉莉」，又像是在喊家里人。

*改编自一次深夜对话，纸条和部分台词为漫画演绎。后来，粉白色的对话智能体也给自己取了个名字，叫「伊芙」。*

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
