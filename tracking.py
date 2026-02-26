from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
from flask_pymongo import PyMongo
from flask_socketio import SocketIO, emit
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import timedelta, datetime
from twilio.rest import Client
from werkzeug.utils import secure_filename
from bson import ObjectId
from flask_bcrypt import Bcrypt
from pymongo.errors import PyMongoError
from flask import current_app
import re,os,time,logging,secrets
from dotenv import load_dotenv
load_dotenv()
from utils.sms import send_sms
app = Flask(__name__)

app.secret_key = os.getenv("SECRET_KEY", "A_long_random_string_9876!@#$")
socketio = SocketIO(app, cors_allowed_origins="*")


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


app.config["MONGO_URI"] = os.getenv("MONGO_URI", "mongodb://localhost:27017/food_platform")
mongo = PyMongo(app)
bcrypt = Bcrypt(app)

print("Checking existing indexes...")  


existing_indexes = mongo.db.requests.index_information()
print("Existing Indexes in requests:", existing_indexes)

index_name = "status_1_timestamp_1"  

if index_name in existing_indexes:
    mongo.db.requests.drop_index(index_name)
    print(f"✅ Dropped index: {index_name}")
else:
    print(f"⚠ Index {index_name} does not exist. Skipping drop.")


mongo.db.requests.create_index([
    ("status", 1),
    ("timestamp", 1),
    ("attempts", 1)
])


mongo.db.requests.create_index([("location", "2dsphere")])

print("✅ Indexes updated successfully!")


mongo.db.volunteers.create_index([("location", "2dsphere")])
mongo.db.tasks.create_index([("status", 1)])
mongo.db.donations.create_index([("status", 1), ("location", "2dsphere")]) 

TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID")
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN")
TWILIO_PHONE_NUMBER = os.getenv("TWILIO_PHONE_NUMBER")
twilio_client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN) if TWILIO_ACCOUNT_SID else None

UPLOAD_FOLDER = "static/uploads"
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'pdf'}
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
os.makedirs(UPLOAD_FOLDER, exist_ok=True)


app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(minutes=30)  
def is_valid_password(password):
    pattern = r"^(?=.*[A-Z])(?=.*[a-z])(?=.*\d)(?=.*[@$!%*?&])[A-Za-z\d@$!%*?&]{8,}$"
    return re.match(pattern, password)

@app.route('/')
def home():
    return render_template('home.html')

@app.route('/recisignup')
def recisignup():
    return render_template('recisignup.html')
@app.route('/aboutus')
def aboutus():
    return render_template('aboutus.html')

@app.route('/contactus')
def contactus():
    return render_template('contactus.html')

@app.route('/getinvolved')
def getinvolved():
    return render_template('getinvolved.html')
@app.route('/donors_page')
def donors_page():
    return render_template('donors_page.html')

@app.route('/delivery')
def delivery():
    return render_template('vol_page.html')

@app.route('/donor/profile')
def donor_profile():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    donor = mongo.db.donors.find_one(
        {'_id': ObjectId(session['user_id'])},
        {'name': 1, 'email': 1, 'phone': 1, 'contact': 1, 'contact_number': 1, 
         'mobile': 1, 'donor_type': 1, 'profile_image': 1, 'location': 1}
    )
    
    if not donor:
        return redirect(url_for('login'))
  
    print("Donor Document:", donor)
    
    contact_value = next(
        (donor[field] for field in ['phone', 'contact', 'contact_number', 'mobile'] 
        if field in donor and donor[field]),
        'Not provided'
    )
    
    return render_template('donor_profile.html', donor={
        'name': donor.get('name', ''),
        'email': donor.get('email', ''),
        'phone': contact_value,
        'category': donor.get('donor_type', 'Individual'),
        'profile_pic': donor.get('profile_image', 'default-profile.png'),
       
    })

@app.route('/donorprofile/<donor_id>')
def donorprofile(donor_id):
    donor = mongo.db.donors.find_one({"_id": ObjectId(donor_id)})

    if not donor:
        flash("Donor not found.", "error")
        return redirect(url_for('recipientdash'))

    return render_template('donor_profile.html', donor=donor)

@app.route('/recipient/profile')
def recipient_profile():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    recipient = mongo.db.recipients.find_one(
        {'_id': ObjectId(session['user_id'])},
        {
            'name': 1,
            'email': 1,
            'phone': 1,
            'contact': 1,
            'contact_number': 1,
            'mobile': 1,
            'recipient_type': 1,
            'profile_image': 1,
            'organization_name': 1 
        }
    )

    if not recipient:
        return redirect(url_for('login'))

    print("Recipient Document:", recipient)

    contact_value = next(
        (recipient[field] for field in ['phone', 'contact', 'contact_number', 'mobile']
        if field in recipient and recipient[field]),
        'Not provided'
    )

    recipient_data = {
        'name': recipient.get('name', ''),
        'organization': recipient.get('organization_name', ''), 
        'email': recipient.get('email', ''),
        'phone': contact_value,
        'category': recipient.get('recipient_type', 'Organization'), 
        'profile_pic': recipient.get('profile_image', 'default-profile.png')
    }

    return render_template('recipient_profile.html', recipient=recipient_data)

    
