from flask import Flask, request, jsonify, render_template, Response, stream_with_context
import ollama, hashlib, sqlite3, json, uuid

app = Flask(__name__)

DB_FILE = "chats.db"

# ---------- Database Setup ----------
def init_db():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute('''
        CREATE TABLE IF NOT EXISTS chats (
            id TEXT PRIMARY KEY,
            messages TEXT,
            password TEXT
        )
    ''')
    conn.commit()
    conn.close()

def get_chat(chat_id):
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("SELECT messages, password FROM chats WHERE id = ?", (chat_id,))
    row = c.fetchone()
    conn.close()
    if row:
        return {"messages": json.loads(row[0]), "password": row[1]}
    return None

def save_chat(chat_id, messages, password=None):
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("REPLACE INTO chats (id, messages, password) VALUES (?, ?, ?)",
              (chat_id, json.dumps(messages), password))
    conn.commit()
    conn.close()

def delete_chat(chat_id):
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("DELETE FROM chats WHERE id = ?", (chat_id,))
    conn.commit()
    conn.close()

# ---------- Routes ----------

@app.route('/')
@app.route('/chat/<chat_id>')
def index(chat_id=None):
    return render_template('index.html')

@app.route('/api/chat/<chat_id>', methods=['POST'])
def get_chat_api(chat_id):
    data = request.json or {}
    password = data.get("password", "")
    chat = get_chat(chat_id)

    if not chat:
        return jsonify({"error": "Chat not found"}), 404

    if chat["password"] and chat["password"] != hashlib.sha256(password.encode()).hexdigest():
        return jsonify({"error": "Wrong password"}), 403

    return jsonify(chat["messages"])

@app.route('/chat', methods=['POST'])
def chat():
    data = request.json
    user_message = data.get("message")
    session_id = data.get("session_id") or str(uuid.uuid4())
    password = data.get("password", "")
    custom_instructions = data.get("custom_instructions", "")
    dev_instructions = data.get("dev_instructions", "")

    if not user_message:
        return jsonify({"error": "No message provided"}), 400

    # Load existing chat or create new one
    chat = get_chat(session_id)
    if not chat:
        chat = {"messages": [], "password": None}

    history = chat["messages"]

    # Save password if provided
    if password:
        chat["password"] = hashlib.sha256(password.encode()).hexdigest()

    # Build system message
    if dev_instructions:
        system_message = "You are DeepSeek, an AI assistant for developers. Respond concisely and with technical accuracy."
        full_message = f"{dev_instructions}\n\n{user_message}"
    else:
        system_message = "You are Aether AI. Always respond in English unless told otherwise."
        full_message = f"{custom_instructions}\n\n{user_message}"

    messages = [{"role": "system", "content": system_message}] + history + [{"role": "user", "content": full_message}]

    def generate():
        try:
            stream = ollama.chat(model="deepseek-r1:8b", messages=messages, stream=True)
            full_response = ""
            for chunk in stream:
                if "message" in chunk and "content" in chunk["message"]:
                    token = chunk["message"]["content"]
                    full_response += token
                    yield token
            history.append({"role": "user", "content": user_message})
            history.append({"role": "assistant", "content": full_response})
            save_chat(session_id, history, chat["password"])
        except Exception as e:
            yield f"Error: {str(e)}"

    return Response(stream_with_context(generate()), mimetype="text/plain")

# ---------- Dev Tools ----------
@app.route("/api/dev/chats", methods=["GET"])
def list_chats():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("SELECT id, messages, password FROM chats")
    rows = c.fetchall()
    conn.close()

    chats = {
        row[0]: {
            "messages": len(json.loads(row[1])),
            "protected": bool(row[2])
        } for row in rows
    }
    return jsonify(chats)

@app.route("/api/dev/chats/<chat_id>", methods=["DELETE"])
def dev_delete_chat(chat_id):
    delete_chat(chat_id)
    return jsonify({"status": "deleted"})

# ---------- Init ----------
if __name__ == "__main__":
    init_db()
    app.run(debug=True, host="0.0.0.0", port=5000)
