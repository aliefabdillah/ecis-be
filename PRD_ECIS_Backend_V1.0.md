# PRD Backend --- ECIS

**Produk:** Employee Compensation Intelligence System (ECIS)\
**Versi:** 1.0 --- Draft MVP untuk validasi stakeholder | 31 Desember 2026

## 1. Konteks dan tujuan

ECIS membantu HR dan stakeholder mengevaluasi kompensasi berdasarkan profil perusahaan, nilai pekerjaan, kompetensi, performa, benchmark pasar dan kemampuan anggaran. Transparansi pada MVP berarti stakeholder dapat menelusuri dasar rekomendasi, bukan membuka gaji individu kepada seluruh karyawan. Sistem tidak menetapkan atau membayarkan gaji secara otomatis.

**Scope:** empat halaman bisnis stakeholder: Overview Dashboard, Company Profile, Employee Data, Recommendation & Simulation; autentikasi, master data, histori analisis, monitoring finansial/payroll/headcount bulanan, monitoring salary band dan management insights. Di luar scope: portal karyawan, absensi, payroll processing, hiring/promotion simulation, workforce planning, analisis kesetaraan lanjutan, notifikasi otomatis, machine learning terlatih dan integrasi HRIS. Payroll monitoring hanya membaca/mencatat agregat biaya, bukan menghitung atau membayarkan gaji.

**Tujuan tambahan V1:** menyediakan monitoring berkala berbasis data aktual dan transparansi kualitas data. Target penggunaan bulanan merupakan hipotesis produk, bukan hasil pengukuran.

**Prioritas:** P0 wajib MVP; P1 setelah fungsi inti stabil. Target dan kebijakan dalam dokumen ini merupakan usulan, bukan hasil validasi empiris. Sumber: pembahasan produk dan tech stack ECIS dalam percakapan pengguna; belum tersedia dataset atau dokumen riset eksternal terpisah.

## 2. Pengguna dan indikator keberhasilan

HR mengelola data dan menjalankan analisis; stakeholder melihat analisis, melakukan simulasi dan mencatat keputusan; admin mengelola pengguna dan master data. Semua akses dibatasi organisasi dan izin. Target UAT: 100% kasus uji kritis lulus; setiap rekomendasi tersimpan memiliki sumber data, versi aturan, alasan dan status; tidak ada akses lintas perusahaan yang tidak sah. Target efisiensi waktu evaluasi diukur terhadap baseline proses manual sebelum menetapkan target bisnis.

HR menginput dan mengoreksi data bulanan; stakeholder membaca dashboard dan menjalankan simulasi sesuai izin. Admin mengelola pengguna/master. Pertahankan tiga kategori akses dari PRD sumber sampai role matrix disetujui. Ukur persentase periode lengkap, waktu sejak pembaruan terakhir, dan penggunaan dashboard bulanan sebagai baseline; jangan menetapkan target adopsi tanpa data.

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

### 4.1 Ekstensi model data V1 (P0)

| Entitas | Field / relasi utama |
|---|---|
| `company_monthly_financials` | id, company_id, month, revision, revenue, net_profit, operating_cost nullable, currency, source_ref, recorded_by, recorded_at, supersedes_id |
| `company_monthly_payrolls` | id, company_id, month, revision, payroll_amount, payroll_basis, currency, source_ref, recorded_by, recorded_at, supersedes_id |
| `company_monthly_headcounts` | id, company_id, month, revision, employee_count, scope, source_ref, recorded_by, recorded_at, supersedes_id |

