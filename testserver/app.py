from flask import Flask, render_template, request, redirect, url_for, session
import json
import uuid
import os
import time
from datetime import datetime
from werkzeug.utils import secure_filename
import socket
from functools import wraps

app = Flask(__name__)
app.config['UPLOAD_FOLDER'] = 'static/uploads'
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024
app.secret_key = 'maxfiy_kalit_bu_yerda'
ADMIN_PASSWORD = '123'

# Fayl yo'llari
OLD_CONFIG_FILE = 'test_config.json'
TESTS_FILE = 'tests.json'
RESULTS_FILE_LEGACY = 'results.json' # Eski fayl nomi (migratsiya uchun)
RESULTS_FOLDER = 'data/results'      # Yangi papka

# --- Yordamchi Funksiyalar ---

def load_tests():
    # Migratsiya: Agar tests.json yo'q bo'lsa, lekin eski config bo'lsa
    if not os.path.exists(TESTS_FILE):
        if os.path.exists(OLD_CONFIG_FILE):
            with open(OLD_CONFIG_FILE, 'r', encoding='utf-8') as f:
                old_data = json.load(f)
            # Eski datani yangi formatga o'tkazamiz
            initial_test = {
                "id": str(int(time.time())),
                "name": "Asosiy Test (Import qilingan)",
                "test_file": old_data.get('test_file', ''),
                "questions": old_data.get('questions', [])
            }
            save_tests([initial_test])
            return [initial_test]
        return []
    
    with open(TESTS_FILE, 'r', encoding='utf-8') as f:
        return json.load(f)

def save_tests(data):
    with open(TESTS_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=4)

def get_test_by_id(test_id):
    tests = load_tests()
    for t in tests:
        if t['id'] == test_id:
            return t
    return None

def update_test(test_id, new_data):
    tests = load_tests()
    for i, t in enumerate(tests):
        if t['id'] == test_id:
            tests[i] = new_data
            save_tests(tests)
            return True
    return False

def get_result_filename(test_name, test_id):
    # Lotin/Kirill harflari va sonlarni qoldiramiz, boshqasini almashtiramiz
    safe_name = "".join([c if c.isalnum() else "_" for c in test_name])
    safe_name = safe_name.replace(" ", "_")
    while "__" in safe_name:
        safe_name = safe_name.replace("__", "_")
    safe_name = safe_name.strip("_")
    
    return f"{safe_name}_{test_id}.json"

def init_results_storage():
    """Natijalar papkasini yaratish va eski ma'lumotlarni ko'chirish/nomlash"""
    if not os.path.exists(RESULTS_FOLDER):
        os.makedirs(RESULTS_FOLDER)
    
    # 1. Eski single-file migratsiyasi (results.json -> ID.json)
    if os.path.exists(RESULTS_FILE_LEGACY):
        print("Migratsiya (Legacy) boshlandi...")
        try:
            with open(RESULTS_FILE_LEGACY, 'r', encoding='utf-8') as f:
                legacy_results = json.load(f)
            
            grouped = {}
            for res in legacy_results:
                tid = res.get('test_id')
                if not tid: continue
                if tid not in grouped: grouped[tid] = []
                if 'id' not in res: res['id'] = str(uuid.uuid4())
                grouped[tid].append(res)
            
            for tid, results in grouped.items():
                # Dastlabki saqlash (ID bilan)
                file_path = os.path.join(RESULTS_FOLDER, f"{tid}.json")
                if not os.path.exists(file_path): 
                     with open(file_path, 'w', encoding='utf-8') as f:
                        json.dump(results, f, indent=4)
            
            os.rename(RESULTS_FILE_LEGACY, RESULTS_FILE_LEGACY + ".backup")
            print("Migratsiya (Legacy) yakunlandi.")
        except Exception as e:
            print(f"Migratsiya xatoligi: {e}")

    # 2. Nomlarni yangilash (ID.json -> Name_ID.json)
    try:
        current_tests = load_tests()
        for test in current_tests:
            tid = test['id']
            # Eski formatdagi fayl (faqat ID)
            old_path = os.path.join(RESULTS_FOLDER, f"{tid}.json")
            
            # Yangi formatdagi kutilgan nom
            new_filename = get_result_filename(test['name'], tid)
            new_path = os.path.join(RESULTS_FOLDER, new_filename)
            
            # Agar eski fayl bo'lsa va yangisi bo'lmasa -> Nomini o'zgartiramiz
            if os.path.exists(old_path) and not os.path.exists(new_path):
                try:
                    os.rename(old_path, new_path)
                    print(f"Qayta nomlandi: {tid}.json -> {new_filename}")
                except Exception as e:
                    print(f"Nomlashda xatolik ({tid}): {e}")
                    
    except Exception as e:
        print(f"Fayl nomlarini yangilashda xatolik: {e}")

