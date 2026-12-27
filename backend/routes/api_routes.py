from flask import Blueprint, request, jsonify, Response, session
from backend.database import get_db
from datetime import datetime
import base64

api_bp = Blueprint("api", __name__, url_prefix="/api")
MAX_STORAGE = 10 * 1024 * 1024


def now():
    return datetime.now().isoformat()


def current_user_id():
    return session.get("user_id")


def require_auth():
    uid = current_user_id()
    if not uid:
        return None, (jsonify({"error": "Authentication required"}), 401)
    return uid, None


def collect_descendants(conn, item_id, uid):
    ids = [item_id]
    stack = [item_id]
    while stack:
        cur = stack.pop()
        rows = conn.execute(
            "SELECT id, type FROM items WHERE parent_id=? AND owner_id=?",
            (cur, uid),
        ).fetchall()
        for r in rows:
            ids.append(r["id"])
            if r["type"] == "folder":
                stack.append(r["id"])
    return ids


# ================= ITEMS =================
@api_bp.route("/items", methods=["GET"])
def list_items():
    uid, err = require_auth()
    if err: return err

    parent = request.args.get("parent", "null")
    conn = get_db()
    if parent in ("null", ""):
        rows = conn.execute(
            "SELECT * FROM items WHERE owner_id=? AND parent_id IS NULL ORDER BY type DESC, name",
            (uid,),
        ).fetchall()
    else:
        # Verify parent folder belongs to this user
        parent_row = conn.execute(
            "SELECT * FROM items WHERE id=? AND owner_id=?",
            (parent, uid),
        ).fetchone()
        if not parent_row:
            conn.close()
            return jsonify([])
        rows = conn.execute(
            "SELECT * FROM items WHERE owner_id=? AND parent_id=? ORDER BY type DESC, name",
            (uid, parent),
        ).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


@api_bp.route("/items/<int:item_id>", methods=["GET"])
def get_item(item_id):
    uid, err = require_auth()
    if err: return err

    conn = get_db()
    row = conn.execute(
        "SELECT * FROM items WHERE id=? AND owner_id=?", (item_id, uid)
    ).fetchone()
    conn.close()
    if not row:
        return jsonify({"error": "Not found"}), 404
    return jsonify(dict(row))


@api_bp.route("/items", methods=["POST"])
def create_item():
    uid, err = require_auth()
    if err: return err

    data = request.get_json() or {}
    name = (data.get("name") or "").strip()
    itype = data.get("type", "file")
    content = data.get("content", "")
    parent_id = data.get("parent_id")

    if not name:
        return jsonify({"error": "Name required"}), 400

    size = len(content.encode("utf-8")) if itype == "file" else 0
    conn = get_db()

    # Verify parent belongs to user
    if parent_id is not None:
        parent = conn.execute(
            "SELECT id FROM items WHERE id=? AND owner_id=?", (parent_id, uid)
        ).fetchone()
        if not parent:
            conn.close()
            return jsonify({"error": "Invalid parent folder"}), 400

    used = conn.execute(
        "SELECT COALESCE(SUM(size),0) FROM items WHERE type='file' AND owner_id=?",
        (uid,),
    ).fetchone()[0]
    if used + size > MAX_STORAGE:
        conn.close()
        return jsonify({"error": "Storage full"}), 400

    cur = conn.execute(
        """INSERT INTO items
           (owner_id,name,type,content,size,parent_id,permissions,created_at,modified_at)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (uid, name, itype, content, size, parent_id, "rwx", now(), now()),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM items WHERE id=?", (cur.lastrowid,)).fetchone()
    conn.close()
    return jsonify(dict(row)), 201


@api_bp.route("/items/<int:item_id>", methods=["PUT"])
def update_item(item_id):
    uid, err = require_auth()
    if err: return err

    data = request.get_json() or {}
    conn = get_db()
    row = conn.execute(
        "SELECT * FROM items WHERE id=? AND owner_id=?", (item_id, uid)
    ).fetchone()
    if not row:
        conn.close()
        return jsonify({"error": "Not found"}), 404

    name = (data.get("name") or row["name"]).strip()
    content = data.get("content", row["content"])
    perms = data.get("permissions", row["permissions"])
    size = len(content.encode("utf-8")) if row["type"] == "file" else 0

    conn.execute(
        """UPDATE items SET name=?, content=?, size=?, permissions=?, modified_at=?
           WHERE id=? AND owner_id=?""",
        (name, content, size, perms, now(), item_id, uid),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
    conn.close()
    return jsonify(dict(row))


@api_bp.route("/items/<int:item_id>", methods=["DELETE"])
def delete_item(item_id):
    uid, err = require_auth()
    if err: return err

    conn = get_db()
    row = conn.execute(
        "SELECT * FROM items WHERE id=? AND owner_id=?", (item_id, uid)
    ).fetchone()
    if not row:
        conn.close()
        return jsonify({"error": "Not found"}), 404

    ids = collect_descendants(conn, item_id, uid)
    placeholders = ",".join("?" for _ in ids)
    rows = conn.execute(
        f"SELECT * FROM items WHERE id IN ({placeholders}) AND owner_id=?", ids + [uid]
    ).fetchall()

    for r in rows:
        conn.execute(
            """INSERT INTO trash
               (owner_id,name,type,content,size,parent_id,permissions,created_at,modified_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (uid, r["name"], r["type"], r["content"], r["size"], r["parent_id"],
             r["permissions"], r["created_at"], r["modified_at"]),
        )

    conn.execute(f"DELETE FROM items WHERE id IN ({placeholders}) AND owner_id=?", ids + [uid])
    conn.commit()
    conn.close()
    return jsonify({"deleted": ids})


# ================= TRASH =================
@api_bp.route("/trash", methods=["GET"])
def get_trash():
    uid, err = require_auth()
    if err: return err

    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM trash WHERE owner_id=? ORDER BY id DESC", (uid,)
    ).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


