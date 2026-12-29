# PRD Backend --- ECIS

**Produk:** Employee Compensation Intelligence System (ECIS)\
**Versi:** 0.1 --- Draft untuk validasi stakeholder \| 29 Desember 2026

## 1. Konteks dan tujuan

ECIS membantu HR dan stakeholder mengevaluasi kompensasi berdasarkan profil perusahaan, nilai pekerjaan, kompetensi, performa, benchmark pasar dan kemampuan anggaran. Transparansi pada MVP berarti stakeholder dapat menelusuri dasar rekomendasi, bukan membuka gaji individu kepada seluruh karyawan. Sistem tidak menetapkan atau membayarkan gaji secara otomatis.

**Scope:** dua halaman bisnis (Company Profile dan Employee Profile, termasuk hasil rekomendasi di halaman kedua), autentikasi, master data, histori analisis. Di luar scope: portal karyawan, absensi, payroll processing, promosi otomatis, machine learning terlatih dan integrasi HRIS.

**Prioritas:** P0 wajib MVP; P1 setelah fungsi inti stabil. Target dan kebijakan dalam dokumen ini merupakan usulan, bukan hasil validasi empiris. Sumber: pembahasan produk dan tech stack ECIS dalam percakapan pengguna; belum tersedia dataset atau dokumen riset eksternal terpisah.

## 2. Pengguna dan indikator keberhasilan

HR mengelola data dan menjalankan analisis; stakeholder melihat analisis, melakukan simulasi dan mencatat keputusan; admin mengelola pengguna dan master data. Semua akses dibatasi organisasi dan izin. Target UAT: 100% kasus uji kritis lulus; setiap rekomendasi tersimpan memiliki sumber data, versi aturan, alasan dan status; tidak ada akses lintas perusahaan yang tidak sah. Target efisiensi waktu evaluasi diukur terhadap baseline proses manual sebelum menetapkan target bisnis.

## 3. Tech stack dan arsitektur

Python, FastAPI, Pydantic, SQLAlchemy, Alembic, PostgreSQL, Decimal, Pytest, Docker Compose. Pandas/NumPy untuk analisis jika diperlukan. Modular monolith: API → service → domain engine → repository → database. OIDC token validation, RBAC dan company isolation pada setiap operasi. Scikit-learn, XGBoost, SHAP ditunda sampai dataset tervalidasi.

## 4. Data model

  -----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
  Entitas                             Field / relasi utama
  ----------------------------------- -----------------------------------------------------------------------------------------------------------------------------------------------------------------------
  users, memberships                  user_id, company_id, role, active; unique membership

  companies                           id, name, industry, subindustry, employee_count, established_year, company_size, branch_count, business_model, version

  company_locations                   id, company_id, province_id, city_id, name, work_mode

  company_financials                  company_id, period_start/end, annual_revenue, annual_net_profit, monthly_payroll, annual_payroll_budget, cash_flow, operating_cost, growth, projected_revenue

  compensation_policies               company_id, effective dates, internal_minimum, target_percentile, review_cycle, max_regular_raise_pct, annual_raise_budget

  job_positions, job_levels           master jabatan dan level

  salary_grades                       company_id, job/level, min, midpoint, max, basis, effective dates

  employees                           company_id, employee_code, name, department, job/level/grade/location IDs, employment_status, join_date, weekly_hours, experience, education, certifications, version

  employee_assessments                employee_id, period, evaluator_id, five scores, rubric_version, evidence, details

  employee_salaries                   employee_id, effective_date, basic_salary, fixed/variable_allowance, annual_bonus, last_raise_pct, last_review_date

  regional_minimum_wages              region, sector, type, amount, year, effective dates, source_url, verification_status

  salary_benchmarks                   industry, job, level, region, currency, basis, percentile, amount, period, source, sample_size, verification_status

  scoring_weights                     version, job scope, weights, approval status, effective dates

  salary_recommendations              company/employee IDs, input snapshot, engine_version, output JSONB, status, created_by, saved_at

  audit_logs                          actor, company, action, entity, timestamp, request_id, redacted change metadata
  -----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------

UUID PK; FK dan indeks company_id; unique (company_id, employee_code). Nominal NUMERIC(20,2), currency IDR; gunakan Decimal, serialisasi string. Tanggal ISO 8601; timestamps UTC. Validasi tenant pada FK lintas entitas. Histori efektif tidak ditimpa; snapshot rekomendasi immutable setelah disimpan. Draft memakai optimistic versioning.

## 5. Business rules dan recommendation engine

### 5.1 Employee value

Usulan bobot: performance 30%, competency 25%, responsibility 20%, relevant experience 15%, contribution 10%. Score = jumlah (nilai × bobot / 100). Semua skor 0--100, bobot total 100, rubric dan periode wajib. Contoh 92,85,85,80,90 menghasilkan 86,85. Skor tidak otomatis menjadi nilai rupiah. Hindari double counting KPI dan kontribusi; rubric perlu persetujuan per jabatan.

