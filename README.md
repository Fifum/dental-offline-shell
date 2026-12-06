# Dental Desk

**The working program of a dental clinic that keeps the clinic running when the internet or the power goes down.**

Dental Desk is a Windows desktop app built for a private dental clinic. It works on top of **Dentist Plus**, the clinic's
certified cloud MIS: it mirrors the schedule and the patients, sends back what was done offline, and adds what the clinic
runs on every day — a medical record with offline dictation, documents in seconds, a cash desk where every handover of cash
is signed for, CRM, a stock and an equipment register with QR labels, a stock app for the staff's phones, the director's
analytics and management accounting.

Every laptop keeps its own copy of the data and works on its own. Laptops of one clinic find each other over the Wi-Fi and
exchange changes directly and through an end-to-end encrypted cloud; one of them talks to Dentist Plus, and another one takes
the role over by itself when it goes quiet. Updates arrive on their own — only the changed files, downloaded once and shared
over the clinic's network.

One `.exe` that installs itself for the current user — no admin rights, no server to run.

**Version 3.34** · 87 releases since 1.3 (December 2026) · 117 test scripts · Python, SQLite and plain HTML/CSS/JS

![Schedule: doctors' columns, the next patient with an allergy flag, visit statuses as in Dentist Plus](docs/screenshots/01-schedule.png)

---

## The problem

The clinic runs everything in Dentist Plus — schedule, patient cards, documents, payments. The power and the internet go down
several times a month, and every time the front desk stops: nobody can see who is booked with which doctor, open a patient's
allergy list or print a consent form while the patient is already in the chair. Paper backups are stale by the next day.

Day to day the clinic needs more than an MIS gives it, too: a stock that knows which cabinet holds what and who approved a
write-off, equipment with service dates and depreciation, a cash desk where every rouble handed over is signed for, and an owner
who gets the day's figures in Telegram without asking.

## The solution

- **Online**, the main computer mirrors Dentist Plus through its partner API — the schedule a year ahead, doctors, branches,
  chairs, payments and full patient cards — and hands the copy to the other computers over the clinic's network.
- **Offline**, everyone keeps working: book and move visits, fill in the record, print documents, take payments, receive
  deliveries. The top bar says how fresh the data is.
- **When the link is back**, everything done offline goes to Dentist Plus automatically — or waits in one checklist, if the
  clinic prefers to check it by hand — and the rules of sending make duplicates impossible.
- **Beyond Dentist Plus**, the program runs the cash desk, the stock, the equipment, CRM, laboratory orders, payroll and
  management accounting on its own.

## Screens

All screenshots show the neutral build in demo mode: an invented clinic with invented patients.

| Patient card | Dental formula |
|---|---|
| ![Patient card: allergy and chronic disease flags, debt, visits](docs/screenshots/03-patient-card.png) | ![Dental formula: fillings, crowns, implants and missing teeth](docs/screenshots/04-dental-formula.png) |

| Medical record with dictation | Document from a template |
|---|---|
| ![Medical record: dictation, visit recording, visit templates, phrase chips, record check](docs/screenshots/05-medical-record.png) | ![Contract filled from the patient, doctor and clinic data](docs/screenshots/06-document.png) |

| Invoice and payment | Cash desk |
|---|---|
| ![Invoice from the price list, partial payment, payment methods](docs/screenshots/07-invoice.png) | ![Cash desk: action tiles, the day's money by method, the open cash shift](docs/screenshots/08-cash-desk.png) |

| Stock and materials | Material card: suppliers and deliveries |
|---|---|
| ![Stock home: four action tiles, balances with pictures, tasks, critical balances and expiry dates](docs/screenshots/09-stock.png) | ![Material card: stock in days, suppliers with the best price, the history of deliveries with lots](docs/screenshots/10-material-card.png) |

| Equipment overview | Equipment card |
|---|---|
| ![Equipment overview: value, depreciation, service due, condition, value by category](docs/screenshots/11-equipment.png) | ![Equipment card: condition, location, ownership, depreciation, quick actions](docs/screenshots/12-equipment-card.png) |

| Director's screen | Inventory label with a QR code |
|---|---|
| ![Director's screen: today and the month against the plan, doctors, hints, weekly summary](docs/screenshots/02-director.png) | ![Equipment card: general data and the inventory label with its QR code](docs/screenshots/13-equipment-qr-label.png) |

**The stock on a phone** — home with tasks, the stock list, an equipment card opened by its QR label:

![Phone app of the stock: home, stock list, equipment card](docs/screenshots/14-phone-app.png)

## What's inside

### Schedule and front desk

| | |
|---|---|
| **Calendar** | Day / 2 days / week, by doctor or by chair, doctor and branch filters; click an empty slot to book (F2), click a visit for its menu — status, move, bill and payment, record, cancel — as in Dentist Plus; drag a visit to another time, doctor or day; recurring visits; overlap warnings; cancelled visits and no-shows behind a counter; doctors' hours from their Dentist Plus schedules; the next patient with an allergy flag above the grid; print the day |
| **Waiting list** | Patients who want an earlier or a specific time, with a count above the calendar and a hint when a visit of that doctor is cancelled |
| **Visit reminders** | One click opens WhatsApp with a ready reminder (name, date, time, doctor, clinic) or copies it for Telegram; editable template; sent reminders are marked for the whole team |
| **Search (Ctrl K)** | Patients by name or phone, screens and actions in one list: type «записать», «оплата», «тема» |
| **Patient tablet** | Any tablet browser on the clinic Wi-Fi, paired once with a 6-digit code; staff send a document or the questionnaire from the card and see «done» when the patient signs |

### Patient card and medical record

| | |
|---|---|
| **Patient card** | Visits, dental formula (permanent and milk teeth), treatments, X-rays and files, periodontal chart, laboratory, CRM, payments, treatment plans, documents; allergies, chronic diseases and the record check right under the header |
| **Medical record** | Complaints, anamnesis, examination, treatment with one-click phrases, ICD-10 dental codes, interactive tooth chart: several states per tooth, caries and fillings on each of the five surfaces, canals and posts, implants with crowns, bridges |
| **Visit templates and prescriptions** | 17 protocols for therapy, surgery, prosthetics, orthodontics, periodontics and pediatrics fill the record, diagnoses, tooth state and prescriptions in one click; prescriptions are checked against the patient's allergies |
| **X-rays and files** | DICOM included (windowing, MONOCHROME1), photos, scans, PDFs; drag & drop, Ctrl+V or the visiograph's export folder; viewer with zoom, brightness, contrast, invert and a before/after split |
| **Periodontal chart** | Pocket depth, recession, bleeding, mobility and furcation for 32 teeth by keyboard or by voice, mean depth, CAL, BOP and the change since the previous chart |
| **Allergy check** | The patient's allergies against the treatment, prescriptions and billed services: the same substance is a stop, the same group (amide anaesthetics, penicillins) a warning |
| **Record check** | Live hints: no ICD-10 diagnosis or tooth, an extraction or root canal without an X-ray, anaesthesia without the drug and dose, no consent, an old questionnaire — rules, not AI |
| **Transfer to Dentist Plus** | «Скопировать для DP» puts the record on the clipboard in the order of the Dentist Plus form; in the automatic mode a record linked to a Dentist Plus visit goes into that visit by itself |

### Documents

| | |
|---|---|
| **Documents** | 15 templates (consents, contract, plan, act, extract, form 043/u, receipt, prescription form 107-1/u, referral, memo) filled from the patient, doctor, clinic and invoice; edit in preview, print, save as PDF, translate with the layout kept |
| **Signatures** | Signed with a mouse, pen or finger here or on the patient tablet; signer, time and a hash of the text are kept, an edit after signing is flagged |
| **Health questionnaire** | Signed by the patient; key answers on the card, allergies fed into the allergy check |
| **Tax deduction certificate** | Year totals from payments, a payer other than the patient, numbering per year, a yearly register |
| **Plan presentation** | Tooth chart with the plan, «economy / standard / premium» options side by side, stages and prices; print, a real PDF (headless Edge), or the patient picks an option and signs on the tablet |

### Money and the cash desk

| | |
|---|---|
| **Cash desk (3.23)** | Starts with tiles, each employee sees the ones of their rights: «Оплата лечения», «Внесение аванса», «Возврат средств», «Дневные расходы», «Передача денег», «Внести в кассу», «Изъять из кассы», opening and closing the shift; the colour of an icon tells money coming, going or moving |
| **Payment before the services (3.23)** | The front desk takes the money even if the doctor has not entered the services yet; the payment waits in «Ждут сверки» and is linked to the invoice with one button once the doctor bills it |
| **Cash handed over by an act (3.22)** | Cash from the drawer to the director, a manager, another administrator or a collector: never more than the shift's expected cash, an act of transfer printed in two copies with the sum in words, «in transfer» until the recipient confirms it under their own account; a finished transfer cannot be changed or deleted |
| **Cash shifts** | Expected cash = opening + cash payments − cash refunds + cash in − cash out; closing with counted cash, terminal and SBP reconciliation, the difference and a printable report |
| **Invoices and plans** | Invoices from the price list with per-line discounts, partial payments, staged treatment plans billed step by step; plan statuses «предложен → продан → в работе → завершён», abandoned plans with a call list |
| **Advance, refunds, installments** | Patient advance and paying from it, refunds with a return receipt, payment schedules with overdue instalments in the debts report and as front-desk tasks |
| **Memberships, certificates, bonuses, families** | Memberships by services and visits; gift certificates by code; bonus points with a cap per invoice; family discounts |
| **Insurance (ДМС)** | Insurers, policies and letters of guarantee; monthly registries in Excel; an insurer's invoice is not the patient's debt |
| **SBP and fiscal receipts** | The clinic's SBP QR with the amount on screen or on the tablet; 54-FZ receipts on ATOL or Shtrih-M registers, or a test mode |
| **Expenses of the day** | Administrators write down every expense — with a receipt or without a document — and see only today's own entries; cash from the drawer goes into the open shift |
| **Dental laboratory** | Work orders with teeth, shade, fittings and due dates; tiles «Новый заказ-наряд», «Принять работу», «Оплатить лаборатории» (3.23.2); paying a lab records an expense, lab cost can be subtracted from the doctor's pay |

### Stock and materials

| | |
|---|---|
| **Home (3.10, 3.23)** | Four tiles — «Принять поставку», «Выдать в кабинет», «Зафиксировать расход», «Создать заявку»; a search that takes a barcode scanner as a keyboard; balances with photos or pictures; «Мои задачи», critical balances and the nearest expiry dates |
| **Separate from Dentist Plus (3.13)** | The stock moves only by the program's own operations and the norms of the services billed here — the clinic's stock, not a guess from the visits |
| **Material card (3.13–3.14)** | Number МТ-…, free balance, reserve for cabinet requests, «в пути», average use and the days the stock will last; balances by cabinet, lots and expiry dates; **every delivery — date, supplier, quantity, price, invoice, lot** — with the last supplier and the best price; analogs; a 40 × 30 mm label with a QR code, the number, the clinic and the name, like the equipment's (3.32.1) |
| **Deliveries** | Supplier, invoice, lots and expiry dates (a «Честный знак» DataMatrix fills them); «+ Новый поставщик» without leaving the delivery (3.21.5); «Завести карточку» makes a new material or a piece of equipment right inside the delivery (3.20) |
| **Requests and approvals** | A nurse asks for materials → the stock manager accepts the request («Принята») and issues it; a nurse's consumption or write-off waits for approval — nothing leaves the stock without a manager |
| **Places** | Main stock, cabinets and branches; transfers as numbered documents |
| **Purchases** | Orders to suppliers seen as «в пути» and never ordered twice; a purchase list from the last 60 days' use with the cheapest supplier; printed requests and Excel |
| **Lots and expiry** | FEFO lots worked out from the move ledger; expired and soon-to-expire materials highlighted, written off in one click |
| **Norms and cost** | Materials per service (техкарта) written off when the service is billed; the cost of a service from norms, purchase prices, laboratory and the doctor's percent |
| **Stock without documents** | A receipt, write-off or count can go without documents: the actual balance moves, the balance «by documents» (accounting only) does not |
| **A card made by mistake (3.21.2)** | Deleted by the director only, and only after its balance is written off — no stock disappears without a document |

### Equipment

| | |
|---|---|
| **Overview (3.15)** | All the clinic's property on one screen: units, initial and residual value, depreciation per month, service due in 30 days, overdue service, repair requests, planned replacement, condition, value by category, the nearest events and quick actions |
| **Equipment card (3.13)** | Photos (several, from the computer or the phone), condition, cabinet and chair, ownership (clinic, rent, leasing, founder's, doctor's), service, documents, inventory, history; quick actions — move, send for repair, plan a replacement, dispose |
| **QR labels** | Inventory numbers continue the clinic's own prefix (СТ-001 → СТ-002); a 40 × 30 mm label for a label printer, one at a time or «Печать наклеек» for the whole list on the screen, one per label (3.32.1); the QR opens the card in the phone app |
| **Receipt and transfers** | Receipt by steps — documents, equipment, accounting, commissioning — each unit with its own card and number; transfers approved by the director: request → approval → move → confirmation, with an act |
| **Service and repair** | Repair, maintenance and diagnostics requests with priority and due date; maintenance schedules with checklists; overdue service on the menu badge and in the day report |
| **Money** | Straight-line depreciation into the P&L every month, the purchase into the cash flow; residual value at disposal; **cost and depreciation are seen with the «Бухгалтерия» right only** |
| **More** | Purchase planning with approval, third-party equipment with contract terms, disposal with acts, documents with validity dates, analytics, an action journal that flags back-dated edits, disposals without documents and night work; 9 reference books; act templates; the sterilization journal |
| **Pictures (3.17–3.18)** | 29 cut-out pictures for items without a photo, picked by name or category; for names the words do not know, the AI set in «Голос и ИИ» picks one |

### Inventory

| | |
|---|---|
| **Materials** | A full-screen count with a printed blank and the scanner; a material found but missing from the list gets its card on the spot (3.22.2); differences become a receipt or a write-off |
| **Equipment** | A check by list: scan the QR or type the inventory number, «Найдено» / «Нет», cabinet and condition, a printed inventory list |

### The stock on the phone

| | |
|---|---|
| **What it does (3.17)** | Home with tasks (approvals, cabinet requests, below minimum, expiry, service), the stock list, material and equipment cards, receipt, consumption and write-off, requests, approval, issue to a cabinet, photos, the scanner for barcodes and QR labels; the same rights as on the computer |
| **The phone of one person (3.18.3)** | «Подключить мой телефон» shows a one-time personal QR (15 minutes); the person makes up a 6-digit PIN on the phone (weak ones are refused) and the phone opens with that PIN only; the director resets PINs and disconnects phones, and a dismissal does it at once |
| **Through the internet** | A PWA on Vercel and a small stock cloud (Supabase edge function): stock and equipment only, no patients; operations queue on the phone without the network and go by themselves |
| **The nurse's phone (3.26)** | Her own home screen of big tiles and big buttons; «Я на месте» / «Ухожу» go into the timesheet of every clinic computer (each puts every mark in once, whatever road it came by); the doctor working in her cabinet's chair now and next, from the Dentist Plus schedule with no patients in it; «Записать расход» in two steps — the material by its picture, then how many |
| **Tasks for employees (3.27)** | The director (or any position given «Задачи сотрудникам: ставить») sets a task — what, to whom, by when; a bell with the count on the computer opens one window «Задачи» (mine with «Сделано», the quick form and «Поставленные мной» with status pills and «Отменить»); on the phone the tab «Задачи» grouped Просрочено / Сегодня / Завтра / Позже / Без срока with a big «Сделано», the nurse sees her first task on her home screen; the tasks travel between computers, the stock cloud and the clinic's Wi-Fi, no patient data in them |
| **The stock manager's phone (3.28)** | Her home screen «Плитки и решения»: the first write-off waiting for her in full with a big green «Согласовать» and «Отклонить» (the nurse sees the reason), six tiles with counts, «Все разделы»; «Заявки медсестёр» — a card per cabinet with the photos, the quantity and the stock on hand, one «Выдать всё · N позиций», and when the main stock is short «Выдать 1 из 2» (the rest stays in the request); the director's per-employee tick «Может утверждать списания» gives or takes the right to approve, on the computers and the phones alike |
| **My shift on the phone (3.29)** | The nurse's card «Моя смена» on top of her home: «Начать смену», the time worked and to the end of the planned shift, «Перерыв» / «Закончить перерыв», «Завершить смену»; the screen of the shift with a ticking timer, the current task, the day's plan (her chair's doctors, today's tasks), «Задачи на смену» — a checklist per position the director keeps in «Графики работы» → «Чек-лист смены», ticked with big boxes — the shift's results and her timesheet by month; breaks come off the timesheet's hours; every computer works the days out the same and writes them only when they change, so two computers never conflict |
| **The управляющий's and the director's phones (3.30)** | A new built-in position «Управляющий» (Manager of the clinic): the stock in full, the reports, the work schedules, the tasks, and the approval of purchases and inventory shortages up to a limit the director sets (30 000 ₽ by default) together with the month's purchase budget; above the limit only the director decides, and «Передать директору» passes a purchase on with who and when. A stock manager's order and a shortage found by a count wait for that decision instead of changing the stock. On the phone: the управляющий's home of three counts (Закупки, Списания, Недостачи), the first decision in full and six tiles (all the stocks, the cabinets, expiry, inventory, the norms, a task); the director's home of his orders, the month's summary and «Ждут вашего решения» over the limit first, with tiles for the finances, the budget, the materials by doctor, the losses, the cost of treatment and the reports — the figures the phone cannot count itself come from the clinic computer, with no patient in them |
| **The doctor's phone and «Что сделать?» (3.31)** | A new right «Склад: заявки и расход своего кабинета» for the built-in «Врач» (positions made from it before get it once): the doctor's home of big tiles on one screen — «Моя смена» with his own hours from the Dentist Plus schedule and the nurse who started her shift in his cabinet, six tiles; «Заказать материалы» — his cabinet's frequent materials with photos, what the cabinet has («мало» in red), «−» / «+» in the row and one «Отправить заявку · N позиций»; «Мои заявки»; the consumption norms without the money. His consumption and write-offs wait for the stock manager, and he sees no price anywhere. A scan now asks «Что сделать?» with the actions the person's rights allow (the nurse and the doctor: used, order more, spoiled; the stock manager: receive, issue, write off; the управляющий and the director open the card first; equipment: in place, service or repair, condition, a photo) |
| **A new material by a photo (3.32)** | The stock manager, the управляющий and the director photograph a package on the phone; a clinic computer reads it — Windows OCR, then the program's own AI (a model that sees pictures looks at the photo, a text-only service gets the text read on it) — and the phone fills the card: the name with its shade, the maker, the pack and the unit it is counted in, the clinic's own category, the barcode (its check digit checked), «годен до» and the lot. What the person typed stays theirs; «Похоже, уже есть» offers a card with the same barcode or name; «Принять сразу» receives the package in hand with its lot. On the clinic's Wi-Fi the computer reads it at once; through the internet the photo waits in the stock cloud, and while the screen is open the computers look for it every few seconds. Nothing of the photo is read in the cloud, and a package carries no patient data |
| **Instruments, sets and «Как обрабатывать» (3.33)** | A section of its own for hand and surgical instruments, handpieces and sets: how many of each and where (receipts, moves, write-offs by place), sets with their state and «Стерилен до» set by a cycle of the sterilization journal, an instrument moved over from the equipment keeps its number and QR. Every instrument, set, piece of equipment and material card has «Как обрабатывать»: the clinic's own videos (a phone clip uploaded in pieces and made small on the computer, about 15–25 MB for two minutes) and PDF instructions. A phone scan offers «Смотреть видео» first; over the clinic's Wi-Fi the video comes from the computer, outside from a 480 px copy in the stock cloud |
| **«База знаний» (3.34)** | The clinic's lessons — a video, subtitles made from its speech and PDFs — in versions, linked to many cards at once (a material, a piece of equipment, an instrument, a set, or every unit of an equipment model) without copying the file. A nurse proposes a video, a doctor or an administrator prepares drafts, the управляющий uploads and links; only the director approves and publishes, and the new version replaces the old one in every card at once. The cards' tab «Обучение» plays a lesson from where one stopped, on the computer and on the phone («Смотреть обучение» after a scan). Each computer keeps every video or fetches the parts it plays from a peer (a 2 GB cache); only the lessons marked «Вне клиники» go to the stock cloud as a 480 px copy (1 GB a clinic, photos included) |
| **Through the clinic's Wi-Fi (3.19)** | No internet — the clinic computer serves the same app under `/s/` and answers its API itself; the camera scanner works over https with **the clinic's own certificate authority** (Android certificate / iPhone profile, the key never leaves the clinic computer, the fingerprint is shown on both sides) |

### CRM

| | |
|---|---|
| **Tasks** | Due dates, assignees, a menu badge, one-click call results; tasks made by rules — a call after an extraction, an implant check-up, a hygiene recall in six months, an agreed plan with no visits — with ids built from rule, patient and date, so two offline laptops make the same task |
| **Requests and funnel** | A board «new → contacted → booked → came / lost» that moves by itself from the schedule, phone matching against existing cards, a funnel by source and channel |
| **Segments and mailing** | Lapsed, unfinished plan, service long ago, birthday, debt — with a WhatsApp mailing queue |
| **Visit scores and reviews** | NPS 0–10 on the tablet, by WhatsApp or by phone; a high score shows QR codes of the clinic's map pages, a low one opens a task for the director |
| **Advertising payback** | Spend by source against requests, new patients and payments |

### Director, reports and accounting

| | |
|---|---|
| **Director's screen** | Today and the month against last month and the plan, a forecast from the pace of working days, average check, new patients, cancellations; doctors with plan, forecast and load; plain-language hints that open the right screen; the weekly summary |
| **Plan vs fact** | Monthly targets for payments, visits and new patients per clinic and doctor |
| **Analytics and reports** | New vs repeat patients, retention cohorts, chair and doctor load with a weekday × hour heat map, conversion consultation → plan → treatment, material share of revenue; revenue by doctor, service and day; debts and advances |
| **Management accounting** | Profit and loss by months, cash flow by days and accounts, the financial model with break-even and «what if», payroll with percent schemes, administrators' motivation, timesheet against the work schedules |
| **Owner's reports (3.21.3, 3.22.1)** | The day, the week and the month in Telegram (the clinic's own bot; every recipient added by a QR code) and by e-mail, with an Excel workbook to read — «Сводка» and a sheet per list, money as numbers, problems in red; a failed recipient is retried alone |

### AI and voice

| | |
|---|---|
| **Dictation** | The doctor dictates the visit; speech is recognized on the laptop (Whisper, no internet), split into record fields, ICD-10 codes and tooth states by offline rules |
| **Visit recording** | A visit is recorded only after the patient's consent is noted; voice prints tell the doctor and the assistant from the patient |
| **Assistant (Ctrl J)** | «who do I have tomorrow», «revenue of Dr. Guseva in October», «book Petrova on Thursday at 15:00» — answers from the program's data with the rights of the employee who asks; bookings and tasks are only proposed and done after «Yes» |
| **Texts in seconds** | A memo for the patient, an explanation of the diagnosis, an extract, a letter to the insurer, translations into nine languages — by rules without the AI, retold by a model with the patient's name, phone and dates removed |
| **Local model** | Ollama with Gemma / Qwen and the clinic's own «dental-desk» model; a quality check on the program's real tasks |

### Staff, sign-in and rights

| | |
|---|---|
| **Accounts** | Self-registration, the director's approval, positions with per-person overrides; passwords as PBKDF2 hashes, sessions by token, every request checked on the server against the employee's rights |
| **Positions and rights** | The director makes positions and ticks what each may see and do; built-in «Менеджер склада» (3.13), «Медсестра», «Бухгалтер» and others; a change works at once on every laptop |
| **PIN sign-in (3.18.4)** | On a shared computer «Кто работает?» opens by itself when the last person signed in has a PIN: pick yourself, type 4–6 digits; five mistakes lock the PIN |
| **Action journal** | Bookings, payments, treatments, stock and equipment operations, rights and sign-ins with the employee's name |

### Platform

| | |
|---|---|
| **Clinic network (3.0)** | No server: every laptop has its own database, laptops of the clinic find each other by UDP and exchange versions directly; joining needs the director's approval with a six-digit code on both screens |
| **Dentist Plus failover (3.21.1)** | One computer talks to Dentist Plus; when it is heard of nowhere for 30 minutes, exactly one other computer takes the role, and the old one steps down when it comes back |
| **Updates (3.1, 3.12, 3.21)** | A signed feed checked once a minute; «только изменения» — about 15 MB instead of 116 MB; downloaded once and shared over the clinic's network; resumed after a break; installed by themselves when nobody is at the computer |
| **Backups** | A verified, compressed copy at start, every 2 hours and on exit, made while the app keeps working; rotation; a second folder on a flash drive; one-click restore |
| **Settings (3.24)** | «Обзор» shows what is set up and what is not; sections named by meaning; search with synonyms («бот», «флешка», «чек», «права») leads to the block and lights it up; a red «not set up» message has a button to the setting |
| **User guide (3.19.1)** | The whole guide inside the program — chapters, search, PDF — for the director and every position, updated with every big release |
| **Look** | The client's red-and-white design (3.18), light and dark themes, every monitor from 1024 to 2560 px and Windows scaling up to 150 % (3.17.2), the program's own drop-down lists (3.24.2), Inter |
| **Demo mode** | An invented clinic with schedule, patients, stock and equipment; leaving it leaves nothing behind (3.19.3) |
| **Moving a base in** | Patients from IDENT, Dentist Plus or any table (.xlsx / CSV, Windows-1251 too) with column recognition and duplicate checks |
| **Disk encryption check** | Settings show whether the drive with the database is protected by BitLocker, read without admin rights |

## Releases since 3.12

| Version | What it brought |
|---|---|
| **3.12** | Updates «только изменения»: only the changed files (about 15 MB instead of 116 MB), shared between the clinic's computers, resumed after a break; cancelled visits behind a counter, as in Dentist Plus |
| **3.13** | The new stock: separate from Dentist Plus; the equipment card with QR labels; the material card with the history of suppliers; «Менеджер склада»; equipment money for accounting only; the Inter font |
| **3.14** | Three sections — «Склад и материалы», «Оборудование», «Инвентаризация»; depreciation in the P&L, purchases in the cash flow; orders to suppliers «в пути» |
| **3.15–3.16** | «Оборудование» by the clinic's mock-ups: overview, register, receipt by steps, transfers with approval, service and repair, purchase planning, documents, analytics, action journal, reference books |
| **3.17** | The stock and the equipment on the staff's phones; photos of equipment; pictures for items without a photo; every monitor from 1024 to 2560 px |
| **3.18** | The client's red-and-white look; the phone of one person with a PIN of their own; the AI picks pictures of equipment |
| **3.19** | The phone's stock over the clinic's Wi-Fi without the internet, with the clinic's own certificate for the camera; the user guide inside the program; the demo as a sandbox |
| **3.20** | «Завести карточку» inside a delivery; a click on a visit opens its menu, as in Dentist Plus |
| **3.21** | Updates install by themselves on every computer; Dentist Plus moves to another computer when the main one is gone; Telegram reports for every recipient; «+ Новый поставщик» in a delivery |
| **3.22** | Cash handed over by an act, confirmed by the recipient; the reports' Excel as a readable workbook; new cards during the inventory count |
| **3.23** | «Касса администратора» with tiles and payments before the services; the same calm tiles in the stock, the equipment and the laboratory |
| **3.24** | Settings that are quick to find; the program's own drop-down lists; an update dialog that fits any laptop screen |
| **3.25** | The phone for every employee: sign in with their own PIN or the program's password, with every right of the position |
| **3.26** | The nurse's own phone screen: «Я на месте» / «Ухожу» into the timesheet, the doctor of her chair, «Записать расход» in two steps |
| **3.27** | Tasks for employees: the bell and the window «Задачи» on the computer, the tab «Задачи» on every phone, «Сделано» in one tap |
| **3.28** | The stock manager's phone: write-offs to approve in one tap, the nurses' requests issued with «Выдать всё», the tick «Может утверждать списания» |
| **3.29** | «Моя смена» on the nurse's phone: start, break and end of the shift, the plan, the shift's checklist, results and history; breaks in the timesheet |
| **3.30** | The position «Управляющий» and the director on the phone: purchases and shortages approved up to the director's limit, the month's budget, the summary and the tiles |

---

## Under the hood

### Three decisions worth explaining

**A tolerant reader on top of the documented schema.** The documented names of the partner API come first (`fname`/`lname`,
`date_of_birth`, `start`/`end`, status codes, `is_cancelled`). Older or unexpected answers still work: every field is read
through a list of candidate names and formats — `start`, `date` + `time`, ISO with a timezone, Unix seconds, `dd.mm.yyyy`;
patient as an id or a nested object; doctor as an object or a list. The raw JSON is always stored too, and a built-in **API
diagnostics** screen shows real responses so the mapping can be tuned without a rebuild. The sync is tested against four
differently shaped fake servers and one that follows the partner documentation to the letter.

**Writes that can't create duplicates.** Automatic sending to the clinic's live system follows strict rules: an item counts as
sent only on a 2xx answer; a write that timed out is never retried automatically (status «check by hand»); before creating a
visit the app looks for the same visit in Dentist Plus; after creating it re-reads the day and compares time and doctor; a change
of a visit reads the visit first and sends its required fields back with the change on top. Endpoint paths and field names live
in settings, so they can be corrected on site. Payments stay manual — they need a fiscal receipt anyway.

**Local edits as an overlay, not a fork.** Offline changes never touch the mirrored tables. A moved appointment is a local row
that hides the mirrored one; the calendar is a `UNION` of both. When the next sync brings the change back from Dentist Plus, the
overlay disappears on its own and a temporary patient card is merged into the real one. The mirror can be replaced at any time
without losing anything typed by staff.

### Clinic network without a server (3.0)

A clinic where the power — and the router with it — goes off several times a day cannot depend on one computer being the
server. Every laptop keeps its own database and works on its own; computers of the same clinic that see each other in the Wi-Fi
find each other by a UDP broadcast and exchange changes directly, every minute and within a second or two after any change. The
installer adds the firewall rule (one UAC prompt), the first computer creates the clinic, and a new computer finds it and asks to
join — the director clicks «Принять» after checking a six-digit code shown on both screens. Until then the new computer gets
nothing: patient data never goes to a device just because it is in the Wi-Fi.

* **Pairing.** The new computer sends a one-time X25519 public key; the code on both screens is made from it, so a substituted
  key shows a different code. On «Принять» the clinic key is sealed for exactly that key (X25519 + HKDF + AES-GCM). Every later
  request and answer is sealed with the clinic key (AES-256-GCM).
* **Versions, peer to peer.** A local change becomes a version with a version vector (`{computer: counter}`, the counter a time
  in ms, so it keeps growing after a restore from a backup) and a link to the row it was made from. A computer passes on what it
  got from a third computer, so every change reaches everyone. A vector that covers another wins; two concurrent versions are
  merged field by field against their common ancestor, and the result gets a version made from its content — two computers
  merging the same pair end up with the same row instead of bouncing it. Files go the same way, encrypted, by checksum.
* **Cloud and LAN together.** The cloud carries the same versions, end-to-end encrypted (AES-256-GCM rows under HMAC names, the
  clinic key never leaves the clinic); each computer remembers which version the cloud has, so a row that came over the Wi-Fi is
  not sent again and is never a false conflict.
* **One computer talks to Dentist Plus (3.7.2), and the role moves by itself (3.21.1).** The clinic has one API login and every
  new login logs the previous one out, so only the «main» computer calls the API and the others take its copy over the LAN. Every
  computer renews a small replicated mark every five minutes. When the main computer is heard of nowhere for 30 minutes, exactly
  one follower with the login takes the role — they queue up by node id — and the old main computer steps down when it comes
  back, without logging in first. Heard of only through the cloud means a broken LAN, not a dead computer: the role stays and the
  follower says what to fix. Rows the old main computer may have sent just before it vanished wait for its own rows, so nothing
  reaches Dentist Plus twice.
* **Stable keys.** Integer primary keys differ between laptops, so replicated rows travel under a stable key (a random uid, or
  the login) and references between tables are translated on the way; staff in schedules, pay schemes and payouts are stored by
  login.

### Accounts and permissions

Every request carries a session token and is checked against the employee's permissions, so a hidden button is never the only
protection. A new employee registers, the director approves the request and picks a position; any position can be fine-tuned
per person. Passwords are PBKDF2 hashes, only token hashes are stored, repeated wrong passwords are throttled, blocking an
employee ends their sessions at once, and the last director cannot be demoted. Accounts and positions replicate by login, so a
change of rights works on every laptop of the clinic within a minute.

### Updates: signed, small, shared and automatic (3.1, 3.12, 3.21)

* **Feed.** Once a minute the program reads `latest.json` from a release feed — a download link, not the REST API, with
  `If-None-Match`, so several laptops behind one IP are never rate-limited. `latest.json` is signed with Ed25519 (the public key is
  built in); size and SHA-256 are checked after the download and again right before installing.
* **Only the changes (3.12).** Every build carries a manifest of its files with sizes and SHA-256. The program compares it with
  its own folder, downloads only the changed files (about 15 MB instead of 116 MB), assembles the new version next to itself and
  checks every file against the signed manifest; a small helper swaps the folders. Anything that does not match — a modified file,
  another version, a damaged download — falls back to the full installer.
* **Over the clinic's network.** A computer that has downloaded and checked an update offers it to the others; they ask their
  neighbours first, wait for a download already in progress and go to the internet only when nobody has it. A file from the LAN is
  checked against the signed manifest, so a computer of another clinic can neither take it nor slip in its own. Broken downloads
  resume from the same byte, after a restart too.
* **By themselves (3.21).** «Устанавливать обновления сами» — one replicated setting for the clinic: every computer installs a new
  version right after start or when nobody has touched the mouse or keyboard for 10–60 minutes, after a minute's warning with «Не
  сейчас»; three failed attempts fall back to the director's button.
* **Privacy.** A clinic's build carries its name, so its installer and notes are stored encrypted with a key that exists only in
  that build (`app/brand.json`, never in git).

### Add-on over Dentist Plus (3.2) and no double entry (3.3)

Dentist Plus is the clinic's official, certified system: the medical record and every document an inspector may ask for live
there, and the program says so out loud. In the mode «Надстройка над Dentist Plus» (on by default, switched by the director only)
data from Dentist Plus carries a discreet «из Dentist Plus», the record and prescriptions carry «Черновик для Dentist Plus», and
official documents say «Не для контролирующих органов» on screen and on paper — or are hidden altogether. Internal papers stay as
they are.

So that nothing is typed twice, «Скопировать для DP» puts the whole record on the clipboard in the order of the Dentist Plus form
(sections, their order and names are a clinic setting); the record is marked «перенесено в Dentist Plus» with who and when, the
mark travels to the other computers, a real change drops it. «Не перенесено» lists unmarked records by day and doctor with a
reminder at 20:00, and «Сверка» compares records, invoices, payments and documents of a period with the finished Dentist Plus
visits.

### Partner API by the documentation (3.7)

The integration follows the partner documentation of Dentist Plus: base `https://api2.dentist-plus.com/partner`,
`POST /auth {login, pass}` → `{token, expires_at}`, `Authorization: Bearer`, pages `?page&per_page` (at most 200) with
`{meta, data}`.

* **Token.** Renewed two minutes before `expires_at`, and on a 401 up to twice.
* **Visits.** Asked with `with_deleted=1`: a cancelled visit shows as «Отменён» instead of vanishing; status codes become words, so
  reports count arrivals and no-shows correctly.
* **Reads.** `/payments` (for «Сверка»), `/schedule` per doctor in windows of 31 days, halved when the answer hits its 100-row cap,
  `/chairs` and `/record_statuses` once an hour.
* **Writes (transfer mode «auto»).** `POST /patients` with the required fields; `POST /visits` with `status_id` matched to
  `/record_statuses` by title and `chair_id` by the chair's title; a move, edit or status reads `GET /visits/{id}` and sends
  `PUT /visits/{id}` with the visit's writable fields and the change on top; a cancel is `POST /visits/{id}/cancel {reason}`; a
  patient edit is `PUT /patients/{id}` with the card read first; a record linked to a Dentist Plus visit goes into that visit's
  fields. 401 and 429 on a write are repeated — the server did not do it.

### Stock and equipment (3.10–3.21)

* **A ledger, not counters.** Materials are a ledger of moves; balances, places and FEFO lots are worked out from it, so an edited
  invoice never breaks a lot. A receipt, transfer or approved write-off is a document whose moves get stable `uid`s: two managers
  approving the same row on two offline laptops converge to one write-off, not two.
* **Separate from Dentist Plus (3.13).** The write-off by finished Dentist Plus visits of 3.5 is retired — the clinic's stock moves
  only by its own operations and the norms of the services billed here; the old write-offs stay in the history.
* **Rights in the API, not in the menu.** `stock_ops` (a nurse: deliveries, issue, requests, consumption), `stock_edit` (receipts,
  write-offs, counts), `stock_approve` (approvals), `equipment`, `accounting` (equipment money); a write-off by someone without the
  right becomes a row of `stock_approvals`, and the equipment card is served without its money fields to everyone without
  «Бухгалтерия».
* **Depreciation.** Straight line from the month after commissioning, cost less salvage over the useful life, stopped by the
  disposal; the total of k months is rounded once, so the schedule adds up to the base exactly.
* **Photos and documents** of materials and equipment travel as files of a hidden owner, shrunk to 1200 px JPEG, by checksum over
  the LAN and the cloud — the same transfer as X-rays, never mixed with a patient's files.
* **The cloud of the stock (3.13–3.18).** A Supabase edge function (`cloud/stock`) keeps the stock and equipment tables for the
  phones — no patients and no patients' money. Unlike the clinic cloud it reads the rows: it checks a phone's rights and runs the
  stock operations itself. The phone app is a PWA on Vercel (`phone/`) with an offline queue and photos uploaded by the phone. A
  personal QR binds one phone to one person; PINs and tokens are stored as hashes.
* **The phone on the clinic's Wi-Fi (3.19).** The clinic computer serves the files of `phone/` under `/s/` and answers the same API
  routes (`phone_lan.py`) as the phone's employee, through the program's own methods and journal; an operation repeated after a
  lost answer is done once. For the camera the computer runs its own certificate authority (`clinic_ca.py`) for addresses inside the
  clinic network only; the phone installs it from `/s/ca`.

### Finance and staff (3.4) and treatment plans (3.6)

* **Profit and loss by months** — revenue, variable costs, margin, fixed costs by category, salaries, depreciation, operating and
  net profit; salaries are accrued pay, so payouts are never counted twice. **Cash flow** — money that really moved, by days or
  months and by «where the money is»; paying from the advance or by bonuses moves no money.
* **Administrators' motivation** — a sum per booking that came, per new patient, per CRM request brought to a visit, a percent of
  own sales and a bonus for the clinic's plan; bookings are matched to visits by id, doctor and minute, or patient and day.
* **Timesheet** — «Я пришёл» / «Я ушёл» against the work schedule: late, early, absent, corrections journaled.
* **Plan statuses** — «Предложен», «Продан», «В работе», «Завершён», «Брошен», «Отказ», set by rules where the data allows (a bill or a
  visit → in work, everything billed → finished, 60 idle days → abandoned) and by hand, with history; abandoned plans make a call
  list whose results become CRM tasks; automatic rows get ids made of the plan and the change, so two offline laptops keep one.

## Architecture

```
Dentist Plus partner API
        │  main computer only, every 5 min (paged, Retry-After), failover by itself (dp_main.py)
        ▼
  sync.py ── api_client.py ── normalize.py (tolerant field reader)
        │                         pusher.py (automatic sending, no duplicates)
        ▼
  SQLite (WAL, one transaction per chunk — safe on power loss)
        ▲
  server.py  HTTP API + UI files · auth.py (accounts, positions, sessions, journal) · /s/ phone app (phone_lan.py)
        ▲
  main.py on every computer (pywebview / WebView2 window)
        ▲
  ui/  plain HTML/CSS/JS, no framework, fully offline (fonts bundled)

  replica.py  triggers → versions · three-way merge · conflict journal
        ├── p2p.py      clinic LAN: UDP discovery, pairing by the director, sealed exchange of versions, files and updates
        └── cloud.py    https: AES-GCM rows under HMAC names → cloud/cloud_server.py (many clinics, one SQLite file each)

  stock_cloud.py ── https ──► cloud/stock (Supabase edge function) ◄── phone/ (PWA on Vercel, offline queue)
  updates.py ── signed latest.json + manifest ──► only the changed files, from the internet or a neighbour ──► update_helper
```

| File | Role |
|---|---|
| `app/main.py` | Window, start, the data API of every screen, autostart |
| `app/server.py` | Each computer's own server: HTTP API, permission checks, UI files, the phone app under `/s/` |
| `app/p2p.py` | Clinic network: discovery, pairing with the director's approval, sealed peer-to-peer exchange of versions and files |
| `app/replica.py` | Replication: change capture by triggers, stable keys, three-way merge, conflict journal |
| `app/cloud.py` / `cloud/cloud_server.py` | Encrypted cloud sync for many clinics (standard library only) |
| `app/dp_main.py` | One computer talks to Dentist Plus; the others take its copy; failover |
| `app/sync.py` / `app/api_client.py` / `app/normalize.py` | Mirror of Dentist Plus: online check, paging in any shape, retries, tolerant field reader |
| `app/pusher.py` / `app/dp_transfer.py` | Automatic sending with dedupe and verification; «Скопировать для DP», marks, «Сверка» |
| `app/db.py` / `app/local.py` | Schema and migrations; everything created in the app: visits, records, documents, invoices, payments |
| `app/auth.py` / `app/staffref.py` | Accounts, positions and rights, sessions, PINs of the computer and the phone, action journal; staff by login |
| `app/stock.py` | Materials as a ledger of moves, receipts, write-offs, counts, norms, lots (FEFO), purchases, places, equipment and depreciation |
| `app/stock_flow.py` | Requests from cabinets, approvals, the stock's home screen |
| `app/stock_auto.py` | Cost of services, materials for the P&L (the 3.5 write-off by Dentist Plus visits, retired in 3.13) |
| `app/stock_cloud.py` / `cloud/stock/` | The cloud of the stock for the phones: rows of the stock and equipment, phones and their PINs |
| `app/phone_lan.py` / `app/clinic_ca.py` / `app/phone_cert_page.py` | The phone app on the clinic's Wi-Fi: its API, the clinic's certificate authority, the page that installs it |
| `app/barcodes.py` | EAN-13 / EAN-8 and internal barcodes of the labels, drawn as SVG |
| `phone/` | The stock app for phones: one page, a service worker, an offline queue, the scanner |
| `app/cash_transfer.py` | Cash handed over by an act, confirmed by the recipient |
| `app/finance.py` / `app/fiscal.py` / `app/loyalty.py` | Advance, refunds, schedules, memberships, cash shifts, insurers; fiscal receipts; certificates, bonuses, families |
| `app/daily.py` | Expenses of the day, the day report: text, Excel, e-mail and Telegram, retries |
| `app/accounting.py` / `app/finmodel.py` / `app/finreport.py` | Expenses and payroll; the financial model; P&L, cash flow, the week and month reports |
| `app/motivation.py` / `app/timesheet.py` / `app/shifts.py` | Administrators' motivation, the timesheet, work schedules |
| `app/director.py` / `app/reports.py` | Director's analytics, plan vs fact; revenue, visits, debts |
| `app/crm.py` / `app/marketing.py` | Tasks and rules, requests and funnel, segments, NPS, advertising payback; call lists |
| `app/plans.py` / `app/plan_status.py` | Treatment plan options, presentation and PDF; plan statuses and the call list for abandoned plans |
| `app/lab.py` | Dental lab orders, labs, paying labs |
| `app/forms.py` / `app/tablet.py` / `app/taxcert.py` | Signatures and the questionnaire; the patient tablet; tax deduction certificates |
| `app/files.py` / `app/perio.py` / `app/allergy.py` / `app/medcheck.py` | Patient files and DICOM; periodontal chart; allergy rules; the record check |
| `app/speech.py` / `app/dictation.py` / `app/voices.py` / `app/consents.py` | Offline speech recognition, dictation into record fields, voice prints, consent to a recording |
| `app/ai.py` / `app/assistant.py` / `app/ai_docs.py` / `app/llm_local.py` / `app/ai_eval.py` | The optional AI layer, the assistant with the asker's rights, texts and translation, the local model and its quality check |
| `app/updates.py` / `app/manifest.py` / `app/update_helper.py` / `app/swap.py` | Signed feed, manifests, «только изменения», sharing over the LAN, swapping the program folder |
| `app/installer.py` / `app/setup_main.py` | The shipped `.exe`: a small installer carrying the program folder |
| `app/backup.py` / `app/security.py` | Backups with integrity check, rotation and restore; disk encryption state |
| `app/guide.py` | The user guide inside the program and its PDF |
| `app/demo.py` / `app/demo_sandbox.py` | The invented demo clinic; leaving the demo leaves nothing behind |
| `app/importer.py` / `app/devreport.py` | Patient import from tables; the developer's report — the shape of API answers without patient data |
| `app/printguard.py` | Print preview over the window that never closes the program |
| `app/config.py` | Paths, settings, DPAPI, the neutral brand and the clinic's `brand.json` |
| `tools/` | `build_guide.py` (guide PDF), `screenshots.py` (these screenshots), `update_sign.py` / `publish_update.py` (signing and publishing releases), `pack_app.py` (manifest) |

## Details that were harder than they looked

- **Power cuts mid-sync.** Visits are replaced one chunk per transaction with SQLite in WAL and `synchronous=FULL`; a cut leaves
  the previous data intact.
- **Endpoints that ignore filters.** If the server returns visits outside the requested dates, or ignores `?page`, the client
  notices and stops instead of looping.
- **Start time.** A single-file PyInstaller build unpacked ~300 MB into a temp folder on every start, and the antivirus re-scanned
  it each time. The shipped `.exe` is a small installer that puts a folder build in place once; the program then starts with
  nothing to unpack (3.2 s → 1.1 s to a ready server on the test laptop).
- **An update dialog drawn by the previous version.** The dialog that offers an update is shown by the version already
  installed, so the notes in the feed are written for the oldest dialog still in the field — versions up to 3.10 cannot scroll it.
- **Two laptops, no network, same stock.** A write-off approved twice offline, a delivery received on two laptops, a rule task made
  twice — every such row gets an id built from its content, so the sync converges to one.
- **Printing closed the program.** WebView2's print preview covers the whole window and its × closed the app; since 3.15.1 the ×
  closes only the preview.
- **A camera on a page without the internet.** A phone's browser gives the camera only to https; the clinic computer issues its
  own certificate for addresses inside the clinic network, and the phone shows the same fingerprint as the program.
- **Secrets.** The API password, the bot token and the mail password are encrypted with Windows DPAPI and decrypt only under the
  same Windows account.

## Stack

Python 3.11 · pywebview (Edge WebView2) · SQLite · requests · cryptography · faster-whisper · segno (QR) · vanilla
HTML/CSS/JS · PyInstaller (a folder build inside a small installer) · Playwright (screenshots and UI tests) · Supabase edge
function and a Vercel PWA for the phones

No web framework: each computer's server is the standard-library HTTP server, and the cloud server is a single standard-library
Python file.

## Running it

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python app\main.py          # desktop window, demo data
.venv\Scripts\python app\devserver.py     # same UI in a browser at http://127.0.0.1:8775 (the phone app at /s/)
powershell -File build.ps1                # release\DentalDesk-<version>.exe, older builds move to release\old\
.venv\Scripts\python tools\screenshots.py # docs/screenshots from a neutral copy in demo mode
.venv\Scripts\python tools\build_guide.py # docs\Руководство Dental Desk.pdf
python cloud\cloud_server.py serve --port 8780          # test cloud (see cloud/README.md for a VPS)
```

Set `DD_SIGN_THUMBPRINT` to a code-signing certificate's thumbprint and `build.ps1` signs the exe files.

The app starts in demo mode with an invented clinic. To connect a real account: Settings → Dentist Plus → untick demo mode →
partner API login and password → «Проверить подключение» → «Сохранить и синхронизировать».

**Branding.** The public build is called *Dental Desk*. A clinic build puts its own name, mark, icon and data folder into
`app/brand.json`, which is kept out of the repository:

```json
{"name": "My Clinic", "short": "MC", "sub": "clinic", "exe": "MyClinic", "folder": "MyClinic"}
```

## Tests

Every test is a plain script that prints its checks and the failures; most start their own throw-away data folder, fake
servers or several processes.

```powershell
.venv\Scripts\python tests\test_api_all_functions.py   # every function of the data API
.venv\Scripts\python tests\test_p2p.py                 # three computers (processes): discovery, pairing, both-way sync, conflicts, LAN + cloud
.venv\Scripts\python tests\test_dp_partner_api.py      # a fake server as the partner documentation says: token, paging, statuses, every write
.venv\Scripts\python tests\test_dp_failover.py         # the main computer vanishes: exactly one follower takes Dentist Plus, nothing sent twice
.venv\Scripts\python tests\test_update_delta.py        # «только изменения»: manifests, a modified file, falling back to the full installer
.venv\Scripts\python tests\test_update_lan.py          # an update shared over the clinic's network, resumed downloads
.venv\Scripts\python tests\test_stock.py               # the stock ledger, receipts, write-offs, counts, rights
.venv\Scripts\python tests\test_stock_roles.py         # the stock manager, accepted requests, a nurse's write-off only through approval
.venv\Scripts\python tests\test_material_card.py       # the material card: reserve, «в пути», days of stock, suppliers and the best price
.venv\Scripts\python tests\test_equipment_card.py      # the equipment card: inventory numbers, QR, documents, disposal, money by right over HTTP
.venv\Scripts\python tests\test_phone_wifi.py          # the phone app on the clinic's Wi-Fi: PINs, sessions, operations done once, the certificate
.venv\Scripts\python tests\test_stock_cloud.py         # the cloud of the stock against a fake edge function
.venv\Scripts\python tests\test_cash_transfer.py       # cash handed over by an act: limits, confirmation by the recipient, immutability
.venv\Scripts\python tests\test_finance_staff.py       # P&L, cash flow, motivation, timesheet, the week and month reports
.venv\Scripts\python tests\test_ui_fit.py              # text stays inside its box on every monitor
.venv\Scripts\python tests\test_select_menu.py         # the program's own drop-down lists, driven in Edge
```

`tests/` holds 95 such scripts — from the tolerant reader and the fiscal register drivers to backups, the installer and the guide.

## Status and privacy

Version 3.24.3, in daily use at a private dental clinic. All screenshots use an invented demo clinic — no real patient appears
anywhere in this repository, and the clinic's name lives only in its own git-ignored `brand.json`. Medical data is stored on the
clinic's computers; the clinic cloud sees only encrypted rows, and the cloud of the stock holds no patients at all. The clinic is
advised to use Windows sign-in and BitLocker, which the program checks for.

Document templates are generic drafts written for this project and are meant to be reviewed by the clinic's lawyer.

## License

Code — MIT. Bundled fonts: Inter and Playfair Display SC — SIL Open Font License 1.1 (`app/ui/fonts/Inter-OFL.txt`,
`app/ui/fonts/OFL.txt`).
