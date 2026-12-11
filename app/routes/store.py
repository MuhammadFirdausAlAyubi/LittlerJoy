from decimal import Decimal
from urllib.parse import urlparse, parse_qs

from flask import (
    Blueprint,
    abort,
    render_template,
    request,
    url_for,
    redirect,
    session,
    flash,
)

from sqlalchemy import (
    MetaData,
    Table,
    select,
    or_,
    asc,
    desc,
    func,
)

from app.extensions import db


store_bp = Blueprint("store", __name__)


# =========================================
# HELPER DATABASE
# =========================================

def get_store_table(table_name):
    """Ambil struktur tabel langsung dari database."""
    return Table(
        table_name,
        MetaData(),
        autoload_with=db.engine,
    )


def normalize_image_url(url):
    """Normalisasi URL gambar produk dari database."""
    if not url:
        return None

    url = str(url).strip().replace("\\", "/")

    if not url:
        return None

    # URL gambar eksternal.
    if url.startswith(("http://", "https://")):
        if "drive.google.com" not in url:
            return url

        parsed = urlparse(url)
        file_id = None
        parts = parsed.path.split("/")

        if "d" in parts:
            index = parts.index("d")
            if index + 1 < len(parts):
                file_id = parts[index + 1]

        if not file_id:
            file_id = parse_qs(parsed.query).get("id", [None])[0]

        if file_id:
            return f"https://drive.google.com/uc?export=view&id={file_id}"

        return url

    # Path gambar lokal.
    url = url.lstrip("/")

    for prefix in ("app/static/", "static/"):
        if url.startswith(prefix):
            url = url[len(prefix):]
            break

    return url


def get_store_image_url(url):
    """Bentuk URL gambar yang benar untuk ditampilkan di toko."""
    image_path = normalize_image_url(url)

    if not image_path:
        return None

    if image_path.startswith(("http://", "https://")):
        return image_path

    if image_path.startswith("/static/"):
        return image_path

    return url_for("static", filename=image_path)


def get_product_images(connection, gambar_table, product_id):
    """Ambil gambar produk dengan gambar utama di urutan pertama."""
    image_query = select(gambar_table).where(
        gambar_table.c.id_produk == product_id
    )

    order_columns = []

    if "is_utama" in gambar_table.c:
        order_columns.append(desc(gambar_table.c.is_utama))

    if "urutan" in gambar_table.c:
        order_columns.append(asc(gambar_table.c.urutan))

    if order_columns:
        image_query = image_query.order_by(*order_columns)

    image_rows = connection.execute(
        image_query
    ).mappings().all()

    product_images = []

    for image in image_rows:
        image_url = get_store_image_url(
            image.get("url_gambar")
        )

        if not image_url:
            continue

        if image_url not in product_images:
            product_images.append(image_url)

    return product_images


def get_product_by_slug(connection, produk_table, slug):
    """Cari produk berdasarkan slug atau ID numerik."""
    product_row = None

    if "slug_produk" in produk_table.c:
        product_row = connection.execute(
            select(produk_table).where(
                produk_table.c.slug_produk == slug
            )
        ).mappings().first()

    if (
        product_row is None
        and slug.isdigit()
        and "id_produk" in produk_table.c
    ):
        product_row = connection.execute(
            select(produk_table).where(
                produk_table.c.id_produk == int(slug)
            )
        ).mappings().first()

    return product_row


def get_cart_data():
    """Ambil isi keranjang pelanggan langsung dari database."""
    cart_items = []
    total = Decimal("0.00")

    user_id = session.get("user_id")

    if not user_id:
        return cart_items, total

    keranjang_table = get_store_table("tb_keranjang_belanja")
    produk_table = get_store_table("tb_produk")
    varian_table = get_store_table("tb_varian_produk")
    gambar_table = get_store_table("tb_gambar_produk")

    with db.engine.connect() as connection:
        query = (
            select(
                keranjang_table.c.id_keranjang_belanja,
                keranjang_table.c.id_user,
                keranjang_table.c.id_varian,
                keranjang_table.c.jumlah_keranjang_belanja,
                varian_table,
                produk_table,
            )
            .select_from(
                keranjang_table
                .join(
                    varian_table,
                    keranjang_table.c.id_varian
                    == varian_table.c.id_varian,
                )
                .join(
                    produk_table,
                    varian_table.c.id_produk
                    == produk_table.c.id_produk,
                )
            )
            .where(
                keranjang_table.c.id_user == int(user_id)
            )
            .order_by(
                keranjang_table.c.id_keranjang_belanja.desc()
            )
        )

        rows = connection.execute(query).mappings().all()

        for row in rows:
            item = dict(row)

            quantity = int(
                item.get("jumlah_keranjang_belanja") or 0
            )

            if quantity <= 0:
                continue

            price_value = (
                item.get("harga_varian")
                or item.get("harga_produk")
                or 0
            )
            price = Decimal(str(price_value))

            images = get_product_images(
                connection,
                gambar_table,
                item["id_produk"],
            )

            item["jumlah"] = quantity
            item["harga_final"] = price
            item["subtotal"] = price * quantity
            item["stok_produk"] = int(
                item.get("stok_produk") or 0
            )

            item["gambar_toko"] = (
                images[0] if images else None
            )

            item["label_varian"] = " / ".join(
                str(value)
                for value in (
                    item.get("ukuran_produk"),
                    item.get("warna_produk"),
                )
                if value
            ) or "Varian standar"

            cart_items.append(item)
            total += item["subtotal"]

    return cart_items, total


@store_bp.app_context_processor
def inject_cart_count():
    """Jumlah barang untuk badge keranjang di seluruh halaman."""
    cart = session.get("cart", {})
    count = 0

    if isinstance(cart, dict):
        for quantity in cart.values():
            try:
                count += max(0, int(quantity))
            except (ValueError, TypeError):
                continue

    return {"cart_count": count}


