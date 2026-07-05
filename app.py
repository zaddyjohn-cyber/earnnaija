from flask import (Flask, render_template, request, redirect, url_for,
                   session, jsonify, flash)
from database import get_conn, hash_password, init_db
from config import *
import os, secrets, random, requests as req
from datetime import date, datetime, timedelta
from functools import wraps

app = Flask(__name__)
app.secret_key = SECRET_KEY

with app.app_context():
    init_db()

# ── Helpers ─────────────────────────────────────────────────────────────────

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated

def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("is_admin"):
            return redirect(url_for("dashboard"))
        return f(*args, **kwargs)
    return decorated

def get_user(uid):
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT * FROM users WHERE id=?", (uid,))
    u = c.fetchone(); conn.close()
    if not u: return None
    u = dict(u)
    # Auto-expire premium
    if u.get("is_premium") and u.get("premium_expires"):
        expires = date.fromisoformat(u["premium_expires"])
        if expires < date.today():
            conn2 = get_conn()
            conn2.execute("UPDATE users SET is_premium=0 WHERE id=?", (uid,))
            conn2.commit(); conn2.close()
            u["is_premium"] = 0
    return u

def user_daily_cap(u):
    return PREMIUM_DAILY_CAP if u.get("is_premium") else FREE_DAILY_CAP

def user_quiz_limit(u):
    return PREMIUM_QUIZ_SESSIONS if u.get("is_premium") else FREE_QUIZ_SESSIONS

def credit_user(uid, amount, description, source="platform", ref=None):
    today = str(date.today())
    conn = get_conn(); c = conn.cursor()
    user = dict(c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone())

    daily = user["daily_earned"] if user["daily_date"] == today else 0
    cap   = PREMIUM_DAILY_CAP if user.get("is_premium") else FREE_DAILY_CAP

    if source not in ("referral", "admin"):
        available = max(0, cap - daily)
        amount    = min(amount, available)
        if amount <= 0:
            conn.close(); return 0

    c.execute("""UPDATE users SET balance=balance+?,total_earned=total_earned+?,
                 daily_earned=CASE WHEN daily_date=? THEN daily_earned+? ELSE ? END,
                 daily_date=? WHERE id=?""",
              (amount, amount, today, amount, amount, today, uid))
    c.execute("INSERT INTO transactions(user_id,type,amount,description,source,ref) VALUES(?,?,?,?,?,?)",
              (uid, "credit", amount, description, source, ref))

    # Referral commission
    if source not in ("referral",) and user.get("referred_by"):
        comm = round(amount * REFERRAL_PERCENT / 100, 2)
        if comm > 0:
            c.execute("UPDATE users SET balance=balance+?,total_earned=total_earned+? WHERE id=?",
                      (comm, comm, user["referred_by"]))
            c.execute("INSERT INTO transactions(user_id,type,amount,description,source,ref) VALUES(?,?,?,?,?,?)",
                      (user["referred_by"], "credit", comm,
                       f"Referral commission from task completion", "referral", str(uid)))
    conn.commit(); conn.close()
    return amount

def debit_user(uid, amount, description):
    conn = get_conn(); c = conn.cursor()
    c.execute("UPDATE users SET balance=balance-? WHERE id=? AND balance>=?", (amount, uid, amount))
    if c.rowcount:
        c.execute("INSERT INTO transactions(user_id,type,amount,description,source) VALUES(?,?,?,?,?)",
                  (uid, "debit", amount, description, "withdrawal"))
        conn.commit(); conn.close(); return True
    conn.close(); return False

# ── Public Routes ────────────────────────────────────────────────────────────

@app.route("/")
def index():
    conn = get_conn(); c = conn.cursor()
    c.execute("""SELECT u.full_name, w.amount, w.processed_at
                 FROM withdrawals w JOIN users u ON w.user_id=u.id
                 WHERE w.status='paid' ORDER BY w.processed_at DESC LIMIT 10""")
    feed = [dict(r) for r in c.fetchall()]
    c.execute("SELECT COUNT(*) FROM users WHERE is_admin=0"); members = c.fetchone()[0]
    c.execute("SELECT COALESCE(SUM(amount),0) FROM withdrawals WHERE status='paid'"); paid = c.fetchone()[0]
    conn.close()
    return render_template("index.html", feed=feed, members=members, paid=paid)

