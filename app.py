import streamlit as st
import sqlite3
import pandas as pd
from datetime import date, timedelta, datetime

st.set_page_config(
    page_title="CIF Tuition Billing Portal (SQLite)",
    page_icon="🎓",
    layout="wide"
)

DB_PATH = "cif_billing.db"

def get_conn():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn

def init_db():
    conn = get_conn()
    cur = conn.cursor()

    cur.executescript("""
    CREATE TABLE IF NOT EXISTS families (
        family_id INTEGER PRIMARY KEY AUTOINCREMENT,
        primary_parent_name TEXT NOT NULL,
        email TEXT UNIQUE NOT NULL,
        payment_method TEXT NOT NULL DEFAULT 'Canadian PAD (ACSS)',
        status TEXT NOT NULL DEFAULT 'Pending Review',
        moodle_synced INTEGER NOT NULL DEFAULT 0,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS programs (
        program_id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        annual_fee REAL NOT NULL,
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
        discount_amount REAL NOT NULL DEFAULT 0.0,
        net_tuition REAL NOT NULL
    );

    CREATE TABLE IF NOT EXISTS invoices (
        invoice_id INTEGER PRIMARY KEY AUTOINCREMENT,
        family_id INTEGER NOT NULL REFERENCES families(family_id) ON DELETE CASCADE,
        installment_number INTEGER NOT NULL,
        description TEXT NOT NULL,
        amount_due REAL NOT NULL,
        due_date TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'Scheduled'
    );

    CREATE TABLE IF NOT EXISTS transactions (
        tx_id INTEGER PRIMARY KEY AUTOINCREMENT,
        invoice_id INTEGER NOT NULL REFERENCES invoices(invoice_id) ON DELETE CASCADE,
        amount_paid REAL NOT NULL,
        payment_method TEXT NOT NULL,
        paid_at TEXT NOT NULL
    );
    """)

    programs_seed = [
        ("prog_g1_8", "Full-Time Academic (Grade 1–8)", 4500.0, "cif_cohort_g1_8"),
        ("prog_quran", "Qur'an Hifz & Tajweed Track", 2400.0, "cif_cohort_quran"),
        ("prog_weekend", "Weekend Islamic Studies", 950.0, "cif_cohort_weekend"),
    ]
    cur.executemany(
        "INSERT OR IGNORE INTO programs (program_id, name, annual_fee, moodle_cohort_id) VALUES (?, ?, ?, ?)",
        programs_seed
    )

    cur.execute("SELECT COUNT(*) FROM families")
    if cur.fetchone()[0] == 0:
        cur.execute(
            "INSERT INTO families (primary_parent_name, email, payment_method, status, moodle_synced) VALUES (?, ?, ?, ?, ?)",
            ("Amina Khan", "amina.khan@example.ca", "Canadian PAD (ACSS ••4821)", "Approved", 1)
        )
        fam1_id = cur.lastrowid

        cur.execute("INSERT INTO students (family_id, full_name, grade_level, moodle_user_id) VALUES (?, ?, ?, ?)", (fam1_id, "Zayd Khan", "Grade 4", 5001))
        s1_id = cur.lastrowid
        cur.execute("INSERT INTO enrollments (student_id, program_id, plan_type, discount_amount, net_tuition) VALUES (?, ?, ?, ?, ?)", (s1_id, "prog_g1_8", "Monthly", 0.0, 4500.0))

        cur.execute("INSERT INTO students (family_id, full_name, grade_level, moodle_user_id) VALUES (?, ?, ?, ?)", (fam1_id, "Maryam Khan", "Grade 1", 5002))
        s2_id = cur.lastrowid
        cur.execute("INSERT INTO enrollments (student_id, program_id, plan_type, discount_amount, net_tuition) VALUES (?, ?, ?, ?, ?)", (s2_id, "prog_quran", "Monthly", 240.0, 2160.0))

        sample_invoices = [
            (fam1_id, 1, "Installment 1 of 10 (Sept 2026)", 666.0, "2026-09-01", "Paid"),
            (fam1_id, 2, "Installment 2 of 10 (Oct 2026)", 666.0, "2026-10-01", "Paid"),
            (fam1_id, 3, "Installment 3 of 10 (Nov 2026)", 666.0, "2026-11-01", "Overdue"),
            (fam1_id, 4, "Installment 4 of 10 (Dec 2026)", 666.0, "2026-12-01", "Scheduled"),
        ]
        for fam_i, inst_n, desc, amt, d_date, st_val in sample_invoices:
            cur.execute(
                "INSERT INTO invoices (family_id, installment_number, description, amount_due, due_date, status) VALUES (?, ?, ?, ?, ?, ?)",
                (fam_i, inst_n, desc, amt, d_date, st_val)
            )
            inv_id = cur.lastrowid
            if st_val == "Paid":
                cur.execute(
                    "INSERT INTO transactions (invoice_id, amount_paid, payment_method, paid_at) VALUES (?, ?, ?, ?)",
                    (inv_id, amt, "Canadian PAD (ACSS ••4821)", f"{d_date} 09:30:00")
                )

        cur.execute(
            "INSERT INTO families (primary_parent_name, email, payment_method, status, moodle_synced) VALUES (?, ?, ?, ?, ?)",
            ("Fatima Siddiqui", "fatima.s@example.ca", "Canadian PAD (ACSS ••7710)", "Pending Review", 0)
        )
        fam2_id = cur.lastrowid
        cur.execute("INSERT INTO students (family_id, full_name, grade_level) VALUES (?, ?, ?)", (fam2_id, "Hana Siddiqui", "Grade 2"))
        s3_id = cur.lastrowid
        cur.execute("INSERT INTO enrollments (student_id, program_id, plan_type, discount_amount, net_tuition) VALUES (?, ?, ?, ?, ?)", (s3_id, "prog_weekend", "Monthly", 0.0, 950.0))
        cur.execute(
            "INSERT INTO invoices (family_id, installment_number, description, amount_due, due_date, status) VALUES (?, ?, ?, ?, ?, ?)",
            (fam2_id, 1, "Installment 1 of 10 (Sept 2026)", 95.0, "2026-09-01", "Scheduled")
        )

    conn.commit()
    conn.close()