# Ishga tushganda tekshiramiz
init_results_storage()

def get_results_file_path(test_id):
    # 1. Test nomini aniqlashga harakat qilamiz
    tests = load_tests() # Bu har safar yuklaydi, keshlash mumkin, lekin hozircha mayli
    test_name = "Noma'lum"
    for t in tests:
        if t['id'] == test_id:
            test_name = t['name']
            break
    
    # Kutilayotgan nom
    expected_filename = get_result_filename(test_name, test_id)
    expected_path = os.path.join(RESULTS_FOLDER, expected_filename)
    
    # 2. Agar fayl shu nomda bo'lsa, qaytaramiz
    if os.path.exists(expected_path):
        return expected_path
        
    # 3. Agar topilmasa, papkani qidiramiz (balki nomi o'zgargandir yoki eski formatdadir)
    # Pattern: *_{test_id}.json yoki {test_id}.json
    if os.path.exists(RESULTS_FOLDER):
        for fname in os.listdir(RESULTS_FOLDER):
            if fname.endswith(f"_{test_id}.json") or fname == f"{test_id}.json":
                return os.path.join(RESULTS_FOLDER, fname)
    
    # 4. Agar umuman topilmasa, yangi fayl ochish uchun kutilgan yo'lni qaytaramiz
    return expected_path

def load_results(test_id=None):
    """
    Agar test_id berilsa, faqat shu test natijalarini qaytaradi.
    Agar test_id None bo'lsa, HAMMA test natijalarini birlashtirib qaytaradi (admin uchun).
    """
    if test_id:
        file_path = get_results_file_path(test_id)
        if not os.path.exists(file_path):
            return []
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except:
            return []
    else:
        # Barcha fayllarni o'qib chiqish
        all_res = []
        if os.path.exists(RESULTS_FOLDER):
            for filename in os.listdir(RESULTS_FOLDER):
                if filename.endswith(".json"):
                    try:
                        with open(os.path.join(RESULTS_FOLDER, filename), 'r', encoding='utf-8') as f:
                            all_res.extend(json.load(f))
                    except:
                        pass
        return all_res

def save_result_entry(entry):
    test_id = entry.get('test_id')
    if not test_id: return
    
    # Faqat shu test uchun natijalarni yuklaymiz
    results = load_results(test_id)
    results.append(entry)
    
    file_path = get_results_file_path(test_id)
    with open(file_path, 'w', encoding='utf-8') as f:
        json.dump(results, f, indent=4)

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'logged_in' not in session:
            return redirect(url_for('login', next=request.url))
        return f(*args, **kwargs)
    return decorated_function

# --- Marshrutlar (Routes) ---

@app.route('/login', methods=['GET', 'POST'])
def login():
    error = None
    if request.method == 'POST':
        if request.form['password'] == ADMIN_PASSWORD:
            session['logged_in'] = True
            return redirect(url_for('admin_dashboard'))
        else:
            error = "Parol noto'g'ri!"
    return render_template('login.html', error=error)

@app.route('/logout')
def logout():
    session.pop('logged_in', None)
    return redirect(url_for('index'))

# --- STUDENT ROUTES ---