### 5.2 Market dan fair salary

Pilih benchmark terverifikasi dengan basis, lokasi, industri, jabatan, level dan periode sebanding; fallback hanya melalui kebijakan eksplisit dengan label confidence/keterbatasan. Market range menggunakan percentile yang tersedia, misalnya P25--P75. Fair range adalah usulan irisan market range dengan salary grade yang valid, kemudian diperiksa terhadap batas pengupahan dan kesetaraan internal. Jika irisan kosong atau data kurang, REVIEW_REQUIRED atau INSUFFICIENT_DATA; jangan mengarang benchmark. Gaji historis digunakan untuk gap dan anggaran, bukan label kebenaran. Formula penempatan dalam band harus disetujui stakeholder sebelum produksi; usulan MVP: posisi linear min + score/100 × (max−min), hanya pada band valid dan setelah kalibrasi. Tanpa aturan disetujui, tampilkan rentang tanpa nominal rekomendasi.

### 5.3 Regulasi

Pilih standar upah yang berlaku berdasarkan lokasi kerja, sektor, tanggal efektif, status dan kondisi pekerja; jangan selalu memilih UMK secara mekanis. Bandingkan komponen upah yang relevan menurut aturan yang berlaku, bukan otomatis total kompensasi atau gaji pokok saja. Data resmi dan interpretasi HR/legal wajib diverifikasi; jika tidak cukup, status REVIEW_REQUIRED dan tidak ada klaim kepatuhan. Batas regulasi tidak boleh dikalahkan anggaran atau skor. Tidak menggunakan atribut sensitif untuk scoring.

### 5.4 Financial capacity

Annualized payroll = monthly_payroll × 12 (asumsi run rate). Net margin = net_profit/revenue × 100; payroll ratio = annualized payroll/revenue × 100; revenue dan profit per employee = nilai tahunan/employee_count. Pembagi nol menghasilkan null. Sisa anggaran = annual_payroll_budget − annualized payroll. Untuk karyawan yang sudah termasuk payroll: delta bulanan = proposed_basic_salary − current_basic_salary; delta tahunan = delta bulanan × 12; projected payroll = annualized payroll + delta tahunan. Untuk tanggal efektif gunakan jumlah bulan terdampak yang disepakati dan tampilkan run rate terpisah. MVP tidak menghitung THR/iuran otomatis; label estimasi gaji pokok. Anggaran kenaikan terpisah jika tersedia; gunakan batas paling ketat tanpa menghitung dua kali. Affordable salary adalah kapasitas berdasarkan anggaran tersedia, bukan nilai pekerjaan. Jika budget tidak cukup, pertahankan fair range dan flag konflik. Jangan mengusulkan penurunan gaji otomatis. Simulasi tidak memesan anggaran; untuk beberapa usulan, hitung kumulatif sebelum keputusan.

### 5.5 Output dan status

READY hanya jika referensi dan aturan tervalidasi, data lengkap dan tidak ada konflik kritis. REVIEW_REQUIRED untuk konflik anggaran, regulasi, band atau kebijakan. INSUFFICIENT_DATA untuk input atau benchmark wajib yang hilang. Output: score, breakdown, market_range, fair_range, affordable_salary, recommended_salary nullable, current_salary, gap, financial_impact, reasons, warnings, source_refs, engine_version, input_version, status. Keputusan akhir manusia; tidak ada update gaji otomatis.

## 6. REST API contract

Semua endpoint di bawah prefix `/api/v1`. JSON, HTTPS, autentikasi wajib kecuali health check. GET list memakai limit/offset dan filter company_id yang diverifikasi.

  Method      Endpoint                      Fungsi
  ----------- ----------------------------- ---------------------------------
  GET/POST    /companies                    Daftar / buat perusahaan
  GET/PATCH   /companies/{id}               Detail / ubah dengan version
  GET/POST    /companies/{id}/locations     Lokasi perusahaan
  POST        /companies/{id}/financials    Simpan periode finansial
  GET         /companies/{id}/metrics       Metrik periode aktif
  GET         /master/regions               Daftar wilayah
  GET         /master/minimum-wages         Filter wilayah, sektor, tanggal
  GET         /master/job-positions         Jabatan dan level
  GET         /master/salary-benchmarks     Filter konteks pekerjaan
  GET/POST    /employees                    Daftar / buat karyawan
  GET/PATCH   /employees/{id}               Detail / ubah
  GET/POST    /employees/{id}/assessments   Histori / tambah penilaian
  POST        /employees/{id}/salaries      Tambah histori kompensasi
  POST        /recommendations/generate     Buat draft analisis
  POST        /recommendations/simulate     Hitung skenario tanpa ubah gaji
  GET         /recommendations              Histori per perusahaan/karyawan
  GET         /recommendations/{id}         Detail snapshot
  POST        /recommendations/{id}/save    Finalisasi snapshot

