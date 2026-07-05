import os, secrets

SECRET_KEY = os.environ.get("SECRET_KEY", secrets.token_hex(32))

# --- Paystack ---
# Get from dashboard.paystack.com -> Settings -> API Keys
PAYSTACK_SECRET_KEY = os.environ.get("PAYSTACK_SECRET_KEY", "sk_test_YOUR_KEY_HERE")
PAYSTACK_PUBLIC_KEY = os.environ.get("PAYSTACK_PUBLIC_KEY", "pk_test_YOUR_KEY_HERE")

# --- Offerwall API Keys (fill in after approval) ---
LOOTABLY_API_KEY    = os.environ.get("LOOTABLY_API_KEY", "")
MONLIX_APP_ID       = os.environ.get("MONLIX_APP_ID", "")
CPX_APP_ID          = os.environ.get("CPX_APP_ID", "")
ADSTERRA_KEY        = os.environ.get("ADSTERRA_KEY", "")

# --- Platform Settings ---
PLATFORM_NAME       = "EarnNaija"
MIN_WITHDRAWAL      = 1000          # Minimum withdrawal in Naira
DAILY_EARN_CAP      = 2500          # Max a user can earn per day (Naira)
REFERRAL_PERCENT    = 10            # % of referral earnings credited to referrer
WITHDRAWAL_DAY      = "Friday"      # Weekly processing day

# --- Spin Wheel Prizes (amount in Naira: weight) ---
SPIN_PRIZES = [
    {"amount": 10,  "weight": 35, "label": "₦10"},
    {"amount": 20,  "weight": 25, "label": "₦20"},
    {"amount": 50,  "weight": 20, "label": "₦50"},
    {"amount": 100, "weight": 12, "label": "₦100"},
    {"amount": 200, "weight": 6,  "label": "₦200"},
    {"amount": 500, "weight": 2,  "label": "₦500"},
]

# --- Quiz Settings ---
QUIZ_REWARD_PER_CORRECT = 10   # Naira per correct answer

# --- Subscription ---
PREMIUM_PRICE           = 1500   # Naira per month
FREE_QUIZ_SESSIONS      = 1      # Free users: quiz sessions per day
PREMIUM_QUIZ_SESSIONS   = 3      # Premium users: quiz sessions per day
FREE_DAILY_CAP          = 500    # Free users: max earnings per day (Naira)
PREMIUM_DAILY_CAP       = 2500   # Premium users: max earnings per day (Naira)

# Admin credentials (change these!)
ADMIN_EMAIL    = "admin@earnnaija.com"
ADMIN_PASSWORD = "EarnNaija@Admin2024"

NIGERIAN_BANKS = [
    ("044", "Access Bank"),
    ("023", "Citibank"),
    ("063", "Diamond Bank"),
    ("050", "EcoBank"),
    ("011", "First Bank"),
    ("214", "First City Monument Bank (FCMB)"),
    ("070", "Fidelity Bank"),
    ("058", "Guaranty Trust Bank (GTBank)"),
    ("030", "Heritage Bank"),
    ("301", "Jaiz Bank"),
    ("082", "Keystone Bank"),
    ("50211","Kuda Bank"),
    ("526", "Moniepoint"),
    ("076", "Polaris Bank"),
    ("101", "Providus Bank"),
    ("221", "Stanbic IBTC"),
    ("068", "Standard Chartered"),
    ("232", "Sterling Bank"),
    ("100", "Suntrust Bank"),
    ("032", "Union Bank"),
    ("033", "United Bank for Africa (UBA)"),
    ("215", "Unity Bank"),
    ("035", "Wema Bank"),
    ("057", "Zenith Bank"),
    ("100004","OPay"),
    ("100033","PalmPay"),
    ("100002","Paga"),
    ("50515","Carbon"),
]