@app.route('/')
def index():
    tests = load_tests()
    # Talabalar uchun faqat ko'rinadigan testlarni chiqaramiz
    visible_tests = [t for t in tests if t.get('visible', True)]
    return render_template('home.html', tests=visible_tests)

@app.route('/test/<test_id>')
def view_test(test_id):
    test = get_test_by_id(test_id)
    if not test:
        return "Test topilmadi", 404
    
    # Parol tekshiruvi
    test_password = test.get('password', '')
    if test_password and test_password.strip() != '':
        # Agar sessiyada ruxsat bo'lmasa
        if not session.get(f'unlocked_{test_id}'):
            return render_template('test_password.html', test_id=test_id, test_name=test['name'])
    
    # Savollarni javobsiz (faqat ID) yuboramiz
    student_questions = [{'id': q['id']} for q in test.get('questions', [])]
    
    return render_template('test_view.html', 
                           test_id=test['id'],
                           test_name=test['name'],
                           test_file=test.get('test_file', ''),
                           questions=student_questions)

@app.route('/submit/<test_id>', methods=['POST'])
def submit_test(test_id):
    test = get_test_by_id(test_id)
    if not test:
        return "Test topilmadi", 404
    
    name = request.form.get('name')
    class_name = request.form.get('class_name', '') # Sinf maydoni
    
    if not name:
        return "Ism kiritilmadi", 400
    
    # Sinf tekshiruvi: bo'sh bo'lmasligi va '-' belgisi o'zi qolib ketmasligi kerak
    if not class_name or class_name.strip() == '-' or class_name.strip() == '':
        return "Sinf kiritilmadi", 400
    
    questions = test.get('questions', [])
    score_values = test.get('score_values', {'B': 1, 'Q': 1, 'M': 1}) # Default
    
    total_score = 0
    max_score = 0
    details = {}
    
    for q in questions:
        qid = str(q['id'])
        correct = q['correct']
        
        # Ballni aniqlash (Types B/Q/M yoki eski points)
        q_type = q.get('type', 'B') # Default B
        points = 0
        
        # Agar type B/Q/M bo'lsa va score_values da bor bo'lsa
        if q_type in score_values:
            points = float(score_values[q_type])
        else:
            # Eski usul (points maydoni bo'lsa)
            points = float(q.get('points', 0))
        
        user_val = request.form.get(f'q_{qid}')
        
        is_correct = (user_val == correct)
        earned = points if is_correct else 0
        
        total_score += earned
        max_score += points
        
        details[qid] = {
            'user_answer': user_val,
            'points': points,
            'earned': earned,
            'is_correct': is_correct,
            'type': q_type 
        }
        
    result_entry = {
        'id': str(uuid.uuid4()), # Unikal ID
        'test_id': test_id,
        'test_name': test['name'],
        'name': name,
        'class_name': class_name, # Yangi maydon
        'timestamp': datetime.now().strftime("%Y-%m-%d %H:%M"),
        'total_score': round(total_score, 1), # Yaxlitlash
        'max_score': max_score,
        'details': details
    }
    save_result_entry(result_entry)
    
    return render_template('result_view.html', result=result_entry, questions=questions)


    return render_template('result_view.html', result=result_entry, questions=questions)

@app.route('/check_password/<test_id>', methods=['POST'])
def check_test_password(test_id):
    test = get_test_by_id(test_id)
    if not test:
        return "Test topilmadi", 404
    
    password = request.form.get('password', '')
    if password == test.get('password', ''):
        session[f'unlocked_{test_id}'] = True
        return redirect(url_for('view_test', test_id=test_id))
    else:
        return render_template('test_password.html', test_id=test_id, test_name=test['name'], error="Parol noto'g'ri")

# --- ADMIN ROUTES ---

@app.route('/admin')
@login_required
def admin_dashboard():
    tests = load_tests()
    return render_template('admin_dashboard.html', tests=tests)