# =========================================
# BERANDA TOKO
# =========================================

@store_bp.route("/")
def home():
    """Halaman utama toko."""
    produk_table = get_store_table("tb_produk")
    kategori_table = get_store_table("tb_kategori")
    gambar_table = get_store_table("tb_gambar_produk")

    search_query = request.args.get("q", "").strip()

    try:
        active_category = int(request.args.get("kategori", ""))
    except (ValueError, TypeError):
        active_category = None

    with db.engine.connect() as connection:
        categories = connection.execute(
            select(kategori_table).limit(12)
        ).mappings().all()

        query = select(produk_table)

        if search_query and "nama_produk" in produk_table.c:
            conditions = [
                produk_table.c.nama_produk.ilike(
                    f"%{search_query}%"
                )
            ]

            if "deskripsi_produk" in produk_table.c:
                conditions.append(
                    produk_table.c.deskripsi_produk.ilike(
                        f"%{search_query}%"
                    )
                )

            query = query.where(or_(*conditions))

        if (
            active_category is not None
            and "id_kategori" in produk_table.c
        ):
            query = query.where(
                produk_table.c.id_kategori == active_category
            )

        if "id_produk" in produk_table.c:
            query = query.order_by(
                produk_table.c.id_produk.desc()
            )

        products = connection.execute(
            query.limit(12)
        ).mappings().all()

        image_query = select(gambar_table)
        order_columns = []

        if "is_utama" in gambar_table.c:
            order_columns.append(desc(gambar_table.c.is_utama))

        if "urutan" in gambar_table.c:
            order_columns.append(asc(gambar_table.c.urutan))

        if order_columns:
            image_query = image_query.order_by(*order_columns)

        images = connection.execute(
            image_query
        ).mappings().all()

    category_names = {
        category.get("id_kategori"): category.get("nama_kategori")
        for category in categories
    }

    active_category_name = category_names.get(active_category)
    image_by_product = {}

    for image in images:
        product_id = image.get("id_produk")
        image_url = get_store_image_url(
            image.get("url_gambar")
        )

        if product_id is not None and image_url:
            image_by_product.setdefault(product_id, image_url)

    product_list = []

    for product in products:
        item = dict(product)
        image_path = image_by_product.get(item.get("id_produk"))

        item["gambar_toko"] = image_path
        item["nama_kategori"] = category_names.get(
            item.get("id_kategori")
        )

        product_list.append(item)

    return render_template(
        "store/home.html",
        products=product_list,
        categories=[dict(category) for category in categories],
        search_query=search_query,
        active_category=active_category,
        active_category_name=active_category_name,
    )


# =========================================
# DETAIL PRODUK
# =========================================

@store_bp.route("/produk/<slug>")
def product_detail(slug):
    """Halaman detail produk beserta pilihan varian dan ulasan."""

    produk_table = get_store_table("tb_produk")
    kategori_table = get_store_table("tb_kategori")
    gambar_table = get_store_table("tb_gambar_produk")
    varian_table = get_store_table("tb_varian_produk")

    reviews = []
    review_count = 0
    average_rating = 0.0
    can_review = False
    already_reviewed = False
    is_in_wishlist = False

    with db.engine.connect() as connection:
        product_row = get_product_by_slug(
            connection,
            produk_table,
            slug,
        )

        if not product_row:
            abort(404)

        product = dict(product_row)

        category_row = None

        if product.get("id_kategori") is not None:
            category_row = connection.execute(
                select(kategori_table).where(
                    kategori_table.c.id_kategori
                    == product["id_kategori"]
                )
            ).mappings().first()

        product_images = get_product_images(
            connection,
            gambar_table,
            product["id_produk"],
        )

        variants = connection.execute(
            select(varian_table)
            .where(
                varian_table.c.id_produk
                == product["id_produk"]
            )
            .order_by(varian_table.c.id_varian)
        ).mappings().all()

        # =========================================
        # DATA ULASAN PRODUK
        # =========================================

        ulasan_table = get_store_table("tb_ulasan")
        user_table = get_store_table("tb_user")
        pesanan_table = get_store_table("tb_pesanan")
        detail_table = get_store_table("tb_detail_pesanan")

        reviews = connection.execute(
            select(
                ulasan_table,
                user_table.c.nama_user,
            )
            .select_from(
                ulasan_table.join(
                    user_table,
                    ulasan_table.c.id_user
                    == user_table.c.id_user,
                )
            )
            .where(
                ulasan_table.c.id_produk
                == product["id_produk"]
            )
            .order_by(
                ulasan_table.c.created_at.desc()
            )
        ).mappings().all()

        review_summary = connection.execute(
            select(
                func.count(ulasan_table.c.id_ulasan),
                func.avg(ulasan_table.c.ulasan),
            ).where(
                ulasan_table.c.id_produk
                == product["id_produk"]
            )
        ).first()

        review_count = review_summary[0] or 0
        average_rating = float(
            review_summary[1] or 0
        )

        # =========================================
        # VALIDASI HAK MEMBERI ULASAN
        # =========================================

        user_id = session.get("user_id")

        if (
            user_id
            and session.get("user_role") == "pelanggan"
        ):
            eligible_purchase = connection.execute(
                select(
                    detail_table.c.id_detail_pesanan
                )
                .select_from(
                    detail_table
                    .join(
                        pesanan_table,
                        detail_table.c.id_pesanan
                        == pesanan_table.c.id_pesanan,
                    )
                    .join(
                        varian_table,
                        detail_table.c.id_varian
                        == varian_table.c.id_varian,
                    )
                )
                .where(
                    pesanan_table.c.id_user == int(user_id),
                    varian_table.c.id_produk
                    == product["id_produk"],
                    func.lower(
                        pesanan_table.c.status_pesanan
                    ) == "selesai",
                    func.lower(
                        pesanan_table.c.status_pembayaran
                    ) == "berhasil",
                )
                .limit(1)
            ).first()

            already_reviewed = connection.execute(
                select(
                    ulasan_table.c.id_ulasan
                )
                .where(
                    ulasan_table.c.id_user == int(user_id),
                    ulasan_table.c.id_produk
                    == product["id_produk"],
                )
                .limit(1)
            ).first() is not None

            can_review = (
                eligible_purchase is not None
                and not already_reviewed
            )

    # =========================================
    # SIAPKAN DATA UNTUK TEMPLATE
    # =========================================

    product["gambar_toko"] = (
        product_images[0]
        if product_images
        else None
    )

    product["nama_kategori"] = (
        category_row.get("nama_kategori")
        if category_row
        else "Koleksi Produk"
    )

    return render_template(
        "store/product_detail.html",
        product=product,
        product_images=product_images,
        variants=variants,
        category_name=product["nama_kategori"],
        reviews=reviews,
        review_count=review_count,
        average_rating=average_rating,
        can_review=can_review,
        already_reviewed=already_reviewed,
        is_in_wishlist=is_in_wishlist,
    )

