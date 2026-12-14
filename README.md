# Central Data Hub

เว็บแอปพลิเคชันต้นแบบสำหรับรวมข้อมูลจากหลายแหล่งเข้าสู่สำเนาฐานข้อมูลกลางแบบอ่านอย่างเดียว เพื่อให้เจ้าหน้าที่ค้นหา กรอง ดูรายละเอียด และติดตามความพร้อมของข้อมูลได้จากหน้าเดียว

โครงการเริ่มจากข้อมูลทะเบียนโบราณวัตถุที่อยู่ใน Excel/Google Sheets และออกแบบให้ขยายไปยังแหล่งข้อมูลของหลายฝ่ายในอนาคต โดยไม่แก้ไขข้อมูลต้นทาง

> สถานะปัจจุบัน: MVP สำหรับทดลองภายใน ยังไม่พร้อมใช้งาน production

## ความสามารถ

- **Data Explorer** — ค้นหาจากเลขทะเบียน เลขทะเบียนเดิม รายการ ชนิด อายุสมัย และประวัติที่มา พร้อมตัวกรองตามชีตและสถานะงาน
- **Detail** — แสดงรายละเอียดของระเบียน แหล่งที่มา สถานะการทำงาน และรายการเลขทะเบียนที่อาจซ้ำ
- **รูปภาพ** — แสดงภาพเมื่อคอลัมน์ `รูปภาพ` มี URL ที่เปิดได้ รวมถึง Google Drive share URL ที่แปลงเป็น image URL อัตโนมัติ
- **Dashboard** — สรุปจำนวนระเบียน ความครบถ้วนของข้อมูล และสถานะงานตามชีตต้นทาง
- **Data Catalog** — แสดงแหล่งข้อมูล จำนวนระเบียน สถานะ sync ล่าสุด และประเด็นคุณภาพข้อมูล
- **คุณภาพข้อมูล** — รวมประเด็นที่ระบบพบจากการ import/sync เช่น เลขทะเบียนหาย, `record_id` ซ้ำ หรือหัวตารางไม่รู้จัก พร้อมลิงก์กลับไปยังระเบียนที่เกี่ยวข้อง
- **หน้าจัดการข้อมูล** — เพิ่ม แก้ไข และลบระเบียนในสำเนากลางหลังปลดล็อกด้วยรหัสผ่านผู้ดูแล
- **Traceability** — เก็บชื่อชีต เลขแถวต้นทาง ข้อมูลต้นฉบับที่นำเข้า และประวัติการ import เพื่อย้อนตรวจได้
- **Audit log** — เก็บประวัติการสร้าง แก้ไข และลบที่ทำผ่านหน้าผู้ดูแล
- **Idempotent import** — นำเข้าไฟล์เดิมซ้ำได้โดยไม่สร้างระเบียนซ้ำ; ระบบจะข้ามแถวที่ไม่มีการเปลี่ยนแปลง

## สถาปัตยกรรม

```text
Excel / Google Sheets ของแต่ละฝ่าย
              │
              ▼
      Import / Sync service
      - validate
      - normalize
      - data-quality checks
              │
              ▼
        PostgreSQL + pgvector
        - records
        - data sources
        - sync history
              │
              ▼
           FastAPI API
              │
              ▼
        Web interface
```

## Tech stack

- Backend: Python, FastAPI, SQLAlchemy
- Database: PostgreSQL 16 with pgvector (Docker) หรือ SQLite สำหรับ local demo
- Import / sync: openpyxl, Google Sheets API (read-only)
- Frontend: HTML, CSS และ JavaScript แบบไม่มี framework
- Container: Docker Compose

## เริ่มต้นใช้งานด้วย Docker

### สิ่งที่ต้องมี

