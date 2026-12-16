import streamlit as st
import sqlite3
import pandas as pd
from datetime import date, timedelta, datetime

st.set_page_config(
    page_title="CIF Tuition & Billing Portal (TUIO Edition)",
    page_icon="🎓",
    layout="wide"
)

DB_PATH = "cif_tuio_billing.db"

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
        ("prog_g1_8", "Full-Time Academic (Grade 1–8)", 4500.0, 100.0, "cif_cohort_g1_8"),
        ("prog_quran", "Qur'an Hifz & Tajweed Track", 2400.0, 75.0, "cif_cohort_quran"),
        ("prog_weekend", "Weekend Islamic Studies", 950.0, 50.0, "cif_cohort_weekend"),
    ]
    cur.executemany(
        "INSERT OR IGNORE INTO programs (program_id, name, annual_fee, registration_fee, moodle_cohort_id) VALUES (?, ?, ?, ?, ?)",
        programs_seed
    )

    cur.execute("SELECT COUNT(*) FROM families")
    if cur.fetchone()[0] == 0:
        cur.execute(
            "INSERT INTO families (primary_parent_name, email, phone, payment_method, auto_pay, status, moodle_synced) VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("Amina Khan", "amina.khan@example.ca", "613-555-0192", "Canadian PAD (ACSS ••4821)", 1, "Approved", 1)
        )
        fam1_id = cur.lastrowid

        cur.execute("INSERT INTO students (family_id, full_name, grade_level, moodle_user_id) VALUES (?, ?, ?, ?)", (fam1_id, "Zayd Khan", "Grade 4", 5001))
        s1_id = cur.lastrowid
        cur.execute("INSERT INTO enrollments (student_id, program_id, plan_type, registration_fee, discount_amount, net_tuition) VALUES (?, ?, ?, ?, ?, ?)", (s1_id, "prog_g1_8", "Monthly", 100.0, 0.0, 4500.0))

        cur.execute("INSERT INTO students (family_id, full_name, grade_level, moodle_user_id) VALUES (?, ?, ?, ?)", (fam1_id, "Maryam Khan", "Grade 1", 5002))
        s2_id = cur.lastrowid
        cur.execute("INSERT INTO enrollments (student_id, program_id, plan_type, registration_fee, discount_amount, net_tuition) VALUES (?, ?, ?, ?, ?, ?)", (s2_id, "prog_quran", "Monthly", 75.0, 240.0, 2160.0))

        sample_invoices = [
            (fam1_id, "Registration", 0, "Annual Student Registration Fees (2 Students)", 175.0, 0.0, "2026-08-15", "Paid"),
            (fam1_id, "Tuition", 1, "Tuition Installment 1 of 10 (Sept 2026)", 666.0, 0.0, "2026-09-01", "Paid"),
            (fam1_id, "Tuition", 2, "Tuition Installment 2 of 10 (Oct 2026)", 666.0, 0.0, "2026-10-01", "Paid"),
            (fam1_id, "Tuition", 3, "Tuition Installment 3 of 10 (Nov 2026)", 666.0, 25.0, "2026-11-01", "Overdue"),
            (fam1_id, "Tuition", 4, "Tuition Installment 4 of 10 (Dec 2026)", 666.0, 0.0, "2026-12-01", "Scheduled"),
            (fam1_id, "Tuition", 5, "Tuition Installment 5 of 10 (Jan 2027)", 666.0, 0.0, "2027-01-01", "Scheduled"),
        ]
        for fam_i, cat, inst_n, desc, amt, l_fee, d_date, st_val in sample_invoices:
            cur.execute(
                "INSERT INTO invoices (family_id, category, installment_number, description, amount_due, late_fee, due_date, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (fam_i, cat, inst_n, desc, amt, l_fee, d_date, st_val)
            )
            inv_id = cur.lastrowid
            if st_val == "Paid":
                cur.execute(
                    "INSERT INTO transactions (invoice_id, amount_paid, payment_method, reference_code, paid_at) VALUES (?, ?, ?, ?, ?)",
                    (inv_id, amt, "Canadian PAD (ACSS ••4821)", f"ACSS-{90000+inv_id}", f"{d_date} 09:30:00")
                )

        cur.execute(
            "INSERT INTO families (primary_parent_name, email, phone, payment_method, auto_pay, status, moodle_synced) VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("Fatima Siddiqui", "fatima.s@example.ca", "613-555-0148", "Canadian PAD (ACSS ••7710)", 1, "Pending Review", 0)
        )
        fam2_id = cur.lastrowid
        cur.execute("INSERT INTO students (family_id, full_name, grade_level) VALUES (?, ?, ?)", (fam2_id, "Hana Siddiqui", "Grade 2"))
        s3_id = cur.lastrowid
        cur.execute("INSERT INTO enrollments (student_id, program_id, plan_type, registration_fee, discount_amount, net_tuition) VALUES (?, ?, ?, ?, ?, ?)", (s3_id, "prog_weekend", "Monthly", 50.0, 0.0, 950.0))
        cur.execute(
            "INSERT INTO invoices (family_id, category, installment_number, description, amount_due, late_fee, due_date, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (fam2_id, "Registration", 0, "Annual Student Registration Fee", 50.0, 0.0, "2026-09-01", "Paid")
        )
        reg_inv_id = cur.lastrowid
        cur.execute(
            "INSERT INTO transactions (invoice_id, amount_paid, payment_method, reference_code, paid_at) VALUES (?, ?, ?, ?, ?)",
            (reg_inv_id, 50.0, "Canadian PAD (ACSS ••7710)", f"ACSS-{90000+reg_inv_id}", "2026-08-25 14:15:00")
        )
        cur.execute(
            "INSERT INTO invoices (family_id, category, installment_number, description, amount_due, late_fee, due_date, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (fam2_id, "Tuition", 1, "Tuition Installment 1 of 10 (Sept 2026)", 95.0, 0.0, "2026-09-01", "Scheduled")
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
        "reg_fee": float(r["registration_fee"]),
        "cohort": r["moodle_cohort_id"]
    }
    for r in program_rows
}

