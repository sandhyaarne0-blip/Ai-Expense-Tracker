from flask import Flask, render_template, request, jsonify, Response, redirect, url_for, session, flash
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
import sqlite3, os, csv, io, secrets
from datetime import date, datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
DB_PATH = BASE / 'spendsense.db'
app = Flask(__name__,templateb_folder='.',static_folder='.')
app.secret_key = os.environ.get('FLASK_SECRET_KEY') or 'dev-only-change-this-secret-before-deployment'
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax')

def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA foreign_keys=ON')
    return con

def init_db():
    with db() as con:
        # Remove the previous single-user tables once; the user approved starting fresh.
        old_txn = con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='transactions'").fetchone()
        if old_txn:
            cols = [r['name'] for r in con.execute('PRAGMA table_info(transactions)').fetchall()]
            if 'user_id' not in cols:
                for table in ('transactions','budgets','custom_categories','savings_goals'):
                    con.execute(f'DROP TABLE IF EXISTS {table}')
        # New records are always linked to one account.
        con.execute('''CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT NOT NULL UNIQUE COLLATE NOCASE,
            password_hash TEXT NOT NULL, display_name TEXT DEFAULT '', created_at TEXT NOT NULL)''')
        con.execute('''CREATE TABLE IF NOT EXISTS transactions(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            kind TEXT NOT NULL CHECK(kind IN ('expense','income')), title TEXT NOT NULL,
            amount REAL NOT NULL CHECK(amount > 0), category TEXT NOT NULL, txn_date TEXT NOT NULL,
            note TEXT DEFAULT '', created_at TEXT NOT NULL)''')
        con.execute('''CREATE TABLE IF NOT EXISTS budgets(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            category TEXT NOT NULL, amount REAL NOT NULL CHECK(amount > 0), UNIQUE(user_id,category))''')
        con.execute('''CREATE TABLE IF NOT EXISTS custom_categories(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            name TEXT NOT NULL, kind TEXT NOT NULL DEFAULT 'expense' CHECK(kind IN ('expense','income')), UNIQUE(user_id,name,kind))''')
        con.execute('''CREATE TABLE IF NOT EXISTS savings_goals(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            title TEXT NOT NULL, target REAL NOT NULL CHECK(target > 0), saved REAL NOT NULL DEFAULT 0 CHECK(saved >= 0), due_date TEXT DEFAULT '')''')
        con.execute('CREATE INDEX IF NOT EXISTS idx_tx_user_date ON transactions(user_id,txn_date)')

init_db()

def login_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not session.get('user_id'):
            if request.path.startswith('/api/'):
                return jsonify(error='Please log in to continue.'), 401
            return redirect(url_for('login'))
        return fn(*args, **kwargs)
    return wrapped

def current_user_id(): return int(session['user_id'])

def suggest_category(title, kind):
    if kind == 'income': return 'Salary'
    s = title.lower()
    rules = {'Food':['food','lunch','dinner','breakfast','snack','restaurant','pizza','tea','coffee','grocery','groceries'],
    'Transport':['bus','train','metro','auto','uber','ola','petrol','fuel','cab'],
    'Shopping':['shirt','dress','shopping','amazon','flipkart','clothes','shoes'],
    'Education':['book','course','college','fees','exam','stationery','class'],
    'Bills':['electricity','recharge','wifi','internet','mobile','water','bill'],
    'Health':['medicine','doctor','hospital','pharmacy','clinic'],
    'Entertainment':['movie','netflix','spotify','game','concert']}
    for category, words in rules.items():
        if any(w in s for w in words): return category
    return 'Other'

@app.get('/login')
def login():
    if session.get('user_id'): return redirect(url_for('index'))
    return render_template('auth.html', mode='login')

@app.get('/register')
def register():
    if session.get('user_id'): return redirect(url_for('index'))
    return render_template('auth.html', mode='register')

@app.post('/auth/register')
def do_register():
    name = request.form.get('name','').strip()[:80]
    email = request.form.get('email','').strip().lower()
    password = request.form.get('password','')
    if not name or '@' not in email or len(password) < 8:
        flash('Enter your name, a valid email, and a password with at least 8 characters.', 'error')
        return redirect(url_for('register'))
    try:
        with db() as con:
            cur = con.execute('INSERT INTO users(email,password_hash,display_name,created_at) VALUES(?,?,?,?)',
                (email, generate_password_hash(password), name, datetime.now().isoformat(timespec='seconds')))
            uid = cur.lastrowid
    except sqlite3.IntegrityError:
        flash('An account with this email already exists. Please log in.', 'error')
        return redirect(url_for('login'))
    session.clear(); session['user_id'] = uid; session['user_email'] = email; session['user_name'] = name
    return redirect(url_for('index'))