- `month` adalah tanggal pertama bulan kalender (YYYY-MM-01), bukan timestamp. Unique `(company_id, month, revision)` pada setiap tabel; hanya satu revisi aktif per periode melalui constraint/transaction. Koreksi membuat revisi baru, bukan menghapus histori. Gunakan expected_revision untuk mencegah lost update.
- Revenue, payroll dan headcount nonnegatif; profit boleh negatif; nilai belum diketahui null, bukan nol. Nominal NUMERIC(20,2), IDR. Headcount integer, cakupan tenaga kerja wajib terdokumentasi. Payroll basis wajib menyatakan komponen yang dicakup; jangan membandingkan basis berbeda tanpa normalisasi yang disetujui.
- Data bulanan adalah actuals, terpisah dari baseline tahunan `company_financials` yang tetap dipakai engine rekomendasi. Jangan mengubah baseline secara otomatis dari input bulanan. Jika baseline diperbarui, buat versi/periode baru sesuai aturan histori.
- Indeks `(company_id, month)` dan FK tenant-scoped; audit setiap pembuatan/koreksi. Dashboard membaca revisi aktif; metadata revisi dan waktu pembaruan dikembalikan. Insights dihitung saat request, tidak memerlukan tabel atau scheduler tambahan pada MVP.
- Migration bersifat additive; data existing tidak dihapus. Jangan mengisi histori bulanan dengan membagi revenue tahunan atau mengulang payroll baseline. Backfill hanya dari sumber aktual yang diverifikasi.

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

### 5.6 Monthly monitoring dan dashboard analytics

Dashboard menerima company_id dari path yang diotorisasi, `month` (YYYY-MM), dan rentang tren maksimal 24 bulan (default 12). Default bulan kalender berjalan menurut timezone bisnis Asia/Jakarta (usulan). Tampilkan bulan yang diminta, bukan diam-diam menggantinya dengan bulan terakhir tersedia. Kembalikan `latest_available_month` dan `last_updated_at` per dataset.

| Metrik | Formula / basis |
|---|---|
| Monthly revenue / profit / payroll | Actuals pada bulan terpilih |
| Headcount | Snapshot akhir bulan dengan scope terdokumentasi |
| Monthly net margin | profit bulan / revenue bulan × 100 |
| Monthly payroll ratio | payroll bulan / revenue bulan × 100, basis sebanding |
| Revenue per employee | revenue bulan / headcount akhir bulan |
| Payroll MoM | (payroll bulan − payroll bulan sebelumnya) / payroll bulan sebelumnya × 100 |
| YTD actual payroll | Jumlah actual payroll Januari hingga bulan terpilih; null jika ada bulan hilang, sertakan partial sum dan coverage |
| Annualized payroll run rate | Payroll bulan terpilih × 12; estimasi, bukan actual tahunan |
| Remaining annual budget (run rate) | Budget tahunan aktif − annualized payroll run rate, jika basis/periode sebanding |
| Actual budget remaining YTD | Budget tahunan aktif − YTD actual payroll; bukan proyeksi akhir tahun |

Pembagi nol atau data hilang menghasilkan null dengan reason code. Tren berisi semua bulan termasuk gap (null); tidak interpolasi. MoM hanya membandingkan bulan berurutan dan basis sama. Anggaran menggunakan tahun kalender yang sesuai (usulan MVP; fiscal year lain memerlukan keputusan). Jangan menjumlahkan snapshot headcount atau mencampur actual bulanan dengan angka tahunan. Tampilkan basis, periode, sumber, coverage dan warning untuk data parsial/tidak sebanding. Data bulan berjalan yang belum ditutup diberi label provisional; status penutupan ditentukan oleh input HR, bukan asumsi tanggal.

### 5.7 Compensation monitoring

Untuk tanggal akhir bulan terpilih (atau tanggal as-of yang tidak melampaui hari ini), pilih karyawan aktif pada tanggal tersebut berdasarkan histori status yang valid, gaji efektif terakhir dan salary grade efektif. Tambahkan `employee_employment_history` (id, company_id, employee_id, effective_from/to, status, job_id, level_id, grade_id, location_id, recorded_at) dengan interval tidak overlap; catat perubahan profil yang relevan secara transaksional. Data sebelum histori tersedia diberi label tidak diketahui, bukan direkonstruksi dari profil terkini.

