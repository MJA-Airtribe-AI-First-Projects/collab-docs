# 📄 CollabDocs — Collaborative Document Management API

> A Django REST Framework backend API for collaborative document management, workspace administration, document versioning, and role-based access control.

**CollabDocs** is a collaborative document management platform inspired by Notion and Google Docs. It enables users to create workspaces, invite collaborators, manage documents, maintain document versions, add comments, and control access through role-based permissions.

The project is built using Python, Django, Django REST Framework, and PostgreSQL. It follows REST API principles and incorporates database transactions, custom middleware, request validation, and query optimization.

---

## ✨ Features

- 👤 User management and authentication
- 🏢 Create and manage workspaces
- 🤝 Invite collaborators to workspaces
- 🔐 Role-based access control (RBAC)
- 📄 Create, retrieve, update, and manage documents
- 📝 Maintain document version history
- 💬 Add comments to documents
- 🏷️ Organize documents using tags
- 📋 Maintain audit logs for tracking activities
- 🔎 Filter and search documents
- 📑 Paginated API responses
- 🆔 UUID-based primary keys
- 🔄 Database transactions for data consistency
- ⚡ Query optimization using `select_related()`, `prefetch_related()`, and `annotate()`
- 🛡️ Custom middleware
- ❌ Consistent API validation and error handling

---

## 🛠️ Tech Stack

| Technology | Purpose |
|---|---|
| Python | Programming language |
| Django | Backend web framework |
| Django REST Framework | REST API development |
| PostgreSQL | Relational database |
| Django ORM | Database operations |
| JWT Authentication | Secure API authentication |
| Python Decouple / dotenv | Environment configuration |
| Postman | API testing |
| Git & GitHub | Version control |

---

# 🚀 Getting Started

Follow these instructions to set up and run the project locally.

## 1. Clone the Repository

Open your terminal or PowerShell and run:

```bash
git clone <repository-url>
```

Navigate to the project directory:

```bash
cd collab_docs
```

## 2. Create a Virtual Environment

Create a Python virtual environment:

```bash
python -m venv .venv
```

Activate the virtual environment.

**Windows:**

```bash
.venv\Scripts\activate
```

**Linux / macOS:**

```bash
source .venv/bin/activate
```

## 3. Install Dependencies

Install all required Python packages:

```bash
pip install -r requirements.txt
```

## 4. Configure Environment Variables

The project uses environment variables to manage database credentials, Django settings, authentication secrets, and other configurations.

A sample environment configuration is provided in:

```text
.env.example
```

Create a `.env` file in the project root directory.

**Windows:**

```bash
copy .env.example .env
```

**Linux / macOS:**

```bash
cp .env.example .env
```

Update the values in `.env` according to your local environment.

Make sure to configure:

- JWT secret key
- PostgreSQL database name
- PostgreSQL username
- PostgreSQL password
- Database host
- Database port
- Other required application settings

**Important:**
- Never commit your actual `.env` file to GitHub.
- The `.env.example` file contains sample configuration values.
- Keep sensitive credentials secure.

## 5. Configure PostgreSQL

CollabDocs uses PostgreSQL as its primary database.

Make sure PostgreSQL is installed and running on your system.

Create a database for the project:

```sql
CREATE DATABASE collab_docs_db;
```

Configure the database credentials in your `.env` file using the variable names specified in `.env.example`.

Ensure that the database name, username, password, host, and port match your local PostgreSQL configuration.

---

# 🗄️ Database Migrations

Django migrations are used to create and update database tables based on the application models.

## 1. Generate Migrations

To generate migration files for model changes:

```bash
python manage.py makemigrations
```

## 2. Apply Migrations

Apply all pending migrations to the PostgreSQL database:

```bash
python manage.py migrate
```

Django will create the required database tables and relationships.

## 3. Check Migration Status

To view the migration status:

```bash
python manage.py showmigrations
```

## 4. Create a Superuser (Optional)

To access the Django administration panel:

