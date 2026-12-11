import os
import uuid
from pathlib import Path
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation

from flask import (
    Blueprint,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    abort,
    current_app,
    session,
)

from werkzeug.utils import secure_filename
from sqlalchemy import (
    MetaData,
    Table,
    select,
    func,
    insert,
    update,
    delete,
    String,
    cast,
    or_,
)
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db


admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


@admin_bp.before_request
def protect_admin_routes():
    """Melindungi seluruh halaman admin."""
    if not session.get("user_id"):
        flash("Silakan login terlebih dahulu.", "warning")
        return redirect(url_for("auth.login"))

    if session.get("user_role") != "admin":
        abort(403)


# =========================================================
# KONFIGURASI TABEL DATABASE CENDEKIA STORE
# =========================================================

TABLES = {
    "tb_produk": "Produk",
    "tb_kategori": "Kategori",
    "tb_gambar_produk": "Gambar Produk",
    "tb_varian_produk": "Varian Produk",
    "tb_pesanan": "Pesanan",
    "tb_detail_pesanan": "Detail Pesanan",
    "tb_user": "Pengguna",
    "tb_keranjang_belanja": "Keranjang Belanja",
    "tb_wishlist": "Wishlist",
    "tb_ulasan": "Ulasan",
}


# =========================================================
# LABEL KOLOM
# =========================================================

COLUMN_LABELS = {
    "id_kategori": "ID Kategori",
    "nama_kategori": "Nama Kategori",
    "slug_kategori": "Slug Kategori",

    "id_produk": "ID Produk",
    "id_gambar": "ID Gambar",
    "id_varian": "ID Varian",
    "id_user": "ID Pengguna",
    "id_wishlist": "ID Wishlist",
    "id_keranjang_belanja": "ID Keranjang",
    "id_ulasan": "ID Ulasan",
    "id_pesanan": "ID Pesanan",
    "id_detail_pesanan": "ID Detail Pesanan",

    "nama_produk": "Nama Produk",
    "slug_produk": "Slug Produk",
    "harga_produk": "Harga Produk",
    "diskon": "Diskon",
    "deskripsi_produk": "Deskripsi Produk",
    "spesifikasi_produk": "Spesifikasi Produk",
    "sop_pengiriman": "Ketentuan Pengiriman",
    "sop_pengembalian": "Ketentuan Pengembalian",
    "panduan_ukuran": "Panduan Ukuran",
    "views_count": "Jumlah Dilihat",

    "url_gambar": "URL Gambar",
    "ukuran_produk": "Ukuran",
    "warna_produk": "Warna",
    "stok_produk": "Stok",
    "harga_varian": "Harga Varian",

    "nama_user": "Nama Pengguna",
    "email_user": "Email",
    "password_user": "Password",
    "no_telepon": "Nomor Telepon",
    "alamat_user": "Alamat Pengguna",
    "oauth_google_id": "Google Account ID",
    "role_user": "Peran Pengguna",

    "jumlah_keranjang_belanja": "Jumlah Barang",
    "ulasan": "Rating",
    "komentar": "Komentar",
    "foto_ulasan": "Foto Ulasan",

    "kode_pesanan": "Kode Pesanan",
    "tanggal_pesanan": "Tanggal Pesanan",
    "status_pesanan": "Status Pesanan",
    "total_harga": "Total Harga",
    "metode_pembayaran": "Metode Pembayaran",
    "status_pembayaran": "Status Pembayaran",
    "kurir": "Kurir",
    "ongkir": "Ongkos Kirim",
    "no_resi": "Nomor Resi",
    "alamat_pengiriman_snapshot": "Alamat Pengiriman",
    "snap_token": "Token Pembayaran",

    "jumlah_detail_pesanan": "Jumlah Pesanan",
    "harga_satuan": "Harga Satuan",

    "created_at": "Tanggal Dibuat",
    "updated_at": "Terakhir Diperbarui",
    "update_at": "Terakhir Diperbarui",
}


# Kolom yang tidak ditampilkan pada tabel daftar.
HIDDEN_COLUMNS = {
    "password_user",
    "oauth_google_id",
    "snap_token",
}


# Kolom sensitif yang tidak boleh diedit melalui CRUD generik.
# Password harus dikelola melalui proses autentikasi khusus
# agar selalu diproses menggunakan hashing.
PROTECTED_COLUMNS = {
    "password_user",
    "oauth_google_id",
    "snap_token",
}