@app.route('/admin/create', methods=['POST'])
@login_required
def create_test():
    name = request.form.get('test_name')
    password = request.form.get('password', '') # Parol (ixtiyoriy)
    if name:
        new_test = {
            "id": str(int(time.time())),
            "name": name,
            "password": password,
            "visible": True,
            "test_file": "",
            "score_values": {"B": 2, "Q": 2.4, "M": 5}, # Default
            "questions": []
        }
        tests = load_tests()
        tests.append(new_test)
        save_tests(tests)
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/edit/<test_id>')
@login_required
def edit_test(test_id):
    test = get_test_by_id(test_id)
    if not test:
        return "Not found", 404
    
    # Agar eski test bo'lsa, score_values yo'q bo'lishi mumkin
    if 'score_values' not in test:
        test['score_values'] = {"B": 0, "Q": 0, "M": 0}

    # Faqat shu test natijalarini yuklaymiz
    test_results = load_results(test_id)
    test_results.reverse()
    
    # Har bir natija uchun B/Q/M va Totalni hisoblash/yaxlitlash
    for res in test_results:
        breakdown = {"B": 0, "Q": 0, "M": 0}
        details = res.get('details', {})
        
        for qid, detail in details.items():
            # detail['earned'] ni qo'shamiz
            q_type = detail.get('type', 'B') # Default B
            earned = detail.get('earned', 0)
            
            if q_type in breakdown:
                breakdown[q_type] += earned
            else:
                # Agar noma'lum type bo'lsa (masalan eski testlarda), B ga qo'shamiz yoki alohida
                breakdown['B'] += earned
        
        # Yaxlitlash (1 xona)
        res['breakdown'] = {
            "B": round(breakdown['B'], 1),
            "Q": round(breakdown['Q'], 1),
            "M": round(breakdown['M'], 1)
        }
        res['total_score'] = round(float(res.get('total_score', 0)), 1)
    
    return render_template('admin_edit.html', test=test, results=test_results)

@app.route('/admin/export/<test_id>')
@login_required
def export_results(test_id):
    import csv
    from io import StringIO
    from flask import Response

    test = get_test_by_id(test_id)
    if not test:
        return "Test topilmadi", 404

    # Faqat shu test natijalari
    test_results = load_results(test_id)
    
    # CSV yaratish
    si = StringIO()
    # Excel uchun ; ajratuvchisi va BOM (\ufeff) muhim
    si.write('\ufeff') 
    cw = csv.writer(si, delimiter=';') 
    
    # Sarlavha (Test Nomi)
    cw.writerow([test['name']])
    cw.writerow([]) # Bo'sh qator
    
    # Header
    cw.writerow(['№', 'Sana', 'Vaqt', 'Sinf', 'Ism', 'Jami Ball', 'Bilish (B)', 'Qo\'llash (Q)', 'Mulohaza (M)'])
    
    for i, res in enumerate(test_results, 1):
        # Breakdown hisoblash
        breakdown = {"B": 0, "Q": 0, "M": 0}
        details = res.get('details', {})
        for qid, detail in details.items():
            q_type = detail.get('type', 'B')
            earned = detail.get('earned', 0)
            if q_type in breakdown:
                breakdown[q_type] += earned
            else:
                breakdown['B'] += earned
        
        timestamp_parts = res.get('timestamp', '').split(' ')
        date_str = timestamp_parts[0] if len(timestamp_parts) > 0 else ''
        time_str = timestamp_parts[1] if len(timestamp_parts) > 1 else ''
        
        # Excel sonlarni to'g'ri o'qishi uchun nuqtani vergulga aylantirish (ixtiyoriy, lekin foydali bo'lishi mumkin)
        # Lekin ; delimiter bo'lganda nuqta ham ketaveradi. 
        # Excel o'zi lokalega qarab moslaydi.
        
        cw.writerow([
            i,
            date_str,
            time_str,
            res.get('class_name', ''),
            res.get('name', ''),
            str(round(float(res.get('total_score', 0)), 1)).replace('.', ','), # Excel (Uz/Ru) uchun nuqta -> vergul
            str(round(breakdown['B'], 1)).replace('.', ','),
            str(round(breakdown['Q'], 1)).replace('.', ','),
            str(round(breakdown['M'], 1)).replace('.', ',')
        ])
        
    output = si.getvalue()
    return Response(
        output,
        mimetype="text/csv",
        headers={"Content-disposition": f"attachment; filename=natijalar_{test_id}.csv"}
    )

