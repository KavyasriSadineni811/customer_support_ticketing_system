from flask import Flask, render_template, request, redirect, url_for, session, flash, Response, jsonify
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime
import os, sqlite3, csv
from io import StringIO, BytesIO
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

app = Flask(__name__)
app.secret_key = "secret_key_change_this"

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DB_PATH = os.path.join(BASE_DIR, "system.db")
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///" + DB_PATH
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db = SQLAlchemy(app)


# -------------------
# MODELS
# -------------------
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)
    tickets = db.relationship("Ticket", backref="user", lazy=True)


class Ticket(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=False)
    category = db.Column(db.String(100))
    priority = db.Column(db.String(50))
    status = db.Column(db.String(50), default="Open")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)


# -------------------
# ROUTES
# -------------------
@app.route("/")
def index():
    if "user_id" in session:
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form["username"].strip()
        password = request.form["password"]

        if not username or not password:
            flash("Please provide username and password", "danger")
            return redirect(url_for("register"))

        existing = User.query.filter_by(username=username).first()
        if existing:
            flash("Username already exists.", "danger")
            return redirect(url_for("register"))

        hashed = generate_password_hash(password)
        user = User(username=username, password=hashed)
        db.session.add(user)
        db.session.commit()
        flash("Registration successful! Please login.", "success")
        return redirect(url_for("login"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form["username"].strip()
        password = request.form["password"]

        user = User.query.filter_by(username=username).first()
        if not user:
            flash("Invalid username or password", "danger")
            return redirect(url_for("login"))

        try:
            valid = check_password_hash(user.password, password)
        except ValueError:
            valid = (user.password == password)

        if valid:
            session["user_id"] = user.id
            session["username"] = user.username
            flash("Login successful!", "success")
            return redirect(url_for("dashboard"))
        else:
            flash("Invalid username or password", "danger")
            return redirect(url_for("login"))

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("login"))


# -------------------
# DASHBOARD + FILTERS
# -------------------
@app.route("/dashboard")
def dashboard():
    if "user_id" not in session:
        flash("Please log in first!", "warning")
        return redirect(url_for("login"))

    user_id = session["user_id"]

    status_filter = request.args.get("status", "")
    priority_filter = request.args.get("priority", "")
    search_query = request.args.get("q", "")

    tickets_query = Ticket.query.filter_by(user_id=user_id)

    if status_filter:
        tickets_query = tickets_query.filter(Ticket.status == status_filter)
    if priority_filter:
        tickets_query = tickets_query.filter(Ticket.priority == priority_filter)
    if search_query:
        tickets_query = tickets_query.filter(Ticket.title.contains(search_query))

    tickets = tickets_query.order_by(Ticket.created_at.desc()).all()

    stats = {
        "total": Ticket.query.filter_by(user_id=user_id).count(),
        "open": Ticket.query.filter_by(user_id=user_id, status="Open").count(),
        "in_progress": Ticket.query.filter_by(user_id=user_id, status="In Progress").count(),
        "closed": Ticket.query.filter_by(user_id=user_id, status="Closed").count(),
    }

    return render_template(
        "dashboard.html",
        username=session.get("username"),
        tickets=tickets,
        stats=stats,
        status_filter=status_filter,
        priority_filter=priority_filter,
        search_query=search_query
    )


# -------------------
# CRUD
# -------------------
@app.route("/add", methods=["GET", "POST"])
def add_ticket():
    if "user_id" not in session:
        return redirect(url_for("login"))

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        category = request.form.get("category", "").strip()
        description = request.form.get("description", "").strip()
        priority = request.form.get("priority", "Low")

        if not title or not description:
            flash("Title and description are required.", "danger")
            return redirect(url_for("add_ticket"))

        t = Ticket(
            title=title,
            category=category or "General",
            description=description,
            priority=priority,
            status="Open",
            user_id=session["user_id"],
        )
        db.session.add(t)
        db.session.commit()
        flash("Ticket created successfully!", "success")
        return redirect(url_for("dashboard"))

    return render_template("create_ticket.html")


@app.route("/edit/<int:ticket_id>", methods=["GET", "POST"])
def edit_ticket(ticket_id):
    if "user_id" not in session:
        return redirect(url_for("login"))

    ticket = Ticket.query.get_or_404(ticket_id)
    if ticket.user_id != session["user_id"]:
        return "Unauthorized", 403

    if request.method == "POST":
        ticket.title = request.form.get("title", ticket.title).strip()
        ticket.category = request.form.get("category", ticket.category).strip()
        ticket.priority = request.form.get("priority", ticket.priority)
        ticket.status = request.form.get("status", ticket.status)
        ticket.description = request.form.get("description", ticket.description).strip()
        db.session.commit()
        flash("Ticket updated successfully!", "success")
        return redirect(url_for("dashboard"))

    return render_template("edit_ticket.html", ticket=ticket)


@app.route("/delete/<int:ticket_id>", methods=["POST"])
def delete_ticket(ticket_id):
    if "user_id" not in session:
        return redirect(url_for("login"))

    ticket = Ticket.query.get_or_404(ticket_id)
    if ticket.user_id != session["user_id"]:
        return "Unauthorized", 403

    db.session.delete(ticket)
    db.session.commit()
    flash("Ticket deleted successfully!", "info")
    return redirect(url_for("dashboard"))


@app.route("/update_status/<int:ticket_id>", methods=["POST"])
def update_status(ticket_id):
    if "user_id" not in session:
        return redirect(url_for("login"))

    ticket = Ticket.query.get_or_404(ticket_id)
    new_status = request.form.get("status")
    if new_status in ["Open", "In Progress", "Resolved", "Closed"]:
        ticket.status = new_status
        db.session.commit()
    return redirect(url_for("dashboard"))


# -------------------
# EXPORT ROUTES
# -------------------
@app.route('/export/csv')
def export_csv():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    user_id = session['user_id']
    tickets = Ticket.query.filter_by(user_id=user_id).all()

    si = StringIO()
    cw = csv.writer(si)
    cw.writerow(['ID', 'Title', 'Category', 'Priority', 'Status', 'Description', 'Created At', 'Updated At'])
    for t in tickets:
        cw.writerow([t.id, t.title, t.category, t.priority, t.status, t.description, t.created_at, t.updated_at])

    output = si.getvalue()
    return Response(
        output,
        mimetype='text/csv',
        headers={'Content-Disposition': 'attachment; filename="tickets.csv"'}
    )


@app.route('/export/pdf')
def export_pdf():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    user_id = session['user_id']
    tickets = Ticket.query.filter_by(user_id=user_id).all()

    buffer = BytesIO()
    p = canvas.Canvas(buffer, pagesize=letter)
    width, height = letter

    y = height - 40
    p.setFont("Helvetica-Bold", 14)
    p.drawString(50, y, "Ticket Report")
    y -= 30

    p.setFont("Helvetica", 10)
    for t in tickets:
        p.drawString(50, y, f"ID: {t.id} | Title: {t.title} | Category: {t.category} | Priority: {t.priority} | Status: {t.status}")
        y -= 15
        p.drawString(70, y, f"Description: {t.description}")
        y -= 25
        if y < 50:
            p.showPage()
            y = height - 40

    p.save()
    buffer.seek(0)

    return Response(
        buffer,
        mimetype='application/pdf',
        headers={'Content-Disposition': 'attachment; filename="tickets.pdf"'}
    )


# -------------------
# ANALYTICS DATA
# -------------------
@app.route('/analytics-data')
def analytics_data():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    user_id = session['user_id']
    status_counts = db.session.execute(
        db.text("SELECT status, COUNT(*) as count FROM ticket WHERE user_id = :uid GROUP BY status"),
        {"uid": user_id}
    ).fetchall()

    status_labels = [row[0] for row in status_counts]
    status_values = [row[1] for row in status_counts]

    return jsonify({
        "status_labels": status_labels,
        "status_values": status_values
    })


# -------------------
# HELPER
# -------------------
def ensure_columns():
    if not os.path.exists(DB_PATH):
        return

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    try:
        cur.execute("PRAGMA table_info(ticket);")
        cols = [r[1] for r in cur.fetchall()]
    except sqlite3.OperationalError:
        cols = []

    if "created_at" not in cols:
        try:
            cur.execute("ALTER TABLE ticket ADD COLUMN created_at DATETIME;")
            conn.commit()
        except sqlite3.OperationalError:
            pass
    if "updated_at" not in cols:
        try:
            cur.execute("ALTER TABLE ticket ADD COLUMN updated_at DATETIME;")
            conn.commit()
        except sqlite3.OperationalError:
            pass

    conn.close()


# -------------------
# MAIN
# -------------------
if __name__ == "__main__":
    with app.app_context():
        db.create_all()
        ensure_columns()
    app.run(debug=True)
