from flask import Flask, render_template, request, redirect, url_for, jsonify
from pymongo import MongoClient
from datetime import datetime, date
from bson.objectid import ObjectId
import os

app = Flask(__name__)

# ========== Configuration ==========
# Use environment variable MONGODB_URI for production, else fallback to local
MONGODB_URI = os.environ.get("MONGODB_URI", "")
client = MongoClient(MONGODB_URI)
db = client['fineapp']
students_col = db['students']
borrowed_col = db['borrowed_items']
transactions_col = db['transactions']

FINE_PER_DAY = 5  # INR per overdue day

# ========== Utilities ==========
def calculate_overdue_and_fine(due_date_str):
    """
    due_date_str expected in ISO format YYYY-MM-DD
    Returns tuple (overdue_days, fine_amount)
    """
    try:
        due_date = datetime.strptime(due_date_str, "%Y-%m-%d").date()
    except Exception:
        return 0, 0
    today = date.today()
    delta = (today - due_date).days
    overdue_days = delta if delta > 0 else 0
    fine = overdue_days * FINE_PER_DAY
    return overdue_days, fine

# ========== Routes ==========
@app.route("/", methods=["GET", "POST"])
def index():
    # simple login by student_id
    if request.method == "POST":
        student_id = request.form.get("student_id", "").strip()
        if not student_id:
            return render_template("index.html", error="Enter student ID")
        # check if student exists
        student = students_col.find_one({"student_id": student_id})
        if not student:
            return render_template("index.html", error="Student not found")
        return redirect(url_for("dashboard", student_id=student_id))
    return render_template("index.html")

@app.route("/dashboard/<student_id>")
def dashboard(student_id):
    student = students_col.find_one({"student_id": student_id})
    if not student:
        return "Student not found", 404

    # fetch borrowed items for this student
    items_cursor = borrowed_col.find({"student_id": student_id})
    items = []
    total_fine = 0
    for it in items_cursor:
        due = it.get("due_date")  # stored as "YYYY-MM-DD"
        overdue_days, fine = calculate_overdue_and_fine(due)
        paid = it.get("fine_paid", False)
        item_obj = {
            "id": str(it.get("_id")),
            "title": it.get("title"),
            "due_date": due,
            "overdue_days": overdue_days,
            "fine": fine,
            "fine_paid": paid
        }
        if not paid:
            total_fine += fine
        items.append(item_obj)

    return render_template("dashboard.html",
                           student=student,
                           items=items,
                           total_fine=total_fine)

# Payment endpoint (simulated)
@app.route("/pay", methods=["POST"])
def pay():
    """
    Simulated payment endpoint:
    Payload: { "student_id": "...", "item_id": "...", "amount": <int> }
    In a real flow you'd create an order with a payment gateway, send
    details to frontend, verify payment signature/webhook etc.
    """
    data = request.get_json()
    if not data:
        return jsonify({"success": False, "msg": "Invalid payload"}), 400

    student_id = data.get("student_id")
    item_id = data.get("item_id")
    amount = data.get("amount", 0)

    # Basic validation
    try:
        obj_id = ObjectId(item_id)
    except Exception:
        return jsonify({"success": False, "msg": "Invalid item id"}), 400

    item = borrowed_col.find_one({"_id": obj_id, "student_id": student_id})
    if not item:
        return jsonify({"success": False, "msg": "Borrowed item not found"}), 404

    overdue_days, fine = calculate_overdue_and_fine(item.get("due_date"))
    if fine != amount:
        # optional: allow partial payments or prevent
        return jsonify({"success": False, "msg": "Amount mismatch", "expected": fine}), 400

    # Simulate successful payment:
    # - mark item fine_paid True
    borrowed_col.update_one({"_id": obj_id}, {"$set": {"fine_paid": True}})
    # - log transaction
    tx = {
        "student_id": student_id,
        "item_id": item_id,
        "amount": amount,
        "timestamp": datetime.utcnow(),
        "provider": "SIMULATED",
        "status": "SUCCESS"
    }
    transactions_col.insert_one(tx)

    return jsonify({"success": True, "msg": "Payment successful", "transaction": str(tx.get("_id", ""))})

# Endpoint to get item fine (AJAX)
@app.route("/item_fine/<item_id>")
def item_fine(item_id):
    try:
        obj_id = ObjectId(item_id)
    except Exception:
        return jsonify({"ok": False, "msg": "Invalid id"}), 400

    it = borrowed_col.find_one({"_id": obj_id})
    if not it:
        return jsonify({"ok": False, "msg": "Not found"}), 404

    overdue_days, fine = calculate_overdue_and_fine(it.get("due_date"))
    return jsonify({"ok": True, "overdue_days": overdue_days, "fine": fine, "fine_paid": it.get("fine_paid", False)})

if __name__ == "__main__":
    app.run(debug=True)