st.title("Cornwall Islamic Foundation (CIF) — Tuition & Billing Portal")
st.caption("TUIO-Style Automated Recurring Billing, Parent Self-Service & Moodle LMS Sync (`cif_tuio_billing.db`)")

tab_register, tab_parent, tab_admin, tab_sql = st.tabs([
    "1. Enrollment & Plan Setup",
    "2. Parent Billing Portal",
    "3. Admin Auto-Billing & LMS",
    "4. SQL Database Inspector"
])

# ==============================================================================
# TAB 1: TUIO-STYLE MULTI-STUDENT ENROLLMENT & PAYMENT PLAN ENGINE
# ==============================================================================
with tab_register:
    col_form, col_summary = st.columns([2, 1], gap="large")

    with col_form:
        st.markdown("### 1. Primary Account Holder")
        p_col1, p_col2, p_col3 = st.columns([2, 2, 1.5])
        with p_col1:
            parent_name = st.text_input("Parent / Guardian Full Name *", placeholder="e.g., Yusuf Ahmed")
        with p_col2:
            parent_email = st.text_input("Email Address (For Receipts & Alerts) *", placeholder="yusuf@example.ca")
        with p_col3:
            parent_phone = st.text_input("Mobile Phone", placeholder="613-555-0100")

        st.divider()

        header_col, btn_col1, btn_col2 = st.columns([3, 1, 1])
        with header_col:
            st.markdown(f"### 2. Students & Academic Tracks ({st.session_state.num_students})")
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
                    s_prog = st.selectbox("Program Track", list(PROGRAMS.keys()), key=f"prog_{i}")

                students_data.append({
                    "name": s_name,
                    "grade": s_grade,
                    "program": s_prog,
                    "program_id": PROGRAMS[s_prog]["id"],
                    "base_fee": PROGRAMS[s_prog]["fee"],
                    "reg_fee": PROGRAMS[s_prog]["reg_fee"]
                })

        st.divider()

        st.markdown("### 3. TUIO Payment Schedule & Auto-Pay Mandate")
        p_plan_col, p_method_col = st.columns(2)
        with p_plan_col:
            plan_type = st.radio(
                "Installment Frequency",
                options=["Monthly", "Semi-Annual", "Annual"],
                format_func=lambda x: {
                    "Monthly": "10 Monthly Installments (Sept – June)",
                    "Semi-Annual": "2 Semi-Annual Installments (Sept & Feb)",
                    "Annual": "Single Annual Payment (100% Upfront)"
                }[x],
            )
        with p_method_col:
            chosen_method = st.selectbox(
                "Payment Method",
                [
                    "Canadian PAD (ACSS Direct Debit - 0% Fee)",
                    "Credit / Debit Card (Stripe - 2.9% Convenience Fee)"
                ]
            )
            enable_autopay = st.checkbox("Enable TUIO Auto-Pay on scheduled due dates", value=True)

        bursary_code = st.text_input("Bursary / Financial Aid Code (Optional)", placeholder="Try CIFAID15 for 15% aid")
        bursary_valid = bursary_code.strip().upper() == "CIFAID15"
        if bursary_code.strip() and not bursary_valid:
            st.warning("Invalid bursary code. Use 'CIFAID15' to apply 15% financial aid.")
        elif bursary_valid:
            st.success("Financial Aid code 'CIFAID15' applied (15% off net tuition).")

    base_total = 0.0
    reg_fee_total = 0.0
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
        reg_fee_total += s["reg_fee"]
        sibling_discount_total += sib_disc

        itemized_students.append({
            **s,
            "discount_amount": round(total_disc, 2),
            "net_tuition": round(net_student_fee, 2)
        })

    subtotal = base_total - sibling_discount_total
    bursary_discount = subtotal * 0.15 if bursary_valid else 0.0
    net_annual_tuition = subtotal - bursary_discount

    num_installments = 10 if plan_type == "Monthly" else (2 if plan_type == "Semi-Annual" else 1)
    per_installment_tuition = round(net_annual_tuition / num_installments, 2)
    due_today = round(reg_fee_total + per_installment_tuition, 2)

    with col_summary:
        with st.container(border=True):
            st.markdown("### Fee Breakdown (CAD)")
            st.write(f"**Base Annual Tuition:** ${base_total:,.2f}")
            if sibling_discount_total > 0:
                st.write(f"**Sibling Discount:** -${sibling_discount_total:,.2f}")
            if bursary_discount > 0:
                st.write(f"**Bursary Aid (15%):** -${bursary_discount:,.2f}")
            st.write(f"**Net Annual Tuition:** ${net_annual_tuition:,.2f}")
            st.write(f"**One-Time Registration Fees:** ${reg_fee_total:,.2f}")

            st.divider()
            st.write(f"**Schedule:** {num_installments} × ${per_installment_tuition:,.2f}")
            st.metric(
                label="Due Today (Registration + 1st Installment)",
                value=f"${due_today:,.2f} CAD"
            )

            if st.button("Authorize & Create Billing Schedule →", type="primary", use_container_width=True):
                if not parent_name or not parent_email or any(not s["name"] for s in students_data):
                    st.error("Please enter the parent name, email, and all student names.")
                else:
                    try:
                        conn = get_conn()
                        cur = conn.cursor()

                        cur.execute(
                            "INSERT INTO families (primary_parent_name, email, phone, payment_method, auto_pay, status, moodle_synced) VALUES (?, ?, ?, ?, ?, ?, ?)",
                            (parent_name.strip(), parent_email.strip().lower(), parent_phone.strip(), chosen_method, 1 if enable_autopay else 0, "Pending Review", 0)
                        )
                        new_fam_id = cur.lastrowid

                        for st_item in itemized_students:
                            cur.execute(
                                "INSERT INTO students (family_id, full_name, grade_level) VALUES (?, ?, ?)",
                                (new_fam_id, st_item["name"].strip(), st_item["grade"])
                            )
                            new_student_id = cur.lastrowid

                            cur.execute(
                                "INSERT INTO enrollments (student_id, program_id, plan_type, registration_fee, discount_amount, net_tuition) VALUES (?, ?, ?, ?, ?, ?)",
                                (new_student_id, st_item["program_id"], plan_type, st_item["reg_fee"], st_item["discount_amount"], st_item["net_tuition"])
                            )

                        # 1. Create & Pay Registration Fee Invoice
                        cur.execute(
                            "INSERT INTO invoices (family_id, category, installment_number, description, amount_due, late_fee, due_date, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                            (new_fam_id, "Registration", 0, f"Annual Registration Fee ({len(itemized_students)} Student(s))", round(reg_fee_total, 2), 0.0, str(date.today()), "Paid")
                        )
                        reg_inv_id = cur.lastrowid
                        cur.execute(
                            "INSERT INTO transactions (invoice_id, amount_paid, payment_method, reference_code, paid_at) VALUES (?, ?, ?, ?, ?)",
                            (reg_inv_id, round(reg_fee_total, 2), chosen_method, f"TX-{100000+reg_inv_id}", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
                        )

                        # 2. Create Tuition Installment Schedule
                        for inst in range(1, num_installments + 1):
                            inv_status = "Paid" if inst == 1 else "Scheduled"
                            if plan_type == "Monthly":
                                desc = f"Tuition Installment {inst} of 10"
                                d_str = str(date(2026, 9, 1) + timedelta(days=30 * (inst - 1)))
                            elif plan_type == "Semi-Annual":
                                desc = f"Semi-Annual Installment {inst} of 2"
                                d_str = "2026-09-01" if inst == 1 else "2027-02-01"
                            else:
                                desc = "Single Annual Tuition (2026–27)"
                                d_str = "2026-09-01"

                            cur.execute(
                                "INSERT INTO invoices (family_id, category, installment_number, description, amount_due, late_fee, due_date, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                                (new_fam_id, "Tuition", inst, desc, per_installment_tuition, 0.0, d_str, inv_status)
                            )
                            new_inv_id = cur.lastrowid

                            if inst == 1:
                                cur.execute(
                                    "INSERT INTO transactions (invoice_id, amount_paid, payment_method, reference_code, paid_at) VALUES (?, ?, ?, ?, ?)",
                                    (new_inv_id, per_installment_tuition, chosen_method, f"TX-{100000+new_inv_id}", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
                                )

                        conn.commit()
                        conn.close()
                        st.success(f"Enrollment & TUIO Billing Schedule Created! Account ID: **FAM-{1000 + new_fam_id}**")
                    except sqlite3.IntegrityError:
                        st.error("A family account with this email address already exists.")

# ==============================================================================
# TAB 2: PARENT SELF-SERVICE PORTAL (AUTO-PAY, INVOICES, CRA TAX RECEIPTS)
# ==============================================================================
with tab_parent:
    st.markdown("### Parent Self-Service Billing Portal")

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
        invoices_rows = conn.execute("SELECT * FROM invoices WHERE family_id = ? ORDER BY due_date ASC, installment_number ASC", (fam_id,)).fetchall()

        total_paid = sum(float(inv["amount_due"]) + float(inv["late_fee"]) for inv in invoices_rows if inv["status"] == "Paid")
        total_remaining = sum(float(inv["amount_due"]) + float(inv["late_fee"]) for inv in invoices_rows if inv["status"] in ("Scheduled", "Overdue"))

        m1, m2, m3 = st.columns(3)
        with m1:
            with st.container(border=True):
                st.caption("STUDENTS & MOODLE LMS ACCESS")
                for sr in students_rows:
                    st.write(f"• **{sr['full_name']}** ({sr['grade_level']})")
                lms_txt = "✅ Active (Enrolled)" if active_fam["moodle_synced"] else "⏳ Pending Admin Approval"
                st.caption(f"Moodle LMS: **{lms_txt}**")

        with m2:
            with st.container(border=True):
                st.caption("ACCOUNT BALANCE SUMMARY")
                st.metric("Paid to Date (YTD)", f"${total_paid:,.2f} CAD")
                st.caption(f"Remaining Scheduled Balance: **${total_remaining:,.2f} CAD**")

        with m3:
            with st.container(border=True):
                st.caption("AUTO-PAY & 2026 CRA TAX RECEIPT")
                autopay_state = bool(active_fam["auto_pay"])
                new_autopay = st.toggle("TUIO Auto-Pay Enabled", value=autopay_state, key=f"ap_{fam_id}")
                if new_autopay != autopay_state:
                    conn.execute("UPDATE families SET auto_pay = ? WHERE family_id = ?", (1 if new_autopay else 0, fam_id))
                    conn.commit()
                    st.rerun()

                tax_receipt = (
                    f"CORNWALL ISLAMIC FOUNDATION (CIF)\n"
                    f"OFFICIAL 2026 CRA TAX / RELIGIOUS INSTRUCTION RECEIPT\n"
                    f"--------------------------------------------------\n"
                    f"Account: {active_fam['primary_parent_name']} ({display_fam_code})\n"
                    f"Total Paid (2026): ${total_paid:,.2f} CAD\n"
                    f"Eligible Religious Instruction Portion (60%): ${total_paid * 0.60:,.2f} CAD\n"
                )
                st.download_button(
                    label="📄 Download 2026 CRA Tax Receipt",
                    data=tax_receipt,
                    file_name=f"CIF-2026-CRA-Receipt-{display_fam_code}.txt",
                    mime="text/plain",
                    use_container_width=True
                )

        # Update Payment Method Expander (TUIO Wallet)
        with st.expander("💳 Manage Payment Method on File"):
            pm_col1, pm_col2 = st.columns([3, 1])
            with pm_col1:
                updated_pm = st.text_input("Current Payment Mandate", value=active_fam["payment_method"], key=f"pm_in_{fam_id}")
            with pm_col2:
                st.write("")
                st.write("")
                if st.button("Update Mandate", key=f"pm_btn_{fam_id}", use_container_width=True):
                    conn.execute("UPDATE families SET payment_method = ? WHERE family_id = ?", (updated_pm.strip(), fam_id))
                    conn.commit()
                    st.success("Payment method updated.")
                    st.rerun()

        st.markdown("#### Billing Schedule, Fees & Receipts")
        for inv in invoices_rows:
            inv_code = f"INV-{2026000 + inv['invoice_id']}"
            total_line = float(inv["amount_due"]) + float(inv["late_fee"])
            with st.container(border=True):
                c1, c2, c3, c4, c5 = st.columns([1.5, 1.5, 3, 1.5, 2])
                c1.write(f"**{inv_code}**\n`{inv['category']}`")
                c2.write(f"Due:\n{inv['due_date']}")
                desc_text = inv["description"]
                if float(inv["late_fee"]) > 0:
                    desc_text += f" *(+${float(inv['late_fee']):,.2f} Late Fee)*"
                c3.write(desc_text)
                c4.write(f"**${total_line:,.2f}**\nStatus: `{inv['status']}`")

                with c5:
                    if inv["status"] == "Paid":
                        receipt_txt = (
                            f"CORNWALL ISLAMIC FOUNDATION (CIF) - OFFICIAL RECEIPT\n"
                            f"Invoice: {inv_code} | Category: {inv['category']}\n"
                            f"Family: {active_fam['primary_parent_name']} ({display_fam_code})\n"
                            f"Amount Paid: ${total_line:,.2f} CAD | Method: {active_fam['payment_method']}\n"
                        )
                        st.download_button(
                            label="✅ Download Receipt",
                            data=receipt_txt,
                            file_name=f"{inv_code}-receipt.txt",
                            mime="text/plain",
                            key=f"dl_{inv['invoice_id']}",
                            use_container_width=True
                        )
                    elif inv["status"] == "Waived":
                        st.button("Waived by Admin", disabled=True, key=f"wv_{inv['invoice_id']}", use_container_width=True)
                    else:
                        btn_lbl = "⚠️ Pay Overdue Now" if inv["status"] == "Overdue" else "💳 Pay Installment"
                        if st.button(btn_lbl, key=f"pay_{inv['invoice_id']}", use_container_width=True):
                            cur = conn.cursor()
                            cur.execute("UPDATE invoices SET status = 'Paid' WHERE invoice_id = ?", (inv["invoice_id"],))
                            cur.execute(
                                "INSERT INTO transactions (invoice_id, amount_paid, payment_method, reference_code, paid_at) VALUES (?, ?, ?, ?, ?)",
                                (inv["invoice_id"], total_line, active_fam["payment_method"], f"TX-{100000+inv['invoice_id']}", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
                            )
                            conn.commit()
                            conn.close()
                            st.rerun()
    conn.close()

# ==============================================================================
# TAB 3: ADMIN TUIO CONTROL CENTER (AUTO-BILLING RUN, QUICK BILL, MOODLE SYNC)
# ==============================================================================
with tab_admin:
    st.markdown("### Admin TUIO Billing & Moodle LMS Control")

    conn = get_conn()
    admin_rows = conn.execute("""
        SELECT
            f.family_id,
            f.primary_parent_name,
            f.email,
            f.auto_pay,
            f.status,
            f.moodle_synced,
            COUNT(DISTINCT s.student_id) AS students_count,
            COALESCE((SELECT SUM(i.amount_due + i.late_fee) FROM invoices i WHERE i.family_id = f.family_id AND i.status != 'Waived'), 0) AS total_billed,
            COALESCE((SELECT SUM(i.amount_due + i.late_fee) FROM invoices i WHERE i.family_id = f.family_id AND i.status = 'Paid'), 0) AS total_collected,
            COALESCE((SELECT SUM(i.amount_due + i.late_fee) FROM invoices i WHERE i.family_id = f.family_id AND i.status = 'Overdue'), 0) AS overdue_amount
        FROM families f
        LEFT JOIN students s ON f.family_id = s.family_id
        GROUP BY f.family_id
        ORDER BY f.family_id ASC
    """).fetchall()

    sum_billed = sum(float(r["total_billed"]) for r in admin_rows)
    sum_collected = sum(float(r["total_collected"]) for r in admin_rows)
    sum_overdue = sum(float(r["overdue_amount"]) for r in admin_rows)
    active_moodle = sum(int(r["students_count"]) for r in admin_rows if r["moodle_synced"] == 1)

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Total Billed (2026–27)", f"${sum_billed:,.2f}")
    k2.metric("Collected to Date", f"${sum_collected:,.2f}")
    k3.metric("Overdue Receivables", f"${sum_overdue:,.2f}")
    k4.metric("Active Moodle Students", f"{active_moodle}")

    st.divider()

    # TUIO Automated Billing Batch & Quick Bill Tools
    tool_col1, tool_col2 = st.columns(2, gap="large")

    with tool_col1:
        with st.container(border=True):
            st.markdown("#### ⚡ Run TUIO Scheduled Auto-Billing Batch")
            st.caption("Automatically processes all `Scheduled` invoices due on or before the selected cutoff date for families with Auto-Pay enabled.")
            cutoff_date = st.date_input("Billing Cutoff Date", value=date(2026, 12, 5))
            if st.button("Execute Auto-Pay Batch Run →", type="primary", use_container_width=True):
                cur = conn.cursor()
                due_invoices = cur.execute("""
                    SELECT i.invoice_id, i.amount_due, i.late_fee, f.payment_method, f.auto_pay
                    FROM invoices i
                    JOIN families f ON i.family_id = f.family_id
                    WHERE i.status = 'Scheduled' AND i.due_date <= ?
                """, (str(cutoff_date),)).fetchall()

                processed_count = 0
                overdue_count = 0
                for di in due_invoices:
                    if di["auto_pay"] == 1:
                        amt = float(di["amount_due"]) + float(di["late_fee"])
                        cur.execute("UPDATE invoices SET status = 'Paid' WHERE invoice_id = ?", (di["invoice_id"],))
                        cur.execute(
                            "INSERT INTO transactions (invoice_id, amount_paid, payment_method, reference_code, paid_at) VALUES (?, ?, ?, ?, ?)",
                            (di["invoice_id"], amt, di["payment_method"], f"AUTO-{100000+di['invoice_id']}", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
                        )
                        processed_count += 1
                    else:
                        cur.execute("UPDATE invoices SET status = 'Overdue', late_fee = 25.0 WHERE invoice_id = ?", (di["invoice_id"],))
                        overdue_count += 1

                conn.commit()
                st.success(f"Batch Complete: {processed_count} Auto-Pay invoice(s) collected; {overdue_count} manual invoice(s) marked Overdue.")
                st.rerun()

    with tool_col2:
        with st.container(border=True):
            st.markdown("#### 🧾 TUIO Quick-Bill (Ad-Hoc Fee / Charge)")
            st.caption("Issue a one-time invoice for field trips, textbooks, Qur'an Mushafs, or late fees.")
            if admin_rows:
                qb_fam_map = {f"{r['primary_parent_name']} (FAM-{1000+r['family_id']})": r["family_id"] for r in admin_rows}
                qb_fam = st.selectbox("Target Family", list(qb_fam_map.keys()), key="qb_fam")
                q_c1, q_c2, q_c3 = st.columns([1.2, 2, 1])
                with q_c1:
                    qb_cat = st.selectbox("Category", ["Books & Supplies", "Field Trip", "Activity Fee", "Late Fee"], key="qb_cat")
                with q_c2:
                    qb_desc = st.text_input("Description", placeholder="e.g., Tajweed Workbook & Mushaf", key="qb_desc")
                with q_c3:
                    qb_amt = st.number_input("Amount ($)", min_value=5.0, value=35.0, step=5.0, key="qb_amt")

                if st.button("Send Ad-Hoc Invoice →", use_container_width=True):
                    if not qb_desc.strip():
                        st.error("Enter an invoice description.")
                    else:
                        cur = conn.cursor()
                        cur.execute(
                            "INSERT INTO invoices (family_id, category, installment_number, description, amount_due, late_fee, due_date, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                            (qb_fam_map[qb_fam], qb_cat, 99, qb_desc.strip(), float(qb_amt), 0.0, str(date.today() + timedelta(days=7)), "Scheduled")
                        )
                        conn.commit()
                        st.success(f"Ad-hoc invoice for ${qb_amt:,.2f} added to {qb_fam}.")
                        st.rerun()

    st.divider()

    filter_choice = st.radio(
        "Filter Family Accounts",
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
                st.caption(f"{r['email']} • Auto-Pay: {'ON' if r['auto_pay'] else 'OFF'}")
            with a2:
                st.write(f"Billed: **${float(r['total_billed']):,.2f}** | Paid: **${float(r['total_collected']):,.2f}**")
                if float(r["overdue_amount"]) > 0:
                    st.caption(f"⚠️ Overdue: **${float(r['overdue_amount']):,.2f}**")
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
                    if st.button("Waive Next Due", key=f"waive_{r['family_id']}", use_container_width=True):
                        cur = conn.cursor()
                        next_inv = cur.execute(
                            "SELECT invoice_id FROM invoices WHERE family_id = ? AND status IN ('Scheduled', 'Overdue') ORDER BY due_date ASC LIMIT 1",
                            (r["family_id"],)
                        ).fetchone()
                        if next_inv:
                            cur.execute("UPDATE invoices SET status = 'Waived' WHERE invoice_id = ?", (next_inv["invoice_id"],))
                            conn.commit()
                        conn.close()
                        st.rerun()

    st.divider()

    df_ledger = pd.DataFrame([dict(row) for row in admin_rows])
    st.download_button(
        label="📥 Export TUIO Accountant Ledger (CSV)",
        data=df_ledger.to_csv(index=False),
        file_name="cif-tuio-ledger-2026.csv",
        mime="text/csv"
    )
    conn.close()

# ==============================================================================
# TAB 4: SQL DATABASE INSPECTOR
# ==============================================================================
with tab_sql:
    st.markdown("### Live SQLite Relational Tables (`cif_tuio_billing.db`)")
    table_name = st.selectbox(
        "Select Table to Inspect",
        ["families", "students", "programs", "enrollments", "invoices", "transactions"]
    )

    conn = get_conn()
    df_table = pd.read_sql_query(f"SELECT * FROM {table_name}", conn)
    conn.close()

    st.dataframe(df_table, use_container_width=True)