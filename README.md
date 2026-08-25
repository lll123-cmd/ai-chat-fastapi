# AI 问答系统

FastAPI + SQLite + 原生 HTML 的多轮对话小应用，模型走硅基流动（SiliconFlow）。

## 运行

1. 安装依赖：

   ```bash
   pip install -r requirements.txt
   ```

2. **设置密钥环境变量**（不要写进代码，写进代码就会随 git 推上 GitHub 泄露）：

   ```powershell
   # Windows PowerShell
   $env:SILICONFLOW_API_KEY="sk-你的密钥"
   ```

   ```bash
   # Linux / macOS
   export SILICONFLOW_API_KEY=sk-你的密钥
   ```

3. 启动后端（这个窗口不要关，**所有真实报错都打在这里**）：

   ```bash
   python main.py
   ```

4. 浏览器打开 `ai问答系统.html` 即可。

## 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/chat` | 发一条消息，返回 `{code, ai_answer, error}`。出错时 `code=500` 且 `error` 里是真实异常 |
| GET | `/session_title/{session_id}` | 取该会话由 AI 生成的标题 |

## 数据库

自动生成 `chat_history.db`，两张表：

- `chat_record(id, session_id, user_text, ai_text, create_time)` —— 逐条对话，多轮上下文从这里读回
- `sessions(session_id, ai_summary_title, first_user_query, create_time)` —— 每个会话的 AI 标题

启动时会核对表结构。**如果报"表是旧结构"，删掉 `chat_history.db` 让它重建即可。**
`step1_create_session.py` / `step2_alter_chat.py` 是早期的一次性迁移脚本，现在 `init_db()` 已经把两张表都建好，不需要再手动跑。

## 排查

前端气泡里的报错只是转述，**以后端窗口的输出为准**。

### 报 `Address already in use`

8000 端口被别的程序占了。看是谁占的：

```bash
ss -ltnp | grep :8000
```

换个端口启动（**前端 html 里的 `http://127.0.0.1:8000` 也要跟着改**）：

```bash
PORT=8010 python main.py
```

### 报 `APITimeoutError: Request timed out`

多半是本机开了代理（Clash / v2ray 等），把 `api.siliconflow.cn` 也代理走了。
硅基流动是国内服务（解析到阿里云上海），绕道境外代理会慢十几倍甚至超时。
把它加进不代理列表：

```bash
export NO_PROXY="$NO_PROXY,api.siliconflow.cn"    # Linux / macOS
```

```powershell
$env:NO_PROXY="api.siliconflow.cn"                # Windows PowerShell
```

Windows 上用 Clash 的话，也可以在软件的「绕过代理」/ Bypass 列表里加上这个域名。