@app.route("/register", methods=["GET","POST"])
def register():
    if "user_id" in session: return redirect(url_for("dashboard"))
    if request.method == "POST":
        name  = request.form.get("full_name","").strip()
        email = request.form.get("email","").strip().lower()
        phone = request.form.get("phone","").strip()
        pw    = request.form.get("password","")
        ref   = request.form.get("ref","").strip().upper()

        if not all([name, email, phone, pw]):
            flash("All fields are required", "error"); return render_template("auth.html", mode="register")
        if len(pw) < 6:
            flash("Password must be at least 6 characters", "error"); return render_template("auth.html", mode="register")

        conn = get_conn(); c = conn.cursor()
        c.execute("SELECT id FROM users WHERE email=? OR phone=?", (email, phone))
        if c.fetchone():
            conn.close(); flash("Email or phone already registered", "error"); return render_template("auth.html", mode="register")

        referred_by = None
        if ref:
            c.execute("SELECT id FROM users WHERE referral_code=?", (ref,))
            r = c.fetchone()
            if r: referred_by = r[0]

        code = secrets.token_hex(4).upper()
        c.execute("""INSERT INTO users (full_name,email,phone,password_hash,referral_code,referred_by)
                     VALUES (?,?,?,?,?,?)""",
                  (name, email, phone, hash_password(pw), code, referred_by))
        uid = c.lastrowid
        conn.commit(); conn.close()

        # Welcome bonus
        credit_user(uid, 100, "Welcome bonus!", "admin")

        session["user_id"] = uid; session["name"] = name; session["is_admin"] = False
        flash("Welcome to EarnNaija! You received a ₦100 welcome bonus.", "success")
        return redirect(url_for("dashboard"))
    ref = request.args.get("ref","")
    return render_template("auth.html", mode="register", ref=ref)

@app.route("/login", methods=["GET","POST"])
def login():
    if "user_id" in session: return redirect(url_for("dashboard"))
    if request.method == "POST":
        identifier = request.form.get("identifier","").strip()
        pw = request.form.get("password","")
        conn = get_conn(); c = conn.cursor()
        c.execute("SELECT * FROM users WHERE email=? OR phone=?", (identifier, identifier))
        u = c.fetchone(); conn.close()
        if u and dict(u)["password_hash"] == hash_password(pw) and dict(u)["is_active"]:
            u = dict(u)
            session.update({"user_id":u["id"],"name":u["full_name"],"is_admin":bool(u["is_admin"])})
            return redirect(url_for("admin_dash") if u["is_admin"] else url_for("dashboard"))
        flash("Invalid credentials", "error")
    return render_template("auth.html", mode="login")

@app.route("/logout")
def logout():
    session.clear(); return redirect(url_for("index"))

# ── User Routes ──────────────────────────────────────────────────────────────

@app.route("/dashboard")
@login_required
def dashboard():
    u = get_user(session["user_id"])
    conn = get_conn(); c = conn.cursor()
    today = str(date.today())
    c.execute("""SELECT COALESCE(SUM(amount),0) FROM transactions
                 WHERE user_id=? AND type='credit' AND date(created_at)=?""",
              (u["id"], today))
    today_earned = c.fetchone()[0]
    c.execute("""SELECT * FROM transactions WHERE user_id=? ORDER BY created_at DESC LIMIT 5""", (u["id"],))
    recent = [dict(r) for r in c.fetchall()]
    c.execute("SELECT COUNT(*) FROM users WHERE referred_by=?", (u["id"],))
    referral_count = c.fetchone()[0]
    conn.close()
    return render_template("dashboard.html", u=u, today_earned=today_earned,
                           recent=recent, referral_count=referral_count,
                           daily_cap=user_daily_cap(u),
                           premium_price=PREMIUM_PRICE)

