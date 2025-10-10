import os
from flask import Flask, request, jsonify, send_file
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import text
from werkzeug.security import generate_password_hash, check_password_hash
import jwt
from datetime import datetime, timezone, timedelta
from functools import wraps
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload, MediaIoBaseDownload
import fitz
import io
from google import genai

app = Flask(__name__)
CORS(app)

app.config['SECRET_KEY'] = os.getenv('SECURE_KEY')
app.config['SQLALCHEMY_DATABASE_URI'] = os.getenv('DATABASE_KEY')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)

# Gemini API
client = genai.Client(api_key=os.getenv('GOOGLE_API_KEY'))

# Path to google service account file
SERVICE_ACCOUNT_FILE = 'tenancy-drive-google-service-account.json'

# The scope needed for Drive access
SCOPES = ['https://www.googleapis.com/auth/drive']

# Folder where PDFs will be uploaded in the Google Drive
GOOGLE_DRIVE_FOLDER_ID = os.getenv('GOOGLE_FOLDER_ID')

# Authenticate with Google
credentials = service_account.Credentials.from_service_account_file(
    SERVICE_ACCOUNT_FILE,
    scopes=SCOPES
)
drive_service = build('drive', 'v3', credentials=credentials)

# -------------------------------------------
# Decorator to verify JWT token
def token_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        token = request.headers.get('Authorization')

        if not token:
            return jsonify({'message': 'Token is missing'}), 401
        
        # Remove 'Bearer ' prefix if present
        if token.startswith('Bearer '):
            token = token[7:]

        try:
            data = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'])
            current_user = None

            # Find user by ID
            sql = text("SELECT id, name, email, password_hash, role, phone FROM users WHERE id = :user_id")
            result = db.session.execute(sql, {"user_id": data['user_id']}).fetchone()

            if not result:
                return jsonify({'message': 'User not found'}), 401
            
            current_user = dict(result._mapping)
            
        except jwt.ExpiredSignatureError:
            return jsonify({'message': 'Token has expired'}), 401
        except jwt.InvalidTokenError:
            return jsonify({'message': 'Invalid token'}), 401
        
        return f(current_user, *args, **kwargs)
    
    return decorated

# Decorator to check user role
def role_required(allowed_roles):
    def decorator(f):
        @wraps(f)
        def decorated_function(current_user, *args, **kwargs):
            if current_user['role'] not in allowed_roles:
                return jsonify({'message': 'Access forbidden: insufficient permissions'}), 403
            return f(current_user, *args, **kwargs)
        return decorated_function
    return decorator

@app.route('/api/login', methods=['POST'])
def login():
    """
    Login endpoint
    Expected Json { "email": "user@example.com", "password": "password123" }
    Returns: { "token": "jwt_token", "user": {...} } or an error message
    """
    data = request.get_json()

    if not data or not data.get('email') or not data.get('password'):
        return jsonify({'message': 'Email and password are required'}), 400
    
    email = data['email'].lower().strip()
    password = data['password']

    # Check if user exists
    sql = text("SELECT id, name, email, password_hash, role, phone FROM users WHERE email =:email")
    result = db.session.execute(sql, {"email": email}).fetchone()

    if not result:
        return jsonify({'message': 'Incorrect email'}), 401
    
    user = dict(result._mapping)

    if not check_password_hash(user['password_hash'], password):
        return jsonify({'message': 'Incorrect password'}), 401
    
    # Generate JWT token (expires in 24 hour)
    token = jwt.encode({
        'user_id': user['id'],
        'role': user['role'],
        'exp': datetime.now(timezone.utc) + timedelta(hours=24)
    }, app.config['SECRET_KEY'], algorithm='HS256')

    # Return token and user info (without password)
    
    return jsonify({
        'success': True,
        'token': token,
        'user': {
            'id': user['id'],
            'name': user['name'],
            'email': user['email'],
            'role': user['role'],
            'phone': user.get('phone', '')
        }
    }), 200

@app.route('/api/verify-token', methods=['GET'])
@token_required
def verify_token(current_user):
    """
    Verify if token is still valid
    Returns user info if token is valid
    """
    return jsonify({
        'valid': True,
        'user': {
            'id': current_user['id'],
            'name': current_user['name'],
            'email': current_user['email'],
            'role': current_user['role'],
            'phone': current_user.get('phone', '')
        }
    }), 200