@app.post('/auth/login')
def do_login():
    email = request.form.get('email','').strip().lower(); password = request.form.get('password','')
    with db() as con: user = con.execute('SELECT * FROM users WHERE email=?', (email,)).fetchone()
    if not user or not user['password_hash'] or not check_password_hash(user['password_hash'], password):
        flash('Incorrect email or password.', 'error'); return redirect(url_for('login'))
    session.clear(); session['user_id'] = user['id']; session['user_email'] = user['email']; session['user_name'] = user['display_name']
    return redirect(url_for('index'))

@app.post('/logout')
def logout():
    session.clear(); return redirect(url_for('login'))

@app.get('/')
@login_required
def index(): return render_template('index.html')

@app.get('/api/me')
@login_required
def me(): return jsonify(email=session.get('user_email',''), name=session.get('user_name',''))

@app.get('/api/transactions')
@login_required
def get_transactions():
    month=request.args.get('month',''); search=request.args.get('search','').strip()
    query='SELECT * FROM transactions WHERE user_id=?'; args=[current_user_id()]
    if month: query+=' AND substr(txn_date,1,7)=?'; args.append(month)
    if search:
        query+=' AND (lower(title) LIKE ? OR lower(category) LIKE ? OR lower(note) LIKE ?)'; term=f'%{search.lower()}%'; args += [term,term,term]
    query+=' ORDER BY txn_date DESC,id DESC'
    with db() as con: rows=con.execute(query,args).fetchall()
    return jsonify([dict(r) for r in rows])

@app.post('/api/transactions')
@login_required
def add_transaction():
    data=request.get_json(force=True); kind=data.get('kind','expense'); title=str(data.get('title','')).strip()
    try: amount=float(data.get('amount',0))
    except (TypeError,ValueError): amount=0
    if kind not in ('expense','income') or not title or amount<=0: return jsonify(error='Enter a title and a valid amount.'),400
    category=str(data.get('category') or suggest_category(title,kind)).strip(); uid=current_user_id()
    with db() as con:
        cur=con.execute('INSERT INTO transactions(user_id,kind,title,amount,category,txn_date,note,created_at) VALUES(?,?,?,?,?,?,?,?)',
            (uid,kind,title,amount,category,data.get('txn_date') or date.today().isoformat(),str(data.get('note','')),datetime.now().isoformat(timespec='seconds')))
        row=con.execute('SELECT * FROM transactions WHERE id=? AND user_id=?',(cur.lastrowid,uid)).fetchone()
    return jsonify(dict(row)),201

@app.put('/api/transactions/<int:txn_id>')
@login_required
def update_transaction(txn_id):
    data=request.get_json(force=True); kind=data.get('kind','expense'); title=str(data.get('title','')).strip()
    try: amount=float(data.get('amount',0))
    except (TypeError,ValueError): amount=0
    if kind not in ('expense','income') or not title or amount<=0: return jsonify(error='Enter a title and a valid amount.'),400
    uid=current_user_id(); category=str(data.get('category') or suggest_category(title,kind)).strip()
    with db() as con:
        cur=con.execute('UPDATE transactions SET kind=?,title=?,amount=?,category=?,txn_date=?,note=? WHERE id=? AND user_id=?',
            (kind,title,amount,category,data.get('txn_date') or date.today().isoformat(),str(data.get('note','')),txn_id,uid))
        if not cur.rowcount: return jsonify(error='Transaction not found.'),404
        row=con.execute('SELECT * FROM transactions WHERE id=? AND user_id=?',(txn_id,uid)).fetchone()
    return jsonify(dict(row))

@app.delete('/api/transactions/<int:txn_id>')
@login_required
def delete_transaction(txn_id):
    with db() as con: cur=con.execute('DELETE FROM transactions WHERE id=? AND user_id=?',(txn_id,current_user_id()))
    if not cur.rowcount: return jsonify(error='Transaction not found.'),404
    return jsonify(ok=True)

@app.get('/api/summary')
@login_required
def summary():
    month=request.args.get('month') or date.today().strftime('%Y-%m'); uid=current_user_id()
    with db() as con:
        totals=con.execute("SELECT COALESCE(SUM(CASE WHEN kind='income' THEN amount ELSE 0 END),0) income,COALESCE(SUM(CASE WHEN kind='expense' THEN amount ELSE 0 END),0) expense FROM transactions WHERE user_id=? AND substr(txn_date,1,7)=?",(uid,month)).fetchone()
        cats=con.execute("SELECT category,SUM(amount) amount FROM transactions WHERE user_id=? AND kind='expense' AND substr(txn_date,1,7)=? GROUP BY category ORDER BY amount DESC",(uid,month)).fetchall()
        recent=con.execute('SELECT * FROM transactions WHERE user_id=? ORDER BY txn_date DESC,id DESC LIMIT 5',(uid,)).fetchall()
        budgets=con.execute('SELECT * FROM budgets WHERE user_id=? ORDER BY category',(uid,)).fetchall()
    income,expense=float(totals['income']),float(totals['expense'])
    return jsonify(month=month,income=income,expense=expense,balance=income-expense,categories=[dict(r) for r in cats],recent=[dict(r) for r in recent],budgets=[dict(r) for r in budgets])