```bash
python manage.py createsuperuser
```

Follow the prompts to create an administrator account.

**Note:** Migration files should be committed to the repository so that other developers can apply the same database schema.

---

# ▶️ Run the Project

Once the environment and database are configured, start the Django development server:

```bash
python manage.py runserver
```

The application will be available at:

```text
http://127.0.0.1:8000/
```

The API endpoints are available under:

```text
http://127.0.0.1:8000/api/
```

---

# 🧪 Running Automated Tests

From the project root, run the Django test suite with:

```powershell
python manage.py test docs
```

To keep Django's test database after the run for inspection in pgAdmin, add `--keepdb`:

```powershell
python manage.py test docs --keepdb
```

The API tests use Django's test case transaction handling, so their data is rolled back; `--keepdb` keeps the database itself, not the test records.

---

# 📁 Project Structure

The Django project is organized into a `config` package for project configuration and a `docs` app for the API implementation.

```text
collab_docs/
├── config/
│   ├── __init__.py
│   ├── asgi.py
│   ├── settings.py
│   ├── urls.py
│   └── wsgi.py
├── docs/
│   ├── migrations/
│   │   ├── __init__.py
│   │   ├── 0001_initial.py
│   │   ├── 0002_user_password_authsession.py
│   │   └── 0003_auditlog_document_comment_tag_documentversion.py
│   ├── __init__.py
│   ├── admin.py
│   ├── apps.py
│   ├── error_constants.py
│   ├── errors.py
│   ├── jwt_auth.py
│   ├── middleware.py
│   ├── models.py
│   ├── serializers.py
│   ├── signals.py
│   ├── tests.py
│   ├── urls.py
│   └── views.py
├── .env.example
├── .gitignore
├── Collaborative_Docs_API.postman_collection.json
├── db.sqlite3
├── manage.py
├── README.md
└── requirements.txt
```

---

# 🔌 API Modules

All API endpoints accept and return JSON.

The API is organized into the following modules:

| Module | Description |
|---|---|
| Users | User registration, retrieval, and management |
| Workspaces | Create, retrieve, update, and manage workspaces |
| Workspaces Members | Create, retrieve and manage workspace Members |
| Documents | Document creation, retrieval, updating, and filtering |
| Document Versions | Maintain and retrieve document version history |
| Comments | Add and manage document comments |
| Tags | Create and manage document tags |
| Audit Logs | Track and retrieve application activities |

---

## 📄 Document Management

Documents are associated with workspaces and support different statuses.

Key capabilities include:

- Create and update documents.
- Retrieve documents by ID.
- Filter documents by workspace.
- Filter documents by status.
- Filter documents by tag name.
- Search documents by title.
- Retrieve document version history.
- Paginate document listing responses.

### Example API

| Method | Endpoint | Description |
|---|---|---|
| GET | `/api/documents/` | List documents |
| POST | `/api/documents/` | Create a document |
| GET | `/api/documents/{id}/` | Retrieve a document |
| PUT | `/api/documents/{id}/` | Update a document |
| PATCH | `/api/documents/{id}/` | Partially update a document |
| DELETE | `/api/documents/{id}/` | Delete a document |
| GET | `/api/documents/{id}/versions/` | Retrieve document versions |

### Document Filtering

Documents can be filtered using query parameters.

Example:

```http
GET /api/documents/?workspace=<workspace_uuid>
```

```http
GET /api/documents/?status=published
```

```http
GET /api/documents/?tag=python
```

```http
GET /api/documents/?search=project
```

Pagination example:

```http
GET /api/documents/?page=1&page_size=10
```

---

# 🔐 Role-Based Access Control (RBAC)

CollabDocs implements role-based permissions to manage workspace and document access.

Workspace membership determines what actions collaborators can perform.

The permission system ensures that users can access resources and perform operations according to their assigned roles.

Access is validated at the API level to prevent unauthorized operations.

---

# 📝 Document Versioning

