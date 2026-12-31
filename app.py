
from flask import Flask, render_template_string, request, redirect, url_for, session, jsonify
from flask_socketio import SocketIO, emit, join_room
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime
import sqlite3
import os
from werkzeug.utils import secure_filename
from flask import send_from_directory

app = Flask(__name__)
UPLOAD_FOLDER = "uploads"
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif"}


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER

@app.route("/uploads/<filename>")
def uploaded_file(filename):
    return send_from_directory(app.config["UPLOAD_FOLDER"], filename)
app.config["SECRET_KEY"] = "sahil-chat-change-this-secret"
socketio = SocketIO(app, async_mode="threading")

DATABASE = "sahil_chat.db"


# DATABASE BANANA
def init_db():
    conn = sqlite3.connect(DATABASE)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE COLLATE NOCASE,
            password TEXT NOT NULL
        )
    """)

    columns = [
        column[1]
        for column in conn.execute("PRAGMA table_info(users)").fetchall()
    ]

    if "profile_photo" not in columns:
        conn.execute(
            "ALTER TABLE users ADD COLUMN profile_photo TEXT DEFAULT ''"
        )

    if "last_seen" not in columns:
        conn.execute(
            "ALTER TABLE users ADD COLUMN last_seen TEXT DEFAULT ''"
        )

    conn.execute("""
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sender_id INTEGER,
            receiver_id INTEGER,
            message TEXT,
            time TEXT
        )
    """)

    conn.commit()
    conn.close()


# DATABASE CONNECTION
def get_db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn


# LOGIN AND REGISTER PAGE
AUTH_HTML = """
<!DOCTYPE html>
<html>
<head>
<title>Sahil Chat Login</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
body {
    font-family: Arial;
    background: #e9edef;
    display: flex;
    justify-content: center;
    align-items: center;
    min-height: 100vh;
    margin: 0;
}
.box {
    background: white;
    padding: 30px;
    width: 300px;
    border-radius: 12px;
}
h2 { color: #075e54; }
input, button {
    width: 100%;
    box-sizing: border-box;
    padding: 12px;
    margin: 8px 0;
}
button {
    background: #075e54;
    color: white;
    border: 0;
    cursor: pointer;
}
.error { color: red; }
a { color: #075e54; }
</style>
</head>
<body>
<div class="box">
<h2>Sahil Chat</h2>
<h3>{{ heading }}</h3>

<p class="error">{{ error }}</p>

<form method="POST">
<input name="username" placeholder="Username"
       minlength="3" maxlength="30" required>

<input name="password" type="password"
       placeholder="Password" minlength="8" required>

<button type="submit">{{ heading }}</button>
</form>

{% if mode == "login" %}
<p>Account nahi hai? <a href="/register">Register karo</a></p>
{% else %}
<p>Account hai? <a href="/login">Login karo</a></p>
{% endif %}
</div>
</body>
</html>
"""


# REGISTER
@app.route("/register", methods=["GET", "POST"])
def register():

    if request.method == "POST":

        username = request.form["username"].strip()
        password = request.form["password"]

        if len(username) < 3 or len(password) < 8:
            return render_template_string(
                AUTH_HTML,
                heading="Register",
                mode="register",
                error="Username 3 aur password 8 characters ka hona chahiye."
            )

        conn = get_db()

        try:
            hashed_password = generate_password_hash(password)

            conn.execute(
                "INSERT INTO users (username, password) VALUES (?, ?)",
                (username, hashed_password)
            )

            conn.commit()

            return redirect(url_for("login"))

        except sqlite3.IntegrityError:
            return render_template_string(
                AUTH_HTML,
                heading="Register",
                mode="register",
                error="Ye username pehle se maujood hai."
            )

        finally:
            conn.close()

    return render_template_string(
        AUTH_HTML,
        heading="Register",
        mode="register",
        error=""
    )


# LOGIN
@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        username = request.form["username"].strip()
        password = request.form["password"]

        conn = get_db()

        user = conn.execute(
            "SELECT * FROM users WHERE username = ?",
            (username,)
        ).fetchone()

        conn.close()

        if user and check_password_hash(user["password"], password):

            session.clear()
            session["user_id"] = user["id"]
            session["username"] = user["username"]

            return redirect(url_for("home"))

        return render_template_string(
            AUTH_HTML,
            heading="Login",
            mode="login",
            error="Username ya password galat hai."
        )

    return render_template_string(
        AUTH_HTML,
        heading="Login",
        mode="login",
        error=""
    )


# LOGOUT
@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

# PROFILE PHOTO UPLOAD
@app.route("/upload_photo", methods=["POST"])
def upload_photo():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if "photo" not in request.files:
        return redirect(url_for("home"))

    file = request.files["photo"]

    if file.filename == "":
        return redirect(url_for("home"))

    if file and allowed_file(file.filename):

        filename = secure_filename(file.filename)

        extension = filename.rsplit(".", 1)[1].lower()

        new_filename = str(session["user_id"]) + "." + extension

        file.save(os.path.join(app.config["UPLOAD_FOLDER"], new_filename))

        conn = get_db()

        conn.execute(
            "UPDATE users SET profile_photo = ? WHERE id = ?",
            (new_filename, session["user_id"])
        )

        conn.commit()
        conn.close()

    return redirect(url_for("home"))

# CHAT PHOTO UPLOAD
@app.route("/send_photo", methods=["POST"])
def send_photo():

    if "user_id" not in session:
        return jsonify({"error": "Login required"}), 401

    if "photo" not in request.files:
        return jsonify({"error": "Photo nahi mili"}), 400

    file = request.files["photo"]

    if file.filename == "" or not allowed_file(file.filename):
        return jsonify({"error": "Galat photo file"}), 400

    receiver_id = request.form.get("receiver_id")

    try:
        receiver_id = int(receiver_id)
    except (ValueError, TypeError):
        return jsonify({"error": "Galat user"}), 400

    conn = get_db()

    receiver = conn.execute(
        "SELECT id FROM users WHERE id = ?",
        (receiver_id,)
    ).fetchone()

    conn.close()

    if not receiver or receiver_id == session["user_id"]:
        return jsonify({"error": "User nahi mila"}), 400

    filename = secure_filename(file.filename)

    extension = filename.rsplit(".", 1)[1].lower()

    new_filename = str(session["user_id"]) + "_" + str(datetime.now().timestamp()) + "." + extension

    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    file.save(os.path.join(app.config["UPLOAD_FOLDER"], new_filename))

    time = datetime.now().strftime("%H:%M")
    my_id = session["user_id"]

    photo_message = "PHOTO:" + new_filename

    conn = get_db()

    conn.execute("""
        INSERT INTO messages
        (sender_id, receiver_id, message, time)
        VALUES (?, ?, ?, ?)
    """, (my_id, receiver_id, photo_message, time))

    conn.commit()
    conn.close()

    data = {
        "sender_id": my_id,
        "receiver_id": receiver_id,
        "message": photo_message,
        "time": time
    }

    socketio.emit("message", data, to="user_" + str(my_id))
    socketio.emit("message", data, to="user_" + str(receiver_id))

    return jsonify({"success": True})

# VOICE MESSAGE UPLOAD
@app.route("/send_voice", methods=["POST"])
def send_voice():

    if "user_id" not in session:
        return jsonify({"error": "Login required"}), 401

    if "voice" not in request.files:
        return jsonify({"error": "Voice nahi mili"}), 400

    file = request.files["voice"]

    if file.filename == "":
        return jsonify({"error": "Recording nahi mili"}), 400

    receiver_id = request.form.get("receiver_id")

    try:
        receiver_id = int(receiver_id)
    except (ValueError, TypeError):
        return jsonify({"error": "Galat user"}), 400

    conn = get_db()

    receiver = conn.execute(
        "SELECT id FROM users WHERE id = ?",
        (receiver_id,)
    ).fetchone()

    conn.close()

    if not receiver or receiver_id == session["user_id"]:
        return jsonify({"error": "User nahi mila"}), 400

    filename = str(session["user_id"]) + "_" + str(datetime.now().timestamp()) + ".webm"

    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    file.save(os.path.join(app.config["UPLOAD_FOLDER"], filename))

    time = datetime.now().strftime("%H:%M")
    my_id = session["user_id"]

    voice_message = "VOICE:" + filename

    conn = get_db()

    conn.execute("""
        INSERT INTO messages
        (sender_id, receiver_id, message, time)
        VALUES (?, ?, ?, ?)
    """, (my_id, receiver_id, voice_message, time))

    conn.commit()
    conn.close()

    data = {
        "sender_id": my_id,
        "receiver_id": receiver_id,
        "message": voice_message,
        "time": time
    }

    socketio.emit("message", data, to="user_" + str(my_id))
    socketio.emit("message", data, to="user_" + str(receiver_id))

    return jsonify({"success": True})

# MAIN CHAT PAGE
CHAT_HTML = """
<!DOCTYPE html>
<html>
<head>
<title>Sahil Chat</title>
<meta name="viewport" content="width=device-width, initial-scale=1">

<style>
* { box-sizing: border-box; }

body {
    font-family: Arial;
    margin: 0;
    background: #e9edef;
}

.main-header {
    position: relative;
    background: #ffffff;
    color: #222222;
    height: 65px;
    padding: 0 18px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    border-bottom: 1px solid #eeeeee;
}

.app-name {
    color: #7BCB91;
    font-size: 25px;
    font-weight: bold;
}
.search-box {
    flex: 1;
    max-width: 350px;
    margin: 0 25px;
}

.search-box input {
    width: 100%;
    padding: 10px 15px;
    border: 1px solid #dddddd;
    border-radius: 25px;
    background: #f5f6f6;
    outline: none;
    font-size: 14px;
}

.header-actions {
    display: flex;
    align-items: center;
    gap: 18px;
}

.profile-form {
    background: transparent;
    padding: 0;
    margin: 0;
}

.header-profile {
    width: 45px;
    height: 45px;
    border-radius: 50%;
    object-fit: cover;
    border: 2px solid #7BCB91;
    cursor: pointer;
}

.default-profile {
    font-size: 30px;
}

.menu {
    position: relative;
    cursor: pointer;
}

.menu summary {
    font-size: 28px;
    list-style: none;
    color: #333333;
}

.menu a {
    position: absolute;
    right: 0;
    top: 35px;
    background: white;
    color: #333333;
    padding: 12px 25px;
    text-decoration: none;
    box-shadow: 0 2px 8px #cccccc;
    z-index: 10;
}

.container {
    display: flex;
    height: calc(100vh - 55px);
    width: 100%;
    position: relative;
    overflow: hidden;
}

.users {
    width: 100%;
    height: 100%;
    background: white;
    overflow-y: auto;
    border-right: none;
}

.user {
    padding: 17px;
    border-bottom: 1px solid #ddd;
    cursor: pointer;
}

.user:hover {
    background: #e9edef;
}

.chat {
    display: none;
    flex-direction: column;
    width: 100%;
    height: 100%;
    min-width: 0;
    background: #efeae2;
}

.chat-title {
    background: white;
    padding: 15px;
    font-weight: bold;
}
.chat-title {
    display: flex;
    align-items: center;
    gap: 12px;
    height: 65px;
    padding: 0 15px;
    background: white;
    border-bottom: 1px solid #eeeeee;
}

.chat-title button {
    background: transparent;
    color: #333333;
    font-size: 25px;
    padding: 5px;
}

#chatUsername {
    font-size: 16px;
    font-weight: bold;
}

.chat-title span {
    white-space: nowrap;
}

#messages {
    flex: 1;
    overflow-y: auto;
    padding: 12px;
}

