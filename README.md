# **Tenancy Management System** 

This project is a Tenancy Management System designed to streamline rental property interactions between tenants and landlords. The system provides secure authentication, tenancy and landlord details access, user roles, file viewing/downloading with files stored securely in the Google Cloud, and Google Gemini AI tenancy queries.

The project utilises concepts such as authentication, role-based access control, REST APIs, secure file handling, and full-stack development with React, Flask and SQL.

---

## 🧠 Features

- ✅ User authentication (JWT-based)
- ✅ Role-based access ('tenant', 'landlord')
- ✅ View and download tenancy documents
- ✅ View other users sharing the same tenancy
- ✅ Computer and mobile friendly design
- ✅ Google Drive integration (document storage)
- ✅ Google Gemini AI support
- ✅ SQL database management system (relational databases)

---

## 🚀 Technologies Used

### Frontend:
- React
- React Router

### Backend:
- Python
- Flask
- SQLAlchemy
- PostgreSQL (or SQLite)
- Google Drive API
- Google Gemini

### Deployment:
- Frontend: Vercel
- Backend: Render
- Database: Neon Postgresql

### Project Structure
- Frontend:

    pages: |
      Login - Contains Login web pages. |
      Landlord - Contains pages only accessible by Landlords. |
      Tenant - Contains pages only accessible by Tenants. |
      Shared - Contains pages accessible by both Landlords and Tenants. |
    
    context: |
      AuthContext - Stores user details once logged in. |
    
    components: |
      Sidebar - Stores design of the sidebar. |
      Layout - Stores design of the page including sidebar, header and the main page. |
      ProtectedRoute - Ensures pages are only accessed by a logged in user. |

    components/RoleBasedRedirect: |
      getRoleBasedRedirect - Assists Sidebar and Layout by displaying 'Tenant portal' or 'Landlord portal' depending on role logged in. |
      RoleBasedHome - Redirects the default root '/' to either /login, /tenant or /landlord. |
    
    App.js - Defines Routes throughout the app
  
    Index.js Runs the app

    .env - File should contain "REACT_APP_BACKEND_URL" variable

- Backend:
  
    app.py - Contains all Backend code in Python - Flask
  
    tenancy-drive-google-service-account.json - This is a google service account used to access the google cloud
  
    .env - File should contain: "GOOGLE_API_KEY" (google gemini API), "SECURE_KEY" (any string), "DATABASE_KEY" (link to SQL database), "GOOGLE_FOLDER_ID (id of folder within google cloud)"

- SQL Database (3 tables):
  
    tenancy - columns: id, address, tenancy_start, tenancy_end, deposit, rent, pdf_id, created_at

    users - columns: id, name, email, password_hash, role, phone, created_at

    tenancy_user_connections - columns: tenancy_id, user_id
    
