import os
from flask import Flask, render_template, request, redirect, url_for, session, jsonify, flash
from pymongo import MongoClient
from bson.objectid import ObjectId
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.urandom(24)

MONGO_URI = "mongodb://localhost:27017/"
MONGO_DB_NAME = "PSkolhapuri"
USE_MONGO = False
mongo_client = None
mongo_db = None
users_collection = None
chappals_collection = None




def init_mongo_connection():
    global USE_MONGO, mongo_client, mongo_db, users_collection, chappals_collection
    if not MONGO_URI:
        return

    try:
        mongo_client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
        mongo_client.server_info()
        mongo_db = mongo_client[MONGO_DB_NAME]
        users_collection = mongo_db["users"]
        chappals_collection = mongo_db["chappals"]
        users_collection.create_index("email", unique=True)
        chappals_collection.create_index("product_id", unique=True)
        USE_MONGO = True
        print("MongoDB connected to", MONGO_DB_NAME)
    except Exception as e:
        print("MongoDB connection failed:", e)
        USE_MONGO = False


def get_cart_count(cart=None):
    cart = cart or session.get("cart", {})
    return sum(cart.values())


def get_page_context():
    cart = session.get("cart", {})
    return {
        "user_name": session.get("user_name"),
        "cart_count": get_cart_count(cart),
    }


def get_products():
    return list(chappals_collection.find({}))


def get_product(product_id):
    return chappals_collection.find_one({'product_id': product_id})


def get_current_user(user_id):
    if not USE_MONGO:
        return None

    try:
        return users_collection.find_one({'_id': ObjectId(user_id)})
    except Exception:
        return None


def init_mongo():
    if not USE_MONGO:
        return

    # Ensure sample chappal data exists in MongoDB
    for product in PRODUCTS.values():
        chappals_collection.update_one(
            {'product_id': product['id']},
            {'$set': product},
            upsert=True
        )


def init_db():
    init_mongo_connection()


init_db()


@app.route('/')
def index():
    context = get_page_context()
    return render_template('index.html', products=get_products(), **context)

@app.route('/home')
def home():
    if 'user_id' not in session:
        flash("Please sign in to access your home page.", "info")
        return redirect(url_for('login'))

    context = get_page_context()
    return render_template('Home_page.html', **context)

@app.route('/profile', methods=['GET', 'POST'])
def profile():
    if 'user_id' not in session:
        flash("Please sign in to access your profile.", "info")
        return redirect(url_for('login'))

    user = get_current_user(session['user_id'])

    if not user:
        session.clear()
        flash("User session could not be validated. Please sign in again.", "error")
        return redirect(url_for('login'))

    if request.method == 'POST':
        fullname = request.form.get('fullname')
        email = request.form.get('email')
        mobile = request.form.get('mobile', '')
        address = request.form.get('address', '')

        if not fullname or not email:
            flash("Full name and email are required.", "error")
            return redirect(url_for('profile'))

        existing = users_collection.find_one({'email': email})
        if existing and str(existing['_id']) != str(user['_id']):
            flash("This email is already registered.", "error")
            return redirect(url_for('profile'))

        users_collection.update_one(
            {'_id': user['_id']},
            {'$set': {
                'fullname': fullname,
                'email': email,
                'mobile': mobile,
                'address': address
            }}
        )

        session['user_name'] = fullname
        session['user_email'] = email
        flash("Your details have been updated.", "success")
        return redirect(url_for('profile'))

    return render_template(
        'profile_page.html',
        user_name=user['fullname'],
        user_email=user['email'],
        mobile=user.get('mobile', ''),
        address=user.get('address', '')
    )

@app.route('/mens')
def mens_section():
    return render_template('Mens_section.html')

@app.route('/womens')
def womens_section():
    return render_template('Womens_section.html')

@app.route('/categories')
def categories():
    return render_template('Categories.html')

@app.route('/festive')
def festive_section():
    return render_template('Festive.html')

@app.route('/cart')
def cart():
    return render_template('Cart.html')



