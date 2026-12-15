import streamlit as st

# Page Configuration
st.set_page_config(
    page_title="CIF Tuition Billing Portal",
    page_icon="🎓",
    layout="wide"
)

# Academic Tracks matching your `programs` table
PROGRAMS = {
    "Full-Time Academic (Grade 1–8) - $4,500/yr": {"id": "prog_g1_8", "fee": 4500.0},
    "Qur'an Hifz & Tajweed Track - $2,400/yr": {"id": "prog_quran", "fee": 2400.0},
    "Weekend Islamic Studies - $950/yr": {"id": "prog_weekend", "fee": 950.0},
}

GRADES = ["JK", "SK", "Grade 1", "Grade 2", "Grade 3", "Grade 4", "Grade 5", "Grade 6", "Grade 7", "Grade 8"]

# Initialize session state for dynamic student rows
if "num_students" not in st.session_state:
    st.session_state.num_students = 1

def add_student():
    st.session_state.num_students += 1

def remove_student():
    if st.session_state.num_students > 1:
        st.session_state.num_students -= 1

# Header
st.title("Cornwall Islamic Foundation (CIF)")
st.subheader("Student Enrollment & Tuition Fee Calculator")
st.divider()

# Two-column layout: Form on left, Live Summary on right
col_form, col_summary = st.columns([2, 1], gap="large")

with col_form:
    # 1. Parent / Guardian Details
    st.markdown("### 1. Primary Parent / Guardian Details")
    p_col1, p_col2 = st.columns(2)
    with p_col1:
        parent_name = st.text_input("Full Name *", placeholder="e.g., Amina Khan")
    with p_col2:
        parent_email = st.text_input("Email Address *", placeholder="parent@example.ca")

    st.divider()

    # 2. Student Enrollment Intake
    header_col, btn_col1, btn_col2 = st.columns([3, 1, 1])
    with header_col:
        st.markdown(f"### 2. Student Enrollment ({st.session_state.num_students})")
    with btn_col1:
        st.button("➕ Add Sibling", on_click=add_student, use_container_width=True)
    with btn_col2:
        st.button("➖ Remove", on_click=remove_student, disabled=(st.session_state.num_students == 1), use_container_width=True)

    students_data = []
    for i in range(st.session_state.num_students):
        discount_badge = ""
        if i == 1:
            discount_badge = " • 10% Sibling Discount"
        elif i >= 2:
            discount_badge = " • 15% Sibling Discount"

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
                "program_label": s_prog,
                "program_id": PROGRAMS[s_prog]["id"],
                "base_fee": PROGRAMS[s_prog]["fee"]
            })

    st.divider()

    # 3. Payment Schedule & Bursary
    st.markdown("### 3. Payment Schedule & Bursary")
    plan_type = st.radio(
        "Select Payment Plan",
        options=["10 Monthly Installments (Sept – June)", "Single Annual Payment"],
        horizontal=True
    )

    bursary_code = st.text_input("Bursary / Scholarship Code (Optional)", placeholder="Try CIFAID15 for 15% aid")
    bursary_valid = bursary_code.strip().upper() == "CIFAID15"
    if bursary_code.strip() and not bursary_valid:
        st.warning("Invalid bursary code. Use 'CIFAID15' to test the 15% discount.")
    elif bursary_valid:
        st.success("Bursary code 'CIFAID15' applied (15% off).")

# Tuition Calculation Engine
base_total = 0.0
sibling_discount_total = 0.0

for idx, student in enumerate(students_data):
    fee = student["base_fee"]
    rate = 0.10 if idx == 1 else (0.15 if idx >= 2 else 0.0)
    disc = fee * rate
    base_total += fee
    sibling_discount_total += disc

subtotal = base_total - sibling_discount_total
bursary_discount = subtotal * 0.15 if bursary_valid else 0.0
net_annual = subtotal - bursary_discount

is_monthly = "Monthly" in plan_type
due_today = (net_annual / 10.0) if is_monthly else net_annual

# Right Column: Live Tuition Summary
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

        label = "Due Today (1st of 10 Installments)" if is_monthly else "Due Today (Full Annual)"
        st.metric(label=label, value=f"${due_today:,.2f} CAD")
        st.caption("Supports Canadian Pre-Authorized Debit (ACSS) & Credit Cards.")

        if st.button("Proceed to Payment Setup →", type="primary", use_container_width=True):
            if not parent_name or not parent_email or any(not s["name"] for s in students_data):
                st.error("Please fill in the parent name, email, and all student names.")
            else:
                st.success("Enrollment validated! Ready to connect to Stripe Checkout.")
                st.json({
                    "family": {"primary_parent_name": parent_name, "email": parent_email},
                    "plan_type": "Monthly" if is_monthly else "Annual",
                    "net_annual_cad": round(net_annual, 2),
                    "due_today_cad": round(due_today, 2),
                    "students": students_data
                })
