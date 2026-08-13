from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from openai import OpenAI
import sqlite3
import time
import asyncio

app = FastAPI()

# ============这里改成你自己硅基流动API密钥============
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
client = OpenAI(
    api_key="sk-slgqtsqfefuqkbcvbiibzgszppcxpyizhdvjfzjgewcsdjjx",
    base_url="https://api.siliconflow.cn/v1"
)

class ChatRequest(BaseModel):
    session_id: str
    user_input: str
    is_first_msg: bool

def init_db():
    conn = sqlite3.connect("chat history.db")
    cur = conn.cursor()
    cur.execute('''
    CREATE TABLE IF NOT EXISTS chat_record (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_text TEXT,
        ai_text TEXT,
        session_id TEXT,
        create_time TEXT
    )
    ''')
    conn.commit()
    conn.close()

init_db()

def save_record(session_id, user_msg, ai_msg):
    conn = sqlite3.connect("chat history.db")
    cur = conn.cursor()
    now_time = time.strftime("%Y-%m-%d %H:%M:%S")
    cur.execute("""
        INSERT INTO chat_record(user_text, ai_text, session_id, create_time)
        VALUES (?,?,?,?)
    """,(user_msg, ai_msg, session_id, now_time))
    conn.commit()
    conn.close()

async def background_make_title(session_id:str, user_text:str, ai_text:str):
    prompt = """
你是对话标题生成器，阅读下面完整对话，输出简短标题。
要求：
1. 5‑15个字，概括整段对话核心主题，不要只看用户第一句
2. 不要标点，不要解释，只输出标题文字
    """
    messages = [
        {"role":"system","content":prompt},
        {"role":"user","content":user_text},
        {"role":"assistant","content":ai_text}
    ]
    try:
        resp = client.chat.completions.create(
            model="Qwen/Qwen2.5-7B-Instruct",
            messages=messages,
            temperature=0.3,
            max_tokens=40
        )
        title = resp.choices[0].message.content.strip()
    except Exception as e:
        print("生成标题出错", e)
        title = user_text
    conn = sqlite3.connect("chat history.db")
    cur = conn.cursor()
    cur.execute('''
    INSERT OR REPLACE INTO sessions(session_id, ai_summary_title, first_user_query, create_time)
    VALUES (?,?,?,?)
    ''',(session_id, title, user_text, time.strftime("%Y-%m-%d %H:%M:%S")))
    conn.commit()
    conn.close()
    print(f"✅会话{session_id}，生成标题：{title}")

@app.post("/chat")
async def chat_api(req: ChatRequest):
    resp = client.chat.completions.create(
        model="Qwen/Qwen2.5-7B-Instruct",
        messages=[{"role":"user","content":req.user_input}],
        temperature=0.7
    )
    ai_answer = resp.choices[0].message.content
    save_record(req.session_id, req.user_input, ai_answer)
    if req.is_first_msg is True:
        asyncio.create_task(background_make_title(req.session_id, req.user_input, ai_answer))
    return {
        "code":200,
        "ai_answer": ai_answer
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)