TEXTAREA_FIELDS = {
    "deskripsi_produk",
    "spesifikasi_produk",
    "sop_pengiriman",
    "sop_pengembalian",
    "panduan_ukuran",
    "alamat_user",
    "alamat_pengiriman_snapshot",
    "komentar",
}


AUTO_FIELDS = {
    "created_at",
    "updated_at",
    "update_at",
}


# Tabel yang tidak boleh dihapus melalui CRUD generik.
DELETE_BLOCKED = {
    "tb_user",
    "tb_pesanan",
}


# =========================================================
# KONFIGURASI UPLOAD GAMBAR
# =========================================================

ALLOWED_IMAGE_EXTENSIONS = {
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
}

MAX_IMAGE_SIZE = 5 * 1024 * 1024  # 5 MB


def save_product_image(file_storage):
    """Simpan gambar produk ke app/static/images/products/."""

    if not file_storage or not file_storage.filename:
        return None

    original_name = secure_filename(file_storage.filename)
    extension = Path(original_name).suffix.lower()

    if extension not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValueError(
            "Format gambar harus JPG, JPEG, PNG, atau WEBP."
        )

    file_storage.stream.seek(0, os.SEEK_END)
    file_size = file_storage.stream.tell()
    file_storage.stream.seek(0)

    if file_size == 0:
        raise ValueError("File gambar kosong.")

    if file_size > MAX_IMAGE_SIZE:
        raise ValueError("Ukuran gambar maksimal 5 MB.")

    filename = f"{uuid.uuid4().hex}{extension}"

    upload_folder = (
        Path(current_app.root_path)
        / "static"
        / "images"
        / "products"
    )

    upload_folder.mkdir(parents=True, exist_ok=True)

    destination = upload_folder / filename
    file_storage.save(destination)

    # Path relatif yang disimpan ke database.
    return f"images/products/{filename}"


def get_product_image_table():
    return get_table("tb_gambar_produk")


def get_product_image(product_id):
    """Ambil satu gambar yang terhubung dengan produk."""

    image_table = get_product_image_table()

    with db.engine.connect() as connection:
        image = connection.execute(
            select(image_table)
            .where(image_table.c.id_produk == product_id)
            .order_by(image_table.c.id_gambar.asc())
            .limit(1)
        ).mappings().first()

    return dict(image) if image else None


def save_product_image_record(connection, product_id, image_path):
    """Simpan atau perbarui gambar produk di database."""

    image_table = get_product_image_table()

    existing = connection.execute(
        select(image_table.c.id_gambar)
        .where(image_table.c.id_produk == product_id)
        .order_by(image_table.c.id_gambar.asc())
        .limit(1)
    ).first()

    if existing:
        connection.execute(
            update(image_table)
            .where(image_table.c.id_gambar == existing[0])
            .values(url_gambar=image_path)
        )
    else:
        connection.execute(
            insert(image_table).values(
                id_produk=product_id,
                url_gambar=image_path,
            )
        )


# =========================================================
# HELPER DATABASE
# =========================================================

def get_table(table_name):
    """Mengambil struktur tabel berdasarkan daftar yang diizinkan."""

    if table_name not in TABLES:
        abort(404)

    return Table(
        table_name,
        MetaData(),
        autoload_with=db.engine,
    )


def get_primary_key(table):
    keys = list(table.primary_key.columns)

    if len(keys) != 1:
        raise ValueError(
            "CRUD generik hanya mendukung satu primary key."
        )

    return keys[0]


def get_column_type(column):
    try:
        return column.type.python_type
    except (AttributeError, NotImplementedError):
        return str


def editable_columns(table, editing=False):
    """
    Mengambil kolom yang boleh digunakan pada form tambah/edit.

    Kolom otomatis dan sensitif tidak boleh diedit melalui
    CRUD generik.
    """

    result = []

    for column in table.columns:

        if column.name in AUTO_FIELDS:
            continue

        if column.name in PROTECTED_COLUMNS:
            continue

        if column.computed is not None:
            continue

        if editing and column.primary_key:
            continue

        if not editing and column.autoincrement is True:
            continue

        result.append(column)

    return result