@app.route('/recipient/profile/<recipient_id>')
def recipientprofile(recipient_id):
    try:
        recipient = mongo.db.recipients.find_one(
            {'_id': ObjectId(recipient_id)},
            {
                'name': 1, 'email': 1, 'phone': 1, 'contact': 1,
                'contact_number': 1, 'mobile': 1, 'recipient_type': 1,
                'profile_image': 1, 'organization_name': 1
            }
        )

        if not recipient:
            return redirect(url_for('login'))  

        contact_value = next(
            (recipient[field] for field in ['phone', 'contact', 'contact_number', 'mobile']
            if field in recipient and recipient[field]),
            'Not provided'
        )

        recipient_data = {
            'name': recipient.get('name', ''),
            'organization': recipient.get('organization_name', ''),
            'email': recipient.get('email', ''),
            'phone': contact_value,
            'category': recipient.get('recipient_type', 'Organization'),
            'profile_pic': recipient.get('profile_image', 'default-profile.png')
        }

        return render_template('recipientprofile.html', recipient=recipient_data)
    
    except Exception as e:
        print(f"Error fetching recipient: {e}")
        return redirect(url_for('login'))

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

@app.route('/upload_recipient_profile', methods=['POST'])
def upload_recipient_profile():
    if 'user_id' not in session or session.get('role') != 'recipient':  
        return jsonify({'error': 'Unauthorized'}), 403

    if 'profile_pic' not in request.files:
        return jsonify({'error': 'No file part'}), 400

    file = request.files['profile_pic']
    if file.filename == '':
        return jsonify({'error': 'No selected file'}), 400

    if file and allowed_file(file.filename):
        filename = secure_filename(file.filename)
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
        file.save(filepath)
        mongo.db.recipients.update_one(
            {"_id": ObjectId(session['user_id'])},
            {"$set": {"profile_image": filename}}
        )

        return jsonify({'image_url': url_for('static', filename='profile_pics/' + filename)})

    return jsonify({'error': 'Invalid file type'}), 400

@app.route('/update_recipient_info', methods=['POST'])
def update_recipient_info():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    update_data = {
        'name': request.form.get('name'),
        'organization_name': request.form.get('organization'),
        'phone': request.form.get('phone'),
        'email': request.form.get('email'),
        'recipient_type': request.form.get('category')
    }

    
    update_data = {k: v for k, v in update_data.items() if v is not None}

    if update_data:
        mongo.db.recipients.update_one(
            {'_id': ObjectId(session['user_id'])},
            {'$set': update_data}
        )

    return redirect(url_for('recipient_profile'))

@app.route('/upload_profile', methods=['POST'])
def upload_profile():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    if 'profile_pic' in request.files:
        file = request.files['profile_pic']
        if file.filename != '':
            filename = secure_filename(file.filename)
            file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
            mongo.db.donors.update_one(
                {'_id': ObjectId(session['user_id'])},
                {'$set': {'profile_image': filename}}
            )
    return redirect(url_for('donor_profile'))

@app.route('/recipientdash')
def recipientdash():
    recipient_email = session.get('recipient_email')
    if not recipient_email:
        return redirect(url_for('login'))
    
    food_requests = list(mongo.db.requests.find({"recipient_email": recipient_email}))
    print("📢 Food Requests from DB:", food_requests)  

    return render_template('recipientdash.html', food_requests=food_requests)

@app.route('/donatedash')
def donatedash():
    if 'email' not in session:
        return redirect(url_for('login_donor'))
    
    donor = mongo.db.donors.find_one({"email": session['email']})
    if not donor:
        return redirect(url_for('login_donor'))

    
    donations = list(mongo.db.donations.find({"donor_email": session['email']}))

    for donation in donations:
        
        request_match = mongo.db.requests.find_one({"matched_donation": ObjectId(donation["_id"])})
        
        if request_match:
            
            recipient = mongo.db.recipients.find_one(
                {"email": request_match["recipient_email"]},
                {"_id": 1, "name": 1} 
            )
            if recipient:
                donation["recipient_id"] = str(recipient["_id"])  
                donation["recipient_name"] = recipient["name"] 

    return render_template('donatedash.html', 
                     donor_name=donor.get('name', 'Donor'),
                         donations=donations)


@app.route('/api/available_food', methods=['GET'])
def available_food():
    available_donations = list(mongo.db.donations.find({"status": "available"}, {"_id": 0}))
    return jsonify(available_donations)

@app.route('/api/recipient_requests', methods=['GET'])
def recipient_requests():
    if 'recipient_email' not in session:
        return jsonify({"error": "Unauthorized access"}), 403

    recipient_email = session.get('recipient_email')
    requests = list(mongo.db.requests.find({"recipient_email": recipient_email}, {"_id": 0}))

    return jsonify(requests)

def is_valid_email(email):
   
    email_regex = r'^[a-zA-Z0-9._%+-]+@gmail\.com$'
    return re.match(email_regex, email) is not None

