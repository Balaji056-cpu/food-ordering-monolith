
from flask import Flask, render_template, request, redirect, url_for, session, flash
import sqlite3
import os
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "food-ordering-demo-secret")

DATABASE = "food_ordering.db"

def get_db():
    db = sqlite3.connect(DATABASE)
    db.row_factory = sqlite3.Row
    return db

def init_db():
    db = get_db()

    db.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL
        )
    """)

    db.execute("""
        CREATE TABLE IF NOT EXISTS restaurants (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            location TEXT NOT NULL
        )
    """)

    db.execute("""
        CREATE TABLE IF NOT EXISTS menu (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            restaurant_id INTEGER,
            name TEXT NOT NULL,
            price REAL NOT NULL
        )
    """)

    db.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            total REAL,
            status TEXT DEFAULT 'Order Placed'
        )
    """)

    db.execute("""
        CREATE TABLE IF NOT EXISTS order_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER,
            item_name TEXT,
            price REAL,
            quantity INTEGER
        )
    """)

    count = db.execute(
        "SELECT COUNT(*) FROM restaurants"
    ).fetchone()[0]

    if count == 0:
        db.execute(
            "INSERT INTO restaurants (name, location) VALUES (?, ?)",
            ("Campus Cafe", "Karunya Campus")
        )

        restaurant_id = db.execute(
            "SELECT id FROM restaurants WHERE name = ?",
            ("Campus Cafe",)
        ).fetchone()["id"]

        foods = [
            ("Chicken Biriyani", 150),
            ("Veg Fried Rice", 100),
            ("Chicken Fried Rice", 130),
            ("Paneer Butter Masala", 140),
            ("Masala Dosa", 60),
            ("Burger", 90),
            ("Pizza", 180),
            ("Fresh Juice", 50)
        ]

        db.executemany(
            "INSERT INTO menu (restaurant_id, name, price) VALUES (?, ?, ?)",
            [(restaurant_id, name, price) for name, price in foods]
        )

    db.commit()
    db.close()


@app.route("/")
def home():
    db = get_db()
    restaurants = db.execute(
        "SELECT * FROM restaurants"
    ).fetchall()
    db.close()
    return render_template("home.html", restaurants=restaurants)


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form["name"].strip()
        email = request.form["email"].strip().lower()
        password = request.form["password"]

        if not name or not email or len(password) < 6:
            flash("Enter valid details. Password must have 6 characters.")
            return redirect(url_for("register"))

        db = get_db()
        try:
            db.execute(
                "INSERT INTO users (name, email, password) VALUES (?, ?, ?)",
                (name, email, generate_password_hash(password))
            )
            db.commit()
            flash("Registration successful! Please login.")
            return redirect(url_for("login"))
        except sqlite3.IntegrityError:
            flash("Email already registered.")
        finally:
            db.close()

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form["email"].strip().lower()
        password = request.form["password"]

        db = get_db()
        user = db.execute(
            "SELECT * FROM users WHERE email = ?", (email,)
        ).fetchone()
        db.close()

        if user and check_password_hash(user["password"], password):
            session["user_id"] = user["id"]
            session["user_name"] = user["name"]
            return redirect(url_for("home"))

        flash("Invalid email or password.")

    return render_template("register.html", login_mode=True)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))


@app.route("/menu/<int:restaurant_id>")
def menu(restaurant_id):
    db = get_db()
    restaurant = db.execute(
        "SELECT * FROM restaurants WHERE id = ?", (restaurant_id,)
    ).fetchone()

    foods = db.execute(
        "SELECT * FROM menu WHERE restaurant_id = ?", (restaurant_id,)
    ).fetchall()
    db.close()

    if not restaurant:
        return "Restaurant not found", 404

    return render_template(
        "menu.html", restaurant=restaurant, foods=foods
    )


@app.route("/add-to-cart/<int:item_id>")
def add_to_cart(item_id):
    if "user_id" not in session:
        flash("Please login before adding food to your cart.")
        return redirect(url_for("login"))

    db = get_db()
    item = db.execute(
        "SELECT * FROM menu WHERE id = ?", (item_id,)
    ).fetchone()
    db.close()

    if not item:
        return "Food item not found", 404

    cart = session.get("cart", {})
    key = str(item_id)
    cart[key] = cart.get(key, 0) + 1
    session["cart"] = cart

    flash("Food added to cart!")
    return redirect(request.referrer or url_for("home"))


@app.route("/cart")
def cart():
    cart_items = []
    total = 0

    db = get_db()
    for item_id, quantity in session.get("cart", {}).items():
        item = db.execute(
            "SELECT * FROM menu WHERE id = ?", (int(item_id),)
        ).fetchone()

        if item:
            subtotal = item["price"] * quantity
            cart_items.append({
                "id": item["id"],
                "name": item["name"],
                "price": item["price"],
                "quantity": quantity,
                "subtotal": subtotal
            })
            total += subtotal

    db.close()
    return render_template(
        "cart.html", cart_items=cart_items, total=total
    )


@app.route("/remove/<int:item_id>")
def remove(item_id):
    cart = session.get("cart", {})
    cart.pop(str(item_id), None)
    session["cart"] = cart
    return redirect(url_for("cart"))


@app.route("/place-order", methods=["POST"])
def place_order():
    if "user_id" not in session:
        return redirect(url_for("login"))

    cart_items = session.get("cart", {})
    if not cart_items:
        flash("Your cart is empty.")
        return redirect(url_for("cart"))

    db = get_db()
    order_details = []
    total = 0

    for item_id, quantity in cart_items.items():
        item = db.execute(
            "SELECT * FROM menu WHERE id = ?", (int(item_id),)
        ).fetchone()

        if item:
            order_details.append((item, quantity))
            total += item["price"] * quantity

    if not order_details:
        db.close()
        session["cart"] = {}
        return redirect(url_for("cart"))

    cursor = db.execute(
        "INSERT INTO orders (user_id, total) VALUES (?, ?)",
        (session["user_id"], total)
    )
    order_id = cursor.lastrowid

    for item, quantity in order_details:
        db.execute("""
            INSERT INTO order_items
            (order_id, item_name, price, quantity)
            VALUES (?, ?, ?, ?)
        """, (order_id, item["name"], item["price"], quantity))

    db.commit()
    db.close()

    session["cart"] = {}
    flash("Order placed successfully!")
    return redirect(url_for("order_detail", order_id=order_id))


@app.route("/orders")
def orders():
    if "user_id" not in session:
        return redirect(url_for("login"))

    db = get_db()
    user_orders = db.execute(
        "SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC",
        (session["user_id"],)
    ).fetchall()
    db.close()

    return render_template("orders.html", orders=user_orders)


@app.route("/order/<int:order_id>")
def order_detail(order_id):
    if "user_id" not in session:
        return redirect(url_for("login"))

    db = get_db()
    order = db.execute(
        "SELECT * FROM orders WHERE id = ? AND user_id = ?",
        (order_id, session["user_id"])
    ).fetchone()

    if not order:
        db.close()
        return "Order not found", 404

    items = db.execute(
        "SELECT * FROM order_items WHERE order_id = ?",
        (order_id,)
    ).fetchall()
    db.close()

    return render_template(
        "order_detail.html", order=order, items=items
    )


init_db()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
