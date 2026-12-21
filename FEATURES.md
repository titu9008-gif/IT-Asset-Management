# New features

## 1. Admin-only management
* **Administrators** (users with *Staff status*, which includes every superuser) can add, edit and delete records and open the Admin Panel.
* **Everyone else who signs in is read-only**: they can browse every list, open asset pages and use Reports and exports, but the Add / Edit / Delete buttons are hidden and the server rejects those requests.
* To create a read-only user: open `/admin/` → Users → Add user, and leave **Staff status** unticked. Tick it to make someone an administrator.

## 2. QR codes for assets
* Every row in **Assets** has a QR icon that opens the asset's detail page (details, current holder, warranty, assignment / service / damage history).
* The detail page shows the QR code and a **Download PNG** button. **Print label** and the **QR labels** button on the asset list open a printable sheet (all assets, the current search, or one asset).
* The QR code contains the asset page address, so anyone scanning it must be signed in. If you later add a custom domain, set `SITE_URL` to it **before printing labels**, so the codes point at the final address.

## 3. Reports and exports
Open **Reports**. Filters: from / to date (assignments, service records, damage reports) and category (everything). Sections: assets by status, by category, departments, current assignments (with overdue returns), service records, service spend by vendor, warranty tracker, damage reports and the full asset register, plus headline figures.

* **Excel (all)** / **PDF (all)** download everything with the current filters; the small icons on each table download just that table.
* Excel files have one sheet per table, real numbers and dates, filters and frozen headers. Text is always stored as text, so a name such as `=1+1` cannot run as a formula.
* Both files are A4: the PDF is upright A4 (the 11-column asset register uses sideways A4 pages so it stays readable), and every Excel sheet is set up to print on A4 with all columns on one page width and the header row repeated.
* PDF uses a standard Latin font: characters outside Latin scripts (for example Bengali) will not display in the PDF. They are fine on screen and in Excel.

## 4. Warranty e-mail alerts
`python manage.py send_warranty_alerts` e-mails one digest of assets whose latest warranty date (from their service records) ends within the next N days. Nothing is sent when nothing is ending. Options: `--days N`, `--dry-run`.

Railway variables (service **itams-web**):

| Variable | Example |
|---|---|
| `EMAIL_HOST` | `smtp.gmail.com` |
| `EMAIL_PORT` | `587` |
| `EMAIL_HOST_USER` | `you@gmail.com` |
| `EMAIL_HOST_PASSWORD` | an **app password**, not your normal password |
| `DEFAULT_FROM_EMAIL` | `you@gmail.com` |
| `WARRANTY_ALERT_RECIPIENTS` | `a@x.com,b@x.com` (empty = every active admin user that has an e-mail address) |
| `WARRANTY_ALERT_DAYS` | `30` |
| `SITE_URL` | `https://itams-web-production.up.railway.app` (adds links to the e-mail) |

Without `EMAIL_HOST` the e-mail is only printed in the log. To run it automatically, add a Railway service from this repo with start command `python manage.py send_warranty_alerts`, the same variables, and a cron schedule such as `0 3 * * 1` (every Monday, 03:00 UTC = 09:00 in Dhaka). Each run lists everything still inside the window, so weekly is usually enough.

## 5. Photo proof on damage reports
The **Add Damage Report** (and Edit) form has a **Photo proof** box, so the report and its pictures are saved together; if any picture is invalid nothing is saved. Open **Damage Reports** and click the camera icon on a row (or click a date inside an asset's page) to open the report. Administrators can add up to 8 pictures (JPG, PNG, WEBP or GIF, up to 10 MB each) and remove them; everyone signed in can view them. Pictures are shrunk to at most 1600 px, location data is removed, and they are stored inside the database, so no extra storage volume is needed and they survive redeploys.

## 6. Extra sample data
`python manage.py seed_more_data` adds 8 employees, 24 assets, assignments (one overdue), service records with upcoming warranty dates, and damage reports. It never duplicates or changes existing records, so running it twice is harmless. On Railway, set the variable `SEED_MORE_DATA=true` and redeploy to load it once, then delete the variable (otherwise records you delete would come back on the next deploy).

## Tests
`python manage.py test ITAMS` (the unmanaged tables are created automatically in the test database).
