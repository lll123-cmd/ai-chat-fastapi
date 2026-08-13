import sqlite3
# 注意文件名中间有空格！！
conn = sqlite3.connect("chat history.db")
cur = conn.cursor()

# 创建会话表
cur.execute('''
CREATE TABLE IF NOT EXISTS sessions (
    session_id TEXT PRIMARY KEY,
    ai_summary_title TEXT NULL,
    first_user_query TEXT,
    create_time TEXT
)
''')

conn.commit()
conn.close()
print("✅会话表sessions创建成功")
input("按回车关闭窗口")