CollabDocs maintains document version history to preserve previous document content.

Whenever a document is updated, its version history can be maintained for future reference.

Version information includes:

- Document reference
- Version number
- Content snapshot
- User who saved the version
- Timestamp

Example:

```http
GET /api/documents/{id}/versions/
```

The endpoint retrieves the document's versions in their respective version-number order.

---

# ⚙️ Backend Design & Implementation

The project incorporates several backend engineering concepts.

### 1. Database Transactions

Django database transactions are used to maintain data consistency when multiple database operations need to succeed or fail together.

Example:

```python
from django.db import transaction

with transaction.atomic():
    # Related database operations
    pass
```

### 2. Query Optimization

Django ORM optimization techniques are used to reduce unnecessary database queries.

Techniques include:

- `select_related()` – Optimize foreign-key and one-to-one relationships.
- `prefetch_related()` – Optimize reverse and many-to-many relationships.
- `annotate()` – Add calculated values to querysets.
- `Count()` – Calculate related object counts.
- `Q()` – Construct complex query conditions.

### 3. Django Signals

Django signals in `docs/signals.py` keep document audit logging in sync with document changes. A `pre_save` receiver records whether a document is being created, and a `post_save` receiver creates an `AuditLog` entry with the actor, action (`created` or `updated`), model name, and document ID. Signals are loaded when the `docs` app starts via `DocsConfig.ready()`.

### 4. Custom Middleware

Custom middleware is implemented to handle request/response processing and application-level functionality.

### 5. Validation & Error Handling

Serializers are used to validate incoming request data.

The API provides meaningful HTTP status codes and consistent error responses for validation failures, missing resources, and permission-related errors.

### 6. UUID Primary Keys

UUIDs are used as primary keys for application models instead of sequential integer identifiers.

This provides globally unique resource identifiers.

---

# 🧪 API Testing with Postman

Postman is used as the API client for testing all CollabDocs endpoints.

A Postman Collection (`.json`) is included in the repository.

The collection covers all **17 API endpoints** and contains:

- Organized API requests.
- Sample request bodies for POST endpoints.
- Sample request bodies for PUT endpoints.
- Separate folders for different API modules.
- Requests for successful API operations.
- Requests for validation and error scenarios.

### Postman Collection Structure

The collection is organized into the following folders:

```text
Collaborative Docs API
│
├── Authentication
│
├── Users
│
├── Workspaces
│
├── Documents
│
├── Comments
│
├── Tags
│
└── Audit Logs
```

### Import Postman Collection

1. Open Postman.
2. Click **Import**.
3. Select the CollabDocs Postman Collection `.json` file from the repository.
4. Import the collection.
5. Configure the base URL and authentication details if required.
6. Execute the requests to test the APIs.

**Base URL:**

```text
http://127.0.0.1:8000/api/
```

The collection can be used to verify API functionality, request validation, authentication, authorization, and error handling.

---

# 🧠 Key Learning Outcomes

This project demonstrates practical implementation of:

- Python and Django
- Django REST Framework
- REST API architecture
- PostgreSQL database integration
- Django ORM
- Database relationships and constraints
- UUID-based primary keys
- Authentication and authorization
- Role-based access control
- Document versioning
- Database transactions
- Custom middleware
- Query optimization
- API validation and error handling
- Postman API testing
- Git-based collaborative development

---

# 👩‍💻 Project Information

**Project Name:** CollabDocs

**Project Type:** Backend REST API

**Framework:** Django REST Framework

**Database:** PostgreSQL

**API Client:** Postman

CollabDocs was developed as a collaborative backend engineering project to practice real-world API development, database design, authorization, and backend architecture.

## Demo

[Watch the CollabDocs demo - Part1](https://www.loom.com/share/6a3a4ab562644660827f6b0f6b59ecba)

[Watch the CollabDocs demo - Part2](https://www.loom.com/share/9cf54edbd38b4bb498d2e64f65caa04b)

---
