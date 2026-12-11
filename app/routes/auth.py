
from urllib.parse import urlparse

from flask import (
    Blueprint,
    render_template,
    request,
    redirect,
    url_for,
    session,
    flash,
)

from sqlalchemy import MetaData, Table, select, insert
from sqlalchemy.exc import SQLAlchemyError, IntegrityError

from werkzeug.security import (
    generate_password_hash,
    check_password_hash,
)

from app.extensions import db


auth_bp = Blueprint("auth", __name__, url_prefix="/auth")


# =========================================================
# DATABASE
# =========================================================

def get_user_table():
    """Membaca struktur tabel tb_user dari database."""
    return Table(
        "tb_user",
        MetaData(),
        autoload_with=db.engine,
    )


# =========================================================
# HELPER AUTENTIKASI
# =========================================================

def safe_next_url(target):
    """
    Memastikan redirect hanya menuju halaman internal.
    Mencegah redirect ke situs eksternal.
    """

    if not target:
        return None

    # Tolak karakter yang berpotensi memanipulasi URL.
    if "\\" in target or "\r" in target or "\n" in target:
        return None

    parsed = urlparse(target)

    if parsed.scheme or parsed.netloc:
        return None

    if not target.startswith("/") or target.startswith("//"):
        return None

    return target


def redirect_by_role(role):
    """Mengarahkan pengguna sesuai role akun."""

    if role == "admin":
        return redirect(url_for("admin.dashboard"))

    return redirect(url_for("store.home"))


# =========================================================
# REGISTRASI
# =========================================================

@auth_bp.route("/register", methods=["GET", "POST"])
def register():

    # Jika sudah login, arahkan sesuai role.
    if session.get("user_id"):
        return redirect_by_role(session.get("user_role"))

    if request.method == "POST":

        nama = request.form.get(
            "nama_user", ""
        ).strip()

        email = request.form.get(
            "email_user", ""
        ).strip().lower()

        password = request.form.get(
            "password_user", ""
        )

        konfirmasi = request.form.get(
            "konfirmasi_password", ""
        )

        # Validasi kolom.
        if not nama or not email or not password or not konfirmasi:
            flash(
                "Semua kolom wajib diisi.",
                "error",
            )
            return render_template("auth/register.html")

        # Validasi panjang nama dan email.
        if len(nama) > 255 or len(email) > 255:
            flash(
                "Nama atau email terlalu panjang.",
                "error",
            )
            return render_template("auth/register.html")

        # Validasi password.
        if len(password) < 8:
            flash(
                "Password minimal 8 karakter.",
                "error",
            )
            return render_template("auth/register.html")

        if password != konfirmasi:
            flash(
                "Konfirmasi password tidak cocok.",
                "error",
            )
            return render_template("auth/register.html")

        try:
            user_table = get_user_table()

            with db.engine.begin() as connection:

                # Periksa apakah email sudah terdaftar.
                existing_user = connection.execute(
                    select(user_table.c.id_user).where(
                        user_table.c.email_user == email
                    )
                ).first()

                if existing_user:
                    flash(
                        "Email sudah terdaftar. Silakan login.",
                        "error",
                    )
                    return render_template("auth/register.html")

                # Registrasi publik hanya membuat akun pelanggan.
                connection.execute(
                    insert(user_table).values(
                        nama_user=nama,
                        email_user=email,
                        password_user=generate_password_hash(password),
                        role_user="pelanggan",
                    )
                )

            flash(
                "Registrasi berhasil. Silakan login.",
                "success",
            )

            return redirect(url_for("auth.login"))

        except IntegrityError:
            flash(
                "Email sudah digunakan. Silakan login.",
                "error",
            )

        except SQLAlchemyError:
            db.session.rollback()

            flash(
                "Registrasi gagal. Periksa koneksi database.",
                "error",
            )

    return render_template("auth/register.html")


# =========================================================
# LOGIN
# =========================================================

@auth_bp.route("/login", methods=["GET", "POST"])
def login():

    # Jika sudah login, jangan tampilkan halaman login lagi.
    if session.get("user_id"):
        return redirect_by_role(session.get("user_role"))

    next_url = safe_next_url(
        request.values.get("next")
    )

    if request.method == "POST":

        email = request.form.get(
            "email_user", ""
        ).strip().lower()

        password = request.form.get(
            "password_user", ""
        )

        if not email or not password:
            flash(
                "Email dan password wajib diisi.",
                "error",
            )

            return render_template(
                "auth/login.html",
                next_url=next_url,
            )

        try:
            user_table = get_user_table()

            with db.engine.connect() as connection:

                user = connection.execute(
                    select(user_table).where(
                        user_table.c.email_user == email
                    )
                ).mappings().first()

            # Verifikasi email dan password.
            if (
                not user
                or not user.get("password_user")
                or not check_password_hash(
                    user["password_user"],
                    password,
                )
            ):
                flash(
                    "Email atau password salah.",
                    "error",
                )

                return render_template(
                    "auth/login.html",
                    next_url=next_url,
                )

            role = (
                user.get("role_user") or ""
            ).strip().lower()

            # Hanya role yang dikenal yang boleh login.
            if role not in ("admin", "pelanggan"):
                flash(
                    "Role akun tidak dikenali.",
                    "error",
                )

                return render_template(
                    "auth/login.html",
                    next_url=next_url,
                )

            # Buat sesi baru setelah login berhasil.
            session.clear()

            session["user_id"] = user["id_user"]
            session["user_name"] = user["nama_user"]
            session["user_role"] = role

            # ADMIN -> DASHBOARD ADMIN
            if role == "admin":

                flash(
                    "Login admin berhasil.",
                    "success",
                )

                return redirect(
                    url_for("admin.dashboard")
                )

            # PELANGGAN -> WEBSITE CENDEKIA STORE
            flash(
                "Berhasil login. Selamat datang di CENDEKIA Store!",
                "success",
            )

            return redirect(
                next_url or url_for("store.home")
            )

        except SQLAlchemyError:
            flash(
                "Login gagal. Periksa koneksi database dan konfigurasi aplikasi.",
                "error",
            )

    return render_template(
        "auth/login.html",
        next_url=next_url,
    )


# =========================================================
# LOGOUT
# =========================================================

@auth_bp.route("/logout", methods=["POST"])
def logout():

    session.clear()

    flash(
        "Kamu berhasil logout.",
        "success",
    )

    return redirect(url_for("store.home"))