def get_foreign_options(columns):
    """
    Mengambil pilihan foreign key dari database.
    Label pilihan menggunakan nama kategori, nama produk,
    nama pengguna, atau kode pesanan jika tersedia.
    """

    options = {}

    preferred_labels = [
        "nama_kategori",
        "nama_produk",
        "nama_user",
        "kode_pesanan",
        "ukuran_produk",
        "email_user",
    ]

    for column in columns:

        if not column.foreign_keys:
            continue

        foreign_key = next(iter(column.foreign_keys))
        target_table_name = foreign_key.column.table.name

        if target_table_name not in TABLES:
            continue

        target_table = get_table(target_table_name)
        target_pk = list(target_table.primary_key.columns)[0]

        label_column = next(
            (
                target_table.c[name]
                for name in preferred_labels
                if name in target_table.c
            ),
            target_pk,
        )

        with db.engine.connect() as connection:
            records = connection.execute(
                select(target_pk, label_column)
                .order_by(label_column.asc())
            ).all()

        options[column.name] = [
            {
                "value": str(record[0]),
                "label": str(record[1]),
            }
            for record in records
        ]

    return options


def convert_value(column, raw):
    """Mengubah input form sesuai tipe data kolom database."""

    if raw == "":
        if column.nullable or column.default is not None:
            return None

        raise ValueError(
            f"{COLUMN_LABELS.get(column.name, column.name)} "
            "wajib diisi."
        )

    kind = get_column_type(column)

    if kind is bool:
        return raw.lower() in ("1", "true", "yes", "on")

    if kind is int:
        return int(raw)

    if kind in (float, Decimal):
        try:
            return Decimal(raw)
        except InvalidOperation as exc:
            raise ValueError(
                "Nilai angka tidak valid."
            ) from exc

    if kind is datetime:
        return datetime.fromisoformat(raw)

    if kind is date:
        return date.fromisoformat(raw)

    if kind is time:
        return time.fromisoformat(raw)

    return raw


def collect_form_data(columns):
    """Mengambil dan mengonversi data dari form."""

    values = {}

    for column in columns:
        raw = request.form.get(column.name, "")

        if raw == "" and (
            column.nullable or column.default is not None
        ):
            continue

        values[column.name] = convert_value(column, raw)

    return values


def dashboard_counts():
    """Menghitung jumlah data pada setiap tabel."""

    result = {}

    with db.engine.connect() as connection:

        for table_name, label in TABLES.items():
            table = get_table(table_name)

            total = connection.execute(
                select(func.count()).select_from(table)
            ).scalar_one()

            result[table_name] = {
                "label": label,
                "count": total,
            }

    return result


# =========================================================
# DASHBOARD
# =========================================================

@admin_bp.route("/dashboard")
def dashboard():

    try:
        counts = dashboard_counts()

    except SQLAlchemyError:
        current_app.logger.exception(
            "Gagal mengambil ringkasan dashboard."
        )

        flash(
            "Dashboard gagal membaca database.",
            "danger",
        )

        counts = {
            name: {"label": label, "count": 0}
            for name, label in TABLES.items()
        }

    return render_template(
        "admin/pages/dashboard.html",
        counts=counts,
    )

# =========================================================
# MANAJEMEN PESANAN
# =========================================================

ORDER_STATUSES = {
    "menunggu_pembayaran",
    "diproses",
    "dikirim",
    "selesai",
    "dibatalkan",
}


@admin_bp.route("/pesanan")
def orders_list():
    """Menampilkan seluruh pesanan untuk admin."""

    order_table = get_table("tb_pesanan")
    user_table = get_table("tb_user")

    page = max(request.args.get("page", 1, type=int), 1)
    per_page = 20
    search_query = request.args.get("q", "").strip()

    query = (
        select(
            order_table,
            user_table.c.nama_user.label("nama_pelanggan"),
            user_table.c.email_user.label("email_pelanggan"),
        )
        .select_from(
            order_table.outerjoin(
                user_table,
                order_table.c.id_user == user_table.c.id_user,
            )
        )
    )

    count_query = select(func.count()).select_from(
        order_table.outerjoin(
            user_table,
            order_table.c.id_user == user_table.c.id_user,
        )
    )

    if search_query:
        keyword = f"%{search_query}%"

        condition = or_(
            cast(order_table.c.kode_pesanan, String).ilike(keyword),
            cast(order_table.c.status_pesanan, String).ilike(keyword),
            cast(order_table.c.status_pembayaran, String).ilike(keyword),
            cast(user_table.c.nama_user, String).ilike(keyword),
            cast(user_table.c.email_user, String).ilike(keyword),
        )

        query = query.where(condition)
        count_query = count_query.where(condition)

    with db.engine.connect() as connection:
        total = connection.execute(count_query).scalar_one()

        total_pages = (total + per_page - 1) // per_page

        if total_pages > 0 and page > total_pages:
            page = total_pages

        orders = connection.execute(
            query
            .order_by(order_table.c.id_pesanan.desc())
            .limit(per_page)
            .offset((page - 1) * per_page)
        ).mappings().all()

    return render_template(
        "admin/pages/orders_list.html",
        orders=orders,
        page=page,
        per_page=per_page,
        total=total,
        total_pages=total_pages,
        search_query=search_query,
    )


