from flask import Blueprint, request, jsonify, session
from backend.database import get_db
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime
import re

auth_bp = Blueprint("auth", __name__, url_prefix="/auth")


def now():
    return datetime.now().isoformat()


def is_valid_email(email):
    pattern = r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$"
    return re.match(pattern, email) is not None


@auth_bp.route("/signup", methods=["POST"])
def signup():
    data = request.get_json() or {}
    full_name = (data.get("full_name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""
    confirm = data.get("confirm_password") or ""

    if not full_name or len(full_name) < 3:
        return jsonify({"error": "Full name must be at least 3 characters"}), 400
    if not is_valid_email(email):
        return jsonify({"error": "Please enter a valid email address"}), 400
    if not username or len(username) < 3 or not re.match(r"^[a-zA-Z0-9_]+$", username):
        return jsonify({"error": "Username must be 3+ chars (letters, numbers, _)"}), 400
    if len(password) < 6:
        return jsonify({"error": "Password must be at least 6 characters"}), 400
    if password != confirm:
        return jsonify({"error": "Passwords do not match"}), 400

    conn = get_db()
    existing = conn.execute(
        "SELECT id FROM users WHERE email=? OR username=?", (email, username)
    ).fetchone()
    if existing:
        conn.close()
        return jsonify({"error": "Email or username already registered"}), 409

    pw_hash = generate_password_hash(password)
    cur = conn.execute(
        "INSERT INTO users (full_name, email, username, password_hash, created_at) VALUES (?,?,?,?,?)",
        (full_name, email, username, pw_hash, now()),
    )
    conn.commit()
    user_id = cur.lastrowid
    conn.close()

    session["user_id"] = user_id
    session["username"] = username
    session["full_name"] = full_name
    return jsonify({"message": "Account created successfully", "user_id": user_id}), 201


@auth_bp.route("/login", methods=["POST"])
def login():
    data = request.get_json() or {}
    identifier = (data.get("identifier") or "").strip()
    password = data.get("password") or ""

    if not identifier or not password:
        return jsonify({"error": "Email/username and password required"}), 400

    conn = get_db()
    user = conn.execute(
        "SELECT * FROM users WHERE email=? OR username=?",
        (identifier.lower(), identifier),
    ).fetchone()
    conn.close()

    if not user or not check_password_hash(user["password_hash"], password):
        return jsonify({"error": "Invalid email/username or password"}), 401

    session["user_id"] = user["id"]
    session["username"] = user["username"]
    session["full_name"] = user["full_name"]
    return jsonify({"message": "Logged in successfully", "user_id": user["id"]})


@auth_bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify({"message": "Logged out"})


@auth_bp.route("/me", methods=["GET"])
def me():
    if "user_id" not in session:
        return jsonify({"error": "Not authenticated"}), 401
    conn = get_db()
    user = conn.execute("SELECT id, full_name, email, username, created_at FROM users WHERE id=?", (session["user_id"],)).fetchone()
    conn.close()
    if not user:
        return jsonify({"error": "User not found"}), 404
    return jsonify(dict(user))


@auth_bp.route("/profile", methods=["PUT"])
def update_profile():
    if "user_id" not in session:
        return jsonify({"error": "Not authenticated"}), 401

    data = request.get_json() or {}
    full_name = (data.get("full_name") or "").strip()
    username = (data.get("username") or "").strip()
    email = (data.get("email") or "").strip().lower()

    if not full_name or len(full_name) < 3:
        return jsonify({"error": "Full name must be at least 3 characters"}), 400
    if not is_valid_email(email):
        return jsonify({"error": "Please enter a valid email address"}), 400
    if not username or len(username) < 3:
        return jsonify({"error": "Username must be at least 3 characters"}), 400

    uid = session["user_id"]
    conn = get_db()
    conflict = conn.execute(
        "SELECT id FROM users WHERE (email=? OR username=?) AND id!=?",
        (email, username, uid),
    ).fetchone()
    if conflict:
        conn.close()
        return jsonify({"error": "Email or username already taken"}), 409

    conn.execute(
        "UPDATE users SET full_name=?, username=?, email=? WHERE id=?",
        (full_name, username, email, uid),
    )
    conn.commit()
    conn.close()

    session["full_name"] = full_name
    session["username"] = username
    return jsonify({"message": "Profile updated successfully"})


@auth_bp.route("/password", methods=["PUT"])
def change_password():
    if "user_id" not in session:
        return jsonify({"error": "Not authenticated"}), 401

    data = request.get_json() or {}
    current = data.get("current_password") or ""
    new_pw = data.get("new_password") or ""

    if len(new_pw) < 6:
        return jsonify({"error": "New password must be at least 6 characters"}), 400

    conn = get_db()
    user = conn.execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()
    if not user or not check_password_hash(user["password_hash"], current):
        conn.close()
        return jsonify({"error": "Current password is incorrect"}), 401

    conn.execute("UPDATE users SET password_hash=? WHERE id=?", (generate_password_hash(new_pw), session["user_id"]))
    conn.commit()
    conn.close()
    return jsonify({"message": "Password changed successfully"})