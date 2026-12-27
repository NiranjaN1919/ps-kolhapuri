import csv
import io
import os
import time
import uuid
from datetime import datetime, timezone
from functools import wraps

from bson.objectid import ObjectId
from flask import (
    Flask,
    Response,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from pymongo import MongoClient
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

from seed_data import (
    INITIAL_CATEGORIES,
    INITIAL_CATEGORY_SECTION_MAP,
    INITIAL_HOME_PRODUCTS,
    INITIAL_MENS_PRODUCTS,
    INITIAL_WOMENS_PRODUCTS,
)

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "ps-kolhapuri-heritage-secret-key")

UPLOAD_FOLDER = os.path.join(app.root_path, "static", "uploads")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "gif", "svg"}

MONGO_URI = os.environ.get("MONGODB_URI", "mongodb://localhost:27017/")
MONGO_DB_NAME = os.environ.get("MONGO_DB_NAME", "PSkolhapuri")
USE_MONGO = False
mongo_client = None
mongo_db = None
users_collection = None
chappals_collection = None
categories_collection = None
orders_collection = None
reviews_collection = None
coupons_collection = None
settings_collection = None
support_inquiries_collection = None


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_IMAGE_EXTENSIONS


def save_uploaded_image(file_storage):
    if not file_storage or not file_storage.filename:
        return None
    if not allowed_file(file_storage.filename):
        return None
    ext = file_storage.filename.rsplit(".", 1)[1].lower()
    base = secure_filename(file_storage.filename.rsplit(".", 1)[0]) or "chappal"
    unique_name = f"{base}-{uuid.uuid4().hex[:8]}.{ext}"
    file_path = os.path.join(UPLOAD_FOLDER, unique_name)
    file_storage.save(file_path)
    return url_for("static", filename=f"uploads/{unique_name}")


def init_mongo_connection():
    global USE_MONGO, mongo_client, mongo_db
    global users_collection, chappals_collection, categories_collection
    global orders_collection, reviews_collection, coupons_collection, settings_collection, support_inquiries_collection

    if not MONGO_URI:
        return

    try:
        mongo_client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
        mongo_client.server_info()
        mongo_db = mongo_client[MONGO_DB_NAME]
        users_collection = mongo_db["users"]
        chappals_collection = mongo_db["chappals"]
        categories_collection = mongo_db["categories"]
        orders_collection = mongo_db["orders"]
        reviews_collection = mongo_db["reviews"]
        coupons_collection = mongo_db["coupons"]
        settings_collection = mongo_db["settings"]
        support_inquiries_collection = mongo_db["support_inquiries"]

        users_collection.create_index("email", unique=True)
        chappals_collection.create_index("product_id", unique=True)
        categories_collection.create_index("category_id", unique=True)
        coupons_collection.create_index("code", unique=True)
        USE_MONGO = True
        print("MongoDB connected to", MONGO_DB_NAME)
        seed_initial_data()
    except Exception as e:
        print("MongoDB connection failed:", e)
        USE_MONGO = False


def seed_initial_data():
    if not USE_MONGO:
        return

    # Ensure existing home products (0..4) have sections=['home'] and stock if not set
    for item in INITIAL_HOME_PRODUCTS:
        item_copy = dict(item)
        item_copy.setdefault("created_at", 0)
        item_copy.setdefault("is_custom", False)
        existing = chappals_collection.find_one({"product_id": item_copy["product_id"]})
        if not existing:
            chappals_collection.insert_one(item_copy)
        else:
            patch = {}
            for key in ("sections", "stock", "color", "style", "sizes", "tag_icon", "sort_order"):
                if key not in existing:
                    patch[key] = item_copy[key]
            # Keep id='0' solely in home unless admin added it elsewhere
            if "sections" not in existing:
                patch["sections"] = ["home"]
            if patch:
                chappals_collection.update_one({"_id": existing["_id"]}, {"$set": patch})

    # Seed Men's, Women's, Categories, Reviews, Coupons, Settings once
    seed_marker = settings_collection.find_one({"_id": "seed_v1"})
    if not seed_marker:
        for item in INITIAL_MENS_PRODUCTS + INITIAL_WOMENS_PRODUCTS:
            doc = dict(item)
            doc.setdefault("created_at", 0)
            doc.setdefault("is_custom", False)
            chappals_collection.update_one(
                {"product_id": doc["product_id"]},
                {"$setOnInsert": doc},
                upsert=True,
            )

        for idx, cat in enumerate(INITIAL_CATEGORIES):
            cat_doc = dict(cat)
            cat_doc["sort_order"] = idx
            categories_collection.update_one(
                {"category_id": cat_doc["category_id"]},
                {"$setOnInsert": cat_doc},
                upsert=True,
            )

        if reviews_collection.count_documents({}) == 0:
            reviews_collection.insert_many(
                [
                    {
                        "review_id": "REV-101",
                        "product_name": "Signature Tan Kolhapuri",
                        "customer_name": "Aarav Deshmukh",
                        "rating": 5,
                        "comment": "Authentic leather smell and super comfortable footbed after two days of wear.",
                        "status": "Published",
                        "created_at": datetime.now(timezone.utc).isoformat(),
                    },
                    {
                        "review_id": "REV-102",
                        "product_name": "Peshwai",
                        "customer_name": "Meera Kulkarni",
                        "rating": 5,
                        "comment": "Wore these for my sister's wedding. Stunning handwork and craftsmanship.",
                        "status": "Published",
                        "created_at": datetime.now(timezone.utc).isoformat(),
                    },
                ]
            )

        if coupons_collection.count_documents({}) == 0:
            coupons_collection.insert_many(
                [
                    {
                        "coupon_id": "CPN-101",
                        "code": "HERITAGE15",
                        "discount_percent": 15,
                        "description": "15% off first handcrafted pair",
                        "active": True,
                        "created_at": datetime.now(timezone.utc).isoformat(),
                    },
                    {
                        "coupon_id": "CPN-102",
                        "code": "FESTIVE10",
                        "discount_percent": 10,
                        "description": "10% festive celebration discount",
                        "active": True,
                        "created_at": datetime.now(timezone.utc).isoformat(),
                    },
                ]
            )

        settings_collection.update_one(
            {"_id": "store_settings"},
            {
                "$setOnInsert": {
                    "store_name": "PS Kolhapuri",
                    "tagline": "Est. 1924 • Handcrafted Heritage Footwear",
                    "free_shipping_threshold": 1999,
                    "support_email": "artisan@pskolhapuri.com",
                    "workshop_address": "Artisan Lane, Kolhapur, Maharashtra 416012",
                }
            },
            upsert=True,
        )

        settings_collection.insert_one(
            {"_id": "seed_v1", "done": True, "seeded_at": datetime.now(timezone.utc).isoformat()}
        )

    # Idempotent migration: assign category_sections and category slugs once
    cat_sec_marker = settings_collection.find_one({"_id": "seed_category_sections_v1"})
    if not cat_sec_marker:
        for pid, cat_secs in INITIAL_CATEGORY_SECTION_MAP.items():
            existing = chappals_collection.find_one({"product_id": pid})
            if existing and "category_sections" not in existing:
                chappals_collection.update_one(
                    {"_id": existing["_id"]},
                    {"$set": {"category_sections": cat_secs}},
                )
        for cat in categories_collection.find({}):
            if not cat.get("slug"):
                categories_collection.update_one(
                    {"_id": cat["_id"]},
                    {"$set": {"slug": _slugify_category(cat.get("name", ""))}},
                )
        settings_collection.insert_one(
            {
                "_id": "seed_category_sections_v1",
                "done": True,
                "seeded_at": datetime.now(timezone.utc).isoformat(),
            }
        )