# ------------------------------------------------------------
# Route to get tenancy details for the user logged in
@app.route('/api/tenancy-details', methods=['POST'])
def get_tenancy_details():
    """
    Tenant Home endpoint
    Expected Json { "user_id": "*int*" }
    Returns: { "id": "*int*", "address": "*string*", "rent": "*int*", 
               "deposit": "*float*", "tenancy_start": "*DD Mon YYYY*", 
               "tenancy_end": "*DD Mon YYYY*"} or an error message
    """
    try:
        data = request.get_json()

        if not data or 'user_id' not in data:
            return jsonify({'error': 'Missing user_id in request'}), 400

        # run raw SQL query
        sql = text("""SELECT tenancy.id, tenancy.address, tenancy.rent, tenancy.deposit, 
                      TO_CHAR(tenancy.tenancy_start, 'DD Mon YYYY') AS tenancy_start, 
                      TO_CHAR(tenancy.tenancy_end, 'DD Mon YYYY') AS tenancy_end FROM tenancy 
                      JOIN tenancy_user_connections ON tenancy.id = tenancy_user_connections.tenancy_id 
                      WHERE tenancy_user_connections.user_id = :user_id
                   """)
        result = db.session.execute(sql, {"user_id": data['user_id']}).fetchone()

        if not result:
            return jsonify({'error:': 'No rent found for this user'}), 404

        return jsonify({'id': result.id, 'address': result.address, 'rent': result.rent, 'deposit': result.deposit, 'tenancy_start': result.tenancy_start, 'tenancy_end': result.tenancy_end}), 200
    
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    
# Route to collect user details for people who share the same tenancy as the user logged in
@app.route('/api/tenancy-users', methods=['POST'])
def get_tenancy_users():
    """
    Tenancy users endpoint
    Expected Json { "user_id": "*int*" }
    Returns: { "id": "*int*", "name": "*string*", "email": "*string*", 
               "role": "*'tenant' OR 'landlord'*", "phone": "*string*", or an error message
    """
    try:
        data = request.get_json()

        if not data or 'user_id' not in data:
            return jsonify({'error': 'Missing user id in request'})
        
        # run raw SQL query
        sql = text("""SELECT users.id, users.name, users.email, users.role, users.phone FROM users
                      JOIN tenancy_user_connections ON users.id = tenancy_user_connections.user_id
                      WHERE tenancy_user_connections.tenancy_id IN (
                      SELECT tenancy_user_connections.tenancy_id FROM tenancy_user_connections 
                      WHERE tenancy_user_connections.user_id = :user_id)
                    """)
        result = db.session.execute(sql, {"user_id": data['user_id']}).fetchall()
        
        if not result:
            return jsonify({'error:': 'No users are associated with your tenancy'}), 404
        
        # convert result to list of dicts
        users = [dict(row._mapping) for row in result]
        return jsonify(users), 200
    
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# --------------------------------
# Route to download the file
@app.route('/api/download', methods=['POST'])
def download_tenancy():
    """
    Tenancy download endpoint
    Expected Json { "user_id": "*int*" }
    Returns: { *downloadable file* } or an error message
    """
    try:
        data = request.get_json()

        if not data or 'user_id' not in data:
            return jsonify({'error': 'Missing user_id in request'}), 400

        # run raw SQL query
        sql = text("""SELECT pdf_id FROM tenancy WHERE id IN (
                      SELECT tenancy_id FROM tenancy_user_connections 
                      WHERE user_id = :user_id)
                   """)
        # Expect one tenancy
        result = db.session.execute(sql, {"user_id": data['user_id']}).fetchone()

        if not result:
            return jsonify({'error': 'No tenancy found for this user'}), 404

        file_id = result.pdf_id
    
    except Exception as e:
        return jsonify({'error': str(e)}), 500

    try:
        # Get file metadata
        file_metadata = drive_service.files().get(
            fileId=file_id,
            fields='name, mimeType'
        ).execute()


        request_drive = drive_service.files().get_media(fileId=file_id)
        fh = io.BytesIO()
        downloader = MediaIoBaseDownload(fh, request_drive)
        done = False
        while not done:
            status, done = downloader.next_chunk()

        fh.seek(0)

        return send_file(
            fh,
            mimetype=file_metadata['mimeType'],
            download_name=file_metadata['name'],
            as_attachment=True
        )
    
    except Exception as e:
        print(f"Error: {e}")
        return jsonify({'error': str(e)}), 500
    