@app.route("/earn")
@login_required
def earn():
    u = get_user(session["user_id"])
    today = str(date.today())
    can_spin = (u["last_spin"] != today)
    max_sessions = user_quiz_limit(u)
    sessions_used = u["quiz_sessions_today"] if u["quiz_date"] == today else 0
    quiz_sessions_left = max(0, max_sessions - sessions_used)
    return render_template("earn.html", u=u, can_spin=can_spin,
                           quiz_sessions_left=quiz_sessions_left,
                           max_quiz_sessions=max_sessions,
                           lootably_key=LOOTABLY_API_KEY,
                           monlix_id=MONLIX_APP_ID,
                           cpx_id=CPX_APP_ID,
                           spin_prizes=SPIN_PRIZES,
                           premium_price=PREMIUM_PRICE,
                           daily_cap=user_daily_cap(u))

@app.route("/wallet")
@login_required
def wallet():
    u = get_user(session["user_id"])
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT * FROM transactions WHERE user_id=? ORDER BY created_at DESC LIMIT 30", (u["id"],))
    txns = [dict(r) for r in c.fetchall()]
    c.execute("SELECT * FROM withdrawals WHERE user_id=? ORDER BY requested_at DESC LIMIT 10", (u["id"],))
    withdrawals = [dict(r) for r in c.fetchall()]
    conn.close()
    return render_template("wallet.html", u=u, txns=txns, withdrawals=withdrawals,
                           min_withdrawal=MIN_WITHDRAWAL, banks=NIGERIAN_BANKS,
                           withdrawal_day=WITHDRAWAL_DAY)

@app.route("/referral")
@login_required
def referral():
    u = get_user(session["user_id"])
    conn = get_conn(); c = conn.cursor()
    c.execute("""SELECT u.full_name, u.created_at, u.total_earned FROM users u
                 WHERE u.referred_by=? ORDER BY u.created_at DESC""", (u["id"],))
    referrals = [dict(r) for r in c.fetchall()]
    c.execute("""SELECT COALESCE(SUM(amount),0) FROM transactions
                 WHERE user_id=? AND source='referral'""", (u["id"],))
    total_commission = c.fetchone()[0]
    conn.close()
    return render_template("referral.html", u=u, referrals=referrals,
                           total_commission=total_commission,
                           referral_percent=REFERRAL_PERCENT)

@app.route("/leaderboard")
@login_required
def leaderboard():
    u = get_user(session["user_id"])
    conn = get_conn(); c = conn.cursor()
    c.execute("""SELECT full_name, total_earned, referral_code FROM users
                 WHERE is_admin=0 AND is_active=1
                 ORDER BY total_earned DESC LIMIT 20""")
    leaders = [dict(r) for r in c.fetchall()]
    conn.close()
    return render_template("leaderboard.html", u=u, leaders=leaders,
                           current_uid=session["user_id"])

# ── API: Spin Wheel ──────────────────────────────────────────────────────────

@app.route("/api/spin", methods=["POST"])
@login_required
def api_spin():
    uid   = session["user_id"]
    today = str(date.today())
    conn  = get_conn(); c = conn.cursor()
    c.execute("SELECT last_spin, daily_earned, daily_date FROM users WHERE id=?", (uid,))
    u = dict(c.fetchone()); conn.close()

    if u["last_spin"] == today:
        return jsonify({"error": "Already spun today"}), 400

    weights = [p["weight"] for p in SPIN_PRIZES]
    prize   = random.choices(SPIN_PRIZES, weights=weights, k=1)[0]
    index   = SPIN_PRIZES.index(prize)
    earned  = credit_user(uid, prize["amount"], "Daily spin wheel", "spin")

    conn = get_conn()
    conn.execute("UPDATE users SET last_spin=? WHERE id=?", (today, uid))
    conn.commit(); conn.close()

    return jsonify({"amount": earned, "index": index, "label": prize["label"]})