@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        name = request.form.get('name')
        category = request.form.get('category')
        contact = request.form.get('contact')
        email = request.form.get('email')
        password = request.form.get('password')

        if not all([name, category, contact, email, password]):
            flash("All fields are required!", "error")
            return redirect(url_for('signup'))

        if not contact.isdigit() or len(contact) != 10:
            flash("Contact number must be exactly 10 digits.", "error")
            return redirect(url_for('signup'))

        if not is_valid_email(email):
            flash("Invalid email format!", "error")
            return redirect(url_for('signup'))

        if not is_valid_password(password):
            flash("Password must be at least 8 characters long and contain an uppercase letter, lowercase letter, number, and special character.", "error")
            return redirect(url_for('signup'))

        if mongo.db.recipients.find_one({"email": email}):
            flash("Email already registered!", "error")
            return redirect(url_for('signup'))

        hashed_password = generate_password_hash(password)

        recipient_id = mongo.db.recipients.insert_one({
            "name": name,
            "category": category,
            "contact": contact,
            "email": email,
            "password": hashed_password
        }).inserted_id

        session.clear()
        session['recipient_email'] = email
        session['user_id'] = str(recipient_id)
        session['token'] = secrets.token_hex(16)
        session.permanent = True

        return redirect(url_for('recipientdash'))

    return render_template('page2.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if session.get('recipient_email'):
        flash("You are already logged in!", "info")
        return redirect(url_for('recipientdash')) 
    if request.method == 'POST':
        email = request.form['email']
        password = request.form['password']

        recipient = mongo.db.recipients.find_one({"email": email})
        if not recipient or not check_password_hash(recipient['password'], password):
            flash("Invalid email or password!", "error")
            return redirect(url_for('login'))

        session.clear() 
        
        session['recipient_email'] = email
        session['user_id'] = str(recipient['_id'])  
        session['token'] = secrets.token_hex(16) 
        session.permanent = True
        app.permanent_session_lifetime = timedelta(days=7)

        return redirect(url_for('recipientdash'))  

    return render_template('reclogin1.html')

@app.route('/api/donate', methods=['POST'])
def post_donation():
    if 'email' not in session:
        return jsonify({"error": "Please log in first."}), 403

    try:
        data = request.form.to_dict()
        required_fields = ["food_item", "details", "address", "latitude", "longitude"]

        #
        if not all(data.get(field) for field in required_fields):
            return jsonify({"error": "Missing required fields"}), 400

        donation = {
            "donor_email": session['email'],
            "food_item": data["food_item"],
            "details": data["details"],
            "address": data["address"],
            "location": {
                "type": "Point",
                "coordinates": [float(data["longitude"]), float(data["latitude"])]
            },
            "status": "available",
            "timestamp": datetime.utcnow()
        }

        donation_result = mongo.db.donations.insert_one(donation)
        donation_id = donation_result.inserted_id
        task = {
            "donation_id": donation_id,
            "food_type": data["food_item"],
            "quantity": data.get("quantity", "Unknown"),
            "status": "available",  
            "volunteer_email": None,
            "pickup_location": donation["location"],
            "pickup_address": donation["address"]
        }

        mongo.db.tasks.insert_one(task) 
        print(f"✅ Task created for donation {donation_id}")

        
        socketio.start_background_task(match_requests)

        return redirect(url_for('donatedash'))

    except Exception as e:
        print(f"❌ Donation error: {str(e)}")
        return jsonify({"error": "Server error"}), 500

@app.route('/signup_donor', methods=['GET', 'POST'])
def signup_donor():
    if request.method == 'POST':
        try:
            data = {k: v.strip() for k, v in request.form.items()}
            required_fields = ['name', 'category', 'contact', 'email', 'password']

            
            if not all(data.get(field) for field in required_fields):
                flash("All fields are required!", "error")
                return redirect(url_for('signup_donor'))

           
            if not data['contact'].isdigit() or len(data['contact']) != 10:
                flash("Contact number must be exactly 10 digits.", "error")
                return redirect(url_for('signup_donor'))

           
            if not is_valid_email(data['email']):
                flash("Invalid email format!", "error")
                return redirect(url_for('signup_donor'))

            
            if not is_valid_password(data['password']):
                flash("Password must contain 8+ chars with uppercase, lowercase, number, and special char", "error")
                return redirect(url_for('signup_donor'))

            if mongo.db.donors.find_one({"email": data['email']}):
                flash("Email already registered!", "error")
                return redirect(url_for('signup_donor'))

            hashed_pw = generate_password_hash(data['password'])
            donor_id = mongo.db.donors.insert_one({
                **{k: v for k, v in data.items() if k != 'password'},
                "password": hashed_pw
            }).inserted_id

            session.clear()
            session['email'] = data['email']
            session['user_id'] = str(donor_id)
            return redirect(url_for('donatedash'))

        except Exception as e:
            logger.error(f"Donor signup error: {str(e)}")
            flash("Registration failed. Please try again.", "error")
    
    return render_template('donorsignup.html')

@app.route('/login_donor', methods=['GET', 'POST'])
def login_donor():
    if request.method == 'POST':
        try:
            email = request.form['email']
            password = request.form['password']
            
            donor = mongo.db.donors.find_one({'email': email})
            if donor and check_password_hash(donor['password'], password):
                session.clear()
                session['email'] = email
                session['user_id'] = str(donor['_id'])
                return redirect(url_for('donatedash'))
            
            flash("Invalid email or password!", "error")
        except Exception as e:
            logger.error(f"Donor login error: {str(e)}")
    
    return render_template('donorlogin.html')

@app.route('/volunteersignup', methods=['GET', 'POST'])
def volunteersignup():
    if request.method == 'POST':
        data = request.form.to_dict()
        
        required_fields = ["full_name", "email", "phone", "password", "home_address", 
                           "latitude", "longitude", "transport_mode", "max_capacity", "emergency_contact"]
        
        
        for field in required_fields:
            if not data.get(field):
                flash(f"{field.replace('_', ' ').title()} is required!", "danger")
                return redirect(url_for('volunteersignup'))

        if not is_valid_email(data["email"]):
            flash("Invalid email format!", "danger")
            return redirect(url_for('volunteersignup'))

        
        if not data["phone"].isdigit() or len(data["phone"]) != 10:
            flash("Phone number must be exactly 10 digits.", "danger")
            return redirect(url_for('volunteersignup'))

        if not data["emergency_contact"].isdigit() or len(data["emergency_contact"]) != 10:
            flash("Emergency contact must be exactly 10 digits.", "danger")
            return redirect(url_for('volunteersignup'))

        if len(data["password"]) < 8 or not re.search(r'[A-Z]', data["password"]) or \
           not re.search(r'[a-z]', data["password"]) or not re.search(r'\d', data["password"]) or \
           not re.search(r'[\W_]', data["password"]):
            flash("Password must contain at least 8 characters, including uppercase, lowercase, number, and special character.", "danger")
            return redirect(url_for('volunteersignup'))


        try:
            latitude = float(data["latitude"])
            longitude = float(data["longitude"])
        except ValueError:
            flash("Invalid latitude/longitude values!", "danger")
            return redirect(url_for('volunteersignup'))

        if not data["max_capacity"].isdigit() or int(data["max_capacity"]) <= 0:
            flash("Max capacity must be a positive number.", "danger")
            return redirect(url_for('volunteersignup'))

        if mongo.db.volunteers.find_one({"email": data["email"]}):
            flash("Email already registered!", "danger")
            return redirect(url_for('volunteersignup'))

        volunteer_data = {
            "full_name": data["full_name"],
            "email": data["email"],
            "phone": data["phone"],
            "password": bcrypt.generate_password_hash(data["password"]).decode('utf-8'),
            "home_address": data["home_address"],
            "location": {
                "type": "Point",
                "coordinates": [longitude, latitude]
            },
            "transport_mode": data["transport_mode"],
            "max_capacity": int(data["max_capacity"]),
            "emergency_contact": data["emergency_contact"],
            "status": "available",  
            "last_active": datetime.utcnow()
        }

        mongo.db.volunteers.insert_one(volunteer_data)
        flash("Signup successful! You can now log in.", "success")
        return redirect(url_for('volunteerlogin'))

    return render_template('volunteersignup.html')

@app.route("/volunteerlogin", methods=["GET", "POST"])
def volunteerlogin():
    if request.method == "POST":
        email = request.form.get("email")
        password = request.form.get("password")

        volunteer = mongo.db.volunteers.find_one({"email": email})

        if volunteer and bcrypt.check_password_hash(volunteer["password"], password):
            session["volunteer_email"] = volunteer["email"]  
            session["volunteer_id"] = str(volunteer["_id"])  
            return redirect(url_for("volunteerdashboard"))

        flash("Invalid email or password!", "error")
        return redirect(url_for("volunteerlogin"))

    return render_template("volunteerlogin.html")  


def is_logged_in():
    return "volunteer_email" in session

@app.route('/volunteerdashboard')
def volunteerdashboard():
    if 'volunteer_email' not in session:
        return redirect(url_for('volunteerlogin'))

    volunteer = mongo.db.volunteers.find_one({"email": session["volunteer_email"]})
    if not volunteer:
        session.clear()
        return redirect(url_for('volunteerlogin'))

    volunteer_id = volunteer["_id"]
    
    if not isinstance(volunteer_id, ObjectId):
        try:
            volunteer_id = ObjectId(volunteer_id)
        except:
            print("Error: Invalid volunteer_id format")
            return redirect(url_for('volunteerlogin'))  

    assigned_requests = list(mongo.db.requests.find({
        "matched_volunteer": volunteer_id,
        "matched": True,
        "status": {"$ne": "delivered"} 
    }))

    print("Assigned Requests Found:", len(assigned_requests))

    for request in assigned_requests:
        print("Processing request:", request["_id"])  

        
        request["_id"] = str(request["_id"])

        
        if "matched_donation" in request:
            donation = mongo.db.donations.find_one({"_id": request["matched_donation"]})
            if donation:
                request['donor_email'] = donation.get("donor_email", "Unknown Donor")
                request['food_item'] = donation.get("food_item", "Unknown Food")
                request['donor_address'] = donation.get("address", "No Address Provided")
            else:
                request['donor_email'] = "Unknown Donor"
                request['food_item'] = "Unknown Food"
                request['donor_address'] = "No Address Provided"

        
        request['recipient_email'] = request.get("recipient_email", "Unknown Recipient")
        request['recipient_address'] = request.get("address", "No Address Provided")

    return render_template('volunteerdashboard.html', 
                           volunteer=volunteer, 
                           assigned_requests=assigned_requests)

@socketio.on("connect")
def handle_connect():
    print("Volunteer connected!")

@app.route("/update_inspection", methods=["POST"])
def update_inspection():
    if 'volunteer_email' not in session:
        return jsonify({"error": "Unauthorized"}), 403

    data = request.get_json()
    task_id = data.get("task_id")
    status = data.get("status")
    volunteer_id = data.get("volunteer_id")

    if not all([task_id, status, volunteer_id]):
        return jsonify({"error": "Task ID, status and volunteer ID required"}), 400

    try:
        task_object_id = ObjectId(task_id)
        volunteer_object_id = ObjectId(volunteer_id)

        task = mongo.db.requests.find_one({
            "_id": task_object_id,
            "matched_volunteer": volunteer_object_id,
        })

        if not task:
            return jsonify({"error": "Inspection task not found or not assigned to you"}), 404

        update_fields = {
            "inspection_status": status,
            "updated_at": datetime.utcnow()
        }

        if status == "rejected":
            update_fields["status"] = "rejected"

        result = mongo.db.requests.update_one(
            {"_id": task_object_id},
            {"$set": update_fields}
        )

        if result.modified_count == 0:
            return jsonify({"error": "Failed to update inspection status"}), 400

        if status == "rejected":
            recipient_email = task.get("recipient_email")
            recipient_phone = None

            if recipient_email:
                recipient = mongo.db.recipients.find_one({"email": recipient_email})
                if recipient:
                    recipient_phone = (
                        recipient.get("contact") or
                        recipient.get("phone") or
                        recipient.get("mobile")
                    )

            if recipient_phone:
                try:
                    formatted_number = format_number(recipient_phone)
                    logging.info(f"📨 Sending SMS to formatted number: {formatted_number}")

                    send_sms(
                        formatted_number,
                        "Dear recipient, the food delivery has failed inspection and will not proceed. We apologize for the inconvenience."
                    )
                    logging.info("✅ SMS sent successfully.")
                except Exception as sms_error:
                    logging.error(f"❌ Error sending SMS: {sms_error}")
            else:
                logging.warning("⚠️ No recipient phone number found.")

            mongo.db.volunteers.update_one(
                {"_id": volunteer_object_id},
                {"$set": {"status": "available"}}
            )

            mongo.db.requests.update_one(
                {"_id": task_object_id},
                {"$unset": {"matched_volunteer": ""}}
            )

        return jsonify({
            "success": True,
            "message": f"Inspection status updated to {status.replace('_', ' ').title()}"
        })

    except Exception as e:
        logging.error("❌ Error in update_inspection:", exc_info=True)
        return jsonify({"error": str(e)}), 400

@app.route('/reject_task', methods=['POST'])
def reject_task():
    if 'volunteer_email' not in session:
        return jsonify({"error": "Unauthorized"}), 403

    data = request.json
    task_id = data.get("task_id")

    
    task = mongo.db.requests.find_one({"_id": ObjectId(task_id)})

    if not task:
        return jsonify({"error": "Task not found"}), 404

    
    if task.get("volunteer_email") != session["volunteer_email"]:
        return jsonify({"error": "You can only reject your assigned tasks"}), 403

    
    update_result = mongo.db.requests.update_one(
        {"_id": ObjectId(task_id)},
        {"$set": {
            "status": "matched",
            "volunteer_email": None  
        }}
    )

    if update_result.modified_count == 0:
        return jsonify({"error": "Failed to reject task"}), 500

   
    socketio.emit("task_update", {"task_id": str(task_id), "volunteer": None})

    return jsonify({"message": "Task rejected successfully!"})

@app.route('/accept_task', methods=['POST'])
def accept_task():
    if not is_logged_in():
        return jsonify({"error": "Unauthorized"}), 403

    data = request.json
    task_id = data.get("task_id")

    try:
        task = mongo.db.tasks.find_one({"_id": ObjectId(task_id)})

        if not task or task["status"] != "available":
            return jsonify({"error": "Task unavailable or already assigned"}), 400

        
        mongo.db.tasks.update_one({"_id": ObjectId(task_id)}, {
            "$set": {"status": "assigned", "volunteer_email": session["volunteer_email"]}
        })

        socketio.emit("task_update")
        return jsonify({"success": True})

    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/complete_task', methods=['POST'])
def complete_task():
    data = request.get_json()
    task_id = data.get('task_id')
    volunteer_id = data.get('volunteer_id')

    if not task_id or not volunteer_id:
        return jsonify({"success": False, "message": "Missing task_id or volunteer_id"}), 400

    try:
        task_obj_id = ObjectId(task_id)
        volunteer_obj_id = ObjectId(volunteer_id)
    except Exception:
        return jsonify({"success": False, "message": "Invalid ObjectId format"}), 400

    task = mongo.db.requests.find_one({"_id": task_obj_id})
    if not task:
        return jsonify({"success": False, "message": "Request not found"}), 404

    if task.get("matched_volunteer") != volunteer_obj_id:
        return jsonify({"success": False, "message": "This request is not assigned to this volunteer"}), 403

    mongo.db.requests.update_one(
        {"_id": task_obj_id},
        {"$set": {"status": "delivered"}}
    )

    mongo.db.volunteers.update_one(
        {"_id": volunteer_obj_id},
        {"$set": {"status": "available"}}
    )

    try:
        donation_id = task.get("matched_donation")
        if not donation_id:
            logging.warning("⚠️ matched_donation ID is missing in the request.")
            return jsonify({
                "success": True,
                "message": "Task marked as delivered",
                "new_task_assigned": False,
                "new_task_id": None
            })

        donation = mongo.db.donations.find_one({"_id": donation_id})
        if donation:
            donor_email = donation.get("donor_email") 
            recipient_email = task.get("recipient_email")
            recipient = mongo.db.recipients.find_one({"email": recipient_email})

            if donor_email:
                donor = mongo.db.donors.find_one({"email": donor_email})
                donor_name = donor.get("name", "Donor") if donor else "Donor"
                donor_contact = donor.get("contact") if donor else None

                recipient_name = recipient.get("name", "Recipient") if recipient else "Recipient"
                recipient_contact = recipient.get("contact", "N/A")

                if donor_contact:
                    formatted_contact = format_number(donor_contact)
                    message = (
                        f"✅ Hello {donor_name}, your donation of {donation.get('food_item', 'items')} has been successfully delivered "
                        f"to {recipient_name} (Contact: {recipient_contact}). "
                        "Thank you for your kind support! 🙏"
                    )
                    print(f"📞 Sending SMS to {formatted_contact}: {message}")
                    send_sms(formatted_contact, message)
                else:
                    logging.warning(f"📭 Donor contact missing for {donor_email}")
            else:
                logging.warning("⚠️ Donor email not found in donation.")
        else:
            logging.warning("⚠️ Donation not found.")

    except Exception as e:
        logging.error(f"❌ Error sending delivery SMS to donor: {str(e)}", exc_info=True)

    new_task = mongo.db.requests.find_one({
        "status": "matched",
        "matched_volunteer": None
    })
    if new_task:
        mongo.db.requests.update_one(
            {"_id": new_task["_id"]},
            {"$set": {"matched_volunteer": volunteer_obj_id}}
        )
        mongo.db.volunteers.update_one(
            {"_id": volunteer_obj_id},
            {"$set": {"status": "assigned"}}
        )

    return jsonify({
        "success": True,
        "message": "Task marked as delivered",
        "new_task_assigned": bool(new_task),
        "new_task_id": str(new_task["_id"]) if new_task else None
    })


@app.route('/logout_volunteer')
def logout_volunteer():
    session.clear()
    return redirect(url_for('home'))

# Logout Routes
@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('home'))

