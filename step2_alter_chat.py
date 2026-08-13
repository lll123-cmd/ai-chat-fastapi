import sqlite3
conn = sqlite3.connect("chat history.db")
cur = conn.cursor()
try:
    cur.execute("ALTER TABLE chat_record ADD COLUMN session_id TEXT;")
    print("✅chat_record增加session_id成功")
except Exception as e:
    print("字段已存在，跳过：", e)

conn.commit()
conn.close()
input("按回车关闭窗口")