Generate request: `company_id`, `employee_id`, `assessment_id`, `as_of_date`, `financial_period_id`, `input_version`. Server memuat data resmi dari DB; tidak percaya score/budget dari client. Simulate request: `recommendation_id`, `proposed_basic_salary` (decimal string), `effective_date`. Response: output pada 5.5 plus `id`, `created_at`; nominal string dan nilai tidak tersedia null. HTTP 200/201 sukses, 401 tidak login, 403 tidak berizin, 404 tidak ditemukan, 409 konflik versi, 422 validasi, 500 error generik. Error body `code`, `message`, `field_errors`, `request_id`. Idempotency key pada generate/save untuk retry. OpenAPI menjadi kontrak final sebelum integrasi.

## 7. Functional requirements dan acceptance criteria

  --------------------------------------------------------------------------------------------------------------------------
  ID                Prioritas         Requirement         Acceptance criteria
  ----------------- ----------------- ------------------- ------------------------------------------------------------------
  BE-01             P0                Auth/RBAC           Token invalid ditolak; akses lintas tenant gagal

  BE-02             P0                Company CRUD        Validasi field dan version; histori finansial tersimpan

  BE-03             P0                Master upah         Filter tanggal/wilayah/sektor; referensi tak valid diberi status

  BE-04             P0                Financial metrics   Decimal presisi; pembagi nol null; profit negatif valid

  BE-05             P0                Employee CRUD       Employee code unik per tenant; lokasi tenant lain ditolak

  BE-06             P0                Assessment          Skor/rubric valid; bobot total 100; snapshot periode

  BE-07             P0                Benchmark           Data tidak sebanding tidak dipakai diam-diam

  BE-08             P0                Engine              Input dan versi sama menghasilkan output deterministik

  BE-09             P0                Simulasi            Tidak mengubah gaji; konflik budget ditampilkan

  BE-10             P0                Histori             Snapshot lama tidak berubah saat master diperbarui

  BE-11             P0                Audit               Aktor, waktu, versi, alasan dan request ID dapat ditelusuri

  BE-12             P1                Export              Data dibatasi izin; basis dan sumber tercantum
  --------------------------------------------------------------------------------------------------------------------------

## 8. Security dan non-functional requirements

HTTPS, token issuer/audience/expiry validation, deny-by-default, tenant-scoped query, least privilege, encryption at rest, secrets di secret manager/env, rate limit, redacted logs, backup dan restore drill. Retensi dan penghapusan data ditetapkan sesuai kebijakan dan UU PDP; audit tidak menyimpan data pribadi berlebihan. Target usulan p95 API CRUD \<500 ms dan generate \<2 detik pada 20 concurrent users dengan dataset uji 1.000 karyawan; validasi melalui load test. Target backup harian, RPO 24 jam, RTO 4 jam (perlu persetujuan). Monitoring error rate, latency dan availability; jangan mencatat nominal gaji di telemetry umum.

## 9. Test plan dan contoh hitung

Fixture dummy: revenue 25 miliar, profit 3 miliar, 75 pekerja, payroll bulanan 600 juta, budget tahunan 8 miliar. Margin 12%; payroll tahunan 7,2 miliar; rasio 28,8%; sisa 800 juta. Gaji 7,5 juta → 8,5 juta: delta 1 juta/bulan, 12 juta/tahun, payroll 7,212 miliar, rasio 28,848%, sisa 788 juta. Score fixture 86,85. Uji tambahan: revenue nol, profit negatif, budget defisit, gaji nol, benchmark hilang, upah tidak terverifikasi, grade tidak beririsan, bobot tidak 100, skor kosong, tanggal efektif salah, tenant berbeda, request duplikat, konflik versi, snapshot lama. Uji fairness dengan kasus pekerjaan sebanding dan cek proxy bias; evaluasi bersama HR sebelum produksi.

## 10. Delivery dan keputusan terbuka

Struktur `app/{api/v1,core,models,schemas,repositories,services,engine,db}`, `migrations`, `tests`. Milestone: schema/migrations/auth → company dan master → employee/assessment → engine/simulation → audit dan UAT. Definition of Done: seluruh BE P0 lulus, OpenAPI disetujui frontend, migration dan restore teruji, security review selesai. Keputusan terbuka: sumber benchmark berlisensi, sumber upah resmi dan interpretasi, rubric/bobot, formula band, periode dan komponen payroll, aturan anggaran kumulatif, role matrix, retensi, SLA. ML baru masuk fase berikutnya setelah dataset representatif, evaluasi bias dan target prediksi disetujui.
