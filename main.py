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

def get_secret(key: str, default: str = "") -> str:
    try:
        if key in st.secrets:
            return str(st.secrets[key])
    except Exception:
        pass
    return os.getenv(key, default)

DATABASE_URL = get_secret("DATABASE_URL", "").strip()
USE_POSTGRES = bool(DATABASE_URL and psycopg2 is not None)
SQLITE_PATH = "cif_billing_local.db"

ADMIN_PASSWORD = get_secret("CIF_ADMIN_PASSWORD", "cif2026admin")
MOODLE_URL = get_secret("MOODLE_URL", "https://lms.cornwallislamicfoundation.ca")
MOODLE_TOKEN = get_secret("MOODLE_TOKEN", "")
STRIPE_SECRET_KEY = get_secret("STRIPE_SECRET_KEY", "")
APP_BASE_URL = get_secret("APP_BASE_URL", "http://localhost:8501")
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
                    cur.execute(
                        sql_q("INSERT INTO transactions (invoice_id, amount_paid, payment_method, reference_code, paid_at) VALUES (%s, %s, 'Stripe ACSS / Card', %s, %s)"),
                        (inv_id, round((session.amount_total or 0) / 100.0, 2), sess_id, now_str)
                    )
                    conn.commit()
                    st.success(f"Stripe payment confirmed for Invoice #{inv_id}!")
                cur.close()
                conn.close()
        except Exception as e:
            st.error(f"Could not verify Stripe session: {e}")

storage_label = "PostgreSQL Cloud (Production)" if USE_POSTGRES else f"SQLite Local ({SQLITE_PATH})"
st.title("🕌 Cornwall Islamic Foundation (CIF) — Tuition & Billing")
st.caption(f"Storage Mode: **{storage_label}** | Stripe Live Checkout: **{'Enabled' if STRIPE_SECRET_KEY else 'Simulated Local Mode'}**")

tab1, tab2, tab3 = st.tabs([
    "1. Enrollment & Calculator",
    "2. Parent Portal",
    "3. Admin & Moodle"
])

