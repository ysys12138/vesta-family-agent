# Vesta · 维斯塔

**一个可自托管的家庭智能体实验项目。** 通过手机快捷指令或网页说出需求，Vesta 可以当场回答，也可以把耗时的工作交给后台，记录每一步的结果。

例如，出门时用手机说「帮我比较两种家庭服务器配置，列出还缺哪些信息」。对话代理可以先澄清需求，主智能体再安排研究和复核。回到电脑前，你可以打开观测页，查看谁在执行、查到了什么、还有什么没完成。

当前版本包含多智能体调度、分层记忆、云端与 Windows 协作、沙箱计算和中文观测页。**家庭设备控制、摄像头感知和车辆控制尚未包含在本仓库中。**

## 一次请求怎么走

```mermaid
flowchart LR
    A[手机快捷指令] --> G[HTTPS 网关]
    B[管理员网页] --> G
    G --> D[对话代理]
    G --> M[主智能体]
    D -->|上报| M
    M <--> H[(SQLite 记忆与任务)]
    M --> T[研究 / 执行 / 复核]
    T --> C[云端计算沙箱]
    T --> P[Windows Docker]
    T -->|执行回执| M
    M -->|答复或任务编号| G
```

- **对话和任务可以分开。** 后台保留目标、轮次和回执。遇到执行状态不明的操作，先核对记录，避免重发。
- **记忆按需要读取。** 最近对话、滚动摘要和历史检索各有预算，主智能体决定给子代理哪些上下文。
- **模型与算力分开选择。** 云端 Codex 账号优先。账号不可用时可以走独立计费的 API，主线路故障时可以切换备用供应商。资源不足时可调度在线的 Windows 节点。
- **观测页分角色。** 公开状态、只读观测和管理员对话使用不同的访问路径。管理员可以查看任务和执行记录。

## 先跑测试

Linux、Python 3.10+ 和 Node.js 18+。测试使用临时数据库和模拟响应，无须填写真实密钥。安装了 `vesta-codex` 时还会运行两个回环接口测试。

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -B tools/check.py
node tests/test_wait.js
```

这是一个**多服务源码发布版**。线上实例的密钥、网络配置、聊天历史、长期记忆、用户数据和二进制依赖均未打包。自托管前请阅读 [部署说明](deploy/README.md) 和 [权限与隐私](SECURITY.md)。

## 从哪里读代码

| 想了解的部分 | 入口 |
| --- | --- |
| 请求鉴权、手机问答、网页会话 | [gateway](gateway/gateway.py) · [webadmin](gateway/webadmin.py) |
| 主智能体如何决策和分工 | [mind](cloud/mind.py) · [supervision](cloud/supervision.py) · [fleet](cloud/fleet.py) |
| 历史检索与滚动摘要 | [layered](cloud/layered.py) · [recall](cloud/recall.py) |
| 模型切换、缓存和异常恢复 | [route](cloud/vesta_mod_route.py) · [cache](cloud/vesta_mod_cache.py) · [recovery](cloud/vesta_mod_recovery.py) |
| 账号会话与计算节点 | [account](account/) · [windows](windows/) |
| 实时观测、成员活动和对话 | [web](web/) · [observatory](cloud/observatory.py) |
| 运行服务与部署模板 | [services](services/) · [deploy](deploy/) |

## 许可

[MIT](LICENSE)。第三方模型、CLI、运行环境及网络服务分别适用各自的许可与服务条款。