.msg {
    background: white;
    padding: 12px;
    margin: 8px 0;
    border-radius: 10px;
    max-width: 75%;
    overflow-wrap: anywhere;
}

.mine {
    background: #d9fdd3;
    margin-left: auto;
}

small {
    display: block;
    color: #666;
    margin-top: 5px;
}

#form {
    display: flex;
    align-items: center;
    gap: 8px;
    background: #f0f2f5;
    padding: 8px 12px;
    width: 100%;
}

#form input {
    flex: 1;
    min-width: 0;
    border: none;
    outline: none;
    border-radius: 25px;
    background: white;
    padding: 14px 18px;
    font-size: 16px;
}

#form button {
    border: none;
    border-radius: 50%;
    width: 45px;
    height: 45px;
    font-size: 21px;
    padding: 0;
    background: white;
    color: #555;
}

#form #sendBtn {
    background: #7BCB91;
    color: white;
}

input {
    flex: 1;
    min-width: 0;
    padding: 12px;
}

button {
    background: #075e54;
    color: white;
    border: 0;
    padding: 12px;
    cursor: pointer;
}

@media(max-width:600px) {
    header {
        height: 60px;
        padding: 0 10px;
    }

    .users {
        width: 35%;
    }

    .user {
        padding: 12px 5px;
        font-size: 13px;
    }
}
.navigation-tabs {
    display: flex;
    background: #ffffff;
    width: 100%;
    border-bottom: 1px solid #dddddd;
    height: 50px;
}