def _slugify_category(name):
    import re
    slug = re.sub(r"[^a-z0-9]+", "-", (name or "").strip().lower()).strip("-")
    return slug or "collection"


def serialize_doc(doc):
    if not doc:
        return None
    out = dict(doc)
    if "_id" in out:
        out["_id"] = str(out["_id"])
    return out


def get_cart_count(cart=None):
    cart = cart or session.get("cart", {})
    return sum(cart.values())


def get_page_context():
    cart = session.get("cart", {})
    return {
        "user_name": session.get("user_name"),
        "cart_count": get_cart_count(cart),
        "user_role": session.get("role"),
        "favorite_ids": _get_user_favorite_ids(),
    }


def get_products(section=None, category_section=None):
    if not USE_MONGO:
        return []
    query = {}
    if section:
        query["sections"] = section
    if category_section:
        query["category_sections"] = category_section
    docs = list(chappals_collection.find(query))
    # Newly added custom products appear first (created_at desc), seeded items keep original sort_order
    docs.sort(
        key=lambda d: (
            0 if d.get("is_custom") else 1,
            -(d.get("created_at") or 0),
            d.get("sort_order", 9999),
        )
    )
    return [serialize_doc(d) for d in docs]


def get_product(product_id):
    if not USE_MONGO or not product_id:
        return None
    return chappals_collection.find_one(
        {"$or": [{"product_id": str(product_id)}, {"id": str(product_id)}]}
    )


def get_current_user(user_id):
    if not USE_MONGO:
        return None
    try:
        return users_collection.find_one({"_id": ObjectId(user_id)})
    except Exception:
        return None


def admin_required(api=False):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if "user_id" not in session:
                if api:
                    return jsonify({"success": False, "error": "Authentication required"}), 401
                return redirect(url_for("login"))
            if session.get("role") != "admin":
                if api:
                    return jsonify({"success": False, "error": "Access Denied"}), 403
                return "Access Denied", 403
            return fn(*args, **kwargs)

        return wrapper

    return decorator


init_mongo_connection()


@app.route("/")
def index():
    context = get_page_context()
    home_products = get_products(section="home")
    return render_template("index.html", products=home_products, **context)


@app.route("/home")
def home():
    if "user_id" not in session:
        flash("Please sign in to access your home page.", "info")
        return redirect(url_for("login"))

    context = get_page_context()
    return render_template("Home_page.html", **context)


def _build_cart_items_and_total():
    cart_data = session.get("cart", {})
    cart_items = []
    total = 0
    for pid, qty in cart_data.items():
        product = get_product(pid)
        if not product:
            continue
        subtotal = int(product["price"]) * qty
        total += subtotal
        cart_items.append(
            {
                "id": product.get("product_id") or product.get("id") or pid,
                "name": product["name"],
                "price": product["price"],
                "qty": qty,
                "image_url": product["image_url"],
                "subtotal": subtotal,
            }
        )
    return cart_items, total


def _get_user_favorite_ids(user=None):
    if user is not None:
        return [str(fid) for fid in (user.get("favorites") or [])]
    if "user_id" in session and USE_MONGO:
        u = get_current_user(session["user_id"])
        if u:
            return [str(fid) for fid in (u.get("favorites") or [])]
    return [str(fid) for fid in session.get("favorites", [])]


