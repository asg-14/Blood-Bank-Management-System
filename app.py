from flask import Flask, render_template, request, redirect, url_for, flash
from flask_mysqldb import MySQL

# -------------------------------------------------
# APP CONFIGURATION
# -------------------------------------------------
app = Flask(__name__)
app.secret_key = "blood_bank_dbms_project"

app.config['MYSQL_HOST'] = 'localhost'
app.config['MYSQL_USER'] = 'root'
app.config['MYSQL_PASSWORD'] = '1234'
app.config['MYSQL_DB'] = 'blood_bank_db'

mysql = MySQL(app)

# -------------------------------------------------
# LOGIN PAGE
# -------------------------------------------------
@app.route('/', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        role = request.form['role']

        if role == 'admin':
            admin_id = request.form['admin_id']
            password = request.form['password']

            cur = mysql.connection.cursor()
            cur.execute(
                "SELECT * FROM admins WHERE admin_id=%s AND password=%s",
                (admin_id, password)
            )

            if cur.fetchone():
                return redirect(url_for('admin_dashboard'))
            else:
                flash("Invalid admin credentials")

        else:
            return redirect(url_for('user_dashboard'))

    return render_template('login.html')

# -------------------------------------------------
# ADMIN DASHBOARD (AGGREGATE + VIEWS)
# -------------------------------------------------
@app.route('/admin')
def admin_dashboard():
    cur = mysql.connection.cursor()

    # Aggregate
    cur.execute("SELECT COUNT(*) FROM donors")
    total_donors = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM donor_requests WHERE status='Pending'")
    pending_requests = cur.fetchone()[0]

    # View: Blood availability
    cur.execute("SELECT * FROM view_blood_availability")
    blood_stock = cur.fetchall()

    # View: Donor summary (aggregate)
    cur.execute("SELECT * FROM view_donor_summary")
    donor_summary = cur.fetchall()

    return render_template(
        'admin_dashboard.html',
        total_donors=total_donors,
        pending_requests=pending_requests,
        blood_stock=blood_stock,
        donor_summary=donor_summary
    )

# -------------------------------------------------
# DONOR REQUESTS (VIEW + TRIGGER)
# -------------------------------------------------
@app.route('/donor_requests')
def donor_requests():
    cur = mysql.connection.cursor()
    cur.execute("SELECT * FROM view_pending_donor_requests")
    requests = cur.fetchall()
    return render_template('donor_requests.html', requests=requests)

@app.route('/approve_donor/<int:request_id>')
def approve_donor(request_id):
    cur = mysql.connection.cursor()

    # Trigger handles stock update
    cur.execute(
        "UPDATE donor_requests SET status='Accepted' WHERE request_id=%s",
        (request_id,)
    )

    # Move approved donor to donors table
    cur.execute(
        "INSERT INTO donors (name, age, gender, blood_group, phone) "
        "SELECT name, age, gender, blood_group, phone "
        "FROM donor_requests WHERE request_id=%s",
        (request_id,)
    )

    mysql.connection.commit()
    flash("Donor request approved (Trigger updated stock)")
    return redirect(url_for('donor_requests'))

@app.route('/reject_donor/<int:request_id>')
def reject_donor(request_id):
    cur = mysql.connection.cursor()
    cur.execute(
        "UPDATE donor_requests SET status='Rejected' WHERE request_id=%s",
        (request_id,)
    )
    mysql.connection.commit()
    flash("Donor request rejected")
    return redirect(url_for('donor_requests'))

# -------------------------------------------------
# URGENT REQUESTS (TRIGGER VALIDATION)
# -------------------------------------------------
@app.route('/urgent_requests')
def urgent_requests():
    cur = mysql.connection.cursor()
    cur.execute("SELECT * FROM urgent_requests")
    urgent = cur.fetchall()
    return render_template('urgent_requests.html', urgent=urgent)

@app.route('/send_warning', methods=['POST'])
def send_warning():
    message = request.form['message']
    cur = mysql.connection.cursor()
    cur.execute(
        "INSERT INTO notifications (message) VALUES (%s)",
        (message,)
    )
    mysql.connection.commit()
    flash("Warning sent to users")
    return redirect(url_for('urgent_requests'))

# -------------------------------------------------
# RECORDS (JOIN / VIEW / AGGREGATE)
# -------------------------------------------------
@app.route('/records')
def records():
    cur = mysql.connection.cursor()

    blood_group = request.args.get('blood_group')

    if blood_group:
        cur.execute(
            "SELECT * FROM donors WHERE blood_group=%s",
            (blood_group,)
        )
    else:
        cur.execute("SELECT * FROM donors")

    donors = cur.fetchall()

    # aggregate view (unchanged)
    cur.execute("SELECT * FROM view_donor_summary")
    donor_summary = cur.fetchall()

    return render_template(
        'records.html',
        donors=donors,
        donor_summary=donor_summary
    )

# -------------------------------------------------
# USER DASHBOARD (VIEW USAGE)
# -------------------------------------------------
@app.route('/user')
def user_dashboard():
    cur = mysql.connection.cursor()

    cur.execute("SELECT * FROM notifications ORDER BY notification_id DESC")
    notifications = cur.fetchall()

    # Optional view usage for DBMS proof
    cur.execute("SELECT * FROM view_blood_availability")
    stock = cur.fetchall()

    return render_template(
        'user_dashboard.html',
        notifications=notifications,
        stock=stock
    )

# -------------------------------------------------
# DONATE FLOW (DML INSERT)
# -------------------------------------------------
@app.route('/donate_rules')
def donate_rules():
    return render_template('donate_rules.html')

@app.route('/donate_form', methods=['GET', 'POST'])
def donate_form():
    if request.method == 'POST':
        data = (
            request.form['name'],
            request.form['age'],
            request.form['gender'],
            request.form['blood_group'],
            request.form['phone']
        )

        cur = mysql.connection.cursor()
        cur.execute(
            "INSERT INTO donor_requests "
            "(name, age, gender, blood_group, phone) "
            "VALUES (%s, %s, %s, %s, %s)",
            data
        )

        mysql.connection.commit()
        flash("Donation request submitted")
        return redirect(url_for('user_dashboard'))

    return render_template('donate_form.html')

# -------------------------------------------------
# RECEIVE BLOOD (VIEW + TRIGGER)
# -------------------------------------------------
@app.route('/receive', methods=['GET', 'POST'])
def receive():
    cur = mysql.connection.cursor()

    if request.method == 'POST':
        blood_group = request.form['blood_group']
        units = request.form['units']
        urgent = request.form.get('urgent')

        if urgent:
            # Trigger prevents insufficient stock
            cur.execute(
                "INSERT INTO urgent_requests (blood_group, units, message) "
                "VALUES (%s, %s, %s)",
                (blood_group, units, "Urgent blood requirement")
            )
        else:
            cur.execute(
                "UPDATE blood_stock "
                "SET units = units - %s "
                "WHERE blood_group=%s AND units >= %s",
                (units, blood_group, units)
            )

        mysql.connection.commit()
        flash("Blood request submitted")
        return redirect(url_for('user_dashboard'))

    # View: blood availability
    cur.execute("SELECT * FROM view_blood_availability")
    stock = cur.fetchall()

    return render_template(
        'receive.html',
        stock=stock
    )

# -------------------------------------------------
# LOGOUT
# -------------------------------------------------
@app.route('/logout')
def logout():
    return redirect(url_for('login'))

# -------------------------------------------------
# RUN SERVER
# -------------------------------------------------
if __name__ == "__main__":
    app.run(debug=True)
