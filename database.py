import sqlite3, os, hashlib
from datetime import datetime
from config import ADMIN_EMAIL, ADMIN_PASSWORD

DB_PATH = os.path.join(os.path.dirname(__file__), "data", "earnnaija.db")

def get_conn():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH, detect_types=sqlite3.PARSE_DECLTYPES)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn

def hash_password(p): return hashlib.sha256(p.encode()).hexdigest()

def init_db():
    conn = get_conn(); c = conn.cursor()

    c.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        full_name TEXT NOT NULL,
        email TEXT UNIQUE NOT NULL,
        phone TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        balance REAL DEFAULT 0,
        total_earned REAL DEFAULT 0,
        referral_code TEXT UNIQUE,
        referred_by INTEGER,
        bank_name TEXT, bank_code TEXT,
        account_number TEXT, account_name TEXT,
        is_admin INTEGER DEFAULT 0,
        is_active INTEGER DEFAULT 1,
        is_premium INTEGER DEFAULT 0,
        premium_expires DATE,
        last_spin DATE,
        quiz_sessions_today INTEGER DEFAULT 0,
        quiz_date DATE,
        daily_earned REAL DEFAULT 0,
        daily_date DATE,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS transactions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        type TEXT NOT NULL,
        amount REAL NOT NULL,
        description TEXT,
        source TEXT,
        ref TEXT,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(user_id) REFERENCES users(id)
    );

    CREATE TABLE IF NOT EXISTS withdrawals (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        amount REAL NOT NULL,
        bank_name TEXT, bank_code TEXT,
        account_number TEXT, account_name TEXT,
        status TEXT DEFAULT 'pending',
        paystack_ref TEXT,
        requested_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        processed_at DATETIME,
        FOREIGN KEY(user_id) REFERENCES users(id)
    );

    CREATE TABLE IF NOT EXISTS quiz_questions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        question TEXT NOT NULL,
        option_a TEXT, option_b TEXT, option_c TEXT, option_d TEXT,
        correct TEXT NOT NULL,
        category TEXT DEFAULT 'General'
    );

    CREATE TABLE IF NOT EXISTS offerwall_completions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        network TEXT,
        offer_id TEXT,
        amount REAL,
        transaction_id TEXT UNIQUE,
        completed_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(user_id) REFERENCES users(id)
    );

    CREATE TABLE IF NOT EXISTS manual_tasks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT, description TEXT, instructions TEXT,
        reward REAL, category TEXT,
        proof_type TEXT DEFAULT 'screenshot',
        is_active INTEGER DEFAULT 1,
        slots_total INTEGER DEFAULT 0,
        slots_used INTEGER DEFAULT 0,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS task_submissions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER, task_id INTEGER,
        proof_url TEXT, status TEXT DEFAULT 'pending',
        submitted_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        reviewed_at DATETIME,
        FOREIGN KEY(user_id) REFERENCES users(id),
        FOREIGN KEY(task_id) REFERENCES manual_tasks(id)
    );

    CREATE TABLE IF NOT EXISTS subscriptions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        months INTEGER DEFAULT 1,
        amount REAL NOT NULL,
        status TEXT DEFAULT 'pending',
        payment_proof TEXT,
        activated_by TEXT,
        expires_at DATE,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        activated_at DATETIME,
        FOREIGN KEY(user_id) REFERENCES users(id)
    );
    """)
    conn.commit()
    _migrate(c, conn)
    _seed_quiz(c, conn)
    _seed_admin(c, conn)
    conn.close()

def _migrate(c, conn):
    existing = {row[1] for row in c.execute("PRAGMA table_info(users)")}
    for col, defn in [("is_premium", "INTEGER DEFAULT 0"), ("premium_expires", "DATE")]:
        if col not in existing:
            c.execute(f"ALTER TABLE users ADD COLUMN {col} {defn}")
    conn.commit()

def _seed_admin(c, conn):
    import secrets as s
    c.execute("SELECT id FROM users WHERE email=?", (ADMIN_EMAIL,))
    if c.fetchone(): return
    code = s.token_hex(4).upper()
    c.execute("""INSERT INTO users (full_name,email,phone,password_hash,referral_code,is_admin)
                 VALUES (?,?,?,?,?,1)""",
              ("Admin", ADMIN_EMAIL, "08000000000", hash_password(ADMIN_PASSWORD), code))
    conn.commit()

def _seed_quiz(c, conn):
    c.execute("SELECT COUNT(*) FROM quiz_questions")
    if c.fetchone()[0] > 0: return
    questions = [
        ("What is the capital of Nigeria?","Lagos","Abuja","Kano","Ibadan","B","Geography"),
        ("Which Nigerian won the 2021 Ballon d'Or runner-up?","Sadio Mane","Riyad Mahrez","Mohamed Salah","Wilfred Ndidi","C","Sports"),
        ("What currency does Nigeria use?","Cedi","Rand","Naira","Shilling","C","General"),
        ("Who is the founder of Paystack?","Sim Shagaya","Shola Akinlade","Jason Njoku","Flutterwave","B","Tech"),
        ("Which Nigerian state is called 'The Centre of Excellence'?","Abuja","Rivers","Lagos","Kano","C","Geography"),
        ("What year did Nigeria gain independence?","1960","1963","1970","1956","A","History"),
        ("Which Nigerian singer released 'Ye' in 2018?","Davido","Wizkid","Burna Boy","Tiwa Savage","C","Music"),
        ("What does GTBank stand for?","Guaranty Trust Bank","General Trade Bank","Global Transfer Bank","Growth Trust Bank","A","Finance"),
        ("Which app is owned by Interswitch Group?","Opay","Quickteller","PalmPay","Paga","B","Tech"),
        ("Nigeria's Super Eagles won the AFCON in which year?","2010","2013","2015","2019","B","Sports"),
        ("What is the largest stadium in Nigeria?","Moshood Abiola Stadium","National Stadium","Sani Abacha Stadium","Teslim Balogun","A","Sports"),
        ("Which company owns OPay?","Opera","Alibaba","Softbank","Sequoia","A","Tech"),
        ("Who founded Dangote Group?","Emeka Dangote","Aliko Dangote","Mike Adenuga","Femi Otedola","B","Business"),
        ("What is the name of Nigeria's central bank?","NBS","NDIC","CBN","FIRS","C","Finance"),
        ("Which Nigerian state produces the most oil?","Delta","Bayelsa","Rivers","Akwa Ibom","C","Geography"),
        ("Burna Boy won a Grammy for which album?","African Giant","Twice As Tall","Love Damini","Outside","B","Music"),
        ("What does USSD stand for?","Unified Structured Subscriber Data","Unstructured Supplementary Service Data","United Subscriber Service Dial","Universal Short Service Data","B","Tech"),
        ("Which Nigerian bank introduced *737# mobile banking?","Access Bank","GTBank","First Bank","Zenith Bank","B","Finance"),
        ("Nollywood is the world's ___ largest film industry?","1st","2nd","3rd","4th","B","Entertainment"),
        ("Which city is known as Nigeria's Silicon Valley?","Lagos","Abuja","Yaba","Port Harcourt","C","Tech"),
    ]
    c.executemany("""INSERT INTO quiz_questions (question,option_a,option_b,option_c,option_d,correct,category)
                     VALUES (?,?,?,?,?,?,?)""", questions)
    conn.commit()