# ── API: Quiz ────────────────────────────────────────────────────────────────

@app.route("/api/quiz/start", methods=["POST"])
@login_required
def api_quiz_start():
    uid   = session["user_id"]
    today = str(date.today())
    conn  = get_conn(); c = conn.cursor()
    c.execute("SELECT quiz_sessions_today, quiz_date, is_premium FROM users WHERE id=?", (uid,))
    u = dict(c.fetchone())

    max_sessions = PREMIUM_QUIZ_SESSIONS if u.get("is_premium") else FREE_QUIZ_SESSIONS
    sessions = u["quiz_sessions_today"] if u["quiz_date"] == today else 0
    if sessions >= max_sessions:
        msg = "Upgrade to Premium for 3 quiz sessions/day" if not u.get("is_premium") else "No quiz sessions left today"
        conn.close(); return jsonify({"error": msg, "upgrade": not u.get("is_premium")}), 400

    conn.execute("UPDATE users SET quiz_sessions_today=CASE WHEN quiz_date=? THEN quiz_sessions_today+1 ELSE 1 END, quiz_date=? WHERE id=?",
                 (today, today, uid))
    conn.commit()

    c.execute("SELECT * FROM quiz_questions ORDER BY RANDOM() LIMIT 5")
    questions = [dict(r) for r in c.fetchall()]
    conn.close()

    # Strip correct answer before sending to client
    session["quiz_questions"] = [q["id"] for q in questions]
    session["quiz_score"]     = 0
    session["quiz_index"]     = 0
    clean = [{"id":q["id"],"question":q["question"],"options":{"A":q["option_a"],"B":q["option_b"],"C":q["option_c"],"D":q["option_d"]},"category":q["category"]} for q in questions]
    return jsonify({"questions": clean, "reward_per_correct": QUIZ_REWARD_PER_CORRECT})

@app.route("/api/quiz/answer", methods=["POST"])
@login_required
def api_quiz_answer():
    uid  = session["user_id"]
    data = request.json
    qid  = data.get("question_id")
    ans  = data.get("answer","").upper()

    if qid not in session.get("quiz_questions", []):
        return jsonify({"error": "Invalid question"}), 400

    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT correct FROM quiz_questions WHERE id=?", (qid,))
    row = c.fetchone(); conn.close()
    if not row: return jsonify({"error": "Question not found"}), 404

    correct = row[0].upper()
    is_correct = (ans == correct)
    earned = 0
    if is_correct:
        earned = credit_user(uid, QUIZ_REWARD_PER_CORRECT, "Quiz correct answer", "quiz")

    return jsonify({"correct": is_correct, "correct_answer": correct, "earned": earned})

# ── API: Withdrawal ──────────────────────────────────────────────────────────

@app.route("/api/withdrawal/request", methods=["POST"])
@login_required
def api_withdrawal_request():
    uid  = session["user_id"]
    data = request.json
    amount = float(data.get("amount", 0))
    bank_code = data.get("bank_code","")
    bank_name = data.get("bank_name","")
    account_number = data.get("account_number","")
    account_name = data.get("account_name","")

    if amount < MIN_WITHDRAWAL:
        return jsonify({"error": f"Minimum withdrawal is ₦{MIN_WITHDRAWAL:,}"}), 400
    if not all([bank_code, account_number, account_name]):
        return jsonify({"error": "Bank details required"}), 400

    u = get_user(uid)
    if u["balance"] < amount:
        return jsonify({"error": "Insufficient balance"}), 400

    # Check no pending withdrawal
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT id FROM withdrawals WHERE user_id=? AND status='pending'", (uid,))
    if c.fetchone():
        conn.close()
        return jsonify({"error": "You already have a pending withdrawal request"}), 400

    if not debit_user(uid, amount, f"Withdrawal request - {bank_name} {account_number}"):
        conn.close(); return jsonify({"error": "Failed to debit balance"}), 400

    c.execute("""INSERT INTO withdrawals (user_id,amount,bank_name,bank_code,account_number,account_name)
                 VALUES (?,?,?,?,?,?)""",
              (uid, amount, bank_name, bank_code, account_number, account_name))

    # Save bank details to user profile
    conn.execute("UPDATE users SET bank_name=?,bank_code=?,account_number=?,account_name=? WHERE id=?",
                 (bank_name, bank_code, account_number, account_name, uid))
    conn.commit(); conn.close()

    return jsonify({"ok": True, "message": f"Withdrawal of ₦{amount:,.0f} requested. Processing every {WITHDRAWAL_DAY}."})

