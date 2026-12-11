
import os

from flask import Flask

from app.extensions import db


def create_app():
    app = Flask(__name__)

    app.config.from_object("config.Config")

    app.config["SECRET_KEY"] = (
        os.environ.get("SECRET_KEY")
        or app.config.get("SECRET_KEY")
        or "littlejoy-dev-secret-key-ganti-nanti"
    )

    db.init_app(app)

    from app.routes.auth import auth_bp
    app.register_blueprint(auth_bp)

    from app.routes.admin import admin_bp
    app.register_blueprint(admin_bp)

    from app.routes.store import store_bp
    app.register_blueprint(store_bp)

    print("========== TEMPLATE CHECK ==========")
    print("Root path:", app.root_path)
    print("Template folder:", app.template_folder)

    try:
        source, filename, uptodate = app.jinja_loader.get_source(
            app.jinja_env,
            "store/home.html"
        )
        print("Template file:", filename)
        print("Old LittleJoy text exists:", "Hal-hal kecil, kebahagiaan yang besar." in source)
        print("New CENDEKIA banner exists:", "hero-cendekia" in source)
    except Exception as error:
        print("Template check error:", error)

    print("====================================")

    return app
