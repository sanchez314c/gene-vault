# GeneVault Changelog

## v1.0.6 - 2026-03-13 - Genome-Centric Dashboard

Restructured the dashboard to support multiple DNA samples:

- Each genome is now a self-contained card showing filename, format, SNP count, upload date, status
- Analyses are nested inside their parent genome card with timestamp and status
- Reports are listed inside each analysis with clear labels (Genetic Health Report, Disease Risk Assessment, Personalized Health Protocol)
- Each level has its own delete button (genome deletes everything under it, analysis deletes its reports)
- Actions (Run Analysis, Chat, Delete) are on each genome card header
- No more flat "Your Reports" list that mixed reports from different DNA samples
- Backend builds grouped data structure: genome -> analyses -> reports

## v1.0.5 - 2026-03-13 - Delete Analyses & Genomes

Added ability to delete analyses and genomes from the dashboard:

- Delete button on each analysis row (deletes analysis + associated reports + PDFs)
- Delete button on each genome row (deletes genome + all analyses + reports + chat messages + uploaded file)
- All deleted files moved to AI-Pre-Trash (not permanently deleted)
- Confirmation dialog before delete
- Backend routes: POST /delete-analysis/{id} and POST /delete-genome/{id}

## v1.0.4 - 2026-03-11 - SSE Crash Fix + Hardening

Fixed progress page stuck at 95% forever:

- Root cause: SSE completion handler used `scalar_one_or_none()` to fetch a report for redirect, but each analysis produces 3 reports, causing `MultipleResultsFound` crash. SSE stream died silently, frontend never got the "complete" event
- Fix: Added `.limit(1)` to the report redirect query
- Hardened all `is_admin` queries with `.limit(1)` (in main.py and auth.py) to prevent same class of crash if multiple admins exist
- Cleaned up failed analysis records from DB

## v1.0.3 - 2026-03-11 - SQLite Lock Fix

Fixed `(sqlite3.OperationalError) database is locked` crash at 95%/100% analysis completion:

- Moved all progress tracking to an in-memory dict (`_analysis_progress`), eliminating DB writes during analysis
- SSE progress endpoint now reads from memory instead of polling SQLite
- DB is only touched for: initial "running" status, final "complete"/"error" status, and report saves
- Root cause: the orchestrator held an open DB session with pending report writes (flush) while the progress callback opened a SEPARATE session to update progress, and the SSE loop was also reading. SQLite only allows one writer at a time, so even with WAL + 30s busy timeout, the long-held write lock during report save caused the second writer to fail
- WAL mode + busy timeout still enabled in database.py as defense in depth

## v1.0.2 - 2026-03-11 - Z.AI GLM-5 Integration

Swapped AI backend from Anthropic Claude to Z.AI GLM-5 via the coding endpoint:

- Replaced `anthropic` SDK with `openai` SDK (Z.AI uses OpenAI-compatible API)
- All report generation (orchestrator.py) now uses GLM-5 through `https://api.z.ai/api/coding/paas/v4`
- Chat handler rewired to GLM-5 (was Claude Haiku)
- Inline chat in main.py rewired to GLM-5 (was Claude Sonnet)
- Config updated: `ANTHROPIC_API_KEY` replaced with `ZAI_API_KEY` + `ZAI_BASE_URL`
- .env updated with Z.AI credentials
- Model: `glm-5` for both reports and chat

## v1.0.1 - 2026-03-10 - Demo Data

Added out-of-the-box demo data so the app works without a real genome file:

- Created `data/sample/demo_genome.txt`: synthetic 23andMe-format file with 2,000 SNPs (194 curated + 1,806 filler), all with realistic genotypes
- Added `_ensure_demo_data()` startup function in `main.py` that auto-loads the demo genome, analysis, and 3 pre-written reports on first boot
- Demo genotypes include: MTHFR C677T carrier, CYP1A2 slow caffeine metabolizer, CYP2C19 intermediate metabolizer, APOE e3/e4, CFTR carrier (cystic fibrosis), TCF7L2 diabetes risk, and benign BRCA1/BRCA2/DPYD results
- Three pre-generated reports: Genetic Analysis (~2000 words), Disease Risk Assessment (~1500 words), Health Protocol (~2000 words)
- Reports include medical disclaimer and realistic clinical content

## v1.0.0 - 2026-03-09 02:45 CST - Initial Release

Built the complete GeneVault genetic health analysis platform:

### Core Application
- FastAPI + Jinja2 + HTMX + Pico CSS dark theme
- 24 routes (auth, dashboard, upload, analysis, reports, chat, admin)
- Session-based auth with bcrypt, invite-only registration
- Admin panel with invite link management and user management
- SQLite databases (app.db for users/reports, clinvar.db for reference data)

### Genome Processing Pipeline
- Multi-format parser (23andMe, AncestryDNA, MyHeritage, FamilyTreeDNA, LivingDNA)
- Genotype normalization (strand complement, allele sorting)
- ClinVar cross-referencing (2,487,939 variants, 2,397,741 unique rsIDs)
- PharmGKB pharmacogenomic annotations (114 drug-gene interactions, 44 rsIDs, 68 drugs)
- Curated SNP knowledge base (191 well-studied SNPs across 9 health categories)

### Analysis Engine
- Claude API integration (Sonnet for reports, Haiku for chat)
- 3 report types: Genetic Report, Disease Risk, Actionable Health Protocol
- SNP batching by category for API efficiency
- Report assembly with markdown, HTML, and PDF (WeasyPrint)
- SSE real-time progress streaming

### Features
- Drag-drop genome file upload
- Real-time analysis progress with category-by-category updates
- Tabbed report viewer
- PDF report download
- Genome chat (ask questions about your genetic data)
- Medical disclaimer on all outputs

### Infrastructure
- Port 19847, systemd service ready
- Conda env: genevault (Python 3.12)
- ClinVar data downloaded from NCBI FTP (auto-import script)