@app.get('/api/budgets')
@login_required
def get_budgets():
    with db() as con: rows=con.execute('SELECT * FROM budgets WHERE user_id=? ORDER BY category',(current_user_id(),)).fetchall()
    return jsonify([dict(r) for r in rows])

@app.post('/api/budgets')
@login_required
def save_budget():
    data=request.get_json(force=True); category=str(data.get('category','')).strip()
    try: amount=float(data.get('amount',0))
    except (TypeError,ValueError): amount=0
    if not category or amount<=0: return jsonify(error='Enter a category and budget greater than zero.'),400
    with db() as con: con.execute('INSERT INTO budgets(user_id,category,amount) VALUES(?,?,?) ON CONFLICT(user_id,category) DO UPDATE SET amount=excluded.amount',(current_user_id(),category,amount))
    return jsonify(ok=True)

@app.delete('/api/budgets/<int:budget_id>')
@login_required
def delete_budget(budget_id):
    with db() as con: cur=con.execute('DELETE FROM budgets WHERE id=? AND user_id=?',(budget_id,current_user_id()))
    return jsonify(ok=cur.rowcount>0)

@app.get('/api/categories')
@login_required
def get_categories():
    defaults=['Food','Transport','Shopping','Education','Bills','Health','Entertainment','Other']
    with db() as con: rows=con.execute('SELECT id,name,kind FROM custom_categories WHERE user_id=? ORDER BY name',(current_user_id(),)).fetchall()
    return jsonify(defaults=defaults,custom=[dict(r) for r in rows])

@app.post('/api/categories')
@login_required
def add_category():
    data=request.get_json(force=True); name=str(data.get('name','')).strip(); kind=data.get('kind','expense')
    if not name or len(name)>40 or kind not in ('expense','income'): return jsonify(error='Enter a category name (1-40 characters).'),400
    try:
        with db() as con: con.execute('INSERT INTO custom_categories(user_id,name,kind) VALUES(?,?,?)',(current_user_id(),name,kind))
    except sqlite3.IntegrityError: return jsonify(error='That category already exists.'),409
    return jsonify(ok=True,name=name,kind=kind),201

@app.delete('/api/categories/<int:category_id>')
@login_required
def delete_category(category_id):
    with db() as con: cur=con.execute('DELETE FROM custom_categories WHERE id=? AND user_id=?',(category_id,current_user_id()))
    return jsonify(ok=cur.rowcount>0)

@app.get('/api/goals')
@login_required
def get_goals():
    with db() as con: rows=con.execute('SELECT * FROM savings_goals WHERE user_id=? ORDER BY id DESC',(current_user_id(),)).fetchall()
    return jsonify([dict(r) for r in rows])

@app.post('/api/goals')
@login_required
def add_goal():
    data=request.get_json(force=True); title=str(data.get('title','')).strip()
    try: target=float(data.get('target',0)); saved=float(data.get('saved',0))
    except (TypeError,ValueError): target=saved=0
    due=str(data.get('due_date',''))
    if not title or target<=0 or saved<0 or saved>target: return jsonify(error='Enter a goal name, target, and valid saved amount.'),400
    with db() as con:
        cur=con.execute('INSERT INTO savings_goals(user_id,title,target,saved,due_date) VALUES(?,?,?,?,?)',(current_user_id(),title,target,saved,due))
        row=con.execute('SELECT * FROM savings_goals WHERE id=? AND user_id=?',(cur.lastrowid,current_user_id())).fetchone()
    return jsonify(dict(row)),201

@app.delete('/api/goals/<int:goal_id>')
@login_required
def delete_goal(goal_id):
    with db() as con: cur=con.execute('DELETE FROM savings_goals WHERE id=? AND user_id=?',(goal_id,current_user_id()))
    return jsonify(ok=cur.rowcount>0)

@app.get('/api/export.csv')
@login_required
def export_csv():
    with db() as con: rows=con.execute('SELECT txn_date,kind,title,category,amount,note FROM transactions WHERE user_id=? ORDER BY txn_date DESC,id DESC',(current_user_id(),)).fetchall()
    out=io.StringIO(); writer=csv.writer(out); writer.writerow(['Date','Type','Title','Category','Amount (INR)','Note'])
    for r in rows: writer.writerow([r['txn_date'],r['kind'],r['title'],r['category'],r['amount'],r['note']])
    return Response('\ufeff'+out.getvalue(),mimetype='text/csv',headers={'Content-Disposition':'attachment; filename=spendsense_transactions.csv'})

@app.get('/api/health')
def health(): return jsonify(status='ok',database='connected')

if __name__=='__main__':
    init_db()
    port = int(os.environ.get('PORT',5000))
    app.run(host='0.0.0.0',port=port,debug=os.environ.get('FLASK_DEBUG')=='1')
