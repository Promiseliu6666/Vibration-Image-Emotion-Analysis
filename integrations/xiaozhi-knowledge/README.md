# 自建小智语音工程知识 MCP 接入

面向实体小智设备的语音问答：工程师说话 → 已有自建小智服务的 ASR → LLM 调用本知识工具 → 读取当前已发布的本厂资料 → 原小智 LLM 组织带出处的回答 → 原小智 TTS 播报。

`knowledge_mcp.py` 只检索知识库，不另调大模型、不实现 ASR/TTS，也不更改固件。它不读取主系统登录令牌；本机管理员通过适用范围白名单控制这一服务实例能访问哪些已发布资料。

## 自建 xiaozhi-esp32-server：优先直接使用 stdio

以 2026-12-02 核对的 xinnan-tech/xiaozhi-esp32-server `main` 分支为依据：服务端 MCP 管理器读取 **`main/xiaozhi-server/data/.mcp_server_settings.json`** 的 `mcpServers`，`command`、`args`、`env` 配置启动子进程，随后完成初始化和工具发现。见[官方配置示例](https://github.com/xinnan-tech/xiaozhi-esp32-server/blob/main/main/xiaozhi-server/mcp_server_settings.json)与[服务端 MCP 管理器](https://github.com/xinnan-tech/xiaozhi-esp32-server/blob/main/main/xiaozhi-server/core/providers/tools/server_mcp/mcp_manager.py)。实际安装版本可能不同，接入前核对本机对应文件；本工作区不包含你的自建语音服务源码。

1. 在知识库管理页上传或录入资料，核对文档编号、修订号、适用范围及正文后发布。草稿与停用版不能被小智查询。
2. 确保运行自建小智服务的主机能访问本项目代码，以及**管理页使用的同一份 SQLite 数据库**。不是建立一个名字相同的新数据库，也不是仅复制一次数据库。
3. 将 `selfhost-mcp-settings.example.json` 内的 `binhua-engineering-knowledge` 项合并到已有 `.mcp_server_settings.json` 的 `mcpServers` 下，保留现有其他服务。示例中的 `/opt/binhua` 和 Python 路径是部署占位路径，必须替换为实际绝对路径；Windows 使用服务器 Python 的绝对路径和 `D:/.../knowledge_mcp.py` 形式。
4. 为该实例设置 `KNOWLEDGE_MCP_ALLOWED_SCOPES` 和 `KNOWLEDGE_MCP_DEFAULT_SCOPE`，默认均为“通用”。多个允许范围以英文逗号分隔。工具调用者不能自行扩大范围；默认范围必须在白名单中。
5. 在原语音服务有效配置中使用支持工具调用的 LLM，并设置 `selected_module.Intent: function_call`。单模块通常修改 `data/.config.yaml`；智控台部署应在角色配置中改对应设置。MCP 工具从服务端 MCP 配置自动发现，不要把这两个外部工具当作 Python 插件名随意加入 `Intent.function_call.functions`。这一路径见[官方配置](https://github.com/xinnan-tech/xiaozhi-esp32-server/blob/main/main/xiaozhi-server/config.yaml)和[连接处理器](https://github.com/xinnan-tech/xiaozhi-esp32-server/blob/main/main/xiaozhi-server/core/connection.py)。
6. 将 `role-prompt.example.txt` 的工程问答规则合并到实际设备角色中。它是模型行为指引，**不是强制每轮检索或答案正确性的程序保证**；需在实际语音模型上验收是否调用工具并遵循依据。
7. 按原系统的方式重启语音服务并让设备重连；在工具发现结果中确认出现 `search_engineering_knowledge` 和 `list_engineering_knowledge_scopes`，再用已发布资料中的问题测试语音问答。

直接 stdio 只需要具备 SQLite FTS5 的 Python 3.10+，不需要安装本目录的 WebSocket 依赖，不需要 MCP 接入点 Token，也不需要开放新端口。不要为了此 stdio 接入去升级原语音服务的 websockets；截至核对时其官方环境使用 websockets 14.2。[官方依赖文件](https://github.com/xinnan-tech/xiaozhi-esp32-server/blob/main/main/xiaozhi-server/requirements.txt)

### Docker 与不同主机

容器配置必须使用**容器内路径**，把代码与 `.runtime` 数据库所在目录挂载到自建小智容器可访问的位置；SQLite 的目录必须能创建锁文件及 WAL，不要只读挂载主文件。管理后端与 MCP 子进程应位于同一主机并共享本机磁盘目录，不要让多台机器通过网络盘并发打开同一 SQLite。不同主机部署时需要进一步实现带认证的知识检索服务适配，当前 stdio 版本不提供远程数据库同步。

## 工具与权限边界

- `search_engineering_knowledge(question, scope?)`：返回已发布原文片段及文档标题、编号、修订号、适用范围和章节/页码。无匹配时返回 `status=no_evidence`，不编造答案。查询包含多个设备位号时，最终授权结果必须覆盖全部位号，否则同样返回无充分依据。
- `list_engineering_knowledge_scopes()`：仅列出已发布且白名单允许的范围及文档数量。

工具不提供上传、发布、停用、写数据库业务记录、文件读取、计算器或设备控制接口；资料管理仍走主系统权限。一个接入实例的范围对白名单内的调用方共享，不等同于识别某位工程师身份或按声纹分配权限。严格的按人/设备资料权限需在实际语音服务中另做可信身份映射。

仅当工具调用发生时才返回所需片段；若原语音服务使用外部 LLM/TTS，查询及返回片段可能进入该服务。原小智服务自己的日志规则独立于本接入，部署时应核对其日志留存设置。

## 可选：通过现成 MCP WebSocket 接入点连接

自建服务采用上述 stdio 时**无需运行 `connect.py`**。只有需要使用现成 MCP 接入点时，才在单独的 Python 环境安装：

```powershell
python -m pip install -r integrations/xiaozhi-knowledge/requirements.txt
```

在本机设置 `KNOWLEDGE_MCP_ENDPOINT`，或在项目根 `.runtime/knowledge-mcp.json` 保存接入点与范围配置。该目录已被项目 `.gitignore` 忽略。示例只含占位值：

```json
{
  "endpoint": "wss://YOUR_PRIVATE_MCP_ACCESS_POINT",
  "allowed_scopes": ["通用"],
  "default_scope": "通用"
}
```

可选 `database_path` 指定同一数据库；环境变量 `KNOWLEDGE_DB_PATH` 优先。相对路径以本项目根目录解析。配置不接受任意可执行命令或插件配置。

```powershell
# 仅离线校验配置，不访问语音平台
python integrations/xiaozhi-knowledge/connect.py --check
# 确认接入点属于目标语音服务后，在本机启动
python integrations/xiaozhi-knowledge/connect.py
```

`connect.py` 只启动固定的 `knowledge_mcp.py` 子进程；非本机连接必须使用 WSS，系统代理不参与连接。连接断开按2至60秒退避重连，退出时回收子进程，不在日志中输出接入 URL、Token、问题或资料片段。不要把带 Token 的接入点贴到聊天、截图或版本库。

此桥按照 [78 官方示例的 stdio ↔ WebSocket 方式](https://github.com/78/mcp-calculator/blob/main/mcp_pipe.py)逐条传递 JSON-RPC，不套用设备侧 `type:mcp` 封包。该项目未改动现有 `mcp-calculator`，也没有连接真实 MCP 接入点。

## 协议与验证

stdio 服务实现 MCP `2024-11-05` 的 `initialize` → `notifications/initialized` → `tools/list` / `tools/call`，以及 `ping`。UTF-8 单行 JSON-RPC，stdout 只输出协议消息；不声明新版无初始化协议支持。服务器版本协商以实际安装的客户端为准。[MCP 生命周期](https://modelcontextprotocol.io/specification/2024-11-05/basic/lifecycle)、[stdio 传输](https://modelcontextprotocol.io/specification/2024-11-05/basic/transports)、[工具结果与错误](https://modelcontextprotocol.io/specification/2024-11-05/server/tools)

```powershell
python tests/test_knowledge_mcp.py
```

12项测试通过，含真实子进程协议、已发布过滤、来源和修订号、范围越权、过滤/截断后的多设备位号覆盖校验、非法工具/参数、错误脱敏、离线配置校验，以及模拟 WebSocket 与真实知识子进程的双向转发及回收。测试未连接语音平台，未验证实体设备的拾音、模型工具选择与 TTS 播报。
