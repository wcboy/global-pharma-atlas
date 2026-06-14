# Quick Start Guide - BfArM Festbetraege Auto Update

## System Status: Ready to Use ✅

All files have been created successfully in:
C:\Users\28372\OneDrive - TianMiao\_Graduation Design\AutoUpdate\BfArM_Festbetraege_AutoUpdate\

---

## Step 1: Check System (Optional)

Double-click: `check_system.bat`

This will verify:
- Python installation
- Required dependencies
- Configuration files

---

## Step 2: Start LetsVPN

1. Open **LetsVPN** application
2. Connect to a server
3. Wait for connection confirmation (green icon)

---

## Step 3: Download Historical Files

Double-click: `download_all_files.bat`

This will:
- Download 51 PDF files (2024-2026)
- Save to: C:\Users\28372\OneDrive - TianMiao\_Graduation Design\数据集\RAW_DATA\DE\
- Takes about 10-20 minutes

**Files will be organized as:**
```
DE\
├── 2024\ (24 files)
├── 2025\ (24 files)
└── 2026\ (3 files)
```

---

## Step 4: Install Daily Auto-Update (Optional)

1. **Right-click** on `install_task_scheduler.bat`
2. Select **"Run as administrator"**
3. Wait for "Task installed successfully" message

The system will automatically check for updates every day at 9:00 AM.

---

## Manual Update Check

To manually check for updates anytime:

Double-click: `run_daily_update.bat`

---

## View Logs

After running, check: `update_log.txt`

This file contains:
- Download progress
- Error messages (if any)
- File statistics

---

## Files Overview

| File | Purpose |
|------|---------|
| `download_all_files.bat` | Download all historical files (2024-2026) |
| `run_daily_update.bat` | Check for new files and download |
| `install_task_scheduler.bat` | Set up daily auto-update |
| `check_system.bat` | Verify system configuration |
| `festbetraege_updater.py` | Main Python script |
| `config.json` | Configuration settings |
| `pdf_links.json` | All 51 PDF file links |
| `update_log.txt` | Execution logs (created after first run) |

---

## Troubleshooting

### Problem: Download fails
**Solution:** 
1. Make sure LetsVPN is connected
2. Check internet connection
3. View `update_log.txt` for error details

### Problem: Python not found
**Solution:**
1. Install Python 3.7 or higher
2. During installation, check "Add Python to PATH"

### Problem: Task scheduler fails
**Solution:**
Right-click `install_task_scheduler.bat` and select "Run as administrator"

---

## Data Statistics

- **Total Files:** 51 PDFs
- **2024:** 24 files (Jan 1 - Dec 15)
- **2025:** 24 files (Jan 1 - Dec 15)
- **2026:** 3 files (Jan 1, Jan 15, Feb 1)
- **Total Size:** ~200-250 MB
- **Update Frequency:** Every 1st and 15th of each month

---

## Support

For detailed documentation, see:
- `README.md` - Complete user guide
- `项目总结.md` - Technical summary (Chinese)

---

**Created:** 2026-02-05  
**Version:** 1.0.0  
**Status:** Production Ready ✅