Klasifikasi salary band: BELOW_BAND jika gaji < minimum, IN_BAND jika minimum ≤ gaji ≤ maksimum, ABOVE_BAND jika gaji > maksimum, UNKNOWN jika data atau basis tidak valid. Gunakan komponen gaji yang sebanding dengan grade. Kembalikan count tiap kategori, assessed_count, unknown_count, population_count, coverage dan daftar kasus terpaginasikan sesuai izin. Jika populasi historis tidak lengkap, tandai coverage parsial; jangan mengklaim seluruh perusahaan telah dinilai. Headcount agregat dan jumlah profil karyawan dapat berbeda; tampilkan selisih tanpa memaksa keduanya sama. BELOW_BAND bukan bukti pelanggaran hukum atau diskriminasi; ABOVE_BAND bukan rekomendasi pemotongan gaji. Pemeriksaan regulasi tetap mengikuti 5.3.

### 5.8 Management insights (deterministik)

| Code | Trigger | Severity usulan |
|---|---|---|
| BUDGET_RUN_RATE_DEFICIT | remaining annual budget run rate < 0 | WARNING |
| PAYROLL_INCREASE | MoM > ambang yang disetujui | INFO |
| BELOW_SALARY_BAND | jumlah BELOW_BAND > 0 | INFO |
| MISSING_MONTHLY_DATA | salah satu dataset wajib tidak tersedia | WARNING |
| INCOMPATIBLE_BASIS | basis data tidak sebanding | WARNING |
| HEADCOUNT_MISMATCH | headcount aktual berbeda dari jumlah profil aktif yang diketahui | INFO |

Ambang payroll increase belum disetujui: jangan aktifkan rule tersebut sampai dikonfigurasi. Insight berisi code, severity, period, metric/value, explanation, source_refs, rule_version dan suggested_action. Tidak menggunakan LLM, tidak mengirim notifikasi otomatis, tidak mengubah gaji. Tidak ada insight numerik bila input tidak cukup; insight kualitas data tetap ditampilkan. Urutkan severity lalu code agar deterministik.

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

### 6.1 Endpoint tambahan V1

Seluruh endpoint tetap di bawah `/api/v1`, dengan aturan auth, error dan serialisasi pada bagian 6.

| Method | Endpoint | Fungsi |
|---|---|---|
| GET | `/companies/{id}/monthly-financials` | Histori actual finansial |
| PUT | `/companies/{id}/monthly-financials/{month}` | Buat/koreksi actual finansial |
| GET | `/companies/{id}/monthly-payrolls` | Histori actual payroll |
| PUT | `/companies/{id}/monthly-payrolls/{month}` | Buat/koreksi payroll |
| GET | `/companies/{id}/monthly-headcounts` | Histori headcount |
| PUT | `/companies/{id}/monthly-headcounts/{month}` | Buat/koreksi headcount |
| GET | `/companies/{id}/dashboard/overview` | KPI, coverage dan ringkasan insight |
| GET | `/companies/{id}/dashboard/trends` | Tren bulanan |
| GET | `/companies/{id}/dashboard/compensation` | Distribusi salary band |
| GET | `/companies/{id}/dashboard/compensation/employees` | Daftar kasus sesuai izin, filter status |
| GET | `/companies/{id}/dashboard/insights` | Management insights |

PUT month format YYYY-MM; request memuat field dataset, `source_ref`, `is_provisional`, `expected_revision` (0 untuk create). Tambahkan `is_provisional` ke ketiga tabel bulanan. Response memuat id, month, revision, updated_at dan field tersimpan. Retry identik tidak membuat revisi tambahan (idempotency key); revision conflict 409. GET histori menerima `from_month`, `to_month`, limit/offset; default revisi aktif, histori revisi tersedia bagi HR/admin berizin. Dashboard overview/compensation/insights menerima `month`; trends menerima `from_month`, `to_month`. Semua query dibatasi tenant dan rentang maksimal 24 bulan.

Contoh response overview (dummy, nominal decimal string):

