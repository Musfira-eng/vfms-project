from flask import Blueprint, render_template, session, redirect, url_for

main_bp = Blueprint("main", __name__)


def login_required(f):
    from functools import wraps

    @wraps(f)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("main.login_page"))
        return f(*args, **kwargs)
    return wrapper


# ================= WELCOME (Landing Page) =================
@main_bp.route("/")
def welcome():
    if "user_id" in session:
        return redirect(url_for("main.dashboard"))
    return render_template("welcome.html")


# ================= AUTH PAGES =================
@main_bp.route("/login")
def login_page():
    if "user_id" in session:
        return redirect(url_for("main.dashboard"))
    return render_template("login.html")


@main_bp.route("/signup")
def signup_page():
    if "user_id" in session:
        return redirect(url_for("main.dashboard"))
    return render_template("signup.html")


# ================= PROTECTED PAGES =================
@main_bp.route("/dashboard")
@login_required
def dashboard():
    return render_template("dashboard.html", active="dashboard")


@main_bp.route("/files")
@login_required
def files():
    return render_template("files.html", active="files")


@main_bp.route("/trash")
@login_required
def trash():
    return render_template("trash.html", active="trash")


@main_bp.route("/settings")
@login_required
def settings():
    return render_template("settings.html", active="settings")


@main_bp.route("/help")
def help_page():
    return render_template("help.html", active="help")