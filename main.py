import os
import sqlite3
from datetime import date, timedelta, datetime
from typing import List
import requests
import stripe
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

try:
    import psycopg2
    from psycopg2.extras import RealDictCursor
except ImportError:
    psycopg2 = None

app = FastAPI(title="Cornwall Islamic Foundation (CIF) — Tuition & Billing System")

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
USE_POSTGRES = bool(DATABASE_URL and psycopg2 is not None)
SQLITE_PATH = "cif_billing_local.db"

ADMIN_PASSWORD = os.getenv("CIF_ADMIN_PASSWORD", "cif2026admin")
MOODLE_URL = os.getenv("MOODLE_URL", "https://lms.cornwallislamicfoundation.ca")
MOODLE_TOKEN = os.getenv("MOODLE_TOKEN", "")
STRIPE_SECRET_KEY = os.getenv("STRIPE_SECRET_KEY", "")
STRIPE_WEBHOOK_SECRET = os.getenv("STRIPE_WEBHOOK_SECRET", "")
stripe.api_key = STRIPE_SECRET_KEY

def get_conn():
    if USE_POSTGRES:
        return psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)
    conn = sqlite3.connect(SQLITE_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn

def sql_q(query: str) -> str:
    return query if USE_POSTGRES else query.replace("%s", "?")

def init_db():
    conn = get_conn()
    cur = conn.cursor()
    if USE_POSTGRES:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS families (
            family_id SERIAL PRIMARY KEY,
            primary_parent_name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            phone TEXT DEFAULT '',
            payment_method TEXT NOT NULL DEFAULT 'Canadian PAD (ACSS)',
            auto_pay BOOLEAN NOT NULL DEFAULT TRUE,
            status TEXT NOT NULL DEFAULT 'Pending Review',
            moodle_synced BOOLEAN NOT NULL DEFAULT FALSE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS programs (
            program_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            annual_fee NUMERIC(10, 2) NOT NULL,
            registration_fee NUMERIC(10, 2) NOT NULL DEFAULT 100.00,
            moodle_cohort_id TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS students (
            student_id SERIAL PRIMARY KEY,
            family_id INTEGER NOT NULL REFERENCES families(family_id) ON DELETE CASCADE,
            full_name TEXT NOT NULL,
            grade_level TEXT NOT NULL,
            moodle_user_id INTEGER
        );
        CREATE TABLE IF NOT EXISTS enrollments (
            enrollment_id SERIAL PRIMARY KEY,
            student_id INTEGER NOT NULL REFERENCES students(student_id) ON DELETE CASCADE,
            program_id TEXT NOT NULL REFERENCES programs(program_id),
            plan_type TEXT NOT NULL,
            registration_fee NUMERIC(10, 2) NOT NULL DEFAULT 100.00,
            discount_amount NUMERIC(10, 2) NOT NULL DEFAULT 0.00,
            net_tuition NUMERIC(10, 2) NOT NULL
        );
        CREATE TABLE IF NOT EXISTS invoices (
            invoice_id SERIAL PRIMARY KEY,
            family_id INTEGER NOT NULL REFERENCES families(family_id) ON DELETE CASCADE,
            category TEXT NOT NULL DEFAULT 'Tuition',
            installment_number INTEGER NOT NULL,
            description TEXT NOT NULL,
            amount_due NUMERIC(10, 2) NOT NULL,
            late_fee NUMERIC(10, 2) NOT NULL DEFAULT 0.00,
            due_date DATE NOT NULL,
            status TEXT NOT NULL DEFAULT 'Scheduled'
        );
        CREATE TABLE IF NOT EXISTS transactions (
            tx_id SERIAL PRIMARY KEY,
            invoice_id INTEGER NOT NULL REFERENCES invoices(invoice_id) ON DELETE CASCADE,
            amount_paid NUMERIC(10, 2) NOT NULL,
            payment_method TEXT NOT NULL,
            reference_code TEXT NOT NULL,
            paid_at TIMESTAMP NOT NULL
        );
        """)
    else:
        cur.executescript("""
        CREATE TABLE IF NOT EXISTS families (
            family_id INTEGER PRIMARY KEY AUTOINCREMENT,
            primary_parent_name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            phone TEXT DEFAULT '',
            payment_method TEXT NOT NULL DEFAULT 'Canadian PAD (ACSS)',
            auto_pay INTEGER NOT NULL DEFAULT 1,
            status TEXT NOT NULL DEFAULT 'Pending Review',
            moodle_synced INTEGER NOT NULL DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS programs (
            program_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            annual_fee REAL NOT NULL,
            registration_fee REAL NOT NULL DEFAULT 100.0,
            moodle_cohort_id TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS students (
            student_id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id INTEGER NOT NULL REFERENCES families(family_id) ON DELETE CASCADE,
            full_name TEXT NOT NULL,
            grade_level TEXT NOT NULL,
            moodle_user_id INTEGER
        );
        CREATE TABLE IF NOT EXISTS enrollments (
            enrollment_id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL REFERENCES students(student_id) ON DELETE CASCADE,
            program_id TEXT NOT NULL REFERENCES programs(program_id),
            plan_type TEXT NOT NULL,
            registration_fee REAL NOT NULL DEFAULT 100.0,
            discount_amount REAL NOT NULL DEFAULT 0.0,
            net_tuition REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS invoices (
            invoice_id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id INTEGER NOT NULL REFERENCES families(family_id) ON DELETE CASCADE,
            category TEXT NOT NULL DEFAULT 'Tuition',
            installment_number INTEGER NOT NULL,
            description TEXT NOT NULL,
            amount_due REAL NOT NULL,
            late_fee REAL NOT NULL DEFAULT 0.0,
            due_date TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Scheduled'
        );
        CREATE TABLE IF NOT EXISTS transactions (
            tx_id INTEGER PRIMARY KEY AUTOINCREMENT,
            invoice_id INTEGER NOT NULL REFERENCES invoices(invoice_id) ON DELETE CASCADE,
            amount_paid REAL NOT NULL,
            payment_method TEXT NOT NULL,
            reference_code TEXT NOT NULL,
            paid_at TEXT NOT NULL
        );
        """)

    programs_seed = [
        ("prog_g1_8", "Full-Time Academic (Grade 1–8)", 4500.00, 100.00, "cif_cohort_g1_8"),
        ("prog_quran", "Qur'an Hifz & Tajweed Track", 2400.00, 75.00, "cif_cohort_quran"),
        ("prog_weekend", "Weekend Islamic Studies", 950.00, 50.00, "cif_cohort_weekend"),
    ]
    for p in programs_seed:
        if USE_POSTGRES:
            cur.execute(
                "INSERT INTO programs (program_id, name, annual_fee, registration_fee, moodle_cohort_id) VALUES (%s, %s, %s, %s, %s) ON CONFLICT (program_id) DO NOTHING",
                p
            )
        else:
            cur.execute(
                "INSERT OR IGNORE INTO programs (program_id, name, annual_fee, registration_fee, moodle_cohort_id) VALUES (?, ?, ?, ?, ?)",
                p
            )

    conn.commit()
    cur.close()
    conn.close()

@app.on_event("startup")
def startup_event():
    init_db()

def sync_student_to_moodle(student_name: str, parent_email: str, cohort_idnumber: str):
    if not MOODLE_TOKEN:
        return None
    parts = student_name.strip().split(" ", 1)
    first_name = parts[0]
    last_name = parts[1] if len(parts) > 1 else "Student"
    username = f"{first_name.lower()}.{last_name.lower()}.{datetime.now().strftime('%H%M%S')}".replace(" ", "")

    endpoint = f"{MOODLE_URL.rstrip('/')}/webservice/rest/server.php"
    params = {
        "wstoken": MOODLE_TOKEN,
        "wsfunction": "core_user_create_users",
        "moodlewsrestformat": "json",
        "users[0][username]": username,
        "users[0][password]": "CifStudent@2026!",
        "users[0][firstname]": first_name,
        "users[0][lastname]": last_name,
        "users[0][email]": parent_email
    }
    try:
        res = requests.post(endpoint, data=params, timeout=10).json()
        if isinstance(res, list) and len(res) > 0 and "id" in res[0]:
            moodle_uid = res[0]["id"]
            cohort_params = {
                "wstoken": MOODLE_TOKEN,
                "wsfunction": "core_cohort_add_cohort_members",
                "moodlewsrestformat": "json",
                "members[0][cohorttype][type]": "idnumber",
                "members[0][cohorttype][value]": cohort_idnumber,
                "members[0][usertype][type]": "id",
                "members[0][usertype][value]": moodle_uid
            }
            requests.post(endpoint, data=cohort_params, timeout=10)
            return moodle_uid
    except Exception:
        pass
    return None

class StudentInput(BaseModel):
    name: str
    grade: str
    program_id: str

class EnrollmentPayload(BaseModel):
    parent_name: str
    parent_email: str
    parent_phone: str = ""
    plan_type: str
    payment_method: str
    auto_pay: bool = True
    bursary_code: str = ""
    students: List[StudentInput]

@app.get("/", response_class=HTMLResponse)
def serve_portal():
    storage_label = "PostgreSQL Cloud (Production)" if USE_POSTGRES else f"SQLite Local ({SQLITE_PATH})"
    return HTML_TEMPLATE.replace("__STORAGE_MODE__", storage_label)

@app.post("/api/enroll")
def create_enrollment(payload: EnrollmentPayload):
    if not payload.parent_name.strip() or not payload.parent_email.strip() or not payload.students:
        raise HTTPException(status_code=400, detail="Parent name, email, and at least one student are required.")

    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT * FROM programs")
    prog_map = {r["program_id"]: dict(r) for r in cur.fetchall()}

    bursary_valid = payload.bursary_code.strip().upper() == "CIFAID15"
    reg_fee_total = 0.0
    net_annual_tuition = 0.0
    itemized = []

    for idx, st_in in enumerate(payload.students):
        prog = prog_map.get(st_in.program_id)
        if not prog:
            raise HTTPException(status_code=400, detail="Invalid program selected.")
        base_fee = float(prog["annual_fee"])
        reg_fee = float(prog["registration_fee"])
        sib_rate = 0.10 if idx == 1 else (0.15 if idx >= 2 else 0.0)
        sib_disc = base_fee * sib_rate
        after_sib = base_fee - sib_disc
        burs_disc = after_sib * 0.15 if bursary_valid else 0.0
        total_disc = round(sib_disc + burs_disc, 2)
        net_fee = round(base_fee - total_disc, 2)

        reg_fee_total += reg_fee
        net_annual_tuition += net_fee
        itemized.append({
            "name": st_in.name.strip() or f"Student {idx+1}",
            "grade": st_in.grade,
            "program_id": st_in.program_id,
            "reg_fee": reg_fee,
            "discount_amount": total_disc,
            "net_tuition": net_fee
        })

    num_inst = 10 if payload.plan_type == "Monthly" else (2 if payload.plan_type == "Semi-Annual" else 1)
    per_inst = round(net_annual_tuition / num_inst, 2)
    ap_val = True if USE_POSTGRES else (1 if payload.auto_pay else 0)
    sync_val = False if USE_POSTGRES else 0

    try:
        if USE_POSTGRES:
            cur.execute(
                "INSERT INTO families (primary_parent_name, email, phone, payment_method, auto_pay, status, moodle_synced) VALUES (%s, %s, %s, %s, %s, 'Pending Review', %s) RETURNING family_id",
                (payload.parent_name.strip(), payload.parent_email.strip().lower(), payload.parent_phone.strip(), payload.payment_method, ap_val, sync_val)
            )
            fam_id = cur.fetchone()["family_id"]
        else:
            cur.execute(
                "INSERT INTO families (primary_parent_name, email, phone, payment_method, auto_pay, status, moodle_synced) VALUES (?, ?, ?, ?, ?, 'Pending Review', ?)",
                (payload.parent_name.strip(), payload.parent_email.strip().lower(), payload.parent_phone.strip(), payload.payment_method, ap_val, sync_val)
            )
            fam_id = cur.lastrowid

        for item in itemized:
            if USE_POSTGRES:
                cur.execute(
                    "INSERT INTO students (family_id, full_name, grade_level) VALUES (%s, %s, %s) RETURNING student_id",
                    (fam_id, item["name"], item["grade"])
                )
                sid = cur.fetchone()["student_id"]
            else:
                cur.execute(
                    "INSERT INTO students (family_id, full_name, grade_level) VALUES (?, ?, ?)",
                    (fam_id, item["name"], item["grade"])
                )
                sid = cur.lastrowid

            cur.execute(
                sql_q("INSERT INTO enrollments (student_id, program_id, plan_type, registration_fee, discount_amount, net_tuition) VALUES (%s, %s, %s, %s, %s, %s)"),
                (sid, item["program_id"], payload.plan_type, item["reg_fee"], item["discount_amount"], item["net_tuition"])
            )

        cur.execute(
            sql_q("INSERT INTO invoices (family_id, category, installment_number, description, amount_due, late_fee, due_date, status) VALUES (%s, 'Registration', 0, %s, %s, 0.0, %s, 'Scheduled')"),
            (fam_id, f"Annual Registration Fee ({len(itemized)} Student(s))", round(reg_fee_total, 2), str(date.today()))
        )

        for inst in range(1, num_inst + 1):
            if payload.plan_type == "Monthly":
                desc = f"Tuition Installment {inst} of 10"
                d_val = str(date(2026, 9, 1) + timedelta(days=30 * (inst - 1)))
            elif payload.plan_type == "Semi-Annual":
                desc = f"Semi-Annual Installment {inst} of 2"
                d_val = "2026-09-01" if inst == 1 else "2027-02-01"
            else:
                desc = "Single Annual Tuition (2026–27)"
                d_val = "2026-09-01"

            cur.execute(
                sql_q("INSERT INTO invoices (family_id, category, installment_number, description, amount_due, late_fee, due_date, status) VALUES (%s, 'Tuition', %s, %s, %s, 0.0, %s, 'Scheduled')"),
                (fam_id, inst, desc, per_inst, d_val)
            )

        conn.commit()
    except Exception as e:
        conn.rollback()
        if "unique" in str(e).lower():
            raise HTTPException(status_code=400, detail="A family account with this email already exists.")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        cur.close()
        conn.close()

    return {"account_id": f"FAM-{1000 + fam_id}", "due_today": round(reg_fee_total + per_inst, 2)}

@app.get("/api/parent")
def get_parent_account(email: str):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(sql_q("SELECT * FROM families WHERE email = %s"), (email.strip().lower(),))
    fam = cur.fetchone()
    if not fam:
        cur.close()
        conn.close()
        raise HTTPException(status_code=404, detail="Family account not found.")

    fam_dict = dict(fam)
    fam_id = fam_dict["family_id"]
    cur.execute(sql_q("SELECT * FROM students WHERE family_id = %s"), (fam_id,))
    students = [dict(r) for r in cur.fetchall()]
    cur.execute(sql_q("SELECT * FROM invoices WHERE family_id = %s ORDER BY due_date ASC, installment_number ASC"), (fam_id,))
    invoices = []
    for r in cur.fetchall():
        d = dict(r)
        d["amount_due"] = float(d["amount_due"])
        d["late_fee"] = float(d["late_fee"])
        d["due_date"] = str(d["due_date"])
        invoices.append(d)

    cur.close()
    conn.close()
    fam_dict["moodle_synced"] = bool(fam_dict["moodle_synced"])
    fam_dict["created_at"] = str(fam_dict["created_at"])
    return {"family": fam_dict, "students": students, "invoices": invoices}

@app.post("/api/invoices/{invoice_id}/pay")
def pay_invoice(invoice_id: int):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(sql_q("""
        SELECT i.*, f.payment_method
        FROM invoices i JOIN families f ON i.family_id = f.family_id
        WHERE i.invoice_id = %s
    """), (invoice_id,))
    inv = cur.fetchone()
    if not inv:
        cur.close()
        conn.close()
        raise HTTPException(status_code=404, detail="Invoice not found.")

    inv_d = dict(inv)
    total = float(inv_d["amount_due"]) + float(inv_d["late_fee"])
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cur.execute(sql_q("UPDATE invoices SET status = 'Paid' WHERE invoice_id = %s"), (invoice_id,))
    cur.execute(
        sql_q("INSERT INTO transactions (invoice_id, amount_paid, payment_method, reference_code, paid_at) VALUES (%s, %s, %s, %s, %s)"),
        (invoice_id, total, inv_d["payment_method"], f"WEB-{100000 + invoice_id}", now_str)
    )
    conn.commit()
    cur.close()
    conn.close()
    return {"status": "Paid"}

@app.get("/api/admin/families")
def admin_list_families(password: str):
    if password != ADMIN_PASSWORD:
        raise HTTPException(status_code=401, detail="Invalid admin passcode.")
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
        SELECT
            f.family_id, f.primary_parent_name, f.email, f.auto_pay, f.status, f.moodle_synced,
            COUNT(DISTINCT s.student_id) AS students_count,
            COALESCE((SELECT SUM(i.amount_due + i.late_fee) FROM invoices i WHERE i.family_id = f.family_id AND i.status != 'Waived'), 0) AS total_billed,
            COALESCE((SELECT SUM(i.amount_due + i.late_fee) FROM invoices i WHERE i.family_id = f.family_id AND i.status = 'Paid'), 0) AS total_collected
        FROM families f
        LEFT JOIN students s ON f.family_id = s.family_id
        GROUP BY f.family_id
        ORDER BY f.family_id ASC
    """)
    rows = []
    for r in cur.fetchall():
        d = dict(r)
        d["total_billed"] = float(d["total_billed"])
        d["total_collected"] = float(d["total_collected"])
        d["moodle_synced"] = bool(d["moodle_synced"])
        rows.append(d)
    cur.close()
    conn.close()
    return {"families": rows}

@app.post("/api/admin/families/{family_id}/approve")
def admin_approve_family(family_id: int, password: str):
    if password != ADMIN_PASSWORD:
        raise HTTPException(status_code=401, detail="Invalid admin passcode.")
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(sql_q("SELECT email FROM families WHERE family_id = %s"), (family_id,))
    fam = cur.fetchone()
    if not fam:
        cur.close()
        conn.close()
        raise HTTPException(status_code=404, detail="Family not found.")

    fam_email = dict(fam)["email"]
    cur.execute(sql_q("""
        SELECT s.student_id, s.full_name, p.moodle_cohort_id
        FROM students s
        JOIN enrollments e ON s.student_id = e.student_id
        JOIN programs p ON e.program_id = p.program_id
        WHERE s.family_id = %s
    """), (family_id,))
    for sr in cur.fetchall():
        sr_d = dict(sr)
        m_uid = sync_student_to_moodle(sr_d["full_name"], fam_email, sr_d["moodle_cohort_id"])
        cur.execute(sql_q("UPDATE students SET moodle_user_id = %s WHERE student_id = %s"), (m_uid or (5000 + sr_d["student_id"]), sr_d["student_id"]))

    sync_true = True if USE_POSTGRES else 1
    cur.execute(sql_q("UPDATE families SET status = 'Approved', moodle_synced = %s WHERE family_id = %s"), (sync_true, family_id))
    conn.commit()
    cur.close()
    conn.close()
    return {"status": "Approved"}

@app.post("/webhooks/stripe")
async def stripe_webhook(request: Request):
    payload = await request.body()
    sig_header = request.headers.get("stripe-signature")
    try:
        event = stripe.Webhook.construct_event(payload, sig_header, STRIPE_WEBHOOK_SECRET)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Webhook signature error: {exc}")

    if event["type"] in ("checkout.session.completed", "checkout.session.async_payment_succeeded", "payment_intent.succeeded"):
        data_obj = event["data"]["object"]
        invoice_id = data_obj.get("metadata", {}).get("invoice_id")
        amount_cents = data_obj.get("amount_total") or data_obj.get("amount") or 0
        if invoice_id:
            conn = get_conn()
            cur = conn.cursor()
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            cur.execute(sql_q("UPDATE invoices SET status = 'Paid' WHERE invoice_id = %s"), (int(invoice_id),))
            cur.execute(
                sql_q("INSERT INTO transactions (invoice_id, amount_paid, payment_method, reference_code, paid_at) VALUES (%s, %s, 'Stripe ACSS / Card', %s, %s)"),
                (int(invoice_id), round(amount_cents / 100.0, 2), data_obj.get("id", "STRIPE-TX"), now_str)
            )
            conn.commit()
            cur.close()
            conn.close()
    return {"received": True}

HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Cornwall Islamic Foundation (CIF) — Tuition & Billing Portal</title>
  <style>
    :root { --primary: #0f5132; --primary-dark: #0a3622; --accent: #d4af37; --bg: #f3f6f4; --card: #ffffff; --border: #dce3e0; }
    body { font-family: system-ui, -apple-system, sans-serif; background: var(--bg); margin: 0; color: #1f2937; }
    .topbar { background: var(--primary); color: #fff; padding: 18px 20px; border-bottom: 4px solid var(--accent); }
    .container { max-width: 920px; margin: 0 auto; padding: 16px; }
    .topbar h1 { margin: 0; font-size: 1.35rem; }
    .topbar p { margin: 4px 0 0; font-size: 0.85rem; opacity: 0.9; }
    .nav { display: flex; gap: 8px; margin-bottom: 16px; flex-wrap: wrap; }
    .nav button { flex: 1; min-width: 140px; padding: 11px 12px; border: 1px solid var(--border); background: #fff; border-radius: 8px; font-weight: 600; cursor: pointer; font-size: 0.9rem; }
    .nav button.active { background: var(--primary); color: #fff; border-color: var(--primary); }
    .card { background: var(--card); border: 1px solid var(--border); border-radius: 10px; padding: 18px; margin-bottom: 16px; box-shadow: 0 1px 3px rgba(0,0,0,0.04); }
    .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
    .grid-3 { display: grid; grid-template-columns: 2fr 1fr 2fr; gap: 10px; }
    @media (max-width: 680px) { .grid, .grid-3 { grid-template-columns: 1fr; } }
    label { display: block; font-size: 0.85rem; font-weight: 600; margin-bottom: 4px; color: #374151; }
    input, select { width: 100%; padding: 10px; border: 1px solid #cbd5e1; border-radius: 6px; box-sizing: border-box; font-size: 0.95rem; }
    .student-box { background: #f8fafc; border: 1px solid #e2e8f0; padding: 12px; border-radius: 8px; margin-bottom: 10px; }
    .btn { background: var(--primary); color: #fff; border: none; padding: 11px 16px; border-radius: 6px; font-weight: 600; cursor: pointer; }
    .btn:hover { background: var(--primary-dark); }
    .btn-sec { background: #e2e8f0; color: #1e293b; }
    .btn-sm { padding: 6px 10px; font-size: 0.85rem; }
    .row { display: flex; justify-content: space-between; padding: 7px 0; border-bottom: 1px dashed #e2e8f0; }
    .total { font-size: 1.1rem; font-weight: 700; color: var(--primary); border-bottom: none; padding-top: 10px; }
    .hidden { display: none; }
    .table-wrap { overflow-x: auto; }
    table { width: 100%; border-collapse: collapse; font-size: 0.88rem; }
    th, td { text-align: left; padding: 9px 8px; border-bottom: 1px solid #e2e8f0; }
    .badge { padding: 3px 8px; border-radius: 99px; font-size: 0.78rem; font-weight: 600; background: #e2e8f0; }
    .badge-paid { background: #dcfce7; color: #166534; }
  </style>
</head>
<body>
  <div class="topbar">
    <div class="container" style="padding:0;">
      <h1>Cornwall Islamic Foundation (CIF) — Tuition & Billing</h1>
      <p>Storage Mode: <strong>__STORAGE_MODE__</strong></p>
    </div>
  </div>

  <div class="container">
    <div class="nav">
      <button class="active" onclick="showTab('register', this)">1. Enrollment & Calculator</button>
      <button onclick="showTab('parent', this)">2. Parent Portal</button>
      <button onclick="showTab('admin', this)">3. Admin & Moodle</button>
    </div>

    <div id="tab-register">
      <div class="card">
        <h3 style="margin-top:0;">1. Primary Parent / Guardian</h3>
        <div class="grid">
          <div><label>Full Name *</label><input id="pName" placeholder="e.g., Yusuf Ahmed" /></div>
          <div><label>Email Address *</label><input id="pEmail" type="email" placeholder="yusuf@example.ca" /></div>
          <div><label>Mobile Phone</label><input id="pPhone" placeholder="613-555-0100" /></div>
          <div>
            <label>Installment Plan</label>
            <select id="pPlan" onchange="calc()">
              <option value="Monthly">Monthly (10 Installments: Sept – June)</option>
              <option value="Semi-Annual">Semi-Annual (2 Installments: Sept & Feb)</option>
              <option value="Annual">Single Annual Payment (100% Upfront)</option>
            </select>
          </div>
          <div>
            <label>Payment Method</label>
            <select id="pMethod">
              <option value="Canadian PAD (ACSS Direct Debit)">Canadian PAD (ACSS Direct Debit - 0% Fee)</option>
              <option value="Credit / Debit Card (Stripe)">Credit / Debit Card (Stripe)</option>
            </select>
          </div>
          <div>
            <label>Bursary / Financial Aid Code</label>
            <input id="pBursary" placeholder="Optional (Try CIFAID15)" oninput="calc()" />
          </div>
        </div>
      </div>

      <div class="card">
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px;">
          <h3 style="margin:0;">2. Students & Academic Tracks</h3>
          <button class="btn btn-sec btn-sm" onclick="addStudent()">+ Add Sibling</button>
        </div>
        <div id="studentsBox"></div>
      </div>

      <div class="card">
        <h3 style="margin-top:0;">3. Fee Summary (CAD)</h3>
        <div id="summaryBox"></div>
        <div style="margin-top:14px; text-align:right;">
          <button class="btn" onclick="submitEnrollment()">Authorize & Create Billing Schedule →</button>
        </div>
      </div>
    </div>

    <div id="tab-parent" class="hidden">
      <div class="card">
        <h3 style="margin-top:0;">Parent Self-Service Portal</h3>
        <div style="display:flex; gap:8px;">
          <input id="lookupEmail" placeholder="Enter registered parent email..." />
          <button class="btn" onclick="loadParent()">Load</button>
        </div>
      </div>
      <div id="parentContent"></div>
    </div>

    <div id="tab-admin" class="hidden">
      <div class="card">
        <h3 style="margin-top:0;">Admin Finance & Moodle Sync</h3>
        <div style="display:flex; gap:8px;">
          <input id="adminPass" type="password" placeholder="Admin Passcode (cif2026admin)" />
          <button class="btn" onclick="loadAdmin()">Unlock</button>
        </div>
      </div>
      <div id="adminContent"></div>
    </div>
  </div>

<script>
  const PROGRAMS = {
    "prog_g1_8": { name: "Full-Time Academic (Grade 1–8)", fee: 4500, reg: 100 },
    "prog_quran": { name: "Qur'an Hifz & Tajweed Track", fee: 2400, reg: 75 },
    "prog_weekend": { name: "Weekend Islamic Studies", fee: 950, reg: 50 }
  };
  const GRADES = ["JK","SK","Grade 1","Grade 2","Grade 3","Grade 4","Grade 5","Grade 6","Grade 7","Grade 8"];
  let students = [{ name: "", grade: "Grade 1", program_id: "prog_g1_8" }];

  function showTab(id, btn) {
    document.querySelectorAll(".nav button").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    ["register","parent","admin"].forEach(t => document.getElementById("tab-" + t).classList.toggle("hidden", t !== id));
  }

  function renderStudents() {
    document.getElementById("studentsBox").innerHTML = students.map((s, i) => `
      <div class="student-box">
        <div style="display:flex; justify-content:space-between; margin-bottom:8px;">
          <strong>Student #${i+1} ${i===1 ? '(10% Sibling Discount)' : i>=2 ? '(15% Sibling Discount)' : ''}</strong>
          ${students.length > 1 ? `<button class="btn btn-sec btn-sm" onclick="students.splice(${i},1); renderStudents();">Remove</button>` : ''}
        </div>
        <div class="grid-3">
          <input placeholder="Student Full Name *" value="${s.name}" oninput="students[${i}].name=this.value" />
          <select onchange="students[${i}].grade=this.value">
            ${GRADES.map(g => `<option ${s.grade===g?'selected':''}>${g}</option>`).join('')}
          </select>
          <select onchange="students[${i}].program_id=this.value; calc()">
            ${Object.entries(PROGRAMS).map(([k,v]) => `<option value="${k}" ${s.program_id===k?'selected':''}>${v.name} ($${v.fee}/yr)</option>`).join('')}
          </select>
        </div>
      </div>
    `).join("");
    calc();
  }

  function addStudent() {
    students.push({ name: "", grade: "Grade 1", program_id: "prog_g1_8" });
    renderStudents();
  }

  function calc() {
    let base = 0, reg = 0, sib = 0;
    students.forEach((s, i) => {
      const p = PROGRAMS[s.program_id];
      base += p.fee; reg += p.reg;
      if (i === 1) sib += p.fee * 0.10;
      if (i >= 2) sib += p.fee * 0.15;
    });
    const sub = base - sib;
    const burs = document.getElementById("pBursary").value.trim().toUpperCase() === "CIFAID15" ? sub * 0.15 : 0;
    const net = sub - burs;
    const plan = document.getElementById("pPlan").value;
    const count = plan === "Monthly" ? 10 : (plan === "Semi-Annual" ? 2 : 1);
    const inst = net / count;
    const due = reg + inst;

    document.getElementById("summaryBox").innerHTML = `
      <div class="row"><span>Base Annual Tuition</span><span>$${base.toFixed(2)}</span></div>
      <div class="row"><span>Sibling Discount</span><span>-$${sib.toFixed(2)}</span></div>
      <div class="row"><span>Bursary Aid</span><span>-$${burs.toFixed(2)}</span></div>
      <div class="row"><span>One-Time Registration Fees</span><span>$${reg.toFixed(2)}</span></div>
      <div class="row"><span>Installment Schedule (${count} payments)</span><span>$${inst.toFixed(2)} / installment</span></div>
      <div class="row total"><span>Due Today (Registration + 1st Installment)</span><span>$${due.toFixed(2)} CAD</span></div>
    `;
  }

  async function submitEnrollment() {
    const payload = {
      parent_name: document.getElementById("pName").value,
      parent_email: document.getElementById("pEmail").value,
      parent_phone: document.getElementById("pPhone").value,
      plan_type: document.getElementById("pPlan").value,
      payment_method: document.getElementById("pMethod").value,
      bursary_code: document.getElementById("pBursary").value,
      students
    };
    const res = await fetch("/api/enroll", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });
    const data = await res.json();
    if (!res.ok) return alert(data.detail || "Error submitting enrollment.");
    alert(`Enrollment Created! Account ID: ${data.account_id}. Open the Parent Portal tab with your email.`);
  }

  async function loadParent() {
    const email = document.getElementById("lookupEmail").value.trim();
    if (!email) return;
    const res = await fetch(`/api/parent?email=${encodeURIComponent(email)}`);
    const data = await res.json();
    if (!res.ok) return alert(data.detail || "Account not found.");

    const paid = data.invoices.filter(i => i.status === "Paid").reduce((a,b) => a + b.amount_due + b.late_fee, 0);
    document.getElementById("parentContent").innerHTML = `
      <div class="card">
        <h3>${data.family.primary_parent_name} (FAM-${1000 + data.family.family_id})</h3>
        <p><strong>Moodle LMS:</strong> ${data.family.moodle_synced ? '✅ Active' : '⏳ Pending Admin Approval'} | <strong>Paid YTD:</strong> $${paid.toFixed(2)} CAD | <strong>CRA Eligible (60%):</strong> $${(paid*0.6).toFixed(2)} CAD</p>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Due Date</th><th>Description</th><th>Amount</th><th>Status</th><th>Action</th></tr></thead>
            <tbody>
              ${data.invoices.map(i => `
                <tr>
                  <td>${i.due_date}</td>
                  <td>${i.description}</td>
                  <td>$${(i.amount_due + i.late_fee).toFixed(2)}</td>
                  <td><span class="badge ${i.status==='Paid'?'badge-paid':''}">${i.status}</span></td>
                  <td>${i.status !== 'Paid' ? `<button class="btn btn-sm" onclick="payInv(${i.invoice_id})">Mark Paid</button>` : 'Receipt Ready'}</td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  async function payInv(id) {
    await fetch(`/api/invoices/${id}/pay`, { method: "POST" });
    loadParent();
  }

  async function loadAdmin() {
    const pass = document.getElementById("adminPass").value;
    const res = await fetch(`/api/admin/families?password=${encodeURIComponent(pass)}`);
    const data = await res.json();
    if (!res.ok) return alert(data.detail || "Unauthorized.");

    document.getElementById("adminContent").innerHTML = `
      <div class="card">
        <div class="table-wrap">
          <table>
            <thead><tr><th>ID</th><th>Parent</th><th>Email</th><th>Billed</th><th>Paid</th><th>Status</th><th>Action</th></tr></thead>
            <tbody>
              ${data.families.map(f => `
                <tr>
                  <td>FAM-${1000+f.family_id}</td>
                  <td>${f.primary_parent_name}</td>
                  <td>${f.email}</td>
                  <td>$${f.total_billed.toFixed(2)}</td>
                  <td>$${f.total_collected.toFixed(2)}</td>
                  <td>${f.status}</td>
                  <td>${f.status === 'Pending Review' ? `<button class="btn btn-sm" onclick="approveFam(${f.family_id})">Approve & Sync Moodle</button>` : '✅ Synced'}</td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  async function approveFam(id) {
    const pass = document.getElementById("adminPass").value;
    await fetch(`/api/admin/families/${id}/approve?password=${encodeURIComponent(pass)}`, { method: "POST" });
    loadAdmin();
  }

  renderStudents();
</script>
</body>
</html>
"""