# =========================================
# TAMBAH ULASAN PRODUK
# =========================================

@store_bp.route("/produk/<slug>/ulasan", methods=["POST"])
def add_product_review(slug):
    """Menyimpan ulasan pelanggan yang memenuhi syarat."""

    if not session.get("user_id"):
        flash(
            "Silakan login terlebih dahulu untuk memberi ulasan.",
            "info",
        )
        return redirect(url_for("auth.login"))

    if session.get("user_role") != "pelanggan":
        flash("Ulasan hanya tersedia untuk pelanggan.", "error")
        return redirect(url_for("store.home"))

    try:
        rating = int(request.form.get("ulasan", 0))
    except (TypeError, ValueError):
        flash("Pilih rating antara 1 sampai 5 bintang.", "error")
        return redirect(url_for("store.product_detail", slug=slug))

    komentar = request.form.get("komentar", "").strip()

    if rating < 1 or rating > 5:
        flash("Rating harus antara 1 sampai 5 bintang.", "error")
        return redirect(url_for("store.product_detail", slug=slug))

    user_id = int(session["user_id"])

    produk_table = get_store_table("tb_produk")
    ulasan_table = get_store_table("tb_ulasan")
    pesanan_table = get_store_table("tb_pesanan")
    detail_table = get_store_table("tb_detail_pesanan")
    varian_table = get_store_table("tb_varian_produk")

    try:
        with db.engine.begin() as connection:
            product = get_product_by_slug(
                connection, produk_table, slug
            )

            if not product:
                abort(404)

            product_id = product["id_produk"]

            # Pastikan pelanggan membeli produk ini,
            # pesanan selesai dan pembayaran berhasil.
            eligible_purchase = connection.execute(
                select(detail_table.c.id_detail_pesanan)
                .select_from(
                    detail_table
                    .join(
                        pesanan_table,
                        detail_table.c.id_pesanan
                        == pesanan_table.c.id_pesanan,
                    )
                    .join(
                        varian_table,
                        detail_table.c.id_varian
                        == varian_table.c.id_varian,
                    )
                )
                .where(
                    pesanan_table.c.id_user == user_id,
                    varian_table.c.id_produk == product_id,
                    func.lower(pesanan_table.c.status_pesanan)
                    == "selesai",
                    func.lower(pesanan_table.c.status_pembayaran)
                    == "berhasil",
                )
                .limit(1)
            ).first()

            if not eligible_purchase:
                flash(
                    "Ulasan hanya dapat diberikan setelah pesanan "
                    "selesai dan pembayaran berhasil.",
                    "error",
                )
                return redirect(
                    url_for("store.product_detail", slug=slug)
                )

            # Satu pelanggan hanya boleh mengulas produk sekali.
            existing_review = connection.execute(
                select(ulasan_table.c.id_ulasan)
                .where(
                    ulasan_table.c.id_user == user_id,
                    ulasan_table.c.id_produk == product_id,
                )
                .limit(1)
            ).first()

            if existing_review:
                flash(
                    "Kamu sudah pernah mengulas produk ini.",
                    "info",
                )
                return redirect(
                    url_for("store.product_detail", slug=slug)
                )

            review_values = {
                "id_user": user_id,
                "id_produk": product_id,
                "ulasan": rating,
                "komentar": komentar or None,
            }

            if "created_at" in ulasan_table.c:
                from datetime import datetime
                review_values["created_at"] = datetime.now()

            connection.execute(
                ulasan_table.insert().values(**review_values)
            )

        flash("Ulasan berhasil dikirim. Terima kasih!", "success")

    except Exception:
        import traceback
        traceback.print_exc()
        flash(
            "Ulasan gagal disimpan. Periksa terminal Flask.",
            "error",
        )

    return redirect(url_for("store.product_detail", slug=slug))


# =========================================
# TAMBAH KE KERANJANG BERDASARKAN VARIAN
# =========================================

