# 5-minute demo (synthetic data only)

1. **0:00** Start: `run.ps1`. Open `http://127.0.0.1:8000`. Point out: no cloud, no account, nothing leaves this PC.
2. **0:30** Create the owner account. Note the disclaimer banner: CareVault explains, it does not diagnose.
3. **1:00** Upload the stamped synthetic prescription. Show the job finishing and every extracted line marked "unreviewed".
4. **2:00** Open a line: the original page with the box drawn around it, the OCR text and confidence. Correct one line.
5. **2:45** Try to schedule an unconfirmed medicine: refused. Confirm one, schedule it. An "only if needed" medicine gets no reminders.
6. **3:30** Export the visit brief and the timetable PDF. Show the disclaimer in each, and that only confirmed items appear.
7. **4:15** Security: `python -m app.audit_cli verify`, create an encrypted backup, run `scripts\phi_scan.py` on the storage folder with the synthetic marker.
8. **4:45** Lock the app. Show that going back does not show any page content, and that the dev tools Storage tab holds no health data.