@app.route('/register', methods=['GET', 'POST'])
def register():
    if 'user_id' in session:
        return redirect(url_for('home'))
        
    if request.method == 'POST':
        fullname = request.form.get('fullname')
        email = request.form.get('email')
        password = request.form.get('password')
        confirm_password = request.form.get('confirm_password')
        
        if not fullname or not email or not password:
            flash("All fields are required.", "error")
            return redirect(url_for('register'))
            
        if password != confirm_password:
            flash("Passwords do not match.", "error")
            return redirect(url_for('register'))
            
        hashed_password = generate_password_hash(password)

        if not USE_MONGO:
            flash("MongoDB is not configured. Please set MONGODB_URI.", "error")
            return redirect(url_for('register'))

        try:
            result = users_collection.insert_one({
                'fullname': fullname,
                'email': email,
                'password': hashed_password,
                'mobile': '',
                'address': '',
                'role' : 'customer'
            })
            session['user_id'] = str(result.inserted_id)
            session['user_name'] = fullname
            session['user_email'] = email
            session['role'] = 'customer'
            flash("Welcome to Prasad Shoes! Your account has been created.", "success")
            return redirect(url_for('home'))
        except Exception:
            flash("Email address already registered.", "error")
            return redirect(url_for('register'))
            
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if 'user_id' in session:
        return redirect(url_for('home'))
        
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        
        if not email or not password:
            flash("Please enter both email and password.", "error")
            return redirect(url_for('login'))

        if not USE_MONGO:
            flash("MongoDB is not configured. Please set MONGODB_URI.", "error")
            return redirect(url_for('login'))

        user = users_collection.find_one({'email': email})
        
        if user and check_password_hash(user['password'], password):

            session['user_id'] = str(user['_id'])
            session['user_name'] = user['fullname']
            session['user_email'] = email
            session['role'] = user.get('role', 'customer')
            print("User Role:", session['role'])

            flash("Welcome back!", "success")

            if session['role'] == 'admin':
                return redirect(url_for('admin_dashboard'))

            return redirect(url_for('home'))
        else:
            flash("Invalid email or password.", "error")
            return redirect(url_for('login'))
            
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.pop('user_id', None)
    session.pop('user_name', None)
    flash("You have been signed out.", "success")
    return redirect(url_for('index'))

@app.route('/add-to-cart', methods=['POST'])
def add_to_cart():
    product_id = request.json.get('product_id')
    product = get_product(product_id)
    if not product:
        return jsonify({"success": False, "error": "Invalid product ID"}), 400
        
    cart = session.get('cart', {})
    cart[product_id] = cart.get(product_id, 0) + 1
    session['cart'] = cart

    return jsonify({"success": True, "cart_count": get_cart_count(cart)})

@app.route('/remove-from-cart', methods=['POST'])
def remove_from_cart():
    product_id = request.json.get('product_id')
    cart = session.get('cart', {})
    if product_id in cart:
        if cart[product_id] > 1:
            cart[product_id] -= 1
        else:
            del cart[product_id]
        session['cart'] = cart
        
    cart_count = sum(cart.values())
    return jsonify({"success": True, "cart_count": cart_count})

@app.route('/cart-details')
def cart_details():
    cart = session.get('cart', {})
    cart_items = []
    total = 0

    for pid, qty in cart.items():
        product = get_product(pid)
        if not product:
            continue

        subtotal = product['price'] * qty
        total += subtotal
        cart_items.append({
            "id": pid,
            "name": product['name'],
            "price": product['price'],
            "qty": qty,
            "image_url": product['image_url'],
            "subtotal": subtotal
        })

    return jsonify({
        "items": cart_items,
        "total": total,
        "count": get_cart_count(cart)
    })

@app.route('/checkout', methods=['POST'])
def checkout():
    session.pop('cart', None)
    flash("Thank you for your order! Your handcrafted Kolhapuris are on the way.", "success")
    return jsonify({"success": True})

@app.route('/admin')
def admin_dashboard():

    if 'user_id' not in session:
        return redirect(url_for('login'))

    if session.get('role') != 'admin':
        return "Access Denied", 403

    return render_template('admin/dashboard.html')

if __name__ == '__main__':
    app.run(debug=True)