.nav-tab {
    flex: 1;
    display: flex;
    justify-content: center;
    align-items: center;
    font-size: 14px;
    font-weight: 600;
    color: #777777;
    cursor: pointer;
}

.nav-tab.active {
    color: #7BCB91;
    border-bottom: 3px solid #7BCB91;
}
</style>
</head>

<body>

<header class="main-header">

    <b class="app-name">Sahil Chat</b>
    <div class="search-box">
    <input type="text" id="userSearch" placeholder="Search people...">
</div>

    <div class="header-actions">

        <form action="/upload_photo"
              method="POST"
              enctype="multipart/form-data"
              class="profile-form">

            <label for="profilePhotoInput">
                {% if current_profile_photo %}
                    <img src="/uploads/{{ current_profile_photo }}"
                         class="header-profile">
                {% else %}
                    <div class="header-profile default-profile">👤</div>
                {% endif %}
            </label>

            <input type="file"
                   id="profilePhotoInput"
                   name="photo"
                   accept="image/png,image/jpeg,image/gif"
                   onchange="this.form.submit()"
                   hidden>
        </form>

        <details class="menu">
            <summary>⋮</summary>
            <a href="/logout">Logout</a>
        </details>

    </div>

</header>



<div class="container" id="mainContainer">

    <div class="users">
        <h3 style="padding:10px">Users</h3>
        <div id="users">Loading...</div>
    </div>

    <div class="chat">

        <div class="chat-title" id="chatTitle">

    <button onclick="backToUsers()">←</button>

    <img id="chatProfile" src=""
         style="width:40px;height:40px;border-radius:50%;object-fit:cover;">

    <span id="chatUsername">Select User</span>

    <div style="margin-left:auto;display:flex;gap:20px;">

        <span style="cursor:pointer;">📹</span>
        <span style="cursor:pointer;">📞</span>
        <span style="cursor:pointer;">⋮</span>

    </div>