# ------------------------------------------
# Route to view as file in browser
@app.route('/api/view/<user_id>', methods=['GET'])
def view_file(user_id):
    """
    Tenancy view endpoint
    Expected Json { "user_id": "*int*" }
    Returns: { *viewable file* } or an error message
    """
    try:

        if not user_id:
            return jsonify({'error': 'Missing user_id in request'}), 400
        
        # run raw SQL query
        sql = text("""SELECT pdf_id FROM tenancy WHERE id IN (
                      SELECT tenancy_id FROM tenancy_user_connections 
                      WHERE user_id = :user_id)
                   """)
        # Expect one tenancy
        result = db.session.execute(sql, {"user_id": user_id}).fetchone()

        if not result:
            return jsonify({'error': 'No tenancy found for this user'}), 404

        file_id = result.pdf_id
    
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    

    try:
        file_metadata = drive_service.files().get(
            fileId=file_id,
            fields='name, mimeType'
        ).execute()

        request_drive = drive_service.files().get_media(fileId=file_id)
        fh = io.BytesIO()
        downloader = MediaIoBaseDownload(fh, request_drive)
        done = False
        while not done:
            status, done = downloader.next_chunk()

        fh.seek(0)
        
        return send_file(
            fh,
            mimetype=file_metadata['mimeType'],
            download_name=file_metadata['name'],
            as_attachment=False
        )
    
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    
# -------------------------------------------------------
# Route to get gemini response (alongside tenancy details)
@app.route('/api/extract_text_and_gemini_response', methods=['POST'])
def extract_text_and_gemini_response():
    """
    Gemini Response endpoint
    Expected Json { "user_id": "*int*", "prompt": "*string*" }
    Returns: { *AI Response* } or an error message
    """
    
    # Get File
    try:
        # Get Prompt and user id
        data = request.json
        prompt = data.get('prompt')
        user_id = data.get('user_id')

        if not prompt:
            return jsonify({'error': 'No prompt provided'}), 400
        if not user_id:
            return jsonify({'error': 'No user id provided'}), 400


        # run raw SQL query
        sql = text("""SELECT pdf_id FROM tenancy WHERE id IN (
                      SELECT tenancy_id FROM tenancy_user_connections 
                      WHERE user_id = :user_id)
                   """)
        # Expect one tenancy
        result = db.session.execute(sql, {"user_id": user_id}).fetchone()

        if not result:
            return jsonify({'error': 'No tenancy found for this user'}), 404

        file_id = result.pdf_id
    
    except Exception as e:
        return jsonify({'error': str(e)}), 500


    # 1. Extract Text from File
    try:
        # Get file metadata
        file_metadata = drive_service.files().get(
            fileId=file_id,
            fields='name, mimeType'
        ).execute()

        if 'pdf' not in file_metadata['mimeType'].lower():
            return jsonify({'error': 'File is not a PDF'}), 400
        
        # Download file into memory
        request_drive = drive_service.files().get_media(fileId=file_id)
        fh = io.BytesIO()
        downloader = MediaIoBaseDownload(fh, request_drive)
        done = False
        while not done:
            status, done = downloader.next_chunk()

        fh.seek(0)

        # Extract text using PyMuPDF from the in-memory PDF bytes
        doc = fitz.open(stream=fh.read(), filetype='pdf')
        full_text = ""
        for page in doc:
            full_text += page.get_text()



        # 2. Prompt Gemini and Receive Response
        try:
            model = 'gemini-2.0-flash-001'
            promptText = "You are about to recieve tenancy information and a prompt. If the prompt asks for information about a tenancy use the tenancy provided to answer the prompt. Otherwise, you may ignore the tenancy and answer the prompt directly." + "****" + "Tenancy:" + full_text + "****" + "Prompt:" + prompt
            response = client.models.generate_content(model=model, contents=promptText)
            return jsonify({'response': response.text})
        
        except Exception as e1:
            return jsonify({'error' :str(e1)}), 500
        

    except Exception as e2:
        return jsonify({'error': str(e2)}), 500



if __name__ == '__main__':
    app.run()

     