@admin_bp.route("/pesanan/<int:order_id>")
def order_detail(order_id):
    """Menampilkan detail satu pesanan."""

    order_table = get_table("tb_pesanan")
    user_table = get_table("tb_user")
    detail_table = get_table("tb_detail_pesanan")
    variant_table = get_table("tb_varian_produk")
    product_table = get_table("tb_produk")

    with db.engine.connect() as connection:

        order = connection.execute(
            select(
                order_table,
                user_table.c.nama_user.label("nama_pelanggan"),
                user_table.c.email_user.label("email_pelanggan"),
                user_table.c.no_telepon.label("telepon_pelanggan"),
            )
            .select_from(
                order_table.outerjoin(
                    user_table,
                    order_table.c.id_user == user_table.c.id_user,
                )
            )
            .where(order_table.c.id_pesanan == order_id)
        ).mappings().first()

        if order is None:
            abort(404)

        items = connection.execute(
            select(
                detail_table,
                product_table.c.nama_produk,
                variant_table.c.ukuran_produk,
                variant_table.c.warna_produk,
            )
            .select_from(
                detail_table
                .join(
                    variant_table,
                    detail_table.c.id_varian == variant_table.c.id_varian,
                )
                .join(
                    product_table,
                    variant_table.c.id_produk == product_table.c.id_produk,
                )
            )
            .where(detail_table.c.id_pesanan == order_id)
            .order_by(detail_table.c.id_detail_pesanan.asc())
        ).mappings().all()

    return render_template(
        "admin/pages/order_detail.html",
        order=dict(order),
        items=items,
        order_statuses=ORDER_STATUSES,
    )


@admin_bp.route(
    "/pesanan/<int:order_id>/update",
    methods=["POST"],
)
def order_update(order_id):
    """Memperbarui status dan informasi pengiriman pesanan."""

    order_table = get_table("tb_pesanan")

    status_pesanan = request.form.get(
        "status_pesanan", ""
    ).strip()

    kurir = request.form.get("kurir", "").strip()
    no_resi = request.form.get("no_resi", "").strip()

    if status_pesanan not in ORDER_STATUSES:
        flash("Status pesanan tidak valid.", "danger")
        return redirect(
            url_for("admin.order_detail", order_id=order_id)
        )

    if status_pesanan == "dikirim" and not kurir:
        flash("Nama kurir wajib diisi saat pesanan dikirim.", "warning")
        return redirect(
            url_for("admin.order_detail", order_id=order_id)
        )

    if status_pesanan == "dikirim" and not no_resi:
        flash("Nomor resi wajib diisi saat pesanan dikirim.", "warning")
        return redirect(
            url_for("admin.order_detail", order_id=order_id)
        )

    try:
        with db.engine.begin() as connection:

            existing = connection.execute(
                select(order_table.c.id_pesanan)
                .where(order_table.c.id_pesanan == order_id)
            ).first()

            if existing is None:
                abort(404)

            connection.execute(
                update(order_table)
                .where(order_table.c.id_pesanan == order_id)
                .values(
                    status_pesanan=status_pesanan,
                    kurir=kurir or None,
                    no_resi=no_resi or None,
                )
            )

        flash("Pesanan berhasil diperbarui.", "success")

    except SQLAlchemyError:
        current_app.logger.exception(
            "Gagal memperbarui pesanan %s.", order_id
        )
        flash("Gagal memperbarui data pesanan.", "danger")

    return redirect(
        url_for("admin.order_detail", order_id=order_id)
    )

# =========================================================
# DAFTAR DATA
# =========================================================