</div>

        <div id="messages"></div>

        <form id="form">

    <button type="button" id="emojiBtn">😊</button>

    <input id="message"
           placeholder="Message"
           maxlength="500" required>

    <button type="button" id="attachBtn">📎</button>
    <input type="file" id="fileInput" accept="image/*" hidden>

    <button type="submit" id="sendBtn">➤</button>
    <button type="button" id="voiceBtn">🎤</button>

</form>

    </div>

</div>

<script src="https://cdn.socket.io/4.8.1/socket.io.min.js"></script>

<script>

const currentUserId = {{ current_user_id }};
const socket = io();

let activeUserId = null;

let onlineUserIds = [];

socket.on("online_users", function(users) {

    onlineUserIds = users.map(Number);

    console.log("ONLINE USERS RECEIVED:", onlineUserIds);

    loadUsers();

});

document.getElementById("userSearch").addEventListener("input", function() {

    const searchText = this.value.toLowerCase().trim();

    const allUsers = document.querySelectorAll(".user");

    let visibleCount = 0;

    allUsers.forEach(function(user) {

        const userName = user.querySelector(".user-name").textContent.toLowerCase();

        if (userName.includes(searchText)) {
            user.style.display = "flex";
            visibleCount++;
        } else {
            user.style.display = "none";
        }

    });

    let noResults = document.getElementById("noResults");

    if (!noResults) {
        noResults = document.createElement("div");
        noResults.id = "noResults";
        noResults.style.padding = "20px";
        noResults.style.textAlign = "center";
        noResults.style.color = "#777";
        document.getElementById("users").appendChild(noResults);
    }

    noResults.textContent = "No results found";
    noResults.style.display = visibleCount === 0 ? "block" : "none";

});