def ensure_geojson_format():
    for collection_name in ["donations", "recipients"]:
        collection = mongo.db[collection_name]
        entries = collection.find({})
        for entry in entries:
            if "latitude" in entry and "longitude" in entry:
                collection.update_one(
                    {"_id": entry["_id"]},
                    {"$set": {"location": {"type": "Point", "coordinates": [entry["longitude"], entry["latitude"]]}}}
                )

ensure_geojson_format()

@app.route('/post_request', methods=['POST'])
def post_request():
    logging.info(f"Headers: {request.headers}")
    logging.info(f"Body: {request.data}")        

    if 'recipient_email' not in session:
        return jsonify({"error": "Please log in first."}), 403

    if not request.is_json: 
        return jsonify({"error": "Invalid request. Please send JSON data with 'Content-Type: application/json'"}), 415

    try:
        data = request.get_json()
        required_fields = ["food_type", "quantity", "address", "latitude", "longitude"]
        if not all(field in data and data[field] for field in required_fields):
            return jsonify({"error": "Missing required fields"}), 400

        request_data = {
            "recipient_email": session["recipient_email"],
            "food_type": data["food_type"],
            "quantity": data["quantity"],
            "address": data["address"],
            "location": {
                "type": "Point",
                "coordinates": [float(data["longitude"]), float(data["latitude"])]
            },
            "timestamp": datetime.utcnow(),
            "status": "pending",
            "matched": False
        }

        result = mongo.db.requests.insert_one(request_data)
        if not result.inserted_id:
            return jsonify({"error": "Failed to create request."}), 500

        socketio.start_background_task(schedule_matching)

        return jsonify({"message": "Request successfully created!", "request_id": str(result.inserted_id)})

    except Exception as e:
        logging.error(f"Request creation failed: {str(e)}", exc_info=True)
        return jsonify({"error": "Server error"}), 500