@store_bp.route("/keranjang/tambah/<slug>", methods=["POST"])
def add_to_cart(slug):
    """Simpan produk ke tabel tb_keranjang_belanja."""

    if not session.get("user_id"):
        flash(
            "Silakan login terlebih dahulu agar keranjang tersimpan.",
            "info",
        )
        return redirect(
            url_for(
                "auth.login",
                next=url_for("store.product_detail", slug=slug),
            )
        )

    if session.get("user_role") != "pelanggan":
        flash(
            "Keranjang hanya tersedia untuk pelanggan.",
            "error",
        )
        return redirect(url_for("store.home"))

    try:
        variant_id = int(request.form.get("id_varian", 0))
        quantity = int(request.form.get("jumlah", 1))
    except (TypeError, ValueError):
        flash("Varian atau jumlah produk tidak valid.", "error")
        return redirect(
            url_for("store.product_detail", slug=slug)
        )

    if variant_id <= 0 or quantity <= 0:
        flash("Pilih varian dan jumlah yang valid.", "error")
        return redirect(
            url_for("store.product_detail", slug=slug)
        )

    quantity = min(quantity, 99)
    user_id = int(session["user_id"])

    produk_table = get_store_table("tb_produk")
    varian_table = get_store_table("tb_varian_produk")
    keranjang_table = get_store_table("tb_keranjang_belanja")

    try:
        with db.engine.begin() as connection:

            # Pastikan produk sesuai dengan slug URL.
            product = get_product_by_slug(
                connection,
                produk_table,
                slug,
            )

            if not product:
                abort(404)

            # Pastikan varian milik produk yang dipilih.
            variant = connection.execute(
                select(varian_table).where(
                    varian_table.c.id_varian == variant_id,
                    varian_table.c.id_produk
                    == product["id_produk"],
                )
            ).mappings().first()

            if not variant:
                raise ValueError(
                    "Varian produk tidak ditemukan."
                )

            # Kunci baris varian ketika memeriksa stok.
            variant = connection.execute(
                select(varian_table)
                .where(
                    varian_table.c.id_varian == variant_id
                )
                .with_for_update()
            ).mappings().first()

            if not variant:
                raise ValueError(
                    "Data varian produk tidak ditemukan."
                )

            available_stock = int(
                variant["stok_produk"] or 0
            )

            if available_stock <= 0:
                raise ValueError(
                    "Stok varian produk sedang habis."
                )

            # Cari varian yang sudah ada di keranjang pelanggan.
            existing_item = connection.execute(
                select(keranjang_table)
                .where(
                    keranjang_table.c.id_user == user_id,
                    keranjang_table.c.id_varian == variant_id,
                )
                .with_for_update()
            ).mappings().first()

            if existing_item:
                new_quantity = (
                    int(existing_item["jumlah_keranjang_belanja"])
                    + quantity
                )

                if new_quantity > available_stock:
                    raise ValueError(
                        f"Stok tersedia hanya {available_stock} unit."
                    )

                connection.execute(
                    keranjang_table.update()
                    .where(
                        keranjang_table.c.id_keranjang_belanja
                        == existing_item["id_keranjang_belanja"]
                    )
                    .values(
                        jumlah_keranjang_belanja=new_quantity
                    )
                )

            else:
                if quantity > available_stock:
                    raise ValueError(
                        f"Stok tersedia hanya {available_stock} unit."
                    )

                connection.execute(
                    keranjang_table.insert().values(
                        id_user=user_id,
                        id_varian=variant_id,
                        jumlah_keranjang_belanja=quantity,
                    )
                )

        flash(
            "Produk berhasil ditambahkan ke keranjang.",
            "success",
        )

    except ValueError as error:
        flash(str(error), "error")

    except Exception as error:
        import traceback

        print("\n========== ERROR ADD TO CART ==========")
        traceback.print_exc()
        print("Detail error:", repr(error))
        print("=======================================\n")

        flash(
            "Produk gagal disimpan. Periksa terminal Flask.",
            "error",
        )

    return redirect(url_for("store.cart"))


# =========================================
# HALAMAN KERANJANG
# =========================================

@store_bp.route("/keranjang")
def cart():
    """Tampilkan keranjang pelanggan."""
    cart_items, total = get_cart_data()

    return render_template(
        "store/cart.html",
        cart_items=cart_items,
        total=total,
    )


@store_bp.route(
    "/keranjang/update/<int:product_id>",
    methods=["POST"],
)
def update_cart(product_id):
    """Perbarui jumlah barang di keranjang database."""

    if not session.get("user_id"):
        flash("Silakan login terlebih dahulu.", "info")
        return redirect(url_for("auth.login"))

    user_id = int(session["user_id"])
    keranjang_table = get_store_table("tb_keranjang_belanja")
    varian_table = get_store_table("tb_varian_produk")

    try:
        quantity = int(request.form.get("jumlah", 1))
    except (TypeError, ValueError):
        flash("Jumlah produk tidak valid.", "error")
        return redirect(url_for("store.cart"))

    try:
        with db.engine.begin() as connection:
            cart_item = connection.execute(
                select(keranjang_table).where(
                    keranjang_table.c.id_keranjang_belanja
                    == product_id,
                    keranjang_table.c.id_user == user_id,
                )
            ).mappings().first()

            if not cart_item:
                flash(
                    "Barang tidak ditemukan di keranjang.",
                    "error",
                )
                return redirect(url_for("store.cart"))

            if quantity <= 0:
                connection.execute(
                    keranjang_table.delete().where(
                        keranjang_table.c.id_keranjang_belanja
                        == product_id,
                        keranjang_table.c.id_user == user_id,
                    )
                )
                flash(
                    "Barang dihapus dari keranjang.",
                    "success",
                )

            else:
                variant = connection.execute(
                    select(varian_table)
                    .where(
                        varian_table.c.id_varian
                        == cart_item["id_varian"]
                    )
                    .with_for_update()
                ).mappings().first()

                if not variant:
                    raise ValueError(
                        "Varian produk tidak ditemukan."
                    )

                stock = int(variant["stok_produk"] or 0)

                if quantity > stock:
                    raise ValueError(
                        f"Stok tersedia hanya {stock} unit."
                    )

                connection.execute(
                    keranjang_table.update()
                    .where(
                        keranjang_table.c.id_keranjang_belanja
                        == product_id,
                        keranjang_table.c.id_user == user_id,
                    )
                    .values(
                        jumlah_keranjang_belanja=min(quantity, 99)
                    )
                )

                flash(
                    "Jumlah barang berhasil diperbarui.",
                    "success",
                )

    except ValueError as error:
        flash(str(error), "error")

    except Exception as error:
        import traceback
        traceback.print_exc()
        print("Error update keranjang:", repr(error))
        flash(
            "Gagal memperbarui keranjang.",
            "error",
        )

    return redirect(url_for("store.cart"))