@api_bp.route("/trash/<int:tid>/restore", methods=["POST"])
def restore(tid):
    uid, err = require_auth()
    if err: return err

    conn = get_db()
    row = conn.execute(
        "SELECT * FROM trash WHERE id=? AND owner_id=?", (tid, uid)
    ).fetchone()
    if not row:
        conn.close()
        return jsonify({"error": "Not found"}), 404

    pid = row["parent_id"]
    if pid is not None and not conn.execute(
        "SELECT id FROM items WHERE id=? AND owner_id=?", (pid, uid)
    ).fetchone():
        pid = None

    conn.execute(
        """INSERT INTO items
           (owner_id,name,type,content,size,parent_id,permissions,created_at,modified_at)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (uid, row["name"], row["type"], row["content"], row["size"], pid,
         row["permissions"], row["created_at"], row["modified_at"]),
    )
    conn.execute("DELETE FROM trash WHERE id=? AND owner_id=?", (tid, uid))
    conn.commit()
    conn.close()
    return jsonify({"restored": True})


@api_bp.route("/trash/<int:tid>", methods=["DELETE"])
def perm_delete(tid):
    uid, err = require_auth()
    if err: return err

    conn = get_db()
    conn.execute("DELETE FROM trash WHERE id=? AND owner_id=?", (tid, uid))
    conn.commit()
    conn.close()
    return jsonify({"deleted": True})


@api_bp.route("/trash/empty", methods=["DELETE"])
def empty_trash():
    uid, err = require_auth()
    if err: return err

    conn = get_db()
    conn.execute("DELETE FROM trash WHERE owner_id=?", (uid,))
    conn.commit()
    conn.close()
    return jsonify({"emptied": True})


# ================= SEARCH =================
@api_bp.route("/search", methods=["GET"])
def search():
    uid, err = require_auth()
    if err: return err

    q = (request.args.get("q") or "").strip().lower()
    if not q:
        return jsonify([])
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM items WHERE owner_id=? AND LOWER(name) LIKE ? ORDER BY type DESC, name",
        (uid, f"%{q}%"),
    ).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


# ================= STATS =================
@api_bp.route("/stats", methods=["GET"])
def stats():
    uid, err = require_auth()
    if err: return err

    conn = get_db()
    files = conn.execute(
        "SELECT COUNT(*) FROM items WHERE type='file' AND owner_id=?", (uid,)
    ).fetchone()[0]
    folders = conn.execute(
        "SELECT COUNT(*) FROM items WHERE type='folder' AND owner_id=?", (uid,)
    ).fetchone()[0]
    used = conn.execute(
        "SELECT COALESCE(SUM(size),0) FROM items WHERE type='file' AND owner_id=?", (uid,)
    ).fetchone()[0]
    trash = conn.execute(
        "SELECT COUNT(*) FROM trash WHERE owner_id=?", (uid,)
    ).fetchone()[0]
    conn.close()
    return jsonify({
        "files": files, "folders": folders,
        "used": used, "max": MAX_STORAGE, "trash": trash,
    })


# ================= RESET (only current user's data) =================
@api_bp.route("/reset", methods=["POST"])
def reset():
    uid, err = require_auth()
    if err: return err

    conn = get_db()
    conn.execute("DELETE FROM items WHERE owner_id=?", (uid,))
    conn.execute("DELETE FROM trash WHERE owner_id=?", (uid,))
    conn.commit()
    conn.close()
    return jsonify({"reset": True})


# ================= UPLOAD =================
@api_bp.route("/upload", methods=["POST"])
def upload_file():
    uid, err = require_auth()
    if err: return err

    if "file" not in request.files:
        return jsonify({"error": "No file selected"}), 400

    f = request.files["file"]
    if not f.filename:
        return jsonify({"error": "Empty filename"}), 400

    raw = f.read()
    size = len(raw)

    conn = get_db()
    used = conn.execute(
        "SELECT COALESCE(SUM(size),0) FROM items WHERE type='file' AND owner_id=?",
        (uid,),
    ).fetchone()[0]
    if used + size > MAX_STORAGE:
        conn.close()
        return jsonify({"error": "Storage full"}), 400

    parent_id = request.form.get("parent_id")
    if parent_id in ("null", "", "None"):
        parent_id = None
    else:
        parent_id = int(parent_id)
        parent = conn.execute(
            "SELECT id FROM items WHERE id=? AND owner_id=?", (parent_id, uid)
        ).fetchone()
        if not parent:
            conn.close()
            return jsonify({"error": "Invalid parent folder"}), 400

    ext = (f.filename.split(".")[-1] or "").lower()
    text_exts = {"txt", "md", "csv", "json", "xml", "py", "js", "html", "css", "log"}

    if ext in text_exts:
        try:
            content = raw.decode("utf-8")
        except UnicodeDecodeError:
            content = "BASE64:" + base64.b64encode(raw).decode("utf-8")
    else:
        content = "BASE64:" + base64.b64encode(raw).decode("utf-8")

    cur = conn.execute(
        """INSERT INTO items
           (owner_id,name,type,content,size,parent_id,permissions,created_at,modified_at)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (uid, f.filename, "file", content, size, parent_id, "rwx", now(), now()),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM items WHERE id=?", (cur.lastrowid,)).fetchone()
    conn.close()
    return jsonify(dict(row)), 201


# ================= RAW / DOWNLOAD =================
@api_bp.route("/items/<int:item_id>/raw", methods=["GET"])
def get_item_raw(item_id):
    uid, err = require_auth()
    if err: return err

    conn = get_db()
    row = conn.execute(
        "SELECT * FROM items WHERE id=? AND owner_id=?", (item_id, uid)
    ).fetchone()
    conn.close()
    if not row or row["type"] != "file":
        return jsonify({"error": "Not found"}), 404

    content = row["content"] or ""
    ext = (row["name"].split(".")[-1] or "txt").lower()

    mime_map = {
        "pdf": "application/pdf", "png": "image/png",
        "jpg": "image/jpeg", "jpeg": "image/jpeg",
        "gif": "image/gif", "webp": "image/webp",
        "svg": "image/svg+xml", "txt": "text/plain",
        "md": "text/plain", "csv": "text/csv",
        "json": "application/json", "xml": "application/xml",
        "html": "text/html", "js": "text/javascript", "css": "text/css",
    }
    mime = mime_map.get(ext, "application/octet-stream")

    if content.startswith("BASE64:"):
        try:
            data = base64.b64decode(content[len("BASE64:"):])
        except Exception:
            data = content.encode("utf-8")
    else:
        data = content.encode("utf-8")

    return Response(
        data, mimetype=mime,
        headers={"Content-Disposition": f'inline; filename="{row["name"]}"'}
    )