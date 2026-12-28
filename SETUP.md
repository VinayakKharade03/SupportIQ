# SupportIQ setup (Windows, PowerShell)

## 1. Install first
- Python 3.10, PostgreSQL 17, Git
- NVIDIA GPU (6 GB), CUDA 12.4, Visual Studio Build Tools (C++)
- Flutter 3.35.3 exactly (newer versions fail to compile the web app):
  git clone -b 3.35.3 https://github.com/flutter/flutter.git C:\flutter-3.35.3

## 2. Get from the project owner (not in git)
- backend\models folder
- SupportIQ_import folder

## 3. Database
In psql or pgAdmin:
  CREATE USER supportiq_app WITH PASSWORD 'choose-one';
  CREATE DATABASE supportiq_db OWNER supportiq_app;

Create backend\.env:
  DATABASE_URL=postgresql://supportiq_app:choose-one@localhost:5432/supportiq_db
  JWT_SECRET_KEY=any-long-random-text

## 4. Backend
  git clone https://github.com/VinayakKharade03/SupportIQ.git
  cd SupportIQ\backend
  py -3.10 -m venv venv
  .\venv\Scripts\Activate.ps1
  pip install -r requirements.txt
  $env:CMAKE_ARGS="-DGGML_CUDA=on"; pip install llama-cpp-python==0.3.35 --no-cache-dir
  $env:GGML_CUDA="1"; pip install pywhispercpp==1.5.1 --no-binary pywhispercpp --no-cache-dir
  python train_classifiers.py
  alembic upgrade head
  python import_catalog.py C:\SupportIQ_import\catalog
  python import_images.py C:\SupportIQ_import\catalog_images
  python seed_categories.py
  python generate_catalog.py --full
  uvicorn app.main:app

The first run needs internet (speech and search models download).
Wait for "TTS cache ready".

## 5. Apps (new terminal, in SupportIQ\frontend)
  C:\flutter-3.35.3\bin\flutter.bat pub get
  Customer: C:\flutter-3.35.3\bin\flutter.bat run -d chrome --web-port 3000
  Admin:    C:\flutter-3.35.3\bin\flutter.bat run -d chrome --web-port 5173 -t lib/main_admin.dart

## 6. Admin account
Sign up through http://127.0.0.1:8000/docs (/auth/signup), then in psql:
  UPDATE users SET is_admin = true WHERE email = 'your@email';
