import os
import sqlite3
from datetime import date, timedelta, datetime
import requests
import stripe
import streamlit as st

try:
    import psycopg2
    from psycopg2.extras import RealDictCursor
except ImportError:
    psycopg2 = None

st.set_page_config(
    page_title="Cornwall Islamic Foundation (CIF) — Tuition & Billing",
    page_icon="🕌",
    layout="wide"
)

# --- CONFIGURATION & ENVIRONMENT VARIABLES ---
def get_secret(key: str, default: str = "") -> str:
    if key in st.secrets:
        return str(st.secrets[key])
    return os.getenv(key, default)

DATABASE_URL = get_secret("DATABASE_URL", "").strip()
USE_POSTGRES = bool(DATABASE_URL and psycopg2 is not None)
SQLITE_PATH = "cif_billing_local.db"

ADMIN_PASSWORD = get_secret("CIF_ADMIN_PASSWORD", "cif2026admin")
MOODLE_URL = get_secret("MOODLE_URL", "https://cornwallislamicfoundation.ca")
MOODLE_TOKEN = get_secret("MOODLE_TOKEN", "")
STRIPE_SECRET_KEY = get_secret("STRIPE_SECRET_KEY", "")
APP_BASE_URL = get_secret("APP_BASE_URL", "http://localhost:8501")
stripe.api_key = STRIPE_SECRET_KEY

# --- DATABASE HELPERS ---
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

init_db()

# --- MOODLE SYNC HELPER ---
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

# --- STRIPE CHECKOUT RETURN HANDLER ---
query_params = st.query_params
if query_params.get("payment") == "success" and "inv_id" in query_params and "session_id" in query_params:
    inv_id = int(query_params["inv_id"])
    sess_id = query_params["session_id"]
    if STRIPE_SECRET_KEY:
        try:
            session = stripe.checkout.Session.retrieve(sess_id)
            if session.payment_status in ("paid", "no_payment_required"):
                conn = get_conn()
                cur = conn.cursor()
                cur.execute(sql_q("SELECT status FROM invoices WHERE invoice_id = %s"), (inv_id,))
                row = cur.fetchone()
                if row and dict(row)["status"] != "Paid":
                    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    cur.execute(sql_q("UPDATE invoices SET status = 'Paid' WHERE invoice_id = %s"), (inv_id,))
