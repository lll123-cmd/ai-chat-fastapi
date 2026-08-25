import os
import sqlite3
import time

from fastapi import FastAPI, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from openai import OpenAI
from pydantic import BaseModel

# ---------------------------------------------------------------
# 配置
# ---------------------------------------------------------------
# 密钥从环境变量读，绝对不要写死在代码里 —— 写死就会随 git 推上 GitHub 泄露。
#   PowerShell:  $env:SILICONFLOW_API_KEY="sk-你的新密钥"
#   Linux/macOS: export SILICONFLOW_API_KEY=sk-你的新密钥
API_KEY = os.environ.get("SILICONFLOW_API_KEY")
if not API_KEY:
    raise RuntimeError(
        "没有读到环境变量 SILICONFLOW_API_KEY。先设置再启动：\n"
        '  PowerShell:  $env:SILICONFLOW_API_KEY="sk-你的新密钥"\n'
        "  Linux/macOS: export SILICONFLOW_API_KEY=sk-你的新密钥"
    )

BASE_URL = "https://api.siliconflow.cn/v1"
MODEL = "Qwen/Qwen2.5-7B-Instruct"   # 硅基流动的模型名必须带厂商前缀 Qwen/，少了会报 20012
DB = "chat_history.db"               # 文件名不带空格；旧的 "chat history.db" 表结构已过时，弃用
HISTORY_TURNS = 10                   # 每次带多少轮历史发给模型
PORT = int(os.environ.get("PORT", "8000"))   # 8000 被占时：PORT=8010 python main.py
                                            # （注意前端 html 里的地址也要跟着改）
SYSTEM_PROMPT = "你是AI助手，简洁友好地回答问题。"

app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
# timeout：SDK 默认读超时是 600 秒，网络不通时要干等 10 分钟才报错，改成 60 秒快速失败。
# max_retries：默认 2 次，显式写出来提醒一下——一次请求最长可能是 60×3 秒。
client = OpenAI(api_key=API_KEY, base_url=BASE_URL, timeout=60.0, max_retries=2)


class ChatRequest(BaseModel):
    session_id: str
    user_input: str
    is_first_msg: bool


# ---------------------------------------------------------------
# 数据库
# ---------------------------------------------------------------
TABLE_SCHEMA = {
    "chat_record": {"id", "session_id", "user_text", "ai_text", "create_time"},
    "sessions": {"session_id", "ai_summary_title", "first_user_query", "create_time"},
}