@app.route("/profile", methods=["GET", "POST"])
def profile():
    if "user_id" not in session:
        flash("Please sign in to access your profile.", "info")
        return redirect(url_for("login"))

    user = get_current_user(session["user_id"])

    if not user:
        session.clear()
        flash("User session could not be validated. Please sign in again.", "error")
        return redirect(url_for("login"))

    if request.method == "POST":
        fullname = request.form.get("fullname")
        email = request.form.get("email")
        mobile = request.form.get("mobile", "")
        address = request.form.get("address", "")

        if not fullname or not email:
            flash("Full name and email are required.", "error")
            return redirect(url_for("profile"))

        existing = users_collection.find_one({"email": email})
        if existing and str(existing["_id"]) != str(user["_id"]):
            flash("This email is already registered.", "error")
            return redirect(url_for("profile"))

        users_collection.update_one(
            {"_id": user["_id"]},
            {
                "$set": {
                    "fullname": fullname,
                    "email": email,
                    "mobile": mobile,
                    "address": address,
                }
            },
        )

        session["user_name"] = fullname
        session["user_email"] = email
        flash("Your details have been updated.", "success")
        return redirect(url_for("profile"))

    user_orders = []
    favorite_products = []
    store_settings = {}
    if USE_MONGO:
        user_orders = [
            serialize_doc(o)
            for o in orders_collection.find(
                {
                    "$or": [
                        {"user_id": str(user["_id"])},
                        {"customer_email": user["email"]},
                    ]
                }
            ).sort("created_at", -1)
        ]
        fav_ids = _get_user_favorite_ids(user)
        for fid in fav_ids:
            prod = get_product(fid)
            if prod:
                favorite_products.append(serialize_doc(prod))
        store_settings = settings_collection.find_one({"_id": "store_settings"}) or {}
        store_settings.pop("_id", None)

    cart_items, cart_total = _build_cart_items_and_total()
    active_tab = request.args.get("tab", "settings")
    if active_tab not in ("orders", "settings", "help", "cart", "favorites"):
        active_tab = "settings"

    return render_template(
        "profile_page.html",
        user_name=user["fullname"],
        user_email=user["email"],
        mobile=user.get("mobile", ""),
        address=user.get("address", ""),
        orders=user_orders,
        cart_items=cart_items,
        cart_total=cart_total,
        favorites=favorite_products,
        store_settings=store_settings,
        active_tab=active_tab,
        cart_count=get_cart_count(),
    )


@app.route("/mens")
def mens_section():
    context = get_page_context()
    products = get_products(section="mens")
    return render_template("Mens_section.html", products=products, **context)


@app.route("/womens")
def womens_section():
    context = get_page_context()
    products = get_products(section="womens")
    return render_template("Womens_section.html", products=products, **context)


@app.route("/categories")
def categories():
    context = get_page_context()
    cats = []
    if USE_MONGO:
        all_prods = list(chappals_collection.find({}, {"category_sections": 1}))
        counts = {}
        for p in all_prods:
            for cs in (p.get("category_sections") or []):
                counts[cs] = counts.get(cs, 0) + 1
        for c in categories_collection.find({}).sort("sort_order", 1):
            doc = serialize_doc(c)
            doc["slug"] = doc.get("slug") or _slugify_category(doc.get("name", ""))
            doc["live_count"] = counts.get(doc.get("name", ""), 0)
            cats.append(doc)
    return render_template("Categories.html", categories=cats, **context)


@app.route("/categories/<category_slug>")
def category_section_page(category_slug):
    context = get_page_context()
    category_doc = None
    if USE_MONGO:
        all_cats = [serialize_doc(c) for c in categories_collection.find({}).sort("sort_order", 1)]
        target_slug = _slugify_category(category_slug)
        for c in all_cats:
            c_slug = c.get("slug") or _slugify_category(c.get("name", ""))
            if c_slug == target_slug or c.get("category_id") == category_slug or c.get("name", "").lower() == category_slug.lower():
                category_doc = c
                category_doc["slug"] = c_slug
                break

    if not category_doc:
        flash("Requested category section was not found.", "error")
        return redirect(url_for("categories"))

    products = get_products(category_section=category_doc["name"])
    return render_template(
        "Category_detail.html",
        category=category_doc,
        products=products,
        **context,
    )


@app.route("/festive")
def festive_section():
    context = get_page_context()
    products = get_products(section="festive")
    return render_template("Festive.html", products=products, **context)


@app.route("/cart")
def cart():
    cart_items, total = _build_cart_items_and_total()
    context = get_page_context()
    return render_template("Cart.html", cart_items=cart_items, total=total, **context)