@store_bp.route(
    "/keranjang/hapus/<int:product_id>",
    methods=["POST"],
)
def remove_from_cart(product_id):
    """Hapus barang dari keranjang database."""

    if not session.get("user_id"):
        flash("Silakan login terlebih dahulu.", "info")
        return redirect(url_for("auth.login"))

    user_id = int(session["user_id"])
    keranjang_table = get_store_table("tb_keranjang_belanja")

    try:
        with db.engine.begin() as connection:
            result = connection.execute(
                keranjang_table.delete().where(
                    keranjang_table.c.id_keranjang_belanja
                    == product_id,
                    keranjang_table.c.id_user == user_id,
                )
            )

            if result.rowcount:
                flash(
                    "Barang berhasil dihapus dari keranjang.",
                    "success",
                )
            else:
                flash(
                    "Barang tidak ditemukan di keranjang.",
                    "info",
                )

    except Exception as error:
        import traceback
        traceback.print_exc()
        print("Error hapus keranjang:", repr(error))
        flash(
            "Gagal menghapus barang dari keranjang.",
            "error",
        )

    return redirect(url_for("store.cart"))


@store_bp.route("/keranjang/kosongkan", methods=["POST"])
def clear_cart():
    """Kosongkan keranjang session."""
    session["cart"] = {}
    session.modified = True

    flash("Keranjang berhasil dikosongkan.", "info")

    return redirect(url_for("store.cart"))


# =========================================
# CHECKOUT
# =========================================

@store_bp.route("/checkout", methods=["GET", "POST"])
def checkout():
    """Validasi checkout dan simpan pesanan beserta detailnya."""

    if not session.get("user_id"):
        flash(
            "Silakan login terlebih dahulu untuk melanjutkan checkout.",
            "info",
        )
        return redirect(
            url_for("auth.login", next=url_for("store.checkout"))
        )

    if session.get("user_role") != "pelanggan":
        flash(
            "Checkout hanya tersedia untuk akun pelanggan.",
            "error",
        )
        return redirect(url_for("store.home"))

    # Setelah pesanan tersimpan, tampilkan konfirmasi lewat pola
    # Post/Redirect/Get agar refresh tidak membuat pesanan duplikat.
    success_code = request.args.get("pesanan")

    if success_code:
        pesanan_table = get_store_table("tb_pesanan")

        with db.engine.connect() as connection:
            order = connection.execute(
                select(pesanan_table).where(
                    pesanan_table.c.kode_pesanan == success_code,
                    pesanan_table.c.id_user == int(session["user_id"]),
                )
            ).mappings().first()

        if not order:
            flash("Pesanan tidak ditemukan.", "error")
            return redirect(url_for("store.home"))

        return render_template(
            "store/checkout.html",
            cart_items=[],
            total=Decimal("0.00"),
            order_success=success_code,
            order_method=order.get("metode_pembayaran"),
            order_status=order.get("status_pesanan"),
        )

    cart_items, total = get_cart_data()

    if not cart_items:
        flash("Keranjang masih kosong.", "info")
        return redirect(url_for("store.cart"))

    order_success = None

    if request.method == "POST":
        alamat_pengiriman = request.form.get(
            "alamat_pengiriman", ""
        ).strip()

        metode_pembayaran = request.form.get(
            "metode_pembayaran", ""
        ).strip()

        metode_valid = {"transfer_bank", "cod"}

        if len(alamat_pengiriman) < 10:
            flash(
                "Alamat pengiriman wajib diisi dengan lengkap.",
                "error",
            )
            return redirect(url_for("store.checkout"))

        if metode_pembayaran not in metode_valid:
            flash(
                "Pilih metode pembayaran yang tersedia.",
                "error",
            )
            return redirect(url_for("store.checkout"))

        try:
            produk_table = get_store_table("tb_produk")
            varian_table = get_store_table("tb_varian_produk")
            pesanan_table = get_store_table("tb_pesanan")
            detail_table = get_store_table("tb_detail_pesanan")

            from datetime import datetime
            import secrets

            # Nomor pesanan dibuat unik.
            kode_pesanan = (
                "LJ"
                + datetime.now().strftime("%Y%m%d%H%M%S")
                + secrets.token_hex(2).upper()
            )

            ongkir = Decimal("0.00")

            with db.engine.begin() as connection:
                fresh_items = []
                fresh_total = Decimal("0.00")

                # Ambil ulang data varian dari database dan kunci baris
                # agar stok tidak berubah saat transaksi diproses.
                for cart_item in cart_items:
                    variant_id = int(cart_item["id_varian"])
                    quantity = int(cart_item["jumlah"])

                    variant = connection.execute(
                        select(varian_table)
                        .where(
                            varian_table.c.id_varian == variant_id
                        )
                        .with_for_update()
                    ).mappings().first()

                    if not variant:
                        raise ValueError(
                            "Salah satu varian produk tidak ditemukan."
                        )

                    stock = int(
                        variant.get("stok_produk") or 0
                    )

                    if stock < quantity:
                        raise ValueError(
                            "Stok varian "
                            + str(variant_id)
                            + " tidak mencukupi. "
                            "Silakan periksa keranjang."
                        )

                    product = connection.execute(
                        select(produk_table).where(
                            produk_table.c.id_produk
                            == variant["id_produk"]
                        )
                    ).mappings().first()

                    if not product:
                        raise ValueError(
                            "Data produk untuk salah satu varian "
                            "tidak ditemukan."
                        )

                    price = Decimal(
                        str(
                            variant.get("harga_varian")
                            or product.get("harga_produk")
                            or 0
                        )
                    )

                    if price <= 0:
                        raise ValueError(
                            "Harga salah satu produk tidak valid."
                        )

                    fresh_items.append({
                        "id_varian": variant_id,
                        "jumlah": quantity,
                        "harga_satuan": price,
                        "subtotal": price * quantity,
                        "stok": stock,
                    })

                    fresh_total += price * quantity

                if metode_pembayaran == "transfer_bank":
                    status_pesanan = "menunggu_pembayaran"
                    status_pembayaran = "menunggu_pembayaran"
                else:
                    status_pesanan = "menunggu_konfirmasi"
                    status_pembayaran = "belum_dibayar"

                order_values = {
                    "id_user": int(session["user_id"]),
                    "kode_pesanan": kode_pesanan,
                    "status_pesanan": status_pesanan,
                    "total_harga": fresh_total + ongkir,
                    "ongkir": ongkir,
                    "metode_pembayaran": metode_pembayaran,
                    "status_pembayaran": status_pembayaran,
                    "alamat_pengiriman_snapshot": alamat_pengiriman,
                }

                now = datetime.now()

                if "created_at" in pesanan_table.c:
                    order_values["created_at"] = now

                if "updated_at" in pesanan_table.c:
                    order_values["updated_at"] = now

                result = connection.execute(
                    pesanan_table.insert().values(**order_values)
                )

                order_id = result.inserted_primary_key[0]

                for item in fresh_items:
                    detail_values = {
                        "id_pesanan": order_id,
                        "id_varian": item["id_varian"],
                        "jumlah_detail_pesanan": item["jumlah"],
                        "harga_satuan": item["harga_satuan"],
                    }

                    if "created_at" in detail_table.c:
                        detail_values["created_at"] = now

                    if "updated_at" in detail_table.c:
                        detail_values["updated_at"] = now

                    connection.execute(
                        detail_table.insert().values(**detail_values)
                    )

                    # Stok dikurangi saat pesanan dibuat.
                    connection.execute(
                        varian_table.update()
                        .where(
                            varian_table.c.id_varian
                            == item["id_varian"]
                        )
                        .values(
                            stok_produk=item["stok"] - item["jumlah"]
                        )
                    )

            session["cart"] = {}
            session.modified = True

            return redirect(
                url_for("store.checkout", pesanan=kode_pesanan)
            )

        except Exception as error:
            import traceback

            print("\n========== ERROR CHECKOUT ==========")
            traceback.print_exc()
            print("Detail error:", repr(error))
            print("====================================\n")

            flash(
                f"Pesanan gagal disimpan: {error}",
                "error",
            )

            return redirect(url_for("store.checkout"))

    return render_template(
        "store/checkout.html",
        cart_items=cart_items,
        total=total,
        order_success=order_success,
    )