with tab1:
    st.subheader("1. Primary Parent / Guardian")
    col1, col2 = st.columns(2)
    with col1:
        p_name = st.text_input("Full Name *", placeholder="e.g., Yusuf Ahmed")
        p_phone = st.text_input("Mobile Phone", placeholder="613-555-0100")
        p_method = st.selectbox("Payment Method", [
            "Canadian PAD (ACSS Direct Debit - 0% Fee)",
            "Credit / Debit Card (Stripe)"
        ])
    with col2:
        p_email = st.text_input("Email Address *", placeholder="yusuf@example.ca")
        p_plan = st.selectbox("Installment Plan", [
            "Monthly",
            "Semi-Annual",
            "Annual"
        ], format_func=lambda x: {
            "Monthly": "Monthly (10 Installments: Sept – June)",
            "Semi-Annual": "Semi-Annual (2 Installments: Sept & Feb)",
            "Annual": "Single Annual Payment (100% Upfront)"
        }[x])
        p_bursary = st.text_input("Bursary / Financial Aid Code", placeholder="Optional (Try CIFAID15)")

    st.divider()
    st.subheader("2. Students & Academic Tracks")

    if "students_list" not in st.session_state:
        st.session_state.students_list = [{"name": "", "grade": "Grade 1", "program_id": "prog_g1_8"}]

    btn_col1, btn_col2, _ = st.columns([1.2, 1.2, 4])
    if btn_col1.button("➕ Add Sibling"):
        st.session_state.students_list.append({"name": "", "grade": "Grade 1", "program_id": "prog_g1_8"})
        st.rerun()
    if len(st.session_state.students_list) > 1 and btn_col2.button("➖ Remove Last"):
        st.session_state.students_list.pop()
        st.rerun()

    PROGRAMS = {
        "prog_g1_8": {"name": "Full-Time Academic (Grade 1–8)", "fee": 4500.00, "reg": 100.00},
        "prog_quran": {"name": "Qur'an Hifz & Tajweed Track", "fee": 2400.00, "reg": 75.00},
        "prog_weekend": {"name": "Weekend Islamic Studies", "fee": 950.00, "reg": 50.00},
    }
    GRADES = ["JK", "SK", "Grade 1", "Grade 2", "Grade 3", "Grade 4", "Grade 5", "Grade 6", "Grade 7", "Grade 8"]

    for idx, student in enumerate(st.session_state.students_list):
        disc_badge = " (10% Sibling Discount)" if idx == 1 else (" (15% Sibling Discount)" if idx >= 2 else "")
        st.markdown(f"**Student #{idx + 1}{disc_badge}**")
        sc1, sc2, sc3 = st.columns([2, 1, 2])
        student["name"] = sc1.text_input("Student Full Name *", value=student["name"], key=f"st_name_{idx}")
        student["grade"] = sc2.selectbox("Grade", GRADES, index=GRADES.index(student["grade"]), key=f"st_grade_{idx}")
        prog_keys = list(PROGRAMS.keys())
        student["program_id"] = sc3.selectbox(
            "Academic Track",
            prog_keys,
            index=prog_keys.index(student["program_id"]),
            format_func=lambda k: f"{PROGRAMS[k]['name']} (${PROGRAMS[k]['fee']:,.0f}/yr)",
            key=f"st_prog_{idx}"
        )

    base_total = 0.0
    reg_total = 0.0
    sib_disc_total = 0.0
    bursary_valid = p_bursary.strip().upper() == "CIFAID15"
    itemized_records = []

    for idx, s in enumerate(st.session_state.students_list):
        p = PROGRAMS[s["program_id"]]
        base_fee = p["fee"]
        reg_fee = p["reg"]
        sib_rate = 0.10 if idx == 1 else (0.15 if idx >= 2 else 0.0)
        sib_disc = base_fee * sib_rate
        after_sib = base_fee - sib_disc
        burs_disc = after_sib * 0.15 if bursary_valid else 0.0
        total_disc = round(sib_disc + burs_disc, 2)
        net_fee = round(base_fee - total_disc, 2)

        base_total += base_fee
        reg_total += reg_fee
        sib_disc_total += sib_disc
        itemized_records.append({
            "name": s["name"].strip() or f"Student {idx+1}",
            "grade": s["grade"],
            "program_id": s["program_id"],
            "reg_fee": reg_fee,
            "discount_amount": total_disc,
            "net_tuition": net_fee
        })

    sub_after_sib = base_total - sib_disc_total
    burs_disc_total = sub_after_sib * 0.15 if bursary_valid else 0.0
    net_annual_tuition = round(sub_after_sib - burs_disc_total, 2)
    num_inst = 10 if p_plan == "Monthly" else (2 if p_plan == "Semi-Annual" else 1)
    per_inst = round(net_annual_tuition / num_inst, 2)
    due_today = round(reg_total + per_inst, 2)

    st.divider()
    st.subheader("3. Fee Summary (CAD)")
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Base Tuition", f"${base_total:,.2f}")
    m2.metric("Total Discounts", f"-${(sib_disc_total + burs_disc_total):,.2f}")
    m3.metric(f"Installment ({num_inst}x)", f"${per_inst:,.2f}")
    m4.metric("Due Today (Reg + 1st)", f"${due_today:,.2f} CAD")

    if st.button("Authorize & Create Billing Schedule →", type="primary"):
        if not p_name.strip() or not p_email.strip():
            st.error("Parent full name and email address are required.")
        else:
            conn = get_conn()
            cur = conn.cursor()
            ap_val = True if USE_POSTGRES else 1
            sync_val = False if USE_POSTGRES else 0
            try:
                if USE_POSTGRES:
                    cur.execute(
                        "INSERT INTO families (primary_parent_name, email, phone, payment_method, auto_pay, status, moodle_synced) VALUES (%s, %s, %s, %s, %s, 'Pending Review', %s) RETURNING family_id",
                        (p_name.strip(), p_email.strip().lower(), p_phone.strip(), p_method, ap_val, sync_val)
                    )
                    fam_id = cur.fetchone()["family_id"]
                else:
                    cur.execute(
                        "INSERT INTO families (primary_parent_name, email, phone, payment_method, auto_pay, status, moodle_synced) VALUES (?, ?, ?, ?, ?, 'Pending Review', ?)",
                        (p_name.strip(), p_email.strip().lower(), p_phone.strip(), p_method, ap_val, sync_val)
                    )
                    fam_id = cur.lastrowid

                for item in itemized_records:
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
                        (sid, item["program_id"], p_plan, item["reg_fee"], item["discount_amount"], item["net_tuition"])
                    )

                cur.execute(
                    sql_q("INSERT INTO invoices (family_id, category, installment_number, description, amount_due, late_fee, due_date, status) VALUES (%s, 'Registration', 0, %s, %s, 0.0, %s, 'Scheduled')"),
                    (fam_id, f"Annual Registration Fee ({len(itemized_records)} Student(s))", round(reg_total, 2), str(date.today()))
                )

                for inst in range(1, num_inst + 1):
                    if p_plan == "Monthly":
                        desc = f"Tuition Installment {inst} of 10"
                        d_val = str(date(2026, 9, 1) + timedelta(days=30 * (inst - 1)))
                    elif p_plan == "Semi-Annual":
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
                st.success(f"Enrollment Created! Account ID: **FAM-{1000 + fam_id}**. Switch to the **Parent Portal** tab with your email.")
            except Exception as e:
                conn.rollback()
                if "unique" in str(e).lower():
                    st.error("A family account with this email already exists.")
                else:
                    st.error(f"Database error: {e}")
            finally:
                cur.close()
                conn.close()