@app.route("/register", methods=["GET", "POST"])
def register():
    if "user_id" in session:
        return redirect(url_for("home"))

    if request.method == "POST":
        fullname = request.form.get("fullname")
        email = request.form.get("email")
        password = request.form.get("password")
        confirm_password = request.form.get("confirm_password")

        if not fullname or not email or not password:
            flash("All fields are required.", "error")
            return redirect(url_for("register"))

        if password != confirm_password:
            flash("Passwords do not match.", "error")
            return redirect(url_for("register"))

        hashed_password = generate_password_hash(password)

        if not USE_MONGO:
            flash("MongoDB is not configured. Please set MONGODB_URI.", "error")
            return redirect(url_for("register"))

        try:
            result = users_collection.insert_one(
                {
                    "fullname": fullname,
                    "email": email,
                    "password": hashed_password,
                    "mobile": "",
                    "address": "",
                    "role": "customer",
                    "created_at": datetime.now(timezone.utc).isoformat(),
                }
            )
            session["user_id"] = str(result.inserted_id)
            session["user_name"] = fullname
            session["user_email"] = email
            session["role"] = "customer"
            flash("Welcome to Prasad Shoes! Your account has been created.", "success")
            return redirect(url_for("home"))
        except Exception:
            flash("Email address already registered.", "error")
            return redirect(url_for("register"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if "user_id" in session:
        if session.get("role") == "admin":
            return redirect(url_for("admin_dashboard"))
        return redirect(url_for("home"))

    if request.method == "POST":
        email = request.form.get("email")
        password = request.form.get("password")

        if not email or not password:
            flash("Please enter both email and password.", "error")
            return redirect(url_for("login"))

        if not USE_MONGO:
            flash("MongoDB is not configured. Please set MONGODB_URI.", "error")
            return redirect(url_for("login"))

        user = users_collection.find_one({"email": email})

        if user and check_password_hash(user["password"], password):
            session["user_id"] = str(user["_id"])
            session["user_name"] = user["fullname"]
            session["user_email"] = email
            session["role"] = user.get("role", "customer")

            flash("Welcome back!", "success")

            if session["role"] == "admin":
                return redirect(url_for("admin_dashboard"))

            return redirect(url_for("home"))
        else:
            flash("Invalid email or password.", "error")
            return redirect(url_for("login"))

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.pop("user_id", None)
    session.pop("user_name", None)
    session.pop("user_email", None)
    session.pop("role", None)
    flash("You have been signed out.", "success")
    return redirect(url_for("index"))


@app.route("/add-to-cart", methods=["POST"])
def add_to_cart():
    payload = request.get_json(silent=True) or {}
    product_id = payload.get("product_id")
    product = get_product(product_id)
    if not product:
        return jsonify({"success": False, "error": "Invalid product ID"}), 400

    pid = str(product.get("product_id") or product.get("id") or product_id)
    cart_data = session.get("cart", {})
    cart_data[pid] = cart_data.get(pid, 0) + 1
    session["cart"] = cart_data

    return jsonify({"success": True, "cart_count": get_cart_count(cart_data)})


@app.route("/remove-from-cart", methods=["POST"])
def remove_from_cart():
    payload = request.get_json(silent=True) or {}
    product_id = str(payload.get("product_id", ""))
    remove_all = bool(payload.get("remove_all", False))
    cart_data = session.get("cart", {})
    if product_id in cart_data:
        if remove_all or cart_data[product_id] <= 1:
            del cart_data[product_id]
        else:
            cart_data[product_id] -= 1
        session["cart"] = cart_data

    cart_count = sum(cart_data.values())
    return jsonify({"success": True, "cart_count": cart_count})


@app.route("/toggle-favorite", methods=["POST"])
def toggle_favorite():
    payload = request.get_json(silent=True) or {}
    product_id = str(payload.get("product_id", "")).strip()
    product = get_product(product_id)
    if not product:
        return jsonify({"success": False, "error": "Invalid product ID"}), 400

    pid = str(product.get("product_id") or product.get("id") or product_id)
    if "user_id" in session and USE_MONGO:
        user = get_current_user(session["user_id"])
        if user:
            favs = [str(x) for x in (user.get("favorites") or [])]
            if pid in favs:
                favs.remove(pid)
                favorited = False
            else:
                favs.append(pid)
                favorited = True
            users_collection.update_one({"_id": user["_id"]}, {"$set": {"favorites": favs}})
            return jsonify({"success": True, "favorited": favorited, "favorites": favs})

    favs = [str(x) for x in session.get("favorites", [])]
    if pid in favs:
        favs.remove(pid)
        favorited = False
    else:
        favs.append(pid)
        favorited = True
    session["favorites"] = favs
    return jsonify({"success": True, "favorited": favorited, "favorites": favs})


@app.route("/favorites-list", methods=["GET"])
def favorites_list():
    return jsonify({"success": True, "favorites": _get_user_favorite_ids()})


@app.route("/support-inquiry", methods=["POST"])
def support_inquiry():
    if "user_id" not in session:
        return jsonify({"success": False, "error": "Please sign in first."}), 401
    payload = request.get_json(silent=True) or {}
    subject = (payload.get("subject") or "").strip()
    message = (payload.get("message") or "").strip()
    if not subject or not message:
        return jsonify({"success": False, "error": "Subject and message are required."}), 400
    if USE_MONGO:
        support_inquiries_collection.insert_one(
            {
                "inquiry_id": f"INQ-{uuid.uuid4().hex[:6].upper()}",
                "user_id": session.get("user_id"),
                "user_name": session.get("user_name"),
                "user_email": session.get("user_email"),
                "subject": subject,
                "message": message,
                "status": "Open",
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
        )
    return jsonify({"success": True, "message": "Your inquiry has been received by our Kolhapur workshop team."})


@app.route("/cart-details")
def cart_details():
    cart_data = session.get("cart", {})
    cart_items = []
    total = 0

    for pid, qty in cart_data.items():
        product = get_product(pid)
        if not product:
            continue

        subtotal = int(product["price"]) * qty
        total += subtotal
        cart_items.append(
            {
                "id": pid,
                "name": product["name"],
                "price": product["price"],
                "qty": qty,
                "image_url": product["image_url"],
                "subtotal": subtotal,
            }
        )

    return jsonify(
        {
            "items": cart_items,
            "total": total,
            "count": get_cart_count(cart_data),
        }
    )


@app.route("/checkout", methods=["POST"])
def checkout():
    cart_data = session.get("cart", {})
    if USE_MONGO and cart_data:
        items = []
        total = 0
        for pid, qty in cart_data.items():
            product = get_product(pid)
            if not product:
                continue
            subtotal = int(product["price"]) * qty
            total += subtotal
            items.append(
                {
                    "product_id": pid,
                    "name": product["name"],
                    "price": int(product["price"]),
                    "qty": qty,
                    "subtotal": subtotal,
                }
            )
        if items:
            order_doc = {
                "order_id": f"ORD-{uuid.uuid4().hex[:6].upper()}",
                "user_id": session.get("user_id"),
                "customer_name": session.get("user_name") or "Guest Artisan Patron",
                "customer_email": session.get("user_email") or "guest@pskolhapuri.com",
                "items": items,
                "total": total,
                "status": "Pending",
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            orders_collection.insert_one(order_doc)

    session.pop("cart", None)
    flash(
        "Thank you for your order! Your handcrafted Kolhapuris are on the way.",
        "success",
    )
    return jsonify({"success": True})


# =====================================================================
# ADMIN DASHBOARD & APIS
# =====================================================================


@app.route("/admin")
@admin_required(api=False)
def admin_dashboard():
    return render_template(
        "admin/dashboard.html",
        admin_name=session.get("user_name", "Admin"),
        admin_email=session.get("user_email", ""),
    )


def _parse_product_payload():
    """Extract product fields from either multipart form-data or JSON."""
    if request.content_type and "multipart/form-data" in request.content_type:
        data = request.form
        sections = request.form.getlist("sections")
        if not sections and data.get("sections"):
            sections = [s.strip() for s in data.get("sections", "").split(",") if s.strip()]
        category_sections = request.form.getlist("category_sections")
        if not category_sections and data.get("category_sections"):
            category_sections = [s.strip() for s in data.get("category_sections", "").split(",") if s.strip()]
        sizes = request.form.getlist("sizes")
        if not sizes and data.get("sizes"):
            sizes = [s.strip() for s in data.get("sizes", "").split(",") if s.strip()]

        uploaded_url = save_uploaded_image(request.files.get("image_file"))
        image_url = uploaded_url or (data.get("image_url") or "").strip()
        return {
            "name": (data.get("name") or "").strip(),
            "category": (data.get("category") or "").strip(),
            "category_sections": category_sections,
            "price": data.get("price"),
            "stock": data.get("stock", 25),
            "description": (data.get("description") or "").strip(),
            "image_url": image_url,
            "sections": sections,
            "style": (data.get("style") or "Classic").strip(),
            "color": (data.get("color") or "Tan").strip(),
            "sizes": sizes,
            "tag": (data.get("tag") or "").strip(),
            "tag_icon": (data.get("tag_icon") or "").strip(),
        }

    payload = request.get_json(silent=True) or {}
    sections = payload.get("sections") or []
    if isinstance(sections, str):
        sections = [s.strip() for s in sections.split(",") if s.strip()]
    category_sections = payload.get("category_sections") or []
    if isinstance(category_sections, str):
        category_sections = [s.strip() for s in category_sections.split(",") if s.strip()]
    sizes = payload.get("sizes") or []
    if isinstance(sizes, str):
        sizes = [s.strip() for s in sizes.split(",") if s.strip()]
    return {
        "name": (payload.get("name") or "").strip(),
        "category": (payload.get("category") or "").strip(),
        "category_sections": category_sections,
        "price": payload.get("price"),
        "stock": payload.get("stock", 25),
        "description": (payload.get("description") or "").strip(),
        "image_url": (payload.get("image_url") or "").strip(),
        "sections": sections,
        "style": (payload.get("style") or "Classic").strip(),
        "color": (payload.get("color") or "Tan").strip(),
        "sizes": sizes,
        "tag": (payload.get("tag") or "").strip(),
        "tag_icon": (payload.get("tag_icon") or "").strip(),
    }


def _infer_tag_icon(tag):
    if not tag:
        return ""
    lowered = tag.lower()
    if "best" in lowered or "hot" in lowered:
        return "local_fire_department"
    if "heritage" in lowered or "limited" in lowered or "new" in lowered:
        return "workspace_premium"
    if "stitch" in lowered or "woven" in lowered or "hand" in lowered:
        return "cut"
    return "workspace_premium"


@app.route("/admin/api/overview", methods=["GET"])
@admin_required(api=True)
def admin_overview():
    if not USE_MONGO:
        return jsonify({"success": False, "error": "Database unavailable"}), 500

    all_products = list(chappals_collection.find({}))
    all_orders = list(orders_collection.find({}))
    total_customers = users_collection.count_documents({"role": {"$ne": "admin"}})
    total_users = users_collection.count_documents({})

    order_sales = sum(int(o.get("total", 0)) for o in all_orders if o.get("status") != "Cancelled")
    pending_orders = sum(1 for o in all_orders if o.get("status") in ("Pending", "In Crafting", "Quality Check"))

    mens_count = sum(1 for p in all_products if "mens" in (p.get("sections") or []))
    womens_count = sum(1 for p in all_products if "womens" in (p.get("sections") or []))
    festive_count = sum(1 for p in all_products if "festive" in (p.get("sections") or []))
    home_count = sum(1 for p in all_products if "home" in (p.get("sections") or []))

    return jsonify(
        {
            "success": True,
            "stats": {
                "total_sales": order_sales,
                "total_orders": len(all_orders),
                "pending_orders": pending_orders,
                "total_customers": total_customers or total_users,
                "total_products": len(all_products),
                "mens_count": mens_count,
                "womens_count": womens_count,
                "festive_count": festive_count,
                "home_count": home_count,
            },
        }
    )


@app.route("/admin/api/products", methods=["GET"])
@admin_required(api=True)
def admin_list_products():
    if not USE_MONGO:
        return jsonify({"success": False, "error": "Database unavailable"}), 500

    section = (request.args.get("section") or "").strip().lower()
    category = (request.args.get("category") or "").strip()
    category_section = (request.args.get("category_section") or "").strip()
    search = (request.args.get("search") or "").strip().lower()

    query = {}
    if section and section != "all":
        query["sections"] = section
    if category and category.lower() != "all categories":
        query["category"] = category
    if category_section and category_section.lower() != "all":
        query["category_sections"] = category_section

    docs = list(chappals_collection.find(query))
    docs.sort(
        key=lambda d: (
            0 if d.get("is_custom") else 1,
            -(d.get("created_at") or 0),
            d.get("sort_order", 9999),
        )
    )

    products = []
    for d in docs:
        item = serialize_doc(d)
        if search:
            haystack = " ".join(
                [
                    str(item.get("name", "")),
                    str(item.get("product_id", "")),
                    str(item.get("category", "")),
                    str(item.get("description", "")),
                    str(item.get("color", "")),
                    str(item.get("style", "")),
                ]
            ).lower()
            if search not in haystack:
                continue
        products.append(item)

    return jsonify({"success": True, "products": products, "total": len(products)})


@app.route("/admin/api/products", methods=["POST"])
@admin_required(api=True)
def admin_create_product():
    if not USE_MONGO:
        return jsonify({"success": False, "error": "Database unavailable"}), 500

    data = _parse_product_payload()
    if not data["name"]:
        return jsonify({"success": False, "error": "Chappal name is required."}), 400
    try:
        price = int(float(data["price"]))
        if price <= 0:
            raise ValueError()
    except (TypeError, ValueError):
        return jsonify({"success": False, "error": "Please enter a valid positive price."}), 400

    try:
        stock = max(0, int(data["stock"]))
    except (TypeError, ValueError):
        stock = 25

    sections = [s for s in data["sections"] if s in ("mens", "womens", "festive", "home")]
    category_sections = [c for c in data.get("category_sections", []) if c]
    if not sections and not category_sections:
        return jsonify(
            {"success": False, "error": "Select at least one website section or category section."}
        ), 400

    if not data["image_url"]:
        return jsonify(
            {"success": False, "error": "Please provide an image URL or upload a chappal photo."}
        ), 400

    default_category = (
        "Women's Kolhapuri"
        if "womens" in sections and "mens" not in sections
        else ("Festive Gold" if "festive" in sections and "mens" not in sections else "Men's Traditional")
    )
    category = data["category"] or default_category

    sizes = data["sizes"]
    if not sizes:
        sizes = ["36", "37", "38", "39", "40", "41"] if "womens" in sections and "mens" not in sections else ["7", "8", "9", "10", "12"]

    product_id = f"PS-K{uuid.uuid4().hex[:5].upper()}"
    while chappals_collection.find_one({"product_id": product_id}):
        product_id = f"PS-K{uuid.uuid4().hex[:5].upper()}"

    tag = data["tag"]
    tag_icon = data["tag_icon"] or _infer_tag_icon(tag)

    doc = {
        "product_id": product_id,
        "id": product_id,
        "name": data["name"],
        "category": category,
        "category_sections": category_sections,
        "color": data["color"] or "Tan",
        "colors": data["color"] or "Tan",
        "style": data["style"] or "Classic",
        "sizes": sizes,
        "sections": sections,
        "description": data["description"],
        "image_url": data["image_url"],
        "price": price,
        "stock": stock,
        "tag": tag,
        "tag_icon": tag_icon,
        "rating": 5.0,
        "reviews": 0,
        "is_custom": True,
        "created_at": time.time(),
        "sort_order": 0,
    }
    chappals_collection.insert_one(doc)
    return jsonify({"success": True, "product": serialize_doc(doc), "message": "Chappal added successfully!"}), 201


@app.route("/admin/api/products/<product_id>", methods=["PUT"])
@admin_required(api=True)
def admin_update_product(product_id):
    if not USE_MONGO:
        return jsonify({"success": False, "error": "Database unavailable"}), 500

    existing = get_product(product_id)
    if not existing:
        return jsonify({"success": False, "error": "Product not found."}), 404

    data = _parse_product_payload()
    if not data["name"]:
        return jsonify({"success": False, "error": "Chappal name is required."}), 400
    try:
        price = int(float(data["price"]))
        if price <= 0:
            raise ValueError()
    except (TypeError, ValueError):
        return jsonify({"success": False, "error": "Please enter a valid positive price."}), 400

    try:
        stock = max(0, int(data["stock"]))
    except (TypeError, ValueError):
        stock = existing.get("stock", 25)

    sections = [s for s in data["sections"] if s in ("mens", "womens", "festive", "home")]
    category_sections = [c for c in data.get("category_sections", []) if c]
    if not sections and not category_sections:
        return jsonify({"success": False, "error": "Select at least one website section or category section."}), 400

    image_url = data["image_url"] or existing.get("image_url", "")
    tag = data["tag"]
    tag_icon = data["tag_icon"] or _infer_tag_icon(tag)

    update_fields = {
        "name": data["name"],
        "category": data["category"] or existing.get("category", "Heritage Leather"),
        "category_sections": category_sections,
        "color": data["color"] or existing.get("color", "Tan"),
        "colors": data["color"] or existing.get("colors", "Tan"),
        "style": data["style"] or existing.get("style", "Classic"),
        "sizes": data["sizes"] or existing.get("sizes", []),
        "sections": sections,
        "description": data["description"],
        "image_url": image_url,
        "price": price,
        "stock": stock,
        "tag": tag,
        "tag_icon": tag_icon,
        "updated_at": time.time(),
    }

    chappals_collection.update_one({"_id": existing["_id"]}, {"$set": update_fields})
    updated = chappals_collection.find_one({"_id": existing["_id"]})
    return jsonify({"success": True, "product": serialize_doc(updated), "message": "Chappal updated successfully!"})


@app.route("/admin/api/products/<product_id>", methods=["DELETE"])
@admin_required(api=True)
def admin_delete_product(product_id):
    if not USE_MONGO:
        return jsonify({"success": False, "error": "Database unavailable"}), 500

    existing = get_product(product_id)
    if not existing:
        return jsonify({"success": False, "error": "Product not found."}), 404

    chappals_collection.delete_one({"_id": existing["_id"]})
    return jsonify({"success": True, "message": "Chappal deleted successfully."})


@app.route("/admin/api/products/<product_id>/remove-category", methods=["POST"])
@admin_required(api=True)
def admin_remove_category_from_product(product_id):
    if not USE_MONGO:
        return jsonify({"success": False, "error": "Database unavailable"}), 500

    existing = get_product(product_id)
    if not existing:
        return jsonify({"success": False, "error": "Product not found."}), 404

    payload = request.get_json(silent=True) or {}
    cat_name = (payload.get("category_name") or "").strip()
    if not cat_name:
        return jsonify({"success": False, "error": "Category name is required."}), 400

    new_cat_secs = [c for c in (existing.get("category_sections") or []) if c != cat_name]
    chappals_collection.update_one(
        {"_id": existing["_id"]},
        {"$set": {"category_sections": new_cat_secs}},
    )
    return jsonify({"success": True, "category_sections": new_cat_secs})


@app.route("/admin/api/categories", methods=["GET"])
@admin_required(api=True)
def admin_list_categories():
    if not USE_MONGO:
        return jsonify({"success": False, "error": "Database unavailable"}), 500

    all_prods = list(chappals_collection.find({}, {"category_sections": 1}))
    counts = {}
    for p in all_prods:
        for cs in (p.get("category_sections") or []):
            counts[cs] = counts.get(cs, 0) + 1

    cats = []
    for c in categories_collection.find({}).sort("sort_order", 1):
        doc = serialize_doc(c)
        doc["slug"] = doc.get("slug") or _slugify_category(doc.get("name", ""))
        doc["live_count"] = counts.get(doc.get("name", ""), 0)
        cats.append(doc)
    return jsonify({"success": True, "categories": cats})


@app.route("/admin/api/categories", methods=["POST"])
@admin_required(api=True)
def admin_create_category():
    if not USE_MONGO:
        return jsonify({"success": False, "error": "Database unavailable"}), 500

    if request.content_type and "multipart/form-data" in request.content_type:
        name = (request.form.get("name") or "").strip()
        style_count = (request.form.get("style_count") or "8 Styles").strip()
        uploaded = save_uploaded_image(request.files.get("image_file"))
        image_url = uploaded or (request.form.get("image_url") or "").strip()
    else:
        payload = request.get_json(silent=True) or {}
        name = (payload.get("name") or "").strip()
        style_count = (payload.get("style_count") or "8 Styles").strip()
        image_url = (payload.get("image_url") or "").strip()

    if not name or not image_url:
        return jsonify({"success": False, "error": "Category name and image are required."}), 400

    cat_doc = {
        "category_id": f"cat-{uuid.uuid4().hex[:6]}",
        "name": name,
        "slug": _slugify_category(name),
        "style_count": style_count,
        "image_url": image_url,
        "sort_order": categories_collection.count_documents({}) + 1,
    }
    categories_collection.insert_one(cat_doc)
    return jsonify({"success": True, "category": serialize_doc(cat_doc)}), 201


@app.route("/admin/api/categories/<category_id>", methods=["DELETE"])
@admin_required(api=True)
def admin_delete_category(category_id):
    if not USE_MONGO:
        return jsonify({"success": False, "error": "Database unavailable"}), 500

    res = categories_collection.delete_one({"category_id": category_id})
    if res.deleted_count == 0:
        return jsonify({"success": False, "error": "Category not found."}), 404
    return jsonify({"success": True})


@app.route("/admin/api/customers", methods=["GET"])
@admin_required(api=True)
def admin_list_customers():
    if not USE_MONGO:
        return jsonify({"success": False, "error": "Database unavailable"}), 500

    search = (request.args.get("search") or "").strip().lower()
    users = list(users_collection.find({}, {"password": 0}))
    out = []
    for u in users:
        doc = serialize_doc(u)
        doc.setdefault("role", "customer")
        if search:
            if search not in (doc.get("fullname", "") + " " + doc.get("email", "")).lower():
                continue
        out.append(doc)
    return jsonify({"success": True, "customers": out})


@app.route("/admin/api/customers/<user_id>/role", methods=["PUT"])
@admin_required(api=True)
def admin_update_customer_role(user_id):
    if not USE_MONGO:
        return jsonify({"success": False, "error": "Database unavailable"}), 500

    payload = request.get_json(silent=True) or {}
    new_role = payload.get("role")
    if new_role not in ("customer", "admin"):
        return jsonify({"success": False, "error": "Invalid role."}), 400

    if user_id == session.get("user_id") and new_role != "admin":
        return jsonify({"success": False, "error": "You cannot remove your own admin role."}), 400

    users_collection.update_one({"_id": ObjectId(user_id)}, {"$set": {"role": new_role}})
    return jsonify({"success": True})


@app.route("/admin/api/orders", methods=["GET"])
@admin_required(api=True)
def admin_list_orders():
    if not USE_MONGO:
        return jsonify({"success": False, "error": "Database unavailable"}), 500

    status = (request.args.get("status") or "").strip()
    query = {}
    if status and status != "All":
        query["status"] = status
    orders = [serialize_doc(o) for o in orders_collection.find(query).sort("created_at", -1)]
    return jsonify({"success": True, "orders": orders})


@app.route("/admin/api/orders/<order_id>/status", methods=["PUT"])
@admin_required(api=True)
def admin_update_order_status(order_id):
    if not USE_MONGO:
        return jsonify({"success": False, "error": "Database unavailable"}), 500

    payload = request.get_json(silent=True) or {}
    status = payload.get("status")
    valid_statuses = ("Pending", "In Crafting", "Quality Check", "Shipped", "Delivered", "Cancelled")
    if status not in valid_statuses:
        return jsonify({"success": False, "error": "Invalid order status."}), 400

    res = orders_collection.update_one({"order_id": order_id}, {"$set": {"status": status}})
    if res.matched_count == 0:
        return jsonify({"success": False, "error": "Order not found."}), 404
    return jsonify({"success": True})


@app.route("/admin/api/reviews", methods=["GET"])
@admin_required(api=True)
def admin_list_reviews():
    if not USE_MONGO:
        return jsonify({"success": False, "error": "Database unavailable"}), 500
    docs = [serialize_doc(r) for r in reviews_collection.find({}).sort("created_at", -1)]
    return jsonify({"success": True, "reviews": docs})


@app.route("/admin/api/reviews/<review_id>", methods=["DELETE"])
@admin_required(api=True)
def admin_delete_review(review_id):
    if not USE_MONGO:
        return jsonify({"success": False, "error": "Database unavailable"}), 500
    reviews_collection.delete_one({"review_id": review_id})
    return jsonify({"success": True})


@app.route("/admin/api/coupons", methods=["GET"])
@admin_required(api=True)
def admin_list_coupons():
    if not USE_MONGO:
        return jsonify({"success": False, "error": "Database unavailable"}), 500
    docs = [serialize_doc(c) for c in coupons_collection.find({}).sort("created_at", -1)]
    return jsonify({"success": True, "coupons": docs})


@app.route("/admin/api/coupons", methods=["POST"])
@admin_required(api=True)
def admin_create_coupon():
    if not USE_MONGO:
        return jsonify({"success": False, "error": "Database unavailable"}), 500

    payload = request.get_json(silent=True) or {}
    code = (payload.get("code") or "").strip().upper()
    description = (payload.get("description") or "").strip()
    try:
        discount = int(payload.get("discount_percent", 10))
        if not (1 <= discount <= 90):
            raise ValueError()
    except (TypeError, ValueError):
        return jsonify({"success": False, "error": "Discount must be between 1% and 90%."}), 400

    if not code:
        return jsonify({"success": False, "error": "Coupon code is required."}), 400

    if coupons_collection.find_one({"code": code}):
        return jsonify({"success": False, "error": "Coupon code already exists."}), 400

    doc = {
        "coupon_id": f"CPN-{uuid.uuid4().hex[:5].upper()}",
        "code": code,
        "discount_percent": discount,
        "description": description or f"{discount}% discount on Kolhapuri collection",
        "active": True,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    coupons_collection.insert_one(doc)
    return jsonify({"success": True, "coupon": serialize_doc(doc)}), 201


@app.route("/admin/api/coupons/<coupon_id>/toggle", methods=["PUT"])
@admin_required(api=True)
def admin_toggle_coupon(coupon_id):
    if not USE_MONGO:
        return jsonify({"success": False, "error": "Database unavailable"}), 500

    coupon = coupons_collection.find_one({"coupon_id": coupon_id})
    if not coupon:
        return jsonify({"success": False, "error": "Coupon not found."}), 404
    new_active = not bool(coupon.get("active", True))
    coupons_collection.update_one({"coupon_id": coupon_id}, {"$set": {"active": new_active}})
    return jsonify({"success": True, "active": new_active})


@app.route("/admin/api/coupons/<coupon_id>", methods=["DELETE"])
@admin_required(api=True)
def admin_delete_coupon(coupon_id):
    if not USE_MONGO:
        return jsonify({"success": False, "error": "Database unavailable"}), 500
    coupons_collection.delete_one({"coupon_id": coupon_id})
    return jsonify({"success": True})


@app.route("/admin/api/settings", methods=["GET", "POST"])
@admin_required(api=True)
def admin_settings():
    if not USE_MONGO:
        return jsonify({"success": False, "error": "Database unavailable"}), 500

    if request.method == "POST":
        payload = request.get_json(silent=True) or {}
        update_doc = {
            "store_name": (payload.get("store_name") or "PS Kolhapuri").strip(),
            "tagline": (payload.get("tagline") or "Est. 1924 • Handcrafted Heritage Footwear").strip(),
            "free_shipping_threshold": int(payload.get("free_shipping_threshold") or 1999),
            "support_email": (payload.get("support_email") or "artisan@pskolhapuri.com").strip(),
            "workshop_address": (payload.get("workshop_address") or "").strip(),
        }
        settings_collection.update_one(
            {"_id": "store_settings"}, {"$set": update_doc}, upsert=True
        )
        return jsonify({"success": True, "settings": update_doc})

    doc = settings_collection.find_one({"_id": "store_settings"}) or {}
    doc.pop("_id", None)
    return jsonify({"success": True, "settings": doc})


@app.route("/admin/export-report", methods=["GET"])
@admin_required(api=False)
def admin_export_report():
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        ["Product ID", "Name", "Sections", "Category", "Style", "Color", "Price (INR)", "Stock", "Tag"]
    )
    if USE_MONGO:
        for p in chappals_collection.find({}):
            writer.writerow(
                [
                    p.get("product_id", ""),
                    p.get("name", ""),
                    ", ".join(p.get("sections", [])),
                    p.get("category", ""),
                    p.get("style", ""),
                    p.get("color", ""),
                    p.get("price", 0),
                    p.get("stock", 0),
                    p.get("tag", ""),
                ]
            )

    csv_data = output.getvalue()
    return Response(
        csv_data,
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=ps_kolhapuri_inventory_report.csv"},
    )


if __name__ == "__main__":
    app.run(debug=True)