# =========================================
# WISHLIST
# =========================================

@store_bp.route("/wishlist")
def wishlist():
    """Menampilkan daftar wishlist pelanggan."""

    if not session.get("user_id"):
        flash(
            "Silakan login terlebih dahulu untuk melihat wishlist.",
            "info",
        )
        return redirect(url_for("auth.login"))

    if session.get("user_role") != "pelanggan":
        flash(
            "Wishlist hanya tersedia untuk pelanggan.",
            "error",
        )
        return redirect(url_for("store.home"))

    user_id = int(session["user_id"])

    wishlist_table = get_store_table("tb_wishlist")
    produk_table = get_store_table("tb_produk")
    gambar_table = get_store_table("tb_gambar_produk")

    wishlist_items = []

    with db.engine.connect() as connection:
        query = (
            select(
                wishlist_table,
                produk_table,
            )
            .select_from(
                wishlist_table.join(
                    produk_table,
                    wishlist_table.c.id_produk
                    == produk_table.c.id_produk,
                )
            )
            .where(
                wishlist_table.c.id_user == user_id
            )
            .order_by(
                wishlist_table.c.created_at.desc()
            )
        )

        rows = connection.execute(
            query
        ).mappings().all()

        for row in rows:
            item = dict(row)

            images = get_product_images(
                connection,
                gambar_table,
                item["id_produk"],
            )

            item["gambar_toko"] = (
                images[0] if images else None
            )

            wishlist_items.append(item)

    return render_template(
        "store/wishlist.html",
        wishlist_items=wishlist_items,
    )


# =========================================
# TAMBAH PRODUK KE WISHLIST
# =========================================