def init_db():
    conn = sqlite3.connect(DB)
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS chat_record (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT,
            user_text TEXT,
            ai_text TEXT,
            create_time TEXT
        )
    """)
    # sessions 表也在这里建，不要再依赖手动执行 step1_create_session.py
    cur.execute("""
        CREATE TABLE IF NOT EXISTS sessions (
            session_id TEXT PRIMARY KEY,
            ai_summary_title TEXT,
            first_user_query TEXT,
            create_time TEXT
        )
    """)
    # CREATE TABLE IF NOT EXISTS 只判断"表在不在"，不判断"结构对不对"。
    # 拿到一个旧版本留下的库时，表存在但字段是旧的，上面两句会静默跳过，
    # 一直要等到 INSERT 才报 "no column named user_text"，而且那时错误已经
    # 被 HTTP 500 包成前端的"连接后端失败"，极难排查。这里主动核对一次，
    # 让它在启动的一瞬间就大声失败。
    for table, needed in TABLE_SCHEMA.items():
        cols = {row[1] for row in cur.execute(f"PRAGMA table_info({table})")}
        missing = needed - cols
        if missing:
            conn.close()
            raise RuntimeError(
                f"{DB} 里的 {table} 表是旧结构，缺少字段 {sorted(missing)}。"
                f"删掉 {DB} 让程序重建，或用 ALTER TABLE 补齐。"
            )
    conn.commit()
    conn.close()


init_db()


def save_record(session_id, user_msg, ai_msg):
    conn = sqlite3.connect(DB)
    now_time = time.strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        "INSERT INTO chat_record(session_id, user_text, ai_text, create_time) VALUES (?,?,?,?)",
        (session_id, user_msg, ai_msg, now_time),
    )
    conn.commit()
    conn.close()


def load_history(session_id, limit=HISTORY_TURNS):
    """把这个会话最近 limit 轮对话读回来，拼成 messages —— 不读历史就只有单轮，模型每句都失忆。"""
    conn = sqlite3.connect(DB)
    rows = conn.execute(
        "SELECT user_text, ai_text FROM chat_record WHERE session_id=? ORDER BY id DESC LIMIT ?",
        (session_id, limit),
    ).fetchall()
    conn.close()
    messages = []
    for user_text, ai_text in reversed(rows):   # 倒序取最近 N 条，再翻回时间正序
        messages.append({"role": "user", "content": user_text})
        messages.append({"role": "assistant", "content": ai_text})
    return messages


def save_title(session_id, title, first_query):
    conn = sqlite3.connect(DB)
    conn.execute(
        "INSERT OR REPLACE INTO sessions(session_id, ai_summary_title, first_user_query, create_time)"
        " VALUES (?,?,?,?)",
        (session_id, title, first_query, time.strftime("%Y-%m-%d %H:%M:%S")),
    )
    conn.commit()
    conn.close()


# ---------------------------------------------------------------
# 接口
# ---------------------------------------------------------------
def background_make_title(session_id: str, user_text: str, ai_text: str):
    """普通 def，交给 BackgroundTasks 丢线程池跑；写成 async def 会用同步 SDK 阻塞事件循环。"""
    prompt = (
        "你是对话标题生成器，阅读下面完整对话，输出简短标题。\n"
        "要求：\n"
        "1. 5-15个字，概括整段对话核心主题，不要只看用户第一句\n"
        "2. 不要标点，不要解释，只输出标题文字"
    )
    # 整段对话塞进一条 user 消息。原来拆成 user + assistant 两条，messages 以
    # assistant 结尾，模型认为这一轮已经答完，直接返回空字符串
    # （实测 completion_tokens=0、finish_reason=stop），标题永远是空的。
    conversation = f"用户：{user_text}\n助手：{ai_text}"
    messages = [
        {"role": "system", "content": prompt},
        {"role": "user", "content": conversation},
    ]
    title = ""
    try:
        resp = client.chat.completions.create(
            model=MODEL, messages=messages, temperature=0.3, max_tokens=40
        )
        title = (resp.choices[0].message.content or "").strip()
    except Exception as e:
        print("生成标题出错：", repr(e))
    if not title:            # 模型没给出标题就退回用户第一句，不要写个空标题进库
        title = user_text[:12]
    try:
        save_title(session_id, title, user_text)
        print(f"会话 {session_id} 生成标题：{title}")
    except Exception as e:
        print("标题写库出错：", repr(e))


@app.post("/chat")
def chat_api(req: ChatRequest, bg: BackgroundTasks):
    """普通 def：FastAPI 会自动丢线程池。写成 async def 时，同步的 OpenAI SDK
    会在等模型回复的几秒里阻塞整个事件循环，其他请求全部排队。"""
    messages = (
        [{"role": "system", "content": SYSTEM_PROMPT}]
        + load_history(req.session_id)
        + [{"role": "user", "content": req.user_input}]
    )
    try:
        resp = client.chat.completions.create(model=MODEL, messages=messages, temperature=0.7)
        ai_answer = resp.choices[0].message.content
        save_record(req.session_id, req.user_input, ai_answer)   # 写库也要包进 try
    except Exception as e:
        # 把真实错误回传给前端。原来这里不捕获，异常变成 HTTP 500 的纯文本
        # "Internal Server Error"，前端 res.json() 解析失败落进 catch，
        # 于是不管什么错都显示成"连接后端失败"。
        print("处理 /chat 出错：", repr(e))
        return {"code": 500, "ai_answer": None, "error": f"{type(e).__name__}: {e}"}

    if req.is_first_msg:
        bg.add_task(background_make_title, req.session_id, req.user_input, ai_answer)
    return {"code": 200, "ai_answer": ai_answer, "error": None}


@app.get("/session_title/{session_id}")
def session_title(session_id: str):
    """前端取 AI 生成的标题。原来后端辛苦生成标题写进 sessions 表，前端却从来不读，
    界面上一直用用户第一句的前 12 个字，这个功能等于白做。"""
    conn = sqlite3.connect(DB)
    row = conn.execute(
        "SELECT ai_summary_title FROM sessions WHERE session_id=?", (session_id,)
    ).fetchone()
    conn.close()
    return {"code": 200, "title": row[0] if row else None}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=PORT)