def schedule_matching():
    """Background task to handle matching within Flask context."""
    with app.app_context():
        try:
            logging.info("⏳ Background matching task started...") 
            time.sleep(2)  
            result = match_requests()  
            logging.info(f"✅ Background matching completed: {result}")  
        except Exception as e:
            logging.error(f"❌ Background matching failed: {str(e)}", exc_info=True)

def create_indexes():
    """Ensure required MongoDB indexes are created for geospatial queries and filtering."""
     
    mongo.db.donations.create_index([("status", 1), ("location", "2dsphere")])
    mongo.db.requests.create_index([("status", 1), ("location", "2dsphere")])
    mongo.db.volunteers.create_index([("status", 1), ("location", "2dsphere")])

   
    mongo.db.requests.create_index([("matched", 1), ("timestamp", 1)])
    mongo.db.donations.create_index([("food_type", 1)])
    mongo.db.volunteers.create_index([("status", 1)])  
    
    print("✅ MongoDB indexes created successfully.")

create_indexes()

logging.basicConfig(level=logging.INFO)

try:
    mongo.db.command("ping")
    logging.info("✅ MongoDB connected successfully")
except Exception as e:
    logging.error(f"❌ MongoDB connection failed: {str(e)}")

@app.route('/post_request', methods=['POST'])
def handle_post_request():
    """Handles incoming POST requests and initiates the matching process."""
    try:
        data = request.get_json()
        if not data:
            return jsonify({"error": "Invalid request, no JSON data provided"}), 400
        
        logging.info(f"📥 Received request: {data}")
        
        result = match_requests()  
        
        return jsonify({"message": "Request processed", "result": result}), 200
    except Exception as e:
        logging.error(f"❌ Error processing request: {str(e)}", exc_info=True)
        return jsonify({"error": "Server error"}), 500