@store_bp.route(
    "/wishlist/tambah/<int:id_produk>",
    methods=["POST"],
)
def add_to_wishlist(id_produk):
    """Simpan produk ke wishlist pelanggan."""

    from flask import jsonify

    is_ajax = (
        request.headers.get("X-Requested-With")
        == "XMLHttpRequest"
    )

    if not session.get("user_id"):
        if is_ajax:
            return jsonify({
                "success": False,
                "message": "Silakan login terlebih dahulu.",
                "redirect_url": url_for("auth.login"),
            }), 401

        flash(
            "Silakan login terlebih dahulu untuk menyimpan wishlist.",
            "info",
        )
        return redirect(url_for("auth.login"))

    if session.get("user_role") != "pelanggan":
        if is_ajax:
            return jsonify({
                "success": False,
                "message": "Wishlist hanya tersedia untuk pelanggan.",
            }), 403

        flash(
            "Wishlist hanya tersedia untuk pelanggan.",
            "error",
        )
        return redirect(url_for("store.home"))

    user_id = int(session["user_id"])

    wishlist_table = get_store_table("tb_wishlist")
    produk_table = get_store_table("tb_produk")

    slug_produk = str(id_produk)
    pesan = "Produk berhasil ditambahkan ke wishlist."

    try:
        with db.engine.begin() as connection:

            product = connection.execute(
                select(produk_table).where(
                    produk_table.c.id_produk == id_produk
                )
            ).mappings().first()

            if not product:
                if is_ajax:
                    return jsonify({
                        "success": False,
                        "message": "Produk tidak ditemukan.",
                    }), 404

                flash("Produk tidak ditemukan.", "error")
                return redirect(url_for("store.home"))

            slug_produk = (
                product.get("slug_produk") or str(id_produk)
            )

            existing_item = connection.execute(
                select(wishlist_table).where(
                    wishlist_table.c.id_user == user_id,
                    wishlist_table.c.id_produk == id_produk,
                )
            ).mappings().first()

            if existing_item:
                pesan = "Produk ini sudah ada di wishlist."

            else:
                from datetime import datetime

                wishlist_values = {
                    "id_user": user_id,
                    "id_produk": id_produk,
                }

                if "created_at" in wishlist_table.c:
                    wishlist_values["created_at"] = datetime.now()

                connection.execute(
                    wishlist_table.insert().values(
                        **wishlist_values
                    )
                )

    except Exception as error:
        import traceback

        traceback.print_exc()
        print("Error tambah wishlist:", repr(error))

        if is_ajax:
            return jsonify({
                "success": False,
                "message": "Produk gagal ditambahkan ke wishlist.",
            }), 500

        flash(
            "Produk gagal ditambahkan ke wishlist.",
            "error",
        )

        return redirect(
            url_for(
                "store.product_detail",
                slug=slug_produk,
            )
        )

    if is_ajax:
        return jsonify({
            "success": True,
            "message": pesan,
            "is_in_wishlist": True,
        })

    flash(
        pesan,
        "success" if "berhasil ditambahkan" in pesan else "info",
    )

    return redirect(
        url_for(
            "store.product_detail",
            slug=slug_produk,
        )
    )


# =========================================
# HAPUS PRODUK DARI WISHLIST
# =========================================

@store_bp.route(
    "/wishlist/hapus/<int:id_produk>",
    methods=["POST"],
)
def remove_from_wishlist(id_produk):
    """Hapus produk dari wishlist pelanggan."""

    if not session.get("user_id"):
        flash("Silakan login terlebih dahulu.", "info")
        return redirect(url_for("auth.login"))

    if session.get("user_role") != "pelanggan":
        flash(
            "Wishlist hanya tersedia untuk pelanggan.",
            "error",
        )
        return redirect(url_for("store.home"))

    wishlist_table = get_store_table("tb_wishlist")
    user_id = int(session["user_id"])

    try:
        with db.engine.begin() as connection:
            result = connection.execute(
                wishlist_table.delete().where(
                    wishlist_table.c.id_user == user_id,
                    wishlist_table.c.id_produk == id_produk,
                )
            )

            deleted = result.rowcount

        if deleted:
            flash(
                "Produk berhasil dihapus dari wishlist.",
                "success",
            )
        else:
            flash(
                "Produk tidak ditemukan di wishlist.",
                "info",
            )

    except Exception as error:
        import traceback

        traceback.print_exc()
        print("Error hapus wishlist:", repr(error))

        flash(
            "Gagal menghapus produk dari wishlist.",
            "error",
        )

    return redirect(url_for("store.wishlist"))


# =========================================
# PROFIL PELANGGAN
# =========================================

@store_bp.route("/profil", methods=["GET", "POST"])
def customer_profile():
    """Menampilkan dan memperbarui profil pelanggan."""

    if not session.get("user_id"):
        flash("Silakan login terlebih dahulu.", "info")
        return redirect(
            url_for(
                "auth.login",
                next=url_for("store.customer_profile"),
            )
        )

    if session.get("user_role") != "pelanggan":
        flash(
            "Halaman profil ini hanya tersedia untuk pelanggan.",
            "error",
        )
        return redirect(url_for("store.home"))

    user_id = int(session["user_id"])
    user_table = get_store_table("tb_user")

    try:
        if request.method == "POST":
            nama_user = request.form.get(
                "nama_user", ""
            ).strip()

            email_user = request.form.get(
                "email_user", ""
            ).strip()

            no_telepon = request.form.get(
                "no_telepon", ""
            ).strip()

            alamat_user = request.form.get(
                "alamat_user", ""
            ).strip()

            if not nama_user:
                flash("Nama wajib diisi.", "error")

            elif not email_user or "@" not in email_user:
                flash(
                    "Masukkan alamat email yang valid.",
                    "error",
                )

            else:
                with db.engine.begin() as connection:

                    current_user = connection.execute(
                        select(user_table).where(
                            user_table.c.id_user == user_id
                        )
                    ).mappings().first()

                    if not current_user:
                        flash(
                            "Data pelanggan tidak ditemukan.",
                            "error",
                        )
                        return redirect(url_for("auth.login"))

                    duplicate_email = connection.execute(
                        select(user_table.c.id_user).where(
                            user_table.c.email_user == email_user,
                            user_table.c.id_user != user_id,
                        )
                    ).first()

                    if duplicate_email:
                        flash(
                            "Email sudah digunakan akun lain.",
                            "error",
                        )

                    else:
                        profile_values = {
                            "nama_user": nama_user,
                            "email_user": email_user,
                            "no_telepon": no_telepon or None,
                            "alamat_user": alamat_user or None,
                        }

                        if "updated_at" in user_table.c:
                            from datetime import datetime
                            profile_values["updated_at"] = datetime.now()

                        elif "update_at" in user_table.c:
                            from datetime import datetime
                            profile_values["update_at"] = datetime.now()

                        connection.execute(
                            user_table.update()
                            .where(
                                user_table.c.id_user == user_id
                            )
                            .values(**profile_values)
                        )

                        flash(
                            "Profil berhasil diperbarui.",
                            "success",
                        )

                return redirect(
                    url_for("store.customer_profile")
                )

        # Ambil data terbaru untuk ditampilkan.
        with db.engine.connect() as connection:
            user = connection.execute(
                select(user_table).where(
                    user_table.c.id_user == user_id
                )
            ).mappings().first()

        if not user:
            flash(
                "Data pelanggan tidak ditemukan.",
                "error",
            )
            return redirect(url_for("store.home"))

        return render_template(
            "store/customer_profile.html",
            customer=dict(user),
        )

    except Exception as error:
        import traceback

        traceback.print_exc()
        print("Error profil pelanggan:", repr(error))

        flash(
            "Terjadi kesalahan saat memproses profil.",
            "error",
        )

        return redirect(url_for("store.home"))