@admin_bp.route("/<table_name>")
def table_list(table_name):

    table = get_table(table_name)
    primary_key = get_primary_key(table)

    # Ambil kata kunci pencarian.
    search_query = request.args.get("q", "").strip()

    # Pagination.
    page = max(
        request.args.get("page", 1, type=int),
        1,
    )

    per_page = 20

    # Kolom yang tidak boleh digunakan untuk pencarian.
    excluded_search_columns = (
        HIDDEN_COLUMNS | PROTECTED_COLUMNS
    )

    # Siapkan kondisi pencarian.
    search_conditions = []

    if search_query:

        keyword = f"%{search_query}%"

        for column in table.columns:

            # Hindari pencarian pada kolom sensitif.
            if column.name in excluded_search_columns:
                continue

            # Hindari kolom binary atau tipe yang tidak sesuai.
            if column.type.python_type in (bytes, bytearray):
                continue

            try:
                search_conditions.append(
                    cast(column, String).ilike(keyword)
                )
            except (AttributeError, NotImplementedError):
                continue

    # Query jumlah data sesuai pencarian.
    count_query = select(
        func.count()
    ).select_from(table)

    # Query daftar data sesuai pencarian.
    data_query = select(table)

    if search_conditions:

        filter_condition = or_(*search_conditions)

        count_query = count_query.where(filter_condition)
        data_query = data_query.where(filter_condition)

    with db.engine.connect() as connection:

        # Hitung total hasil pencarian.
        total = connection.execute(
            count_query
        ).scalar_one()

        # Hitung jumlah halaman.
        total_pages = (
            (total + per_page - 1) // per_page
        )

        # Jika halaman melebihi jumlah halaman,
        # arahkan ke halaman terakhir yang tersedia.
        if total_pages > 0 and page > total_pages:
            page = total_pages

        # Ambil data berdasarkan halaman.
        rows = connection.execute(
            data_query
            .order_by(primary_key.desc())
            .limit(per_page)
            .offset((page - 1) * per_page)
        ).mappings().all()

    return render_template(
        "admin/pages/table_list.html",
        table_name=table_name,
        table_label=TABLES[table_name],
        columns=list(table.columns),
        rows=rows,
        primary_key=primary_key.name,
        page=page,
        total=total,
        per_page=per_page,
        total_pages=total_pages,
        search_query=search_query,
        can_delete=table_name not in DELETE_BLOCKED,
        column_labels=COLUMN_LABELS,
        hidden_columns=HIDDEN_COLUMNS,
    )
# =========================================================
# TAMBAH DATA
# =========================================================

@admin_bp.route(
    "/<table_name>/tambah",
    methods=["GET", "POST"],
)
def table_create(table_name):

    table = get_table(table_name)
    columns = editable_columns(table)

    if request.method == "POST":

        saved_image_path = None

        try:
            # Pada tabel gambar, url_gambar berasal dari file upload.
            form_columns = [
                column for column in columns
                if not (
                    table_name == "tb_gambar_produk"
                    and column.name == "url_gambar"
                )
            ]

            values = collect_form_data(form_columns)

            if table_name in ("tb_produk", "tb_gambar_produk"):

                uploaded_file = request.files.get("gambar_produk")

                if not uploaded_file or not uploaded_file.filename:
                    raise ValueError(
                        "Gambar produk wajib dipilih."
                    )

                saved_image_path = save_product_image(uploaded_file)

                if table_name == "tb_gambar_produk":
                    values["url_gambar"] = saved_image_path

            with db.engine.begin() as connection:

                result = connection.execute(
                    insert(table).values(**values)
                )

                if table_name == "tb_produk" and saved_image_path:

                    product_id = result.inserted_primary_key[0]

                    if product_id is None:
                        raise ValueError(
                            "ID produk baru tidak berhasil diperoleh."
                        )

                    save_product_image_record(
                        connection,
                        product_id,
                        saved_image_path,
                    )

            flash(
                "Data berhasil ditambahkan.",
                "success",
            )

            return redirect(
                url_for(
                    "admin.table_list",
                    table_name=table_name,
                )
            )

        except (
            ValueError,
            TypeError,
            SQLAlchemyError,
        ):

            current_app.logger.exception(
                "Gagal menambahkan data ke %s.",
                table_name,
            )

            # Bersihkan file jika penyimpanan database gagal.
            if saved_image_path:

                try:
                    image_path = (
                        Path(current_app.root_path)
                        / "static"
                        / saved_image_path
                    )

                    if image_path.exists():
                        image_path.unlink()

                except OSError:
                    current_app.logger.exception(
                        "Gagal membersihkan file gambar."
                    )

            flash(
                "Data gagal ditambahkan. Periksa isian dan gambar.",
                "danger",
            )

    return render_template(
        "admin/pages/table_form.html",
        table_name=table_name,
        table_label=TABLES[table_name],
        columns=columns,
        row=None,
        mode="Tambah",
        column_labels=COLUMN_LABELS,
        textarea_fields=TEXTAREA_FIELDS,
        foreign_options=get_foreign_options(columns),
    )