with tab2:
    st.subheader("Parent Self-Service Portal")
    lookup_email = st.text_input("Enter registered parent email", key="parent_lookup")

    if lookup_email.strip():
        conn = get_conn()
        cur = conn.cursor()
        cur.execute(sql_q("SELECT * FROM families WHERE email = %s"), (lookup_email.strip().lower(),))
        fam = cur.fetchone()

        if not fam:
            st.warning("Family account not found.")
        else:
            fam_d = dict(fam)
            fam_id = fam_d["family_id"]
            cur.execute(sql_q("SELECT * FROM invoices WHERE family_id = %s ORDER BY due_date ASC, installment_number ASC"), (fam_id,))
            invoices = [dict(r) for r in cur.fetchall()]

            paid_ytd = sum(float(i["amount_due"]) + float(i["late_fee"]) for i in invoices if i["status"] == "Paid")
            moodle_status = "✅ Active" if fam_d["moodle_synced"] else "⏳ Pending Admin Approval"

            st.markdown(f"### {fam_d['primary_parent_name']} (`FAM-{1000 + fam_id}`)")
            c1, c2, c3 = st.columns(3)
            c1.metric("Moodle LMS Status", moodle_status)
            c2.metric("Paid YTD", f"${paid_ytd:,.2f} CAD")
            c3.metric("CRA Eligible (60%)", f"${(paid_ytd * 0.6):,.2f} CAD")

            st.divider()
            for inv in invoices:
                inv_id = inv["invoice_id"]
                total_amt = float(inv["amount_due"]) + float(inv["late_fee"])
                ic1, ic2, ic3, ic4, ic5 = st.columns([1.3, 2.5, 1.2, 1.3, 1.5])
                ic1.write(f"**{inv['due_date']}**")
                ic2.write(inv["description"])
                ic3.write(f"${total_amt:,.2f}")
                ic4.write("🟢 Paid" if inv["status"] == "Paid" else f"🟡 {inv['status']}")

                if inv["status"] != "Paid":
                    if STRIPE_SECRET_KEY:
                        if ic5.button("Pay via Stripe", key=f"stripe_{inv_id}"):
                            checkout_session = stripe.checkout.Session.create(
                                payment_method_types=["card", "acss_debit"],
                                payment_method_options={
                                    "acss_debit": {
                                        "currency": "cad",
                                        "mandate_options": {
                                            "payment_schedule": "sporadic",
                                            "transaction_type": "personal",
                                        },
                                    }
                                },
                                line_items=[{
                                    "price_data": {
                                        "currency": "cad",
                                        "product_data": {"name": f"CIF {inv['description']}"},
                                        "unit_amount": int(round(total_amt * 100)),
                                    },
                                    "quantity": 1,
                                }],
                                mode="payment",
                                customer_email=fam_d["email"],
                                metadata={"invoice_id": str(inv_id)},
                                success_url=f"{APP_BASE_URL}/?payment=success&inv_id={inv_id}&session_id={{CHECKOUT_SESSION_ID}}",
                                cancel_url=f"{APP_BASE_URL}/?payment=cancelled",
                            )
                            st.link_button("Proceed to Stripe Checkout ↗", checkout_session.url)
                    else:
                        if ic5.button("Mark Paid (Test)", key=f"pay_{inv_id}"):
                            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                            cur.execute(sql_q("UPDATE invoices SET status = 'Paid' WHERE invoice_id = %s"), (inv_id,))
                            cur.execute(
                                sql_q("INSERT INTO transactions (invoice_id, amount_paid, payment_method, reference_code, paid_at) VALUES (%s, %s, %s, %s, %s)"),
                                (inv_id, total_amt, fam_d["payment_method"], f"WEB-{100000 + inv_id}", now_str)
                            )
                            conn.commit()
                            st.rerun()
                else:
                    ic5.write("✅ Receipt Ready")

        cur.close()
        conn.close()

