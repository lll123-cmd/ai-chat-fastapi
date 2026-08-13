from openai import OpenAI
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import sqlite3
import time
from pydantic import BaseModel

# ---------------------- 固定配置，不要乱改 ----------------------
app = FastAPI()

# 解决前后端跨域报错
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# =========【重点！这里改你自己的硅基流动API密钥】=========
client = OpenAI(
    api_key="sk-slgqtsqfefuqkbcvbiibzgszppcxpyizhdvjfzjgewcsdjjx",
    base_url="https://api.siliconflow.cn/v1"
)

# 接收前端传来数据的格式模板
class ChatRequest(BaseModel):
    user_input: str

# ---------------------- 持久化数据库（保存聊天记录） ----------------------
def init_db():
    conn = sqlite3.connect("chat history.db")
    cur = conn.cursor()
    cur.execute('''
    CREATE TABLE IF NOT EXISTS chat_record(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        session_id TEXT,
        question TEXT,
        answer TEXT,
        create_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')
    conn.commit()
    conn.close()
# 初始化数据库，程序启动自动执行
init_db()

# 保存对话记录函数
def save_record(user_msg, ai_msg):
    conn = sqlite3.connect("chat_history.db")
    cur = conn.cursor()
    now_time = time.strftime("%Y-%m-%d %H:%M:%S")
    cur.execute("INSERT INTO chat_record(user_text, ai_text, create_time) VALUES (?,?,?)",
                (user_msg, ai_msg, now_time))
    conn.commit()
    conn.close()

# ---------------------- 聊天接口（前端调用这个地址） ----------------------
@app.post("/chat")
async def chat_api(req: ChatRequest):
    # 请求大模型
    resp = client.chat.completions.create(
        model="Qwen2.5-7B-Instruct",
        messages=[
            {"role": "system", "content": "你是AI助手，简洁友好回答问题"},
            {"role": "user", "content": req.user_input}
        ]
    )
    answer = resp.choices[0].message.content
    # 持久化：存入数据库
    save_record(req.user_input, answer)
    return {"result": answer}

# 运行命令：uvicorn main:app --reload
if __name__ == "__main__":
    try:
        print("准备启动服务……")
        import uvicorn
        uvicorn.run(app, host="127.0.0.1", port=8001)
    except Exception as err:
        print("启动出错：", err)
        input("按回车退出")