- [Docker Desktop](https://www.docker.com/products/docker-desktop/)
- Git (เฉพาะกรณี clone จาก GitHub)

### 1. Clone และเปิดโฟลเดอร์โครงการ

```powershell
git clone <repository-url>
cd Central-data-hub
```

### 2. เริ่มระบบ

ก่อนเปิดครั้งแรก คัดลอก `.env.example` เป็น `.env` แล้วตั้ง `POSTGRES_PASSWORD` เป็นรหัสสุ่มที่มีแต่ตัวอักษรอังกฤษและตัวเลข (ถ้าไม่ตั้ง Docker Compose จะไม่เริ่ม)

```powershell
docker compose up -d --build
```

ฐานข้อมูล (พอร์ต 5433) และระบบทดลอง (พอร์ต 8001) เปิดให้เข้าจากเครื่องนี้เท่านั้น เครื่องอื่นเข้าได้เฉพาะเว็บพอร์ต 8000

ตรวจสอบสถานะ:

```powershell
docker compose ps
```

ควรเห็นทั้ง `db` และ `web` มีสถานะ `Up` โดย `db` ต้องเป็น `healthy`

### 3. นำเข้าไฟล์ Excel

คำสั่งนี้ mount ไฟล์จากเครื่องเข้าสู่ container แบบอ่านอย่างเดียว (`:ro`) ดังนั้นระบบจะไม่แก้ไขไฟล์ต้นฉบับ

```powershell
docker compose run --rm -v "C:\path\to\your-file.xlsx:/imports/source.xlsx:ro" web python -m app.import_workbook /imports/source.xlsx
```

ตัวอย่างสำหรับไฟล์บน Desktop:

```powershell
docker compose run --rm -v "C:\Users\Supakon\Desktop\บัญชีเดินทุ่ง.xlsx:/imports/source.xlsx:ro" web python -m app.import_workbook /imports/source.xlsx
```

เมื่อ import สำเร็จ ระบบจะแสดงจำนวน `inserted`, `updated` และ `skipped`

### 4. เปิดเว็บไซต์

ไปที่ [http://127.0.0.1:8000](http://127.0.0.1:8000)

หากเพิ่งอัปเดต frontend แต่ Chrome ยังแสดงหน้าเดิม ให้เปิด URL ใหม่พร้อม query ชั่วคราว เช่น:

```text
http://127.0.0.1:8000/?refresh=latest
```

## ใช้งานจากคอมพิวเตอร์กลางในเครือข่ายภายใน

เมื่อต้องให้เจ้าหน้าที่หลายคนเข้าใช้ ให้ติดตั้งระบบไว้บนคอมพิวเตอร์กลางที่เปิดในเวลางาน แล้วให้เจ้าหน้าที่เข้าเว็บผ่าน IP หรือชื่อเครื่องของคอมพิวเตอร์นั้นแทน `127.0.0.1` เช่น `http://192.168.1.50:8000`

มีไฟล์เริ่มระบบอัตโนมัติและคู่มือสำหรับผู้ดูแลที่ [docs/คู่มือคอมพิวเตอร์กลาง.md](docs/คู่มือคอมพิวเตอร์กลาง.md) หลังติดตั้งครั้งเดียว เจ้าหน้าที่ทั่วไปใช้เพียง URL ผ่านเบราว์เซอร์ ไม่ต้องเปิด Terminal หรือ Docker Desktop

## คำสั่ง Docker ที่ใช้บ่อย

| งาน | คำสั่ง |
|---|---|
| เริ่มระบบ | `docker compose up -d` |
| rebuild หลังแก้โค้ด | `docker compose up -d --build --force-recreate` |
| ดู log ของเว็บ | `docker compose logs web --tail 100` |
| ดูสถานะ container | `docker compose ps` |
| หยุดระบบ | `docker compose down` |

`docker compose down` จะไม่ลบข้อมูล PostgreSQL volume โดยปกติ หลีกเลี่ยง `docker compose down -v` หากยังต้องการเก็บข้อมูลทดสอบ

## เริ่มต้นใช้งานแบบ local demo (ไม่ใช้ Docker)

วิธีนี้ใช้ SQLite ในโฟลเดอร์ `data/` เหมาะกับการพัฒนาและทดลองคนเดียว

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
$env:PYTHONPATH = "backend"
.\.venv\Scripts\python.exe -m app.import_workbook "C:\path\to\your-file.xlsx"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

เปิด [http://127.0.0.1:8000](http://127.0.0.1:8000)

> ไม่จำเป็นต้อง activate virtual environment จึงไม่ติดปัญหา PowerShell execution policy

## รูปภาพในระเบียน

ระบบจะแสดงรูปภาพได้เมื่อคอลัมน์ `รูปภาพ` มี URL `http://` หรือ `https://` ที่ browser เข้าถึงได้ เช่น URL ของ object storage หรือ Google Drive ที่ตั้ง permission ถูกต้อง

- สถานะ `ถ่ายภาพแล้ว` เป็นเพียง workflow status และไม่ใช่ไฟล์ภาพ
- รูปที่ฝังลงใน Excel จะถูกดึงออกมาเมื่อ anchor อยู่ในคอลัมน์ที่มีหัวข้อ `รูปภาพ` ของชีตนั้น ระบบหา column นี้จากชื่อหัวตาราง จึงรองรับทั้ง G, H หรือคอลัมน์อื่น
- หากพบรูปมากกว่า 1 รูปในช่องเดียวกัน ระบบจะไม่เดาเลือกภาพ แต่บันทึกเป็นประเด็นให้เจ้าหน้าที่ตรวจสอบ
- Google Sheets รองรับ URL ในช่อง `รูปภาพ` และสูตร `=IMAGE("URL")`; ระบบจะอ่าน URL จากสูตรดังกล่าวตอน sync
- รูปที่แทรก/ลากวางเป็นวัตถุใน Google Sheets ไม่ได้มี URL ที่ API อ่านได้อย่างสม่ำเสมอ จึงไม่ควรใช้เป็นแหล่งภาพหลักของระบบ
- สำหรับข้อมูลจริง ให้ใช้ URL ที่จัดการสิทธิ์แล้ว หรืออัปโหลดภาพเข้าสู่พื้นที่เก็บภาพกลางของระบบตามหัวข้อถัดไป

### ฐานภาพกลางสำหรับ AI (Step 1)

ผู้ดูแลสามารถเปิดระเบียนที่มีอยู่ในหน้า **จัดการข้อมูล** แล้วเลือก `อัปโหลดภาพ` เพื่อเก็บสำเนา JPEG, PNG, GIF หรือ WebP (ไม่เกิน 10 MB) ใน Central Data Hub ได้ ภาพจะมี URL ภายในระบบ (`/media/...`) และไม่เขียนกลับไปเปลี่ยน Google Sheets ต้นทาง

- เพิ่มคอลัมน์ `image_url` หรือ `ลิงก์รูปภาพ` ใน Google Sheets ได้ ระบบอ่านเป็นภาพเช่นเดียวกับคอลัมน์ `รูปภาพ`
- หากระเบียนจาก Google Sheets ไม่มี URL รูป ระบบจะรักษาภาพกลางที่ผู้ดูแลอัปโหลดไว้แม้มีการ sync ข้อมูลใหม่
- ภาพกลางคือชุดข้อมูลที่ใช้เตรียมสร้าง embedding และค้นหาความคล้ายของภาพในขั้นตอน AI ถัดไป
- Google Drive file ต้องอนุญาตให้ผู้ใช้เว็บเปิดดูได้ มิฉะนั้น browser จะไม่สามารถแสดงภาพ

### นำภาพเข้าจำนวนมากด้วย `record_id`

เมื่อชีตมีคอลัมน์ `record_id` ที่คงที่แล้ว ผู้ดูแลสามารถอัปโหลดภาพหลายไฟล์เข้าสู่คลังภาพกลางได้จากหน้า **จัดการข้อมูล → นำภาพเข้าจำนวนมากสำหรับ AI** โดยไม่แก้ข้อมูลใน Google Sheets

1. เลือกแหล่งข้อมูลและชีตที่ต้องการ
2. ตั้งชื่อไฟล์ให้ตรงกับ `record_id` ทุกตัวอักษร เช่น ระเบียน `ARC-69-0001` ใช้ไฟล์ `ARC-69-0001.jpg`
3. เลือกได้สูงสุด 100 ไฟล์ หรือรวมไม่เกิน 100 MB ต่อครั้ง (แต่ละไฟล์ไม่เกิน 10 MB)
4. ระบบจะแสดงรายการที่จับคู่ไม่พบหรือไฟล์ที่ข้ามให้ตรวจสอบ ส่วนภาพที่จับคู่สำเร็จจะปรากฏในหน้ารายละเอียดและพร้อมสำหรับขั้นตอน AI

การอัปโหลดชุดนี้แทนภาพเดิมของระเบียนเฉพาะรายการที่ชื่อไฟล์จับคู่สำเร็จเท่านั้น ภาพและ audit log เก็บใน Central Data Hub ไม่ถูกส่งกลับไปที่ชีตต้นทาง

## เปิดใช้หน้าจัดการข้อมูล

หน้าจัดการใช้แก้เฉพาะ **สำเนากลาง** ในระบบนี้ ไม่ได้เขียนกลับไปยัง Excel หรือ Google Sheets ต้นทาง เพื่อป้องกันการแก้ข้อมูลของแต่ละฝ่ายโดยไม่ตั้งใจ

ผู้ดูแลยังสามารถเปิดแท็บ **คุณภาพข้อมูล** เพื่อทำเครื่องหมายว่าแต่ละประเด็นได้รับการตรวจแล้วได้ การกดปิดประเด็นไม่ได้ลบหรือแก้ไขข้อมูลต้นทาง และมี audit log เก็บไว้เสมอ หากปัญหากลับมาอีกครั้ง สามารถเปิดประเด็นเดิมกลับมาตรวจสอบได้

1. Rebuild ระบบก่อนหนึ่งครั้ง:

```powershell
docker compose up -d --build --force-recreate
```

2. สร้าง password hash และ session secret โดยคำสั่งนี้จะถามรหัสผ่าน (อย่างน้อย 12 ตัวอักษร) และแสดงค่า 2 บรรทัด โดยไม่บันทึกรหัสผ่านลงไฟล์เอง:

```powershell
docker compose run --rm -it web python -m app.generate_admin_credentials
```

3. เปิดไฟล์ `.env` ในโฟลเดอร์โครงการ แล้ววางสองบรรทัดที่คำสั่งแสดง เช่น:

```text
ADMIN_PASSWORD_HASH='pbkdf2_sha256$...'
ADMIN_SESSION_SECRET=...
ADMIN_SESSION_TTL_SECONDS=28800
```

4. Recreate web container เพื่อให้อ่านค่าล่าสุด:

```powershell
docker compose up -d --force-recreate
```

5. เปิดเว็บ แล้วเลือกแท็บ **จัดการข้อมูล** เว้นช่องชื่อผู้ใช้ว่าง แล้วกรอกรหัสผ่านที่ตั้งไว้ (รหัสผ่านร่วม)

### บัญชีผู้ใช้รายคน

รหัสผ่านร่วมใน `.env` มีไว้ตั้งค่าครั้งแรกเท่านั้น หลัง login ด้วยรหัสผ่านร่วม ให้เปิดส่วน **บัญชีผู้ใช้** แล้วสร้างบัญชีผู้ดูแลระบบของตัวเอง **ทันทีที่มีบัญชีผู้ดูแลบัญชีแรก รหัสผ่านร่วมจะใช้ไม่ได้** (session ที่ login ด้วยรหัสผ่านร่วมจะหลุดด้วย) จากนั้น login ด้วยชื่อผู้ใช้ของตัวเอง

| บทบาท | ทำอะไรได้ |
|---|---|
| ผู้ดูแลระบบ (`admin`) | ทุกอย่าง: แก้ระเบียน, แหล่งข้อมูล, นำภาพเข้า, บัญชีผู้ใช้ และงานของผู้ตรวจข้อมูล |
| ผู้ตรวจข้อมูล (`reviewer`) | อนุมัติ/ปฏิเสธ/ยกเลิกคู่ทะเบียน–ตำแหน่ง (ทีละคู่และเป็นชุด), ปิดประเด็นคุณภาพข้อมูล, ดาวน์โหลดรายงานขอข้อมูลเพิ่ม |
| ผู้ดูอย่างเดียว (`viewer`) | เข้าสู่ระบบได้ แต่แก้ไขอะไรไม่ได้ |

- audit log และผลตรวจคู่บันทึกชื่อผู้ใช้ที่ทำรายการจริง
- ผู้ดูแลตั้งรหัสผ่านใหม่ให้ผู้ที่ลืมได้ ผู้ใช้ควรเปลี่ยนเองที่ **เปลี่ยนรหัสผ่านของฉัน** หลังเข้าสู่ระบบ
- ปิดบัญชีแล้วผู้ใช้ออกจากระบบทันที แต่ประวัติการทำงานยังอยู่; ระบบไม่ยอมให้ปิดหรือลดบทบาทผู้ดูแลระบบคนสุดท้าย

การแก้ไขระเบียนจาก Excel/Google Sheets จะถูกเก็บใน Audit log และยังอยู่ต่อเมื่อแถวต้นทางไม่เปลี่ยน แต่หาก sync ในอนาคตพบว่าแถวต้นทางมีข้อมูลใหม่ ระบบจะใช้ข้อมูลใหม่จากต้นทางแทนค่าในสำเนากลาง ส่วนระเบียนที่เพิ่มจากหน้าผู้ดูแลจะอยู่ใต้แหล่งข้อมูล `แก้ไขโดยเจ้าหน้าที่` และการลบระเบียนจากแหล่งข้อมูลที่ sync อาจถูกนำเข้ากลับมาได้ในการ sync รอบถัดไป

## โครงสร้างโครงการ

```text
central-data-hub/
├── backend/
│   ├── app/
│   │   ├── main.py             # Creates the app: routers, static files, background sync
│   │   ├── routers/            # HTTP routes, one module per area (records, dashboard,
│   │   │                       #   quality, locations, admin_auth, admin_sources, admin_records)
│   │   ├── services/           # Shared logic: filters, location matching, cache, audit, Google guards
│   │   ├── schemas.py          # Request bodies
│   │   ├── dependencies.py     # Database session and administrator check
│   │   ├── models.py           # Database schema
│   │   ├── normalization.py    # Data and image URL normalization
│   │   ├── import_workbook.py  # Excel import command
│   │   ├── configure_google_sheet.py # Register an approved Google Sheets tab
│   │   └── sync_google_sheet.py      # Read-only Google Sheets sync command
│   ├── tests/                  # pytest suite (uses a temporary SQLite database)
│   ├── Dockerfile
│   ├── pyproject.toml          # pytest and ruff settings
│   ├── requirements.txt
│   └── requirements-dev.txt    # + pytest, httpx, ruff
├── scripts/
│   └── api_snapshot.py         # Record/compare read-only API responses around a refactor
├── frontend/
│   ├── templates/             # Jinja page shell, partials, and sections
│   ├── js/                    # Browser modules: core, views, and main entry
│   └── css/                   # base.css plus one stylesheet per page
├── docker-compose.yml
└── .env.example
```

## ทดสอบโค้ด

ชุดทดสอบใช้ฐานข้อมูล SQLite ชั่วคราว จึงไม่แตะข้อมูลจริงใน PostgreSQL รันใน container เดียวกับระบบได้เลย

```powershell
$backend = (Resolve-Path backend).Path
docker compose run --rm --no-deps -v "${backend}:/app/backend" -w /app/backend web sh -c "pip install -q -r requirements-dev.txt && ruff check app tests && python -m pytest"
```

ก่อนปรับโครงสร้างโค้ดครั้งใหญ่ ให้บันทึกผลของ API แบบอ่านอย่างเดียวไว้ แล้วเทียบอีกครั้งหลังแก้ (ต้องเปิดระบบไว้ที่ `localhost:8000` และข้อมูลต้องเหมือนเดิม)

```powershell
python scripts\api_snapshot.py record $env:TEMP\api-before
python scripts\api_snapshot.py compare $env:TEMP\api-before
```

## โครงสร้างฐานข้อมูล (migration)

ระบบใช้ Alembic (`backend/migrations/`) และอัปเดตโครงสร้างตารางเองทุกครั้งที่ web container เริ่มทำงาน ฐานข้อมูลที่สร้างก่อนมี migration จะถูกบันทึกว่าอยู่ที่รุ่น `0001_baseline` โดยไม่สร้างตารางซ้ำ

เมื่อแก้ `backend/app/models.py` ให้สร้าง migration ใหม่ ตรวจไฟล์ที่ได้ แล้ว commit คู่กับการแก้ model:

```powershell
$backend = (Resolve-Path backend).Path
docker compose run --rm --no-deps -v "${backend}:/app/backend" -w /app/backend web alembic revision --autogenerate -m "อธิบายการเปลี่ยนแปลง"
```

อัปเดตฐานข้อมูลด้วยมือ (ปกติไม่ต้อง เพราะทำตอนเริ่มระบบ): `docker compose exec web python -m app.db_upgrade`

ก่อนเปลี่ยนโครงสร้างฐานข้อมูลจริง ให้ backup ก่อนเสมอ:

```powershell
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > data\backups\central_data_hub-before-change.dump
```

## Backup อัตโนมัติ

service `backup` สำรองฐานข้อมูลวันละครั้งไว้ที่ `data/backups/central_data_hub-<วันเวลา>-auto.dump` (และทันทีที่ service เริ่ม) เก็บย้อนหลัง 14 วัน ไฟล์ที่ backup ด้วยมือในโฟลเดอร์เดียวกันไม่ถูกลบ ปรับรอบและจำนวนวันได้ด้วย `BACKUP_INTERVAL_SECONDS` และ `BACKUP_KEEP_DAYS` ใน `.env`

```powershell
docker compose up -d backup
docker compose logs backup --tail 5
```

ทดสอบว่า backup ล่าสุด restore ได้จริง (restore ลงฐานชั่วคราว นับแถวทุกตารางเทียบกับฐานจริง แล้วลบทิ้ง ฐานจริงถูกอ่านอย่างเดียว):

```powershell
docker compose exec backup sh /scripts/restore-check.sh
```

กู้คืนจริง (เขียนทับฐานข้อมูลปัจจุบัน — หยุด web ก่อน และ backup ฐานปัจจุบันไว้อีกชุด):

```powershell
docker compose stop web
docker compose exec backup sh -c 'pg_restore --clean --if-exists --no-owner --dbname="$PGDATABASE" /backups/<ไฟล์>.dump'
docker compose start web
```

> `data/backups/` อยู่ในเครื่องเดียวกับฐานข้อมูล ถ้าเครื่องเสียจะหายพร้อมกัน ควรคัดลอกโฟลเดอร์นี้ (และ `data/images/`) ไปที่อื่นเป็นระยะ

## ระบบทดลองนำเข้า (trial)

ใช้ทดสอบการนำเข้าไฟล์ Excel ชุดใหม่ก่อนนำเข้าระบบหลัก มีฐานข้อมูลของตัวเอง (`central_data_hub_trial`) และโฟลเดอร์ภาพแยก (`data/trial-images`) เปิดที่ [http://localhost:8001](http://localhost:8001) ข้อมูลในระบบหลักไม่ถูกแตะ

ครั้งแรกให้สร้างฐานข้อมูลทดลองก่อน:

```powershell
docker compose exec db createdb -U central_data_hub central_data_hub_trial
```

เปิดระบบทดลอง (อ่านไฟล์ Excel จากโฟลเดอร์ `..\RawData` แบบอ่านอย่างเดียว เปลี่ยนได้ด้วย `RAWDATA_DIR` ใน `.env`):

```powershell
docker compose --profile trial up -d --build web-trial
```

นำเข้าด้วย import profile (รายละเอียดรูปแบบอยู่ใน [backend/import_profiles/README.md](backend/import_profiles/README.md)):

```powershell
docker compose --profile trial run --rm web-trial python -m app.import_profile backend/import_profiles --dry-run
docker compose --profile trial run --rm web-trial python -m app.import_profile backend/import_profiles
```

ล้างฐานทดลองเพื่อเริ่มใหม่: ลบแล้วสร้างใหม่ด้วย `dropdb`/`createdb` ระบบจะสร้างตารางเองตอนเปิด `web-trial`

## การจัดการข้อมูลและข้อจำกัด

- Import ปัจจุบันรองรับไฟล์ `.xlsx`
- ระบบเก็บแถวข้อมูลตาม `source / sheet / row` เพื่อรักษาที่มา
- เลขทะเบียนซ้ำจะถูกแสดงเป็น candidate สำหรับตรวจสอบ ไม่ถูก merge อัตโนมัติ
- Google Sheets connector อ่านข้อมูลผ่าน Google Sheets API แบบ **read-only** เท่านั้น และต้องมีแหล่งข้อมูลใน Data Catalog ก่อนจึงจะสั่ง sync ได้
- MVP รองรับหัวตารางที่แถวแรกของ range (`A:ZZ`) โดยแนะนำให้มีคอลัมน์ `record_id` ที่คงที่สำหรับแต่ละรายการ เพื่อรองรับการย้ายหรือเรียงแถวโดยข้อมูลไม่สลับกัน
- ยังไม่มีระบบ login, SSO, RBAC หรือ audit retention ที่เพียงพอสำหรับ production

## Google Sheets read-only sync (Pilot)

ใช้กับ Google Sheets ที่เจ้าของข้อมูลอนุมัติเท่านั้น ระบบไม่มีหน้าสำหรับวาง credential หรือ URL ของชีต และ credential จะไม่ถูกบันทึกลงฐานข้อมูล

1. เลือกชีตทดสอบ 1 ชุด ระบุเจ้าของข้อมูล และเตรียมหัวคอลัมน์ที่ระบบรู้จัก เช่น `เลขทะเบียน`, `รายการ`, `ชนิด` โดยให้หัวตารางอยู่แถวแรกของช่วงข้อมูล
2. สร้าง Google service account สำหรับงานนี้ แล้วแชร์เฉพาะ spreadsheet ทดสอบให้ email ของ service account ในสิทธิ์ **Viewer**
3. Rebuild เพื่อให้ container มี Google Sheets library:

```powershell
docker compose up -d --build --force-recreate
```

4. ลงทะเบียนชีตไว้ใน Data Catalog (คำสั่งนี้ยังไม่อ่านข้อมูลจาก Google):

```powershell
docker compose run --rm web python -m app.configure_google_sheet --source-name "ทะเบียนโบราณวัตถุ ฝ่ายตัวอย่าง" --spreadsheet-id "SPREADSHEET_ID" --sheet "Sheet1" --read-range "A:ZZ" --owner "ชื่อฝ่าย"
```

`SPREADSHEET_ID` คือข้อความระหว่าง `/d/` และ `/edit` ใน URL ของ Google Sheets ไม่ใช่ URL ทั้งเส้น

5. นำไฟล์ service-account JSON จากตำแหน่งที่ปลอดภัยมา mount เข้า container แบบอ่านอย่างเดียว แล้วทดสอบ **dry-run** ก่อน ทุกอย่างในคำสั่งนี้เป็นข้อมูลในเครื่องและไฟล์ credential จะไม่ถูกเขียนลง project:

```powershell
docker compose run --rm -v "C:\safe\google-service-account.json:/run/secrets/google-service-account.json:ro" -e GOOGLE_SHEETS_ENABLED=true -e GOOGLE_SERVICE_ACCOUNT_FILE=/run/secrets/google-service-account.json web python -m app.sync_google_sheet --source-name "ทะเบียนโบราณวัตถุ ฝ่ายตัวอย่าง" --dry-run
```

ผลลัพธ์ dry-run ต้องมี `ready_to_import: true` และรายชื่อ header ที่รู้จักก่อนดำเนินการต่อ หากขึ้น permission error ให้ตรวจว่าแชร์ชีตให้ service account แล้ว และหากขึ้นว่าไม่พบ header ให้ตรวจชื่อคอลัมน์หรือเพิ่ม field mapping ก่อน

6. เมื่อ dry-run ถูกต้อง ให้สั่งคำสั่งเดิมโดยตัด `--dry-run` ออก ระบบจะนำเข้าหรืออัปเดตเฉพาะข้อมูลที่เปลี่ยนไป และไม่แก้ไข Google Sheet ต้นทาง:

```powershell
docker compose run --rm -v "C:\safe\google-service-account.json:/run/secrets/google-service-account.json:ro" -e GOOGLE_SHEETS_ENABLED=true -e GOOGLE_SERVICE_ACCOUNT_FILE=/run/secrets/google-service-account.json web python -m app.sync_google_sheet --source-name "ทะเบียนโบราณวัตถุ ฝ่ายตัวอย่าง"
```

### สั่ง Sync จากหน้าเว็บ (เฉพาะผู้ดูแล)

หลังทดสอบด้วยคำสั่งจนถูกต้องแล้ว สามารถเปิดปุ่ม `Sync ข้อมูลล่าสุด` ในหน้า **Data Catalog** ได้ โดยปุ่มจะปรากฏเฉพาะเมื่อเข้าสู่หน้าจัดการข้อมูลด้วยรหัสผ่านแล้ว และทำงานกับ Google Sheets ที่ลงทะเบียนไว้เท่านั้น

1. คัดลอกไฟล์ตั้งค่าตัวอย่างเป็นไฟล์เฉพาะในเครื่อง (ไฟล์ใหม่นี้ถูก ignore โดย Git):

```powershell
Copy-Item docker-compose.google-sheets.yml.example docker-compose.google-sheets.yml
```

2. เปิด `.env` แล้วใส่พาธ **ไฟล์ JSON จริง** ในเครื่องของคุณ (ไม่ใช่โฟลเดอร์) เช่น:

```dotenv
GOOGLE_SERVICE_ACCOUNT_HOST_FILE=C:\safe\google-service-account.json
```

3. เปิดระบบโดยรวมไฟล์ตั้งค่า Google Sheets แล้วเปิดหน้าเว็บใหม่:

```powershell
docker compose -f docker-compose.yml -f docker-compose.google-sheets.yml up -d --build --force-recreate
```

4. เข้าสู่แท็บ **จัดการข้อมูล** เพื่อปลดล็อกด้วยรหัสผู้ดูแล แล้วไปที่ **Data Catalog** กด `Sync ข้อมูลล่าสุด` ที่แหล่งข้อมูล Google Sheets ที่ต้องการ ระบบจะแสดงผลจำนวนแถวที่อ่าน/เพิ่ม/อัปเดต/ข้าม และบันทึกเหตุการณ์ `sync` ในประวัติผู้ดูแล

ระบบจะอ่านข้อมูลแบบ read-only และไม่แก้ไข Google Sheets ต้นทาง เมื่อ sync สำเร็จ ระบบจะทำให้สำเนากลางตรงกับทุกแท็บที่ได้รับอนุมัติ: ระเบียนที่ถูกลบออกจาก Google Sheets จะถูกลบจากสำเนากลางของแท็บนั้นด้วย แต่จะไม่แตะข้อมูลจาก Excel หรือระเบียนที่เจ้าหน้าที่สร้างเอง

### เพิ่มแหล่งข้อมูลหรือแท็บจากหน้าเว็บ

หลังผู้ดูแลตั้งค่า service account ในเครื่อง/server แล้ว ให้เปิดแท็บ **จัดการข้อมูล** และเปิดหัวข้อ **จัดการแหล่งข้อมูล Google Sheets** เพื่อ:

1. กรอกชื่อแหล่งข้อมูล, Spreadsheet ID, ชื่อแท็บ และช่วงข้อมูล (ปกติ `A:ZZ`)
2. กด `บันทึกแหล่งข้อมูล / เพิ่มแท็บ` — การกระทำนี้เพียงเพิ่ม allow-list ยังไม่อ่านหรือแก้ไขข้อมูล
3. กด `ตรวจสอบก่อน Sync` เพื่อดูจำนวนแถว, หัวตารางที่ระบบรู้จัก และสถานะ `record_id`

### ตั้งรอบ Sync อัตโนมัติ (เลือกใช้)

ค่าเริ่มต้นของระบบคือ **ปิด** การ sync อัตโนมัติ เพื่อให้ปลอดภัยในช่วงทดลอง ผู้ดูแลต้องเปิดทั้งสองระดับนี้ก่อน:

1. เปิด `.env` และกำหนด:

```dotenv
GOOGLE_SHEETS_AUTO_SYNC_ENABLED=true
AUTO_SYNC_POLL_SECONDS=60
```

2. Recreate container โดยใช้ไฟล์ Google Sheets override ตามปกติ
3. ในหน้า **จัดการข้อมูล → จัดการแหล่งข้อมูล Google Sheets** เลือกแหล่งข้อมูล แล้วตั้งค่า **รอบ Sync ข้อมูล** เช่น ทุก 1 ชั่วโมง

ระบบที่กำลังทำงานจะตรวจทุก `AUTO_SYNC_POLL_SECONDS` ว่ามีแหล่งข้อมูลใดถึงรอบหรือไม่ จากนั้นจะ sync ตารางก่อน และ sync Image Bridge ต่อเมื่อแหล่งข้อมูลนั้นตั้งค่า Bridge ไว้ การตั้งรอบอย่างเดียวจะยังไม่เริ่มทำงานหากสวิตช์ใน `.env` ยังเป็น `false`

ข้อสำคัญ: scheduler รุ่นนี้ทำงานภายใน container `web` จึงทำงานเฉพาะขณะ Docker และเครื่อง/server เปิดอยู่ เหมาะกับ pilot หรือเครื่อง server ที่เปิดต่อเนื่อง สำหรับระบบจริงที่ต้องทำงานแม้ web container ถูกขยายหลายตัว ควรย้ายงานนี้ไป worker หรือ platform scheduler โดยเฉพาะ
4. เมื่อผลถูกต้อง จึงไปกด `Sync ข้อมูลล่าสุด` ใน **Data Catalog**

หน้าเว็บนี้ไม่รับ, แสดง หรือบันทึก private key. ชื่อแหล่งข้อมูลหนึ่งชื่อผูกกับ Spreadsheet ID เดียว เพื่อป้องกันการเพิ่มแท็บผิดไฟล์โดยไม่ตั้งใจ

### ล้างข้อมูลที่ Sync เข้ามาเพื่อเริ่มทดสอบใหม่

เมื่อทดลอง sync แล้วต้องการเริ่มใหม่ ให้ผู้ดูแลไปที่ **Data Catalog** และกด **ล้างข้อมูลที่ Sync แล้ว** ของแหล่งข้อมูลนั้น ระบบจะให้ยืนยันชื่อแหล่งข้อมูลก่อนทำรายการ

- ลบเฉพาะระเบียนกลางและประเด็นคุณภาพข้อมูลของแหล่งนั้น
- **ไม่แก้ไขหรือลบ** Google Sheets ต้นทาง
- เก็บการตั้งค่าแหล่งข้อมูล, ประวัติการ sync และ audit log ไว้ จึงกด Sync ใหม่ได้ภายหลัง
- ปุ่มนี้ใช้ได้เฉพาะแหล่งข้อมูล Google Sheets ที่มีระเบียนอยู่แล้ว

### ป้องกันข้อมูลสลับเมื่อย้ายหรือเรียงแถว

สำหรับ Google Sheets ที่เจ้าหน้าที่อาจย้ายหรือเรียงแถว ให้เพิ่มคอลัมน์หัวข้อ `record_id` ในทุกแท็บ แล้วกำหนดรหัสที่ไม่ซ้ำและ **ห้ามเปลี่ยน** ให้ทุกรายการ เช่น `ARC-64-000001`, `ARC-64-000002` ระบบจะใช้ค่านี้ตามระเบียนเดิม แม้ตำแหน่งแถวเปลี่ยนไป

- `record_id` เป็นรหัสเทคนิคสำหรับการ sync ไม่ใช่เลขทะเบียนโบราณวัตถุ จึงไม่ต้องแสดงต่อผู้ใช้ทั่วไป
- กำหนดให้ครบทุกแถวและใช้ค่าไม่ซ้ำกันในแท็บเดียวกัน; หากซ้ำ ระบบจะข้ามแถวที่ซ้ำและบันทึกประเด็นคุณภาพข้อมูล
- อย่าใช้สูตรที่อิงเลขแถว เช่น `ROW()` เพราะค่าอาจเปลี่ยนเมื่อเรียงข้อมูล ควรสร้างรหัสหนึ่งครั้งแล้ววางเป็นค่า (Paste values)
- ชีตเดิมที่ยังไม่มี `record_id` ยัง sync ได้ แต่จะกลับไปอ้างอิงตำแหน่งแถวตามเดิม

## Image Bridge สำหรับรูปภาพใน Google Sheets

Google Sheets API อ่านค่าตารางได้ แต่ไม่ส่งไฟล์ภาพที่แทรกในเซลล์ออกมาพร้อมค่าตาราง และการ export ทั้งไฟล์ Google Sheets มีข้อจำกัดขนาดไฟล์ จึงไม่ควรใช้เป็นวิธีหลักกับชีตจริงขนาดใหญ่

Image Bridge แก้ปัญหานี้โดยไม่แก้ไขชีตหรือรูปต้นฉบับ:

```text
Google Sheet (ภาพในเซลล์หรือรูปลอยทับเซลล์)
  -> Apps Script สร้างสำเนา Excel ชั่วคราวทีละชีต
  -> Export สำเนาไว้ใน Drive folder เฉพาะแหล่งข้อมูล
  -> เขียน central-data-hub-images.json
  -> Central Data Hub อ่าน manifest และดึงรูปตามตำแหน่งแถว/คอลัมน์
  -> หน้ารายละเอียดแสดงหลายรูปต่อหนึ่งระเบียนได้
```

การ export แยกทีละชีตช่วยหลีกเลี่ยงข้อจำกัดขนาดไฟล์ของการ export ทั้ง Spreadsheet และรองรับรูปที่วางทับเซลล์ในชีตเดิมได้ดีกว่า `CellImage` โดยตรง

### ตั้งค่าหนึ่งครั้งต่อ Google Sheet

1. ตรวจว่าแท็บที่ต้องการมีหัวคอลัมน์ `รูปภาพ` ตรงกับคอลัมน์ที่วางรูปภาพ
2. สร้าง Google Drive folder ว่างสำหรับชีตนี้หนึ่งโฟลเดอร์ ห้ามใช้ปนกับไฟล์ทั่วไป
3. เปิด Google Sheet แล้วเลือก **Extensions → Apps Script** วางโค้ดจาก `google_apps_script/ImageBridge.gs`
4. ใส่ Folder ID ใน `DRIVE_FOLDER_ID` และระบุชื่อแท็บที่อนุมัติใน `SHEET_NAMES` แล้วกด Run ฟังก์ชัน `exportCentralDataHubImages` หนึ่งครั้ง Google จะถามสิทธิ์สำหรับ Google Sheets, Google Drive และการ export ไฟล์ในบัญชีเจ้าของชีต
5. แชร์ **โฟลเดอร์รูปภาพ** ให้ service-account เดิมของ Data Hub เป็น Viewer (ไม่ต้องให้ Editor)
6. ลงทะเบียน folder กับแหล่งข้อมูลที่มีอยู่แล้ว โดยเข้าสู่หน้า **จัดการข้อมูล → จัดการแหล่งข้อมูล Google Sheets** แล้ววาง URL ของโฟลเดอร์ Google Drive ทั้งเส้น (หรือ Folder ID) ในส่วน **Image Bridge สำหรับภาพในเซลล์** จากนั้นกด **บันทึก Image Bridge** ระบบจะแปลง URL เป็น Folder ID ให้อัตโนมัติ
7. กด **ตรวจสอบสิทธิ์** เพื่อยืนยันว่า service account เห็นโฟลเดอร์และ `central-data-hub-images.json` แล้วกด **ทดลองดึงรูป** เพื่อตรวจจำนวนที่จับคู่ได้ก่อนบันทึกจริง
8. เมื่อผลทดลองถูกต้อง จึงกด **ดึงรูปภาพตอนนี้** เพื่อบันทึกสำเนารูปเข้าระบบ

หากต้องตั้งค่าผ่าน terminal แทนหน้าเว็บ ใช้คำสั่งนี้:

```powershell
docker compose -f docker-compose.yml -f docker-compose.google-sheets.yml run --rm web python -m app.configure_google_image_bridge --source-name "ฝ่ายตัวอย่าง" --drive-folder-id "DRIVE_FOLDER_ID"
```

หากต้องทดลองหรือดึงรูปผ่าน terminal:

```powershell
docker compose -f docker-compose.yml -f docker-compose.google-sheets.yml run --rm web python -m app.sync_google_image_bridge --source-name "ฝ่ายตัวอย่าง" --dry-run
```

เมื่อผล `matched_records` ถูกต้อง จึงดึงภาพจริง:

```powershell
docker compose -f docker-compose.yml -f docker-compose.google-sheets.yml run --rm web python -m app.sync_google_image_bridge --source-name "ฝ่ายตัวอย่าง"
```

Script ไม่แก้ไขค่าในชีตและไม่ลบรูปต้นฉบับ มันย้ายสำเนา Excel เก่าที่ Script สร้างเองใน Drive folder ของ Bridge ไปยังถังขยะเมื่อสร้าง manifest ชุดใหม่ และย้าย Spreadsheet ชั่วคราวไปยังถังขยะทันทีหลัง export สำเร็จหรือไม่สำเร็จ

ปุ่ม **ยกเลิกการเชื่อมต่อ** ใช้เมื่อตั้งค่าโฟลเดอร์ผิดหรือเลิกใช้ Bridge แล้ว โดยจะลบเฉพาะการตั้งค่า Bridge ใน Data Hub เท่านั้น — ระเบียน รูปที่ดึงเข้ามาแล้ว และไฟล์ใน Google Drive จะยังอยู่ครบ

ข้อมูลรูปเชื่อมด้วย `sheet_name + source_row_number` ของสำเนา Excel จึงต้องกด Sync ข้อมูล Google Sheets ล่าสุดก่อน แล้วจึงรัน Image Bridge หากมีการเรียงหรือย้ายแถวในชีต หากพบรูปมากกว่า 1 รูปในจุดเดียวกัน ระบบจะไม่เดาสุ่มผูกภาพ แต่รายงานรายการให้เจ้าหน้าที่ตรวจสอบก่อน

## ความปลอดภัย

- อย่า commit `.env`, service-account JSON, รหัสผ่าน หรือไฟล์ข้อมูลจริงขึ้น GitHub
- ค่า `ADMIN_PASSWORD_HASH` เป็น hash ทางเดียว; ห้ามตั้ง `ADMIN_PASSWORD_HASH` เป็นรหัสผ่านธรรมดา และควรเปลี่ยนรหัสผ่านด้วยการสร้าง hash ใหม่
- ค่า PostgreSQL password ใน `docker-compose.yml` เป็นค่า development เท่านั้น ต้องเปลี่ยนก่อนใช้งานนอกเครื่องส่วนตัว
- ควรใช้ข้อมูลที่ anonymized สำหรับ demo เมื่อข้อมูลมีข้อจำกัดด้านการเข้าถึง
- รหัสผ่านหน้าแอดมินนี้เหมาะกับ pilot ภายในเครื่อง/เครือข่ายที่เชื่อถือได้เท่านั้น; ก่อนเปิดสู่ Internet ต้องเปลี่ยนเป็น SSO/RBAC, HTTPS, rate limiting และระบบจัดการ secrets ที่เหมาะสม

## Roadmap

- [x] Google Sheets read-only sync service พร้อม dry-run และ allow-list ของชีต
- [x] ปุ่ม sync แบบ manual สำหรับผู้ดูแล พร้อม audit log
- [x] Password-protected admin page สำหรับแก้ไขสำเนากลาง พร้อม audit log
- [x] Scheduled sync แบบ opt-in รายแหล่งข้อมูล พร้อมสถานะผลลัพธ์ล่าสุด
- [x] หน้าเพิ่ม Google Sheets source/แท็บที่อนุมัติ และตรวจสอบก่อน sync สำหรับผู้ดูแล
- [ ] หน้าแก้ไข Data Source และ Field Mapping สำหรับผู้ดูแล
- [ ] User authentication, SSO และ RBAC
- [x] Data-quality workflow สำหรับดู กรอง และปิด/เปิดประเด็นพร้อม audit log
- [ ] Workflow สำหรับตรวจสอบ duplicate candidates โดยเฉพาะ
- [ ] Export ที่ควบคุมสิทธิ์
- [x] Image storage และ preview สำหรับไฟล์ภาพจริง
- [ ] ต่อยอดสู่ระบบ AI ค้นหาความคล้ายของภาพโบราณวัตถุ