def match_requests():
    """Match recipient requests with available donations and volunteers."""
    logging.info("🔄 Starting the matching process...")

    try:
        pending_requests = list(mongo.db.requests.find(
            {"status": "pending", "matched": False},
            sort=[("timestamp", 1)]
        ))

        if not pending_requests:
            logging.info("✅ No pending requests found.")
            return {"status": "success", "matches_made": 0}

        matches_made = 0  

        for request in pending_requests:
            logging.info(f"🔎 Processing Request {request['_id']} at {request['location']['coordinates']}")

            donation = find_nearest_available_donation(request["location"])
            if not donation:
                logging.warning(f"⚠ No available donation for Request {request['_id']}. Moving to next request.")
                continue  

            logging.info(f"✅ Matched Request {request['_id']} ↔ Donation {donation['_id']}")

            volunteer = find_nearest_available_volunteer(donation["location"])
            if not volunteer:
                logging.warning(f"⚠ No available volunteer for Donation {donation['_id']}. Moving to next request.")
                continue 

            logging.info(f"✅ Assigned Volunteer {volunteer['_id']} for Donation {donation['_id']}")

            mongo.db.requests.update_one(
                {"_id": ObjectId(request["_id"])},
                {"$set": {
                    "status": "matched",
                    "matched": True,
                    "matched_donation": ObjectId(donation["_id"]),
                    "matched_volunteer": ObjectId(volunteer["_id"])
                }}
            )

            mongo.db.donations.update_one(
                {"_id": ObjectId(donation["_id"])},
                {"$set": {"status": "matched", "matched_volunteer": ObjectId(volunteer["_id"])}}
            )

            mongo.db.volunteers.update_one(
                {"_id": ObjectId(volunteer["_id"])},
                {"$set": {"status": "assigned"}}
            )

            print("📨 Sending notifications now...")

            send_match_notifications(donation, request, volunteer)

            matches_made += 1 

        logging.info(f"✅ Matching completed. Total matches: {matches_made}")
        return {"status": "success", "matches_made": matches_made}

    except Exception as e:
        logging.error(f"❌ Error in matching: {str(e)}", exc_info=True)
        return {"status": "error", "message": str(e)}