with tab3:
    st.subheader("Admin Finance & Moodle Sync")
    admin_pass = st.text_input("Admin Passcode", type="password", placeholder="cif2026admin")

    if admin_pass:
        if admin_pass != ADMIN_PASSWORD:
            st.error("Invalid admin passcode.")
        else:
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
            families = [dict(r) for r in cur.fetchall()]

            if not families:
                st.info("No families enrolled yet.")
            else:
                for f in families:
                    fid = f["family_id"]
                    ac1, ac2, ac3, ac4, ac5, ac6 = st.columns([1.2, 2, 2.2, 1.3, 1.3, 1.8])
                    ac1.write(f"**FAM-{1000 + fid}**")
                    ac2.write(f["primary_parent_name"])
                    ac3.write(f["email"])
                    ac4.write(f"Billed: ${float(f['total_billed']):,.2f}")
                    ac5.write(f"Paid: ${float(f['total_collected']):,.2f}")

                    if f["status"] == "Pending Review":
                        if ac6.button("Approve & Sync Moodle", key=f"app_{fid}"):
                            cur.execute(sql_q("""
                                SELECT s.student_id, s.full_name, p.moodle_cohort_id
                                FROM students s
                                JOIN enrollments e ON s.student_id = e.student_id
                                JOIN programs p ON e.program_id = p.program_id
                                WHERE s.family_id = %s
                            """), (fid,))
                            for sr in cur.fetchall():
                                sr_d = dict(sr)
                                m_uid = sync_student_to_moodle(sr_d["full_name"], f["email"], sr_d["moodle_cohort_id"])
                                cur.execute(
                                    sql_q("UPDATE students SET moodle_user_id = %s WHERE student_id = %s"),
                                    (m_uid or (5000 + sr_d["student_id"]), sr_d["student_id"])
                                )
                            sync_true = True if USE_POSTGRES else 1
                            cur.execute(sql_q("UPDATE families SET status = 'Approved', moodle_synced = %s WHERE family_id = %s"), (sync_true, fid))
                            conn.commit()
                            st.rerun()
                    else:
                        ac6.write("✅ Synced")

            cur.close()
            conn.close()