```json
{
  "month": "2026-12",
  "currency": "IDR",
  "metrics": {
    "monthly_payroll": "600000000.00",
    "monthly_revenue": null,
    "headcount": 75,
    "monthly_payroll_ratio": null,
    "annualized_payroll": "7200000000.00",
    "remaining_budget_run_rate": "800000000.00"
  },
  "coverage": {"financials": false, "payroll": true, "headcount": true},
  "warnings": ["MISSING_MONTHLY_DATA"],
  "is_provisional": true
}
```

Response aktual juga memuat metadata basis, source_refs, revision, last_updated_at, latest_available_month, alasan null dan insight summary. Trends: `items[]` dengan month, metrics, coverage dan basis. Compensation: counts, assessed_count, population_count nullable, unknown_count, coverage dan as_of_date. Insights: `items[]` sesuai 5.8. Gunakan schema Pydantic eksplisit dan export OpenAPI; jangan menghitung ulang KPI di frontend. Data parsial adalah HTTP 200 dengan warning, bukan 500. Daftar individu membutuhkan izin kompensasi terpisah dari izin agregat.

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

### 7.1 Requirement tambahan V1

| ID | Prioritas | Requirement | Acceptance criteria |
|---|---|---|---|
| BE-13 | P0 | Monthly financials | Actual bulanan tersimpan; profit negatif valid; revisi lama dapat ditelusuri |
| BE-14 | P0 | Payroll monitoring | Basis wajib; tren gap null; tidak mengubah payroll aktual atau gaji |
| BE-15 | P0 | Headcount history | Integer nonnegatif; revisi per bulan; scope tercatat |
| BE-16 | P0 | Overview API | KPI sesuai periode; actual dan run rate terpisah; coverage tersedia |
| BE-17 | P0 | Trend API | Bulan berurutan; maksimal 24 bulan; MoM null jika gap/basis berbeda |
| BE-18 | P0 | Compensation monitoring | Klasifikasi band deterministik; UNKNOWN untuk data kurang; histori status/grade digunakan |
| BE-19 | P0 | Management insights | Rule deterministik, sumber dan alasan tersedia; ambang belum disetujui tidak aktif |
| BE-20 | P0 | Dashboard security | Akses lintas tenant gagal; izin agregat tidak otomatis memberi akses gaji individu |
| BE-21 | P0 | Migration compatibility | Data lama utuh; endpoint lama tetap kompatibel; tidak ada backfill fiktif |

## 8. Security dan non-functional requirements

HTTPS, token issuer/audience/expiry validation, deny-by-default, tenant-scoped query, least privilege, encryption at rest, secrets di secret manager/env, rate limit, redacted logs, backup dan restore drill. Retensi dan penghapusan data ditetapkan sesuai kebijakan dan UU PDP; audit tidak menyimpan data pribadi berlebihan. Target usulan p95 API CRUD \<500 ms dan generate \<2 detik pada 20 concurrent users dengan dataset uji 1.000 karyawan; validasi melalui load test. Target backup harian, RPO 24 jam, RTO 4 jam (perlu persetujuan). Monitoring error rate, latency dan availability; jangan mencatat nominal gaji di telemetry umum.

Target tambahan usulan: p95 dashboard overview dan trends < 2 detik pada 20 concurrent users, 1.000 karyawan dan 24 bulan histori; ukur melalui load test. Gunakan agregasi SQL dan indeks; cache eksternal belum diperlukan. Terapkan izin baca agregat dan baca detail kompensasi secara terpisah; cegah kebocoran melalui error, log dan ekspor.

## 9. Test plan dan contoh hitung

Fixture dummy: revenue 25 miliar, profit 3 miliar, 75 pekerja, payroll bulanan 600 juta, budget tahunan 8 miliar. Margin 12%; payroll tahunan 7,2 miliar; rasio 28,8%; sisa 800 juta. Gaji 7,5 juta → 8,5 juta: delta 1 juta/bulan, 12 juta/tahun, payroll 7,212 miliar, rasio 28,848%, sisa 788 juta. Score fixture 86,85. Uji tambahan: revenue nol, profit negatif, budget defisit, gaji nol, benchmark hilang, upah tidak terverifikasi, grade tidak beririsan, bobot tidak 100, skor kosong, tanggal efektif salah, tenant berbeda, request duplikat, konflik versi, snapshot lama. Uji fairness dengan kasus pekerjaan sebanding dan cek proxy bias; evaluasi bersama HR sebelum produksi.