@app.route("/api/verify-account", methods=["POST"])
@login_required
def api_verify_account():
    data = request.json
    account_number = data.get("account_number","")
    bank_code = data.get("bank_code","")
    if not (account_number and bank_code):
        return jsonify({"error": "Account number and bank required"}), 400
    # TEST MODE: verification disabled — user enters account name manually
    return jsonify({"error": "Auto-verify not active in test mode. Enter your account name manually."}), 503

# ── API: Offerwall Postbacks ─────────────────────────────────────────────────

@app.route("/api/postback/lootably")
def postback_lootably():
    uid    = request.args.get("uid")
    reward = float(request.args.get("reward", 0))
    tx_id  = request.args.get("transaction_id","")
    api_key= request.args.get("api_key","")
    if api_key != LOOTABLY_API_KEY or not uid: return "INVALID", 400

    conn = get_conn(); c = conn.cursor()
    try:
        c.execute("INSERT INTO offerwall_completions(user_id,network,amount,transaction_id) VALUES(?,?,?,?)",
                  (int(uid),"lootably", reward, tx_id))
        conn.commit()
    except: conn.close(); return "DUP", 200
    conn.close()
    credit_user(int(uid), reward, "Lootably task completed", "offerwall", tx_id)
    return "OK", 200

@app.route("/api/postback/monlix")
def postback_monlix():
    uid    = request.args.get("user_id")
    reward = float(request.args.get("reward", 0))
    tx_id  = request.args.get("oid","")
    conn = get_conn(); c = conn.cursor()
    try:
        c.execute("INSERT INTO offerwall_completions(user_id,network,amount,transaction_id) VALUES(?,?,?,?)",
                  (int(uid),"monlix", reward, tx_id))
        conn.commit()
    except: conn.close(); return "1"
    conn.close()
    credit_user(int(uid), reward, "Monlix task completed", "offerwall", tx_id)
    return "1"

# ── API: Live Feed ───────────────────────────────────────────────────────────

@app.route("/api/feed")
def api_feed():
    conn = get_conn(); c = conn.cursor()
    c.execute("""SELECT u.full_name, w.amount, w.processed_at
                 FROM withdrawals w JOIN users u ON w.user_id=u.id
                 WHERE w.status='paid' ORDER BY w.processed_at DESC LIMIT 12""")
    rows = []
    for r in c.fetchall():
        name = r[0].split()[0] + " " + (r[0].split()[1][0]+"." if len(r[0].split())>1 else "")
        rows.append({"name": name, "amount": r[1], "time": r[2]})
    conn.close()
    return jsonify(rows)

# ── Subscription Routes ──────────────────────────────────────────────────────

@app.route("/upgrade")
@login_required
def upgrade():
    u = get_user(session["user_id"])
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT * FROM subscriptions WHERE user_id=? ORDER BY created_at DESC LIMIT 1", (u["id"],))
    latest_sub = c.fetchone()
    if latest_sub: latest_sub = dict(latest_sub)
    conn.close()
    return render_template("upgrade.html", u=u, latest_sub=latest_sub,
                           premium_price=PREMIUM_PRICE,
                           free_quiz=FREE_QUIZ_SESSIONS,
                           premium_quiz=PREMIUM_QUIZ_SESSIONS,
                           free_cap=FREE_DAILY_CAP,
                           premium_cap=PREMIUM_DAILY_CAP)