init_db()

GRADES = ["JK", "SK", "Grade 1", "Grade 2", "Grade 3", "Grade 4", "Grade 5", "Grade 6", "Grade 7", "Grade 8"]

if "num_students" not in st.session_state:
    st.session_state.num_students = 1

def add_student():
    st.session_state.num_students += 1

def remove_student():
    if st.session_state.num_students > 1:
        st.session_state.num_students -= 1

conn = get_conn()
program_rows = conn.execute("SELECT * FROM programs").fetchall()
conn.close()

PROGRAMS = {
    f"{r['name']} - ${r['annual_fee']:,.0f}/yr": {
        "id": r["program_id"],
        "fee": float(r["annual_fee"]),
        "cohort": r["moodle_cohort_id"]
    }
    for r in program_rows
}

st.title("Cornwall Islamic Foundation (CIF)")
st.caption("Persistent SQLite Tuition Billing, Parent Portal & Moodle LMS System (`cif_billing.db`)")

tab_register, tab_parent, tab_admin, tab_sql = st.tabs([
    "1. Student Registration",
    "2. Parent Self-Service",
    "3. Admin Finance & LMS",
    "4. SQL Database Inspector"
])

with tab_register:
    col_form, col_summary = st.columns([2, 1], gap="large")

    with col_form:
        st.markdown("### Primary Parent / Guardian Details")
        p_col1, p_col2 = st.columns(2)
        with p_col1:
            parent_name = st.text_input("Full Name *", placeholder="e.g., Yusuf Ahmed")
        with p_col2:
            parent_email = st.text_input("Email Address *", placeholder="yusuf@example.ca")

        st.divider()

        header_col, btn_col1, btn_col2 = st.columns([3, 1, 1])
        with header_col:
            st.markdown(f"### Student Enrollment ({st.session_state.num_students})")
        with btn_col1:
            st.button("➕ Add Sibling", on_click=add_student, use_container_width=True)
        with btn_col2:
            st.button("➖ Remove", on_click=remove_student, disabled=(st.session_state.num_students == 1), use_container_width=True)

        students_data = []
        for i in range(st.session_state.num_students):
            discount_badge = " • 10% Sibling Discount" if i == 1 else (" • 15% Sibling Discount" if i >= 2 else "")
            with st.container(border=True):
                st.caption(f"**STUDENT #{i + 1}{discount_badge}**")
                s_col1, s_col2, s_col3 = st.columns([2, 1, 2])
                with s_col1:
                    s_name = st.text_input("Student Full Name *", key=f"name_{i}", placeholder="Student Name")
                with s_col2:
                    s_grade = st.selectbox("Grade Level", GRADES, index=2, key=f"grade_{i}")
                with s_col3:
                    s_prog = st.selectbox("Academic Track", list(PROGRAMS.keys()), key=f"prog_{i}")

                students_data.append({
                    "name": s_name,
                    "grade": s_grade,
                    "program": s_prog,
                    "program_id": PROGRAMS[s_prog]["id"],
                    "base_fee": PROGRAMS[s_prog]["fee"]
                })

        st.divider()

        st.markdown("### Payment Schedule & Bursary")
        p_plan_col, p_method_col = st.columns(2)
        with p_plan_col:
            plan_type = st.radio(
                "Payment Plan",
                options=["Monthly", "Annual"],
                format_func=lambda x: "10 Monthly Installments (Sept – June)" if x == "Monthly" else "Single Annual Payment",
            )
        with p_method_col:
            chosen_method = st.selectbox(
                "Preferred Payment Method",
                ["Canadian PAD (ACSS Direct Debit)", "Credit / Debit Card (Stripe)"]
            )

        bursary_code = st.text_input("Bursary / Scholarship Code (Optional)", placeholder="Try CIFAID15 for 15% aid")
        bursary_valid = bursary_code.strip().upper() == "CIFAID15"
        if bursary_code.strip() and not bursary_valid:
            st.warning("Invalid bursary code. Use 'CIFAID15' to test the 15% discount.")
        elif bursary_valid:
            st.success("Bursary code 'CIFAID15' applied (15% off).")

    base_total = 0.0
    sibling_discount_total = 0.0
    itemized_students = []

    for idx, s in enumerate(students_data):
        rate = 0.10 if idx == 1 else (0.15 if idx >= 2 else 0.0)
        sib_disc = s["base_fee"] * rate
        after_sib = s["base_fee"] - sib_disc
        burs_disc = after_sib * 0.15 if bursary_valid else 0.0
        total_disc = sib_disc + burs_disc
        net_student_fee = s["base_fee"] - total_disc

        base_total += s["base_fee"]
        sibling_discount_total += sib_disc

        itemized_students.append({
            **s,
            "discount_amount": round(total_disc, 2),
            "net_tuition": round(net_student_fee, 2)
        })

    subtotal = base_total - sibling_discount_total
    bursary_discount = subtotal * 0.15 if bursary_valid else 0.0
    net_annual = subtotal - bursary_discount
    due_today = (net_annual / 10.0) if plan_type == "Monthly" else net_annual

    with col_summary:
        with st.container(border=True):
            st.markdown("### Tuition Summary (CAD)")
            st.write(f"**Base Annual Tuition:** ${base_total:,.2f}")
            if sibling_discount_total > 0:
                st.write(f"**Sibling Discount:** -${sibling_discount_total:,.2f}")
            if bursary_discount > 0:
                st.write(f"**Bursary Aid (15%):** -${bursary_discount:,.2f}")

            st.divider()
            st.write(f"**Net Annual Total:** ${net_annual:,.2f}")
            st.metric(
                label="Due Today (1st Installment)" if plan_type == "Monthly" else "Due Today (Full Annual)",
                value=f"${due_today:,.2f} CAD"
            )

            if st.button("Save Enrollment to Database →", type="primary", use_container_width=True):
                if not parent_name or not parent_email or any(not s["name"] for s in students_data):
                    st.error("Please enter the parent name, email, and all student names.")
                else:
                    try:
                        conn = get_conn()
                        cur = conn.cursor()

                        cur.execute(
                            "INSERT INTO families (primary_parent_name, email, payment_method, status, moodle_synced) VALUES (?, ?, ?, ?, ?)",
                            (parent_name.strip(), parent_email.strip().lower(), chosen_method, "Pending Review", 0)
                        )
                        new_fam_id = cur.lastrowid

                        for st_item in itemized_students:
                            cur.execute(
                                "INSERT INTO students (family_id, full_name, grade_level) VALUES (?, ?, ?)",
                                (new_fam_id, st_item["name"].strip(), st_item["grade"])
                            )
                            new_student_id = cur.lastrowid

                            cur.execute(
                                "INSERT INTO enrollments (student_id, program_id, plan_type, discount_amount, net_tuition) VALUES (?, ?, ?, ?, ?)",
                                (new_student_id, st_item["program_id"], plan_type, st_item["discount_amount"], st_item["net_tuition"])
                            )

                        num_inst = 10 if plan_type == "Monthly" else 1
                        for inst in range(1, num_inst + 1):
                            inv_status = "Paid" if inst == 1 else "Scheduled"
                            desc = f"Installment {inst} of 10" if plan_type == "Monthly" else "Single Annual Payment (2026–27)"
                            d_str = str(date(2026, 9, 1) + timedelta(days=30 * (inst - 1)))

                            cur.execute(
                                "INSERT INTO invoices (family_id, installment_number, description, amount_due, due_date, status) VALUES (?, ?, ?, ?, ?, ?)",
                                (new_fam_id, inst, desc, round(due_today, 2), d_str, inv_status)
                            )
                            new_inv_id = cur.lastrowid

                            if inst == 1:
                                cur.execute(
                                    "INSERT INTO transactions (invoice_id, amount_paid, payment_method, paid_at) VALUES (?, ?, ?, ?)",
                                    (new_inv_id, round(due_today, 2), chosen_method, datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
                                )

                        conn.commit()
                        conn.close()
                        st.success(f"Saved permanently to SQLite! Family ID: **FAM-{1000 + new_fam_id}**")
                    except sqlite3.IntegrityError:
                        st.error("A family account with this email address already exists in the database.")

with tab_parent:
    st.markdown("### Parent Self-Service Portal")

    conn = get_conn()
    families_rows = conn.execute("SELECT * FROM families ORDER BY family_id ASC").fetchall()

    if not families_rows:
        st.info("No families registered yet.")
    else:
        fam_map = {f"{r['primary_parent_name']} (FAM-{1000 + r['family_id']})": r for r in families_rows}
        selected_fam_label = st.selectbox("Select Family Account", list(fam_map.keys()))
        active_fam = fam_map[selected_fam_label]
        fam_id = active_fam["family_id"]
        display_fam_code = f"FAM-{1000 + fam_id}"

        students_rows = conn.execute("SELECT * FROM students WHERE family_id = ?", (fam_id,)).fetchall()
        invoices_rows = conn.execute("SELECT * FROM invoices WHERE family_id = ? ORDER BY installment_number ASC", (fam_id,)).fetchall()
        net_annual_row = conn.execute(
            """
            SELECT COALESCE(SUM(e.net_tuition), 0) AS total_net
            FROM enrollments e
            JOIN students s ON e.student_id = s.student_id
            WHERE s.family_id = ?
            """,
            (fam_id,)
        ).fetchone()

        total_paid = sum(float(inv["amount_due"]) for inv in invoices_rows if inv["status"] == "Paid")

        m1, m2, m3 = st.columns(3)
        with m1:
            with st.container(border=True):
                st.caption("ENROLLED STUDENTS & LMS STATUS")
                for sr in students_rows:
                    st.write(f"• **{sr['full_name']}** ({sr['grade_level']})")
                lms_txt = "Active (Enrolled)" if active_fam["moodle_synced"] else "Pending Admin Approval"
                st.caption(f"Moodle LMS: **{lms_txt}**")

        with m2:
            with st.container(border=True):
                st.caption("TOTAL PAID (YTD)")
                st.metric("Paid to Date", f"${total_paid:,.2f} CAD")
                st.caption(f"Net Annual Tuition: ${float(net_annual_row['total_net']):,.2f} CAD")

        with m3:
            with st.container(border=True):
                st.caption("PAYMENT METHOD & CRA TAX RECEIPT")
                st.write(f"**Method:** {active_fam['payment_method']}")
                tax_receipt = (
                    f"CORNWALL ISLAMIC FOUNDATION (CIF)\n"
                    f"OFFICIAL 2026 CRA TAX / RELIGIOUS INSTRUCTION RECEIPT\n"
                    f"--------------------------------------------------\n"
                    f"Family: {active_fam['primary_parent_name']} ({display_fam_code})\n"
                    f"Total Tuition Paid (2026): ${total_paid:,.2f} CAD\n"
                    f"Eligible Religious Instruction Portion (60%): ${total_paid * 0.60:,.2f} CAD\n"
                )
                st.download_button(
                    label="📄 Download 2026 CRA Tax Receipt",
                    data=tax_receipt,
                    file_name=f"CIF-2026-CRA-Receipt-{display_fam_code}.txt",
                    mime="text/plain",
                    use_container_width=True
                )

        st.markdown("#### Installment Schedule & Receipts")
        for inv in invoices_rows:
            inv_code = f"INV-{2026000 + inv['invoice_id']}"
            with st.container(border=True):
                c1, c2, c3, c4, c5 = st.columns([1.5, 1.5, 3, 1.5, 2])
                c1.write(f"**{inv_code}**")
                c2.write(inv["due_date"])
                c3.write(inv["description"])
                c4.write(f"**${float(inv['amount_due']):,.2f}**")

                with c5:
                    if inv["status"] == "Paid":
                        receipt_txt = (
                            f"CORNWALL ISLAMIC FOUNDATION (CIF) - PAYMENT RECEIPT\n"
                            f"Invoice: {inv_code} | Due Date: {inv['due_date']}\n"
                            f"Family: {active_fam['primary_parent_name']} ({display_fam_code})\n"
                            f"Amount Paid: ${float(inv['amount_due']):,.2f} CAD | Status: PAID\n"
                        )
                        st.download_button(
                            label="✅ Receipt",
                            data=receipt_txt,
                            file_name=f"{inv_code}-receipt.txt",
                            mime="text/plain",
                            key=f"dl_{inv['invoice_id']}",
                            use_container_width=True
                        )
                    else:
                        btn_lbl = "⚠️ Pay Overdue" if inv["status"] == "Overdue" else "💳 Pay Now"
                        if st.button(btn_lbl, key=f"pay_{inv['invoice_id']}", use_container_width=True):
                            cur = conn.cursor()
                            cur.execute("UPDATE invoices SET status = 'Paid' WHERE invoice_id = ?", (inv["invoice_id"],))
                            cur.execute(
                                "INSERT INTO transactions (invoice_id, amount_paid, payment_method, paid_at) VALUES (?, ?, ?, ?)",
                                (inv["invoice_id"], float(inv["amount_due"]), active_fam["payment_method"], datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
                            )
                            conn.commit()
                            conn.close()
                            st.rerun()
    conn.close()

with tab_admin:
    st.markdown("### Admin Finance & Moodle LMS Control")

    conn = get_conn()
    admin_rows = conn.execute("""
        SELECT
            f.family_id,
            f.primary_parent_name,
            f.email,
            f.status,
            f.moodle_synced,
            COUNT(DISTINCT s.student_id) AS students_count,
            COALESCE(SUM(e.net_tuition), 0) AS net_annual,
            COALESCE((SELECT SUM(i.amount_due) FROM invoices i WHERE i.family_id = f.family_id AND i.status = 'Overdue'), 0) AS overdue_amount
        FROM families f
        LEFT JOIN students s ON f.family_id = s.family_id
        LEFT JOIN enrollments e ON s.student_id = e.student_id
        GROUP BY f.family_id
        ORDER BY f.family_id ASC
    """).fetchall()

    total_billed = sum(float(r["net_annual"]) for r in admin_rows)
    total_overdue = sum(float(r["overdue_amount"]) for r in admin_rows)
    active_moodle = sum(int(r["students_count"]) for r in admin_rows if r["moodle_synced"] == 1)

    k1, k2, k3 = st.columns(3)
    k1.metric("Total Net Tuition (2026–27)", f"${total_billed:,.2f} CAD")
    k2.metric("Aging Receivables (Overdue)", f"${total_overdue:,.2f} CAD")
    k3.metric("Active Moodle Students", f"{active_moodle} Students")

    st.divider()

    filter_choice = st.radio(
        "Filter Family Ledgers",
        ["All Families", "Pending Review", "Overdue Balances"],
        horizontal=True
    )

    for r in admin_rows:
        if filter_choice == "Pending Review" and r["status"] != "Pending Review":
            continue
        if filter_choice == "Overdue Balances" and float(r["overdue_amount"]) <= 0:
            continue

        disp_id = f"FAM-{1000 + r['family_id']}"
        with st.container(border=True):
            a1, a2, a3, a4 = st.columns([2.5, 2, 2, 2.5])
            with a1:
                st.write(f"**{r['primary_parent_name']}** (`{disp_id}`)")
                st.caption(f"{r['email']} • {r['students_count']} student(s)")
            with a2:
                st.write(f"Net Annual: **${float(r['net_annual']):,.2f}**")
                if float(r["overdue_amount"]) > 0:
                    st.caption(f"Overdue: **${float(r['overdue_amount']):,.2f}**")
                else:
                    st.caption("Overdue: $0.00")
            with a3:
                st.write(f"Status: **{r['status']}**")
                st.caption(f"Moodle LMS: {'Synced' if r['moodle_synced'] else 'Not Synced'}")
            with a4:
                b_col1, b_col2 = st.columns(2)
                with b_col1:
                    if r["status"] == "Pending Review":
                        if st.button("Approve & Sync", key=f"app_{r['family_id']}", type="primary", use_container_width=True):
                            cur = conn.cursor()
                            cur.execute("UPDATE families SET status = 'Approved', moodle_synced = 1 WHERE family_id = ?", (r["family_id"],))
                            st_rows = cur.execute("SELECT student_id FROM students WHERE family_id = ?", (r["family_id"],)).fetchall()
                            for sr in st_rows:
                                cur.execute("UPDATE students SET moodle_user_id = ? WHERE student_id = ?", (5000 + sr["student_id"], sr["student_id"]))
                            conn.commit()
                            conn.close()
                            st.rerun()
                with b_col2:
                    if st.button("-$250 Aid", key=f"aid_{r['family_id']}", use_container_width=True):
                        cur = conn.cursor()
                        first_enr = cur.execute(
                            """
                            SELECT e.enrollment_id, e.net_tuition, e.discount_amount
                            FROM enrollments e
                            JOIN students s ON e.student_id = s.student_id
                            WHERE s.family_id = ?
                            LIMIT 1
                            """,
                            (r["family_id"],)
                        ).fetchone()
                        if first_enr:
                            deduction = min(250.0, float(first_enr["net_tuition"]))
                            cur.execute(
                                "UPDATE enrollments SET net_tuition = net_tuition - ?, discount_amount = discount_amount + ? WHERE enrollment_id = ?",
                                (deduction, deduction, first_enr["enrollment_id"])
                            )
                            conn.commit()
                        conn.close()
                        st.rerun()

    st.divider()

    df_ledger = pd.DataFrame([dict(row) for row in admin_rows])
    st.download_button(
        label="📥 Export Accountant Ledger (CSV)",
        data=df_ledger.to_csv(index=False),
        file_name="cif-sqlite-ledger-2026.csv",
        mime="text/csv"
    )
    conn.close()

with tab_sql:
    st.markdown("### Live SQLite Relational Tables (`cif_billing.db`)")
    st.caption("Inspect the underlying relational tables created from your schema.")

    table_name = st.selectbox(
        "Select Table to Inspect",
        ["families", "students", "programs", "enrollments", "invoices", "transactions"]
    )

    conn = get_conn()
    df_table = pd.read_sql_query(f"SELECT * FROM {table_name}", conn)
    conn.close()

    st.dataframe(df_table, use_container_width=True)