### 9.1 Test plan tambahan V1

Fixture dummy: November payroll 590 juta, Desember 600 juta, revenue Desember 2 miliar, profit 240 juta, headcount 75, budget tahunan 8 miliar. Expected: MoM 1,694915...%, monthly payroll ratio 30%, margin 12%, revenue per employee 26.666.666,67, annualized payroll 7,2 miliar, remaining budget run rate 800 juta. YTD actual null jika Januari–Oktober belum tersedia; partial sum 1,19 miliar. Uji pula revenue nol, bulan hilang, basis berbeda, provisional, budget defisit, koreksi bersamaan, retry identik, tenant berbeda, histori grade/status, employee tanpa grade, salary tepat di batas band, populasi parsial, headcount mismatch, dan rule insight belum disetujui. Uji regresi seluruh BE-01 sampai BE-12 sesuai prioritas. Fixture bukan data perusahaan nyata.

## 10. Delivery dan keputusan terbuka

Struktur `app/{api/v1,core,models,schemas,repositories,services,engine,db}`, `migrations`, `tests`. Milestone: schema/migrations/auth → company dan master → employee/assessment → engine/simulation → audit dan UAT. Definition of Done: seluruh BE P0 lulus, OpenAPI disetujui frontend, migration dan restore teruji, security review selesai. Keputusan terbuka: sumber benchmark berlisensi, sumber upah resmi dan interpretasi, rubric/bobot, formula band, periode dan komponen payroll, aturan anggaran kumulatif, role matrix, retensi, SLA. ML baru masuk fase berikutnya setelah dataset representatif, evaluasi bias dan target prediksi disetujui.


### 10.1 Strategi upgrade dan milestone V1

1. Audit repository dan petakan BE-01–BE-21; jangan mengasumsikan implementasi lama selesai.
2. Pertahankan modul/API lama; buat migration additive dan tes upgrade dari schema existing.
3. Implementasi monthly financials, payroll, headcount dan histori status karyawan; audit dan validasi.
4. Implementasi analytics service, trend, compensation monitoring dan insight engine; unit/integration test.
5. Export OpenAPI dan dokumentasikan API baru; sinkronisasi PRD frontend empat halaman.
6. Regression test, tenant isolation, load test, UAT dan review bisnis.

Definition of Done V1: seluruh P0 (BE-01–11, BE-13–21) lulus; BE-12 tetap P1. Migration upgrade/restore diuji; data existing tidak hilang; dashboard membedakan actual/estimasi dan data hilang; OpenAPI disepakati frontend. Belum ada klaim implementasi atau production readiness dari dokumen ini.

### 10.2 Keputusan terbuka tambahan

Basis payroll dan revenue, tahun fiskal, timezone, definisi headcount aktif, status penutupan bulan, sumber data actual, threshold insight, izin agregat vs individu, dan ketersediaan histori status/grade. Semua perlu validasi stakeholder; jangan mengarang data untuk menutup gap.

### 10.3 Roadmap di luar MVP

- V1.1: hiring/promotion simulation, salary equity analysis lanjutan, workforce planning, early warning/notifikasi otomatis.
- V2: ML salary prediction, payroll forecasting, advanced analytics dan integrasi HRIS setelah dataset tervalidasi.

### 10.4 Changelog

V1.0 (31 Desember 2026): memperluas scope dari dua menjadi empat halaman bisnis, menambah actual bulanan, histori payroll/headcount, histori status pekerjaan, dashboard analytics, compensation monitoring, deterministic insights, API, acceptance criteria, test plan dan strategi migration. Tech stack, tiga kategori akses pada sumber, aturan rekomendasi, endpoint lama dan batasan keamanan dipertahankan. Penambahan merupakan rancangan produk berdasarkan pembahasan, bukan hasil validasi empiris atau pemeriksaan repository.