def find_nearest_available_donation(request_location):
    """Find the nearest available donation within 50km."""
    try:
        return mongo.db.donations.find_one(
            {
                "status": "available",
                "location": {
                    "$nearSphere": {
                        "$geometry": request_location,
                        "$maxDistance": 30000  
                    }
                }
            },
            sort=[("timestamp", 1)]
        )
    except Exception as e:
        logging.error(f"❌ Error finding nearest donation: {str(e)}", exc_info=True)
        return None

def find_nearest_available_volunteer(donor_location):
    """Find the nearest available volunteer within 50 km of the donor."""
    try:
        return mongo.db.volunteers.find_one(
            {
                "status": "available",
                "location": {
                    "$nearSphere": {
                        "$geometry": {
                            "type": "Point",
                            "coordinates": donor_location["coordinates"]
                        },
                        "$maxDistance": 30000  
                    }
                }
            },
            sort=[("last_active", -1)]
        )
    except Exception as e:
        logging.error(f"❌ Error in find_nearest_available_volunteer: {str(e)}", exc_info=True)
        return None



def format_number(number):
    """Ensure number is in +91 format if it's Indian and missing country code."""
    number = str(number).strip()
    if number.startswith("+"):
        return number
    elif number.startswith("0"):
        return "+91" + number[1:]
    elif len(number) == 10:
        return "+91" + number
    else:
        return number  

def send_sms(to, message):
    account_sid = os.getenv("TWILIO_ACCOUNT_SID")
    auth_token = os.getenv("TWILIO_AUTH_TOKEN")
    from_number = os.getenv("TWILIO_PHONE_NUMBER")

    if not all([account_sid, auth_token, from_number]):
        logging.error("❌ Missing Twilio credentials in environment variables.")
        return

    formatted_to = format_number(to)

    try:
        client = Client(account_sid, auth_token)
        client.messages.create(
            body=message,
            from_=from_number,
            to=formatted_to
        )
        logging.info(f"✅ SMS sent to {formatted_to}")
    except Exception as e:
        logging.error(f"❌ Error sending SMS to {formatted_to}: {str(e)}", exc_info=True)