@app.route("/api/subscription/request", methods=["POST"])
@login_required
def api_sub_request():
    uid   = session["user_id"]
    data  = request.json or {}
    months = int(data.get("months", 1))
    proof  = data.get("payment_proof", "").strip()  # user pastes transaction reference

    if months < 1 or months > 12:
        return jsonify({"error": "Invalid duration"}), 400

    amount = PREMIUM_PRICE * months
    conn = get_conn(); c = conn.cursor()

    # Check for existing pending request
    c.execute("SELECT id FROM subscriptions WHERE user_id=? AND status='pending'", (uid,))
    if c.fetchone():
        conn.close()
        return jsonify({"error": "You already have a pending subscription request. Wait for admin approval."}), 400

    c.execute("""INSERT INTO subscriptions (user_id, months, amount, status, payment_proof)
                 VALUES (?,?,?,?,?)""", (uid, months, amount, "pending", proof))
    conn.commit(); conn.close()
    return jsonify({"ok": True, "message": f"Subscription request submitted! Admin will activate within 24 hours after payment of ₦{amount:,} is confirmed."})

# ── Admin Routes ─────────────────────────────────────────────────────────────

@app.route("/admin")
@login_required
@admin_required
def admin_dash():
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT COUNT(*) FROM users WHERE is_admin=0"); total_users = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM withdrawals WHERE status='pending'"); pending_w = c.fetchone()[0]
    c.execute("SELECT COALESCE(SUM(amount),0) FROM withdrawals WHERE status='paid'"); total_paid = c.fetchone()[0]
    c.execute("SELECT COALESCE(SUM(balance),0) FROM users WHERE is_admin=0"); total_bal = c.fetchone()[0]
    c.execute("""SELECT w.*,u.full_name,u.email FROM withdrawals w JOIN users u ON w.user_id=u.id
                 WHERE w.status='pending' ORDER BY w.requested_at ASC""")
    pending = [dict(r) for r in c.fetchall()]
    c.execute("SELECT * FROM users WHERE is_admin=0 ORDER BY created_at DESC LIMIT 20")
    users = [dict(r) for r in c.fetchall()]
    c.execute("SELECT * FROM manual_tasks ORDER BY created_at DESC")
    tasks = [dict(r) for r in c.fetchall()]
    c.execute("SELECT COUNT(*) FROM users WHERE is_premium=1 AND is_admin=0"); premium_count = c.fetchone()[0]
    c.execute("""SELECT s.*, u.full_name, u.email FROM subscriptions s JOIN users u ON s.user_id=u.id
                 WHERE s.status='pending' ORDER BY s.created_at ASC""")
    pending_subs = [dict(r) for r in c.fetchall()]
    conn.close()
    return render_template("admin.html", total_users=total_users, pending_w=pending_w,
                           total_paid=total_paid, total_bal=total_bal,
                           pending=pending, users=users, tasks=tasks,
                           premium_count=premium_count, pending_subs=pending_subs)

@app.route("/admin/withdrawal/<int:wid>/<action>", methods=["POST"])
@login_required
@admin_required
def admin_withdrawal(wid, action):
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT * FROM withdrawals WHERE id=?", (wid,))
    w = dict(c.fetchone())

    if action == "approve" and w["status"] == "pending":
        # TEST MODE: marks as paid without Paystack transfer
        # When going live, replace this block with real Paystack transfer API calls
        ref = f"TEST-{secrets.token_hex(6).upper()}"
        conn.execute("UPDATE withdrawals SET status='paid',paystack_ref=?,processed_at=CURRENT_TIMESTAMP WHERE id=?", (ref, wid))
        conn.commit()
        flash(f"[TEST MODE] Withdrawal ₦{w['amount']:,.0f} marked as paid (no real transfer).", "success")

    elif action == "reject" and w["status"] == "pending":
        # Refund user
        conn.execute("UPDATE users SET balance=balance+? WHERE id=?", (w["amount"], w["user_id"]))
        conn.execute("INSERT INTO transactions(user_id,type,amount,description,source) VALUES(?,?,?,?,?)",
                     (w["user_id"],"credit",w["amount"],"Withdrawal rejected - refunded","admin"))
        conn.execute("UPDATE withdrawals SET status='rejected',processed_at=CURRENT_TIMESTAMP WHERE id=?", (wid,))
        conn.commit()
        flash("Withdrawal rejected and refunded to user.", "info")

    conn.close()
    return redirect(url_for("admin_dash"))

