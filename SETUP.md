# SupportIQ backend setup

Needs: Python 3.10, PostgreSQL 17, NVIDIA GPU with CUDA.
Get separately (not in git): backend/models folder and the SupportIQ_import folder.

1. Create an empty PostgreSQL database and user.
2. Create backend/.env with DATABASE_URL and JWT_SECRET_KEY.
3. In backend:
   py -3.10 -m venv venv
   ./venv/Scripts/Activate.ps1
   pip install -r requirements.txt
   python train_classifiers.py
   alembic upgrade head
   python import_catalog.py D:/SupportIQ_import/catalog
   python import_images.py D:/SupportIQ_import/catalog_images
   python seed_categories.py
   python generate_catalog.py --full
   uvicorn app.main:app

Admin: sign up through /auth/signup, then set is_admin = true for that user in the database.
Web frontends must run on port 3000 or 5173.