# =========================================
# RIWAYAT PESANAN PELANGGAN
# =========================================

@store_bp.route("/riwayat-pesanan")
def order_history():
    """Menampilkan riwayat pesanan pelanggan yang login."""

    if not session.get("user_id"):
        flash("Silakan login terlebih dahulu.", "info")
        return redirect(
            url_for(
                "auth.login",
                next=url_for("store.order_history"),
            )
        )

    if session.get("user_role") != "pelanggan":
        flash(
            "Riwayat pesanan hanya tersedia untuk pelanggan.",
            "error",
        )
        return redirect(url_for("store.home"))

    user_id = int(session["user_id"])
    pesanan_table = get_store_table("tb_pesanan")

    try:
        with db.engine.connect() as connection:

            # Gunakan tanggal_pesanan jika tersedia.
            # Jika tidak, gunakan created_at atau ID pesanan.
            if "tanggal_pesanan" in pesanan_table.c:
                order_column = pesanan_table.c.tanggal_pesanan

            elif "created_at" in pesanan_table.c:
                order_column = pesanan_table.c.created_at

            else:
                order_column = pesanan_table.c.id_pesanan

            orders = connection.execute(
                select(pesanan_table)
                .where(
                    pesanan_table.c.id_user == user_id
                )
                .order_by(order_column.desc())
            ).mappings().all()

        return render_template(
            "store/order_history.html",
            orders=[dict(order) for order in orders],
        )

    except Exception as error:
        import traceback

        traceback.print_exc()
        print("Error riwayat pesanan:", repr(error))

        flash(
            "Gagal memuat riwayat pesanan.",
            "error",
        )

        return redirect(url_for("store.home"))


# =========================================
# DETAIL PESANAN PELANGGAN
# =========================================

@store_bp.route("/pesanan/<int:id_pesanan>")
def order_detail(id_pesanan):
    """Menampilkan detail pesanan milik pelanggan yang login."""

    if not session.get("user_id"):
        flash("Silakan login terlebih dahulu.", "info")
        return redirect(
            url_for(
                "auth.login",
                next=url_for(
                    "store.order_detail",
                    id_pesanan=id_pesanan,
                ),
            )
        )

    if session.get("user_role") != "pelanggan":
        flash(
            "Detail pesanan hanya tersedia untuk pelanggan.",
            "error",
        )
        return redirect(url_for("store.home"))

    user_id = int(session["user_id"])

    pesanan_table = get_store_table("tb_pesanan")
    detail_table = get_store_table("tb_detail_pesanan")
    varian_table = get_store_table("tb_varian_produk")
    produk_table = get_store_table("tb_produk")
    gambar_table = get_store_table("tb_gambar_produk")

    try:
        with db.engine.connect() as connection:

            # Pastikan pesanan benar-benar milik pelanggan yang login.
            order = connection.execute(
                select(pesanan_table).where(
                    pesanan_table.c.id_pesanan == id_pesanan,
                    pesanan_table.c.id_user == user_id,
                )
            ).mappings().first()

            if not order:
                abort(404)

            query = (
                select(
                    detail_table,
                    varian_table,
                    produk_table,
                )
                .select_from(
                    detail_table
                    .join(
                        varian_table,
                        detail_table.c.id_varian
                        == varian_table.c.id_varian,
                    )
                    .join(
                        produk_table,
                        varian_table.c.id_produk
                        == produk_table.c.id_produk,
                    )
                )
                .where(
                    detail_table.c.id_pesanan == id_pesanan
                )
                .order_by(
                    detail_table.c.id_detail_pesanan.asc()
                )
            )

            rows = connection.execute(
                query
            ).mappings().all()

            items = []

            for row in rows:
                item = dict(row)

                jumlah = int(
                    item.get("jumlah_detail_pesanan") or 0
                )

                harga = Decimal(
                    str(item.get("harga_satuan") or 0)
                )

                item["subtotal"] = jumlah * harga

                item["nama_produk"] = (
                    item.get("nama_produk") or "Produk"
                )

                item["label_varian"] = " / ".join(
                    str(value)
                    for value in (
                        item.get("ukuran_produk"),
                        item.get("warna_produk"),
                    )
                    if value
                ) or "Varian standar"

                # Ambil gambar produk.
                images = get_product_images(
                    connection,
                    gambar_table,
                    item["id_produk"],
                )

                item["gambar_toko"] = (
                    images[0] if images else None
                )

                items.append(item)

        return render_template(
            "store/order_detail.html",
            order=dict(order),
            items=items,
        )

    except Exception as error:
        import traceback

        traceback.print_exc()
        print("Error detail pesanan:", repr(error))

        flash(
            "Gagal memuat detail pesanan.",
            "error",
        )

        return redirect(url_for("store.order_history"))