@app.route("/admin/task/add", methods=["POST"])
@login_required
@admin_required
def admin_add_task():
    conn = get_conn()
    conn.execute("""INSERT INTO manual_tasks(title,description,instructions,reward,category,proof_type,slots_total)
                    VALUES(?,?,?,?,?,?,?)""",
                 (request.form["title"], request.form["description"],
                  request.form["instructions"], float(request.form["reward"]),
                  request.form["category"], request.form["proof_type"],
                  int(request.form.get("slots",0))))
    conn.commit(); conn.close()
    flash("Task added.", "success")
    return redirect(url_for("admin_dash"))

@app.route("/admin/credit/<int:uid>", methods=["POST"])
@login_required
@admin_required
def admin_credit(uid):
    amount = float(request.form.get("amount", 0))
    desc   = request.form.get("desc", "Admin credit")
    if amount > 0:
        credit_user(uid, amount, desc, "admin")
        flash(f"Credited ₦{amount:,.0f} to user.", "success")
    return redirect(url_for("admin_dash"))

@app.route("/admin/subscription/<int:sid>/<action>", methods=["POST"])
@login_required
@admin_required
def admin_subscription(sid, action):
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT * FROM subscriptions WHERE id=?", (sid,))
    sub = c.fetchone()
    if not sub:
        conn.close(); flash("Subscription not found.", "error"); return redirect(url_for("admin_dash"))
    sub = dict(sub)

    if action == "activate" and sub["status"] == "pending":
        months = sub["months"]
        uid = sub["user_id"]
        # Calculate expiry from today (or extend existing)
        c.execute("SELECT premium_expires, is_premium FROM users WHERE id=?", (uid,))
        u = dict(c.fetchone())
        base = date.today()
        if u.get("is_premium") and u.get("premium_expires"):
            try:
                existing = date.fromisoformat(u["premium_expires"])
                if existing > base: base = existing
            except: pass
        expires = base + timedelta(days=30 * months)
        conn.execute("UPDATE users SET is_premium=1, premium_expires=? WHERE id=?", (str(expires), uid))
        conn.execute("UPDATE subscriptions SET status='active', activated_by=?, expires_at=?, activated_at=CURRENT_TIMESTAMP WHERE id=?",
                     (ADMIN_EMAIL, str(expires), sid))
        conn.commit()
        flash(f"Premium activated for user until {expires}.", "success")

    elif action == "reject" and sub["status"] == "pending":
        conn.execute("UPDATE subscriptions SET status='rejected' WHERE id=?", (sid,))
        conn.commit()
        flash("Subscription request rejected.", "info")

    conn.close()
    return redirect(url_for("admin_dash"))

@app.route("/admin/premium/<int:uid>/toggle", methods=["POST"])
@login_required
@admin_required
def admin_toggle_premium(uid):
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT is_premium FROM users WHERE id=?", (uid,))
    u = c.fetchone()
    if u:
        new_status = 0 if u[0] else 1
        expires = str(date.today() + timedelta(days=30)) if new_status else None
        conn.execute("UPDATE users SET is_premium=?, premium_expires=? WHERE id=?", (new_status, expires, uid))
        conn.commit()
        flash(f"User premium {'enabled' if new_status else 'disabled'}.", "success")
    conn.close()
    return redirect(url_for("admin_dash"))

if __name__ == "__main__":
    init_db()
    port = int(os.environ.get("PORT", 5001))
    print(f"EarnNaija running at http://localhost:{port}")
    app.run(debug=False, host="0.0.0.0", port=port)