# =========================================================
# EDIT DATA
# =========================================================

@admin_bp.route(
    "/<table_name>/<record_id>/edit",
    methods=["GET", "POST"],
)
def table_edit(table_name, record_id):

    table = get_table(table_name)
    primary_key = get_primary_key(table)
    columns = editable_columns(table, editing=True)

    with db.engine.connect() as connection:

        row = connection.execute(
            select(table).where(primary_key == record_id)
        ).mappings().first()

    if row is None:
        abort(404)

    row = dict(row)

    # Siapkan gambar saat ini untuk preview pada form edit produk.
    if table_name == "tb_produk":

        image_record = get_product_image(record_id)

        if image_record:

            image_path = image_record.get("url_gambar")

            if image_path and image_path.startswith(
                ("http://", "https://")
            ):
                row["gambar_toko"] = image_path

            elif image_path:
                row["gambar_toko"] = url_for(
                    "static",
                    filename=image_path,
                )

    if request.method == "POST":

        saved_image_path = None

        try:
            # url_gambar tidak diambil dari form teks.
            # Pada edit, gambar lama tetap dipakai jika tidak ada file baru.
            form_columns = [
                column for column in columns
                if not (
                    table_name == "tb_gambar_produk"
                    and column.name == "url_gambar"
                )
            ]

            values = collect_form_data(form_columns)

            if table_name in ("tb_produk", "tb_gambar_produk"):

                uploaded_file = request.files.get("gambar_produk")

                if uploaded_file and uploaded_file.filename:

                    saved_image_path = save_product_image(
                        uploaded_file
                    )

                    if table_name == "tb_gambar_produk":
                        values["url_gambar"] = saved_image_path

            with db.engine.begin() as connection:

                if values:
                    connection.execute(
                        update(table)
                        .where(primary_key == record_id)
                        .values(**values)
                    )

                if table_name == "tb_produk" and saved_image_path:

                    save_product_image_record(
                        connection,
                        record_id,
                        saved_image_path,
                    )

            flash(
                "Data berhasil diperbarui.",
                "success",
            )

            return redirect(
                url_for(
                    "admin.table_list",
                    table_name=table_name,
                )
            )

        except (
            ValueError,
            TypeError,
            SQLAlchemyError,
        ):

            current_app.logger.exception(
                "Gagal memperbarui data %s.",
                table_name,
            )

            # Jangan biarkan file baru tertinggal jika proses gagal.
            if saved_image_path:

                try:
                    image_path = (
                        Path(current_app.root_path)
                        / "static"
                        / saved_image_path
                    )

                    if image_path.exists():
                        image_path.unlink()

                except OSError:
                    current_app.logger.exception(
                        "Gagal membersihkan file gambar."
                    )

            flash(
                "Data gagal diperbarui. Periksa isian dan gambar.",
                "danger",
            )

    return render_template(
        "admin/pages/table_form.html",
        table_name=table_name,
        table_label=TABLES[table_name],
        columns=columns,
        row=row,
        mode="Edit",
        column_labels=COLUMN_LABELS,
        textarea_fields=TEXTAREA_FIELDS,
        foreign_options=get_foreign_options(columns),
    )


# =========================================================
# HAPUS DATA
# =========================================================

@admin_bp.route(
    "/<table_name>/<record_id>/hapus",
    methods=["POST"],
)
def table_delete(table_name, record_id):

    if table_name in DELETE_BLOCKED:

        flash(
            "Penghapusan pengguna dan pesanan dinonaktifkan "
            "melalui CRUD generik.",
            "warning",
        )

        return redirect(
            url_for(
                "admin.table_list",
                table_name=table_name,
            )
        )

    table = get_table(table_name)
    primary_key = get_primary_key(table)

    try:
        with db.engine.begin() as connection:

            result = connection.execute(
                delete(table).where(primary_key == record_id)
            )

        if result.rowcount:
            flash(
                "Data berhasil dihapus.",
                "success",
            )
        else:
            flash(
                "Data tidak ditemukan.",
                "warning",
            )

    except SQLAlchemyError:

        current_app.logger.exception(
            "Gagal menghapus data dari %s.",
            table_name,
        )

        flash(
            "Data tidak bisa dihapus karena mungkin masih "
            "digunakan oleh data lain.",
            "danger",
        )

    return redirect(
        url_for(
            "admin.table_list",
            table_name=table_name,
        )
    )
        