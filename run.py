from flask import Flask
from backend.database import init_db
from backend.routes.main_routes import main_bp
from backend.routes.api_routes import api_bp
from backend.routes.auth_routes import auth_bp

app = Flask(__name__)
app.secret_key = "vfms-secret-key-change-in-production-2026"

app.register_blueprint(main_bp)
app.register_blueprint(api_bp)
app.register_blueprint(auth_bp)

init_db()

if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5000)