@app.route('/admin/delete_result/<test_id>/<result_id>', methods=['POST'])
@login_required
def delete_result_by_id(test_id, result_id):
    # Faqat shu testga tegishli natijalarni yuklaymiz
    results = load_results(test_id)
    
    # ID bo'yicha qidirib o'chiramiz
    target_result = None
    for r in results:
        if r.get('id') == result_id:
            target_result = r
            break
            
    if target_result:
        results.remove(target_result)
        # Faylga qayta yozamiz
        file_path = get_results_file_path(test_id)
        with open(file_path, 'w', encoding='utf-8') as f:
            json.dump(results, f, indent=4)
            
    return redirect(url_for('edit_test', test_id=test_id))

@app.route('/admin/save_test_config/<test_id>', methods=['POST'])
@login_required
def save_test_config(test_id):
    test = get_test_by_id(test_id)
    if not test:
        return "Test topilmadi", 404

    # 1. Ballarni saqlash
    # 1. Ballarni saqlash
    score_b = request.form.get('score_b', 0)
    score_q = request.form.get('score_q', 0)
    score_m = request.form.get('score_m', 0)
    
    # Parolni saqlash
    password = request.form.get('password', '')
    test['password'] = password

    test['score_values'] = {
        "B": float(score_b),
        "Q": float(score_q),
        "M": float(score_m)
    }

    # 2. PDF yuklash
    if 'pdf_file' in request.files:
        file = request.files['pdf_file']
        if file and file.filename != '':
            filename = secure_filename(f"test_{test_id}_{file.filename}")
            # Upload papkasini tekshirish
            upload_folder = app.config['UPLOAD_FOLDER']
            if not os.path.exists(upload_folder):
                os.makedirs(upload_folder)
            
            file_path = os.path.join(upload_folder, filename)
            file.save(file_path)
            # URL formatida saqlash (static/uploads/...)
            test['test_file'] = f"{upload_folder}/{filename}".replace('\\', '/')

    # 3. Savollar matritsasini saqlash
    questions_json = request.form.get('questions_json')
    if questions_json:
        try:
            questions_data = json.loads(questions_json)
            # Id bo'yicha tartiblash (ixtiyoriy, lekin yaxshi)
            questions_data.sort(key=lambda x: int(x['id']))
            test['questions'] = questions_data
        except ValueError:
            pass # JSON xato bo'lsa

    update_test(test_id, test)
    return redirect(url_for('edit_test', test_id=test_id))

@app.route('/admin/delete_test/<test_id>', methods=['POST'])
@login_required
def delete_test(test_id):
    tests = load_tests()
    # Testni o'chirish
    new_tests = [t for t in tests if t['id'] != test_id]
    save_tests(new_tests)
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/toggle_visibility/<test_id>', methods=['POST'])
@login_required
def toggle_visibility(test_id):
    test = get_test_by_id(test_id)
    if not test:
        return "Test topilmadi", 404
    
    # Holatni teskarisiga o'zgartiramiz
    test['visible'] = not test.get('visible', True)
    update_test(test_id, test)
    
    return {"status": "ok", "visible": test['visible']}



if __name__ == '__main__':
    hostname = socket.gethostname()
    try:
        ip_address = socket.gethostbyname(hostname)
    except:
        ip_address = "localhost"
        
    print(f"\n --- TEST SERVER V3 (MULTI-CLASS) --- \n")
    print(f" Admin Panel: http://{hostname}:80/admin")
    print(f" Student: http://{hostname}:80\n")
    app.run(host='0.0.0.0', port=80, debug=True)