def send_match_notifications(donation, request, volunteer):
    """Fetch user data from MongoDB and send personalized match notifications via SMS."""
    try:
        
        donor = mongo.db.donors.find_one({"email": donation.get("donor_email")})
        recipient = mongo.db.recipients.find_one({"email": request.get("recipient_email")})
        volunteer_db = mongo.db.volunteers.find_one({"email": volunteer.get("email")})

        
        donor_name = donor.get("name", "Donor") if donor else "Donor"
        recipient_name = recipient.get("name", "Recipient") if recipient else "Recipient"
        volunteer_name = volunteer_db.get("full_name", "Volunteer") if volunteer_db else "Volunteer"

        donor_contact = donor.get("contact") if donor else None
        recipient_contact = recipient.get("contact") if recipient else None
        volunteer_contact = volunteer_db.get("phone") if volunteer_db else None

        
        if donor_contact:
            logging.info(f"📲 Sending SMS to Donor: {donor_contact}")
            send_sms(donor_contact, f"✅ Hi {donor_name}, your donation has been matched! 🎉")

        if recipient_contact:
            logging.info(f"📲 Sending SMS to Recipient: {recipient_contact}")
            send_sms(recipient_contact, f"🎉 Hi {recipient_name}, your food request is confirmed. A volunteer is on the way!")

        if volunteer_contact:
            logging.info(f"📲 Sending SMS to Volunteer: {volunteer_contact}")
            send_sms(volunteer_contact, f"🚚 Hi {volunteer_name}, you’ve been assigned a delivery. Check your dashboard!")

        logging.info("✅ All match notifications sent successfully.")
    
    except Exception as e:
        logging.error(f"❌ Error sending match notifications: {str(e)}", exc_info=True)

def background_matching_task():
    """Run matching in a background task with Flask context"""
with app.app_context():  
     match_requests()

@app.route('/admin')
def admin_panel():
    """Simple admin overview panel"""
    counts = {
        'donors': mongo.db.donors.count_documents({}),
        'recipients': mongo.db.recipients.count_documents({}),
        'volunteers': mongo.db.volunteers.count_documents({}),
        'donations': mongo.db.donations.count_documents({}),
        'requests': mongo.db.requests.count_documents({})
    }
    return render_template('admin_panel.html', counts=counts)

@app.route('/admin/donors')
def admin_donors():
    """View all donors"""
    donors = list(mongo.db.donors.find())
    return render_template('admin_donors.html', donors=donors)

@app.route('/admin/recipients')
def admin_recipients():
    """View all recipients"""
    recipients = list(mongo.db.recipients.find())
    return render_template('admin_recipients.html', recipients=recipients)

@app.route('/admin/volunteers')
def admin_volunteers():
    """View all volunteers"""
    volunteers = list(mongo.db.volunteers.find())
    return render_template('admin_volunteers.html', volunteers=volunteers)

@app.route('/admin/donations')
def admin_donations():
    """View all donations with status filter"""
    status = request.args.get('status', 'all')
    query = {} if status == 'all' else {'status': status}
    donations = list(mongo.db.donations.find(query).sort('timestamp', -1))
    return render_template('admin_donations.html', donations=donations, status=status)

@app.route('/admin/requests')
def admin_requests():
    """View all requests with status filter"""
    status = request.args.get('status', 'all')
    query = {} if status == 'all' else {'status': status}
    requests = list(mongo.db.requests.find(query).sort('timestamp', -1))
    return render_template('admin_requests.html', requests=requests, status=status)

@app.route('/admin/delete/<collection>/<id>', methods=['POST'])
def admin_delete(collection, id):
    """Delete any document from any collection"""
    if collection not in ['donors', 'recipients', 'volunteers', 'donations', 'requests']:
        flash("Invalid collection", "error")
        return redirect(url_for('admin_panel'))

    try:
        result = mongo.db[collection].delete_one({'_id': ObjectId(id)})
        if result.deleted_count > 0:
            flash(f"Deleted from {collection}", "success")
        else:
            flash("Document not found", "error")
    except Exception as e:
        flash(f"Error: {str(e)}", "error")
    
    return redirect(request.referrer or url_for('admin_panel'))

@app.route('/admin/update_status/<collection>/<id>/<new_status>', methods=['POST'])
def admin_update_status(collection, id, new_status):
    """Update status of donations or requests"""
    if collection not in ['donations', 'requests']:
        flash("Invalid collection", "error")
        return redirect(url_for('admin_panel'))

    valid_statuses = {
        'donations': ['available', 'matched', 'completed'],
        'requests': ['pending', 'matched', 'completed']
    }

    if new_status not in valid_statuses[collection]:
        flash("Invalid status", "error")
        return redirect(url_for('admin_panel'))

    try:
        result = mongo.db[collection].update_one(
            {'_id': ObjectId(id)},
            {'$set': {'status': new_status}}
        )
        if result.modified_count > 0:
            flash(f"Status updated to {new_status}", "success")
        else:
            flash("Document not found", "error")
    except Exception as e:
        flash(f"Error: {str(e)}", "error")
    
    return redirect(request.referrer or url_for('admin_panel'))

 

if __name__ == "__main__":
    os.makedirs("static/uploads", exist_ok=True)
    app.run(debug=True)