const chat = document.getElementById("messages");
const messageInput = document.getElementById("message");
// EMOJI BUTTON
document.getElementById("emojiBtn").addEventListener("click", function() {

    const emojis = ["😊", "😂", "❤️", "😍", "👍", "🙏", "😭", "🔥", "🎉", "😘"];

    const emoji = prompt("Emoji number likho (1 se 10): " + emojis.join(" "));

    if (emoji >= 1 && emoji <= 10) {
        messageInput.value += emojis[emoji - 1];
    }

    messageInput.focus();

});
// ATTACHMENT BUTTON
document.getElementById("attachBtn").addEventListener("click", function() {
    document.getElementById("fileInput").click();
});
// PHOTO SELECT KARKE BHEJNA
document.getElementById("fileInput").addEventListener("change", async function() {

    const file = this.files[0];

    if (!file) return;

    if (!activeUserId) {
        alert("Pehle kisi user ko select karo.");
        this.value = "";
        return;
    }

    const formData = new FormData();

    formData.append("photo", file);
    formData.append("receiver_id", activeUserId);

    const response = await fetch("/send_photo", {
        method: "POST",
        body: formData
    });

    const result = await response.json();

    if (result.success) {
        alert("Photo bhej di gayi!");
    } else {
        alert(result.error || "Photo nahi bheji ja saki.");
    }

    this.value = "";

});

// VOICE RECORDING
let mediaRecorder = null;
let audioChunks = [];
let isRecording = false;

document.getElementById("voiceBtn").addEventListener("click", async function() {

    if (!activeUserId) {
        alert("Pehle kisi user ko select karo.");
        return;
    }

    if (!isRecording) {

        try {

            const receiverId = activeUserId;

            const stream = await navigator.mediaDevices.getUserMedia({
                audio: true
            });

            audioChunks = [];

            mediaRecorder = new MediaRecorder(stream);

            mediaRecorder.ondataavailable = function(event) {
                if (event.data.size > 0) {
                    audioChunks.push(event.data);
                }
            };

            mediaRecorder.onstop = async function() {

                const audioBlob = new Blob(audioChunks, {
                    type: "audio/webm"
                });

                const formData = new FormData();

                formData.append("voice", audioBlob, "voice.webm");
                formData.append("receiver_id", receiverId);

                const response = await fetch("/send_voice", {
                    method: "POST",
                    body: formData
                });

                const result = await response.json();

                if (!result.success) {
                    alert(result.error || "Voice nahi bheji ja saki.");
                }

                stream.getTracks().forEach(track => track.stop());
            };

            mediaRecorder.start();

            isRecording = true;
            this.textContent = "⏹️";
            this.style.background = "#ffdddd";

        } catch (error) {

            alert("Microphone permission nahi mili ya recording supported nahi hai: " + error.message);

        }

    } else {

        mediaRecorder.stop();

        isRecording = false;
        this.textContent = "🎤";
        this.style.background = "white";

    }

});

// USERS LOAD KARNA
async function loadUsers() {

    const response = await fetch("/users");
    const users = await response.json();

    const userBox = document.getElementById("users");
    userBox.innerHTML = "";

    users.forEach(user => {

        const div = document.createElement("div");
        div.className = "user";

        div.style.display = "flex";
        div.style.alignItems = "center";
        div.style.gap = "12px";

        // PROFILE PHOTO
        const img = document.createElement("img");

        if (user.profile_photo) {
            img.src = "/uploads/" + user.profile_photo;
        } else {
            img.src = "https://cdn-icons-png.flaticon.com/512/149/149071.png";
        }

        img.style.width = "50px";
        img.style.height = "50px";
        img.style.borderRadius = "50%";
        img.style.objectFit = "cover";

        // NAME AND LAST MESSAGE
        const info = document.createElement("div");

        info.style.flex = "1";
        info.style.minWidth = "0";

        const name = document.createElement("div");
        name.className = "user-name";
        name.textContent = user.username;
        name.style.fontSize = "16px";
        name.style.fontWeight = "bold";

        const preview = document.createElement("div");
        preview.textContent = user.last_message || "No messages yet";
        preview.style.fontSize = "13px";
        preview.style.color = "#777";
        preview.style.whiteSpace = "nowrap";
        preview.style.overflow = "hidden";
        preview.style.textOverflow = "ellipsis";
        preview.style.marginTop = "5px";

        info.append(name, preview);

        // MESSAGE TIME
        const time = document.createElement("small");
        time.textContent = user.last_message_time || "";
        time.style.color = "#777";
        time.style.fontSize = "11px";
        time.style.whiteSpace = "nowrap";

        div.append(img, info, time);

        div.onclick = () => openChat(user.id, user.username, user.profile_photo);

        userBox.appendChild(div);

    });
}


// CHAT KHOLNA
async function openChat(userId, username, profilePhoto) {

    activeUserId = userId;
    document.querySelector(".users").style.display = "none";
    document.querySelector(".chat").style.display = "flex";

    document.getElementById("chatUsername").textContent = username;

    document.getElementById("chatProfile").src =
        profilePhoto ? "/uploads/" + profilePhoto :
        "https://cdn-icons-png.flaticon.com/512/149/149071.png";

    chat.innerHTML = "";

    const response = await fetch("/messages/" + userId);
    const messages = await response.json();

    messages.forEach(showMessage);

}
// CHAT SE WAPAS USER LIST PAR JANA
function backToUsers() {

    activeUserId = null;

    document.querySelector(".chat").style.display = "none";

    document.querySelector(".users").style.display = "block";

}

// MESSAGE SCREEN PAR DIKHANA
function showMessage(data) {

    if (
        data.sender_id !== activeUserId &&
        data.receiver_id !== activeUserId
    ) {
        return;
    }

    const box = document.createElement("div");

    box.className = "msg";

    if (data.sender_id === currentUserId) {
        box.classList.add("mine");
    }

    const message = document.createElement("div");

if (data.message.startsWith("PHOTO:")) {

    const photoName = data.message.substring(6);

    const img = document.createElement("img");

    img.src = "/uploads/" + photoName;
    img.style.maxWidth = "200px";
    img.style.maxHeight = "250px";
    img.style.borderRadius = "10px";
    img.style.cursor = "pointer";

    img.onclick = function() {
        window.open(img.src, "_blank");
    };

    message.appendChild(img);

} else if (data.message.startsWith("VOICE:")) {

    const voiceName = data.message.substring(6);

    const audio = document.createElement("audio");

    audio.controls = true;
    audio.src = "/uploads/" + voiceName;
    audio.style.maxWidth = "230px";

    message.appendChild(audio);

} else {

    message.textContent = data.message;

}

    const time = document.createElement("small");
    time.textContent = data.time;

    box.append(message, time);

    chat.appendChild(box);
    chat.scrollTop = chat.scrollHeight;

}


// MESSAGE RECEIVE KARNA
socket.on("message", function(data) {
    showMessage(data);
});


// MESSAGE SEND KARNA
document.getElementById("form").addEventListener(
    "submit",
    function(e) {

        e.preventDefault();

        const message = messageInput.value.trim();

        if (!activeUserId) {
            alert("Pehle kisi user ko select karo.");
            return;
        }

        if (message) {

            socket.emit("send_message", {
                receiver_id: activeUserId,
                message: message
            });

            messageInput.value = "";

        }

    }
);

loadUsers();

</script>

<div class="navigation-tabs">

    <div class="nav-tab active">Chats</div>
    <div class="nav-tab">Updates</div>
    <div class="nav-tab">Communities</div>
    <div class="nav-tab">Calls</div>

</div>

</body>
</html>
"""


# HOME
@app.route("/")
def home():

    if "user_id" not in session:
        return redirect(url_for("login"))

    conn = get_db()

    user = conn.execute(
        "SELECT profile_photo FROM users WHERE id = ?",
        (session["user_id"],)
    ).fetchone()

    conn.close()

    return render_template_string(
        CHAT_HTML,
        username=session["username"],
        current_user_id=session["user_id"],
        current_profile_photo=user["profile_photo"] if user else ""
    )


# USER LIST
@app.route("/users")
def users():

    if "user_id" not in session:
        return jsonify([]), 401

    conn = get_db()
    my_id = session["user_id"]

    result = conn.execute("""
        SELECT
            u.id,
            u.username,
            u.profile_photo,
            u.last_seen,

            (
                SELECT m.message
                FROM messages m
                WHERE
                    (m.sender_id = ? AND m.receiver_id = u.id)
                    OR
                    (m.sender_id = u.id AND m.receiver_id = ?)
                ORDER BY m.id DESC
                LIMIT 1
            ) AS last_message,

            (
                SELECT m.time
                FROM messages m
                WHERE
                    (m.sender_id = ? AND m.receiver_id = u.id)
                    OR
                    (m.sender_id = u.id AND m.receiver_id = ?)
                ORDER BY m.id DESC
                LIMIT 1
            ) AS last_message_time

        FROM users u
        WHERE u.id != ?
    """, (my_id, my_id, my_id, my_id, my_id)).fetchall()

    conn.close()

    return jsonify([dict(user) for user in result])


# OLD MESSAGES
@app.route("/messages/<int:user_id>")
def get_messages(user_id):

    if "user_id" not in session:
        return jsonify([]), 401

    my_id = session["user_id"]

    conn = get_db()

    result = conn.execute("""
        SELECT sender_id, receiver_id, message, time
        FROM messages
        WHERE (sender_id = ? AND receiver_id = ?)
           OR (sender_id = ? AND receiver_id = ?)
        ORDER BY id
    """, (my_id, user_id, user_id, my_id)).fetchall()

    conn.close()

    return jsonify([dict(row) for row in result])

# ONLINE USERS RECORD
# ONLINE USERS RECORD
online_users = {}

# SOCKET LOGIN CHECK
@socketio.on("connect")
def connect_user(auth=None):
    print("USER CONNECTED:", session.get("user_id"))

    if "user_id" not in session:
        return False

    user_id = session["user_id"]

    join_room("user_" + str(user_id))

    if user_id not in online_users:
        online_users[user_id] = set()

    online_users[user_id].add(request.sid)

    send_online_users()


# ONLINE USERS UPDATE
def send_online_users():
    print("CURRENT ONLINE USERS:", list(online_users.keys()))

    socketio.emit(
        "online_users",
        list(online_users.keys())
    )


# USER OFFLINE
@socketio.on("disconnect")
def disconnect_user():
    print("USER DISCONNECTED:", session.get("user_id"))

    user_id = session.get("user_id")

    if user_id in online_users:

        online_users[user_id].discard(request.sid)

        if not online_users[user_id]:
            del online_users[user_id]
            conn = get_db()

            conn.execute(
                "UPDATE users SET last_seen = ? WHERE id = ?",
                (datetime.now().strftime("%d-%m-%Y %I:%M %p"), user_id)
            )

            conn.commit()
            conn.close()

        send_online_users()

# PRIVATE MESSAGE SEND
@socketio.on("send_message")
def send_message(data):

    if "user_id" not in session:
        return

    my_id = session["user_id"]

    try:
        receiver_id = int(data.get("receiver_id"))
    except (ValueError, TypeError):
        return

    message = str(data.get("message", "")).strip()[:500]

    if not message or receiver_id == my_id:
        return

    conn = get_db()

    receiver = conn.execute(
        "SELECT id FROM users WHERE id = ?",
        (receiver_id,)
    ).fetchone()

    if not receiver:
        conn.close()
        return

    time = datetime.now().strftime("%H:%M")

    conn.execute("""
        INSERT INTO messages
        (sender_id, receiver_id, message, time)
        VALUES (?, ?, ?, ?)
    """, (my_id, receiver_id, message, time))

    conn.commit()
    conn.close()

    data = {
        "sender_id": my_id,
        "receiver_id": receiver_id,
        "message": message,
        "time": time
    }

    # MESSAGE SIRF DONO USERS KO BHEJNA
    socketio.emit(
        "message",
        data,
        to="user_" + str(my_id)
    )

    socketio.emit(
        "message",
        data,
        to="user_" + str(receiver_id)
    )


# APP START
init_db()

if __name__ == "__main__":
    socketio.run(
        app,
        host="0.0.0.0",
        port=5000,
        allow_unsafe_werkzeug=True
    )
