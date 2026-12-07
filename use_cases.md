# ClassHub — Use Cases & Real-World Scenarios

This document captures the core student and parent pain points and use-case scenarios derived from real-world class group coordination. All scenarios are generalized and anonymized so this file serves as a clean, permanent product specification.

---

## 1. Personas & Roles

| Persona | Primary Needs | Typical Device |
| :--- | :--- | :--- |
| **Student** | Check tomorrow's packing list, verify exact homework questions, catch up on missed notes, revise exam portions & past papers. | Mobile / Shared Parent Phone |
| **Parent** | Confirm school timings/holidays/uniforms, verify homework due dates, check whether a missing notebook is actually submitted to the teacher, find school portal links & procedures. | Mobile |
| **Active Contributor / Class Rep** | Share daily recaps, board notes, and teacher reminders once in a structured place instead of answering the same question 5 times. | Mobile / Desktop |
| **Class Admin / Coordinator** | Maintain the class timetable, post holiday/half-day overrides, pin official school FAQs/links, moderate posts, and manage the class invite code. | Mobile / Desktop |

---

## 2. Use Case Scenarios

### Group A: Daily Prep & Packing ("What do I need for tomorrow?")

- **UC-A1 — Specific Books to Pack:** Subjects often have multiple books (e.g., Literature Reader, Coursebook, Grammar Textbook, Novel, Classwork, Lab Record). Students need an evening checklist of *which exact books* are required tomorrow.
- **UC-A2 — Activity Supplies & Uniform Reminders:** Clear reminders for one-off supplies (A4 sheets, scissors, craft materials, map outlines, diary slips, leave letters) and dress code changes (House/Sports uniform on match days, field trip dry lunch/umbrella).
- **UC-A3 — Timetable & Schedule Overrides:** Clarity on which timetable applies tomorrow:
  - Regular weekday (Mon–Fri)
  - Special working Saturdays (e.g., 1st Saturday / 3rd Saturday timetables)
  - Altered timetables, half-days, or sudden rain/event holidays
  - Grade-specific exceptions (e.g., holiday for other grades, but working day for a field trip)
- **UC-A4 — Personal Checkoffs:** Each student/parent can check off packing items and homework independently without affecting other classmates.
- **UC-A5 — Daily Digest for Group Chat:** One-tap formatted summary of tomorrow's reminders, homework, and upcoming tests that can be copied and pasted into the class chat so non-app users still stay informed.

---

### Group B: Homework & Activity Clarity

- **UC-B1 — Exact Questions & Page Scope (No Answers):** Eliminate ambiguity around *"Ex 1 Q2 & Q3 or Q2 & Q4?"*, *"Was Q10 finished in class or assigned as HW?"*, or *"Stop a While vs. Case Study?"*. Guardrail: store **questions and instructions only**, not solved answers.
- **UC-B2 — Submission Format Clarity:** Clearly specify *where* the work must be done — Classwork Notebook, Homework Notebook, A4 Sheet, Lab Record, Textbook, or Worksheet — avoiding last-minute confusion.
- **UC-B3 — Due Date Tracking & Holiday Shifts:** Show due dates unambiguously (including upcoming 7-day homework) so holiday shifts (e.g., Monday holiday pushing submission to Tuesday) are immediately visible.
- **UC-B4 — Track & Batch Filtering:** Filter homework, reminders, and notes by each student's personal profile so they only see relevant items:
  - **2nd Language** (e.g., Tamil / Hindi / Sanskrit / French)
  - **3rd / Additional Language**
  - **Lab Batch** (Batch 1 vs. Batch 2)
- **UC-B5 — Single Source of Truth (Easy Corrections):** When a contributor accidentally posts the wrong question number or due date, it can be updated or removed in one place rather than buried in a 20-message correction thread.

---

### Group C: Absence Catch-Up ("What happened in school today?")

- **UC-C1 — Full-Day or Multi-Day Absence Recap:** A parent or student returning from leave can pick any date (or range of dates) and see a clean, subject-by-subject summary of what was taught, what homework was assigned, and which notes were shared that day.
- **UC-C2 — Partial-Day Absence:** Students pulled out of specific periods (e.g., sports trials, annual day rehearsals, competitions) can quickly see what happened in the periods they missed.
- **UC-C3 — Notes Available Even When Notebooks Are Submitted:** Because notes are uploaded to the Vault when written, absent students can still catch up even if classmates' physical notebooks have been collected by the teacher for correction.

---

### Group D: Searchable Notes, Worksheets & Exam Prep Vault

- **UC-D1 — Organized Multi-Format Uploads:** Upload and bundle classwork notes, textbook markings ("refer the textbook" answers), printed worksheets, exam portions, and past question papers. Supports text/Markdown, images, PDFs, and MS Office documents (`.doc/.docx/.xls/.xlsx/.ppt/.pptx`), with inline previews for text and images.
- **UC-D2 — Search & Filter Instead of Endless Scrolling:** Search by keyword or filter by Subject, Chapter, Resource Type, and Track so students never have to scroll through hundreds of chat messages or re-request already-shared files.
- **UC-D3 — Backup When Official School Apps Fail:** Provide a reliable class-level mirror for worksheets, circulars, and portion PDFs when official school apps fail to notify, fail to download attachments, or accidentally send files for the wrong grade.
- **UC-D4 — Exam Portions, Scope Clarifications & Past Papers:** Track upcoming tests/exams with exact scope (chapters, page limits, number of poem lines to memorize, map place lists, included/excluded grammar topics) alongside linked revision worksheets and previous term question papers.
- **UC-D5 — Reference Links & Textbook Verification:** Store verified reference URLs (curriculum PDFs, correct textbook editions/links) so parents don't accidentally purchase the wrong edition.

---

### Group E: Notebook Tracking & Lost-and-Found

- **UC-E1 — Notebook Submission Status ("Lost vs. Submitted?"):** A shared status board per subject/notebook (*With Students*, *Submitted to Teacher*, *In Class Cupboard*) so students and parents immediately know whether a missing notebook is simply with the teacher for correction.
- **UC-E2 — Lost & Found Board:** Post misplaced or found textbooks, notebooks, and stationery with descriptions and mark items as *Resolved* once returned.

---

### Group F: School Logistics & Parent FAQs

- **UC-F1 — Pinned Quick Links & Contacts:** Centralize frequently requested links and contacts (fee payment portal URL, school helpdesk email, leave-letter format/template) so parents don't have to ask repeatedly.
- **UC-F2 — Recurring Procedures & Timings:** Capture institutional knowledge in one place (lunch break timings, PTM schedules, procedure for a sick student writing an exam in the infirmary, field trip pickup logistics).

---

### Group G: Low-Friction Contribution & Optional AI Intake

- **UC-G1 — Solving the Contributor Bottleneck:** In practice, a small handful of helpful students/parents do most of the sharing. Posting must be fast on mobile. When an OpenAI-compatible AI endpoint is configured (`config.ini` + `AI_API_KEY` in `.env`), contributors can paste a raw forwarded announcement or daily recap and auto-fill structured form fields for 1-click review and save.
- **UC-G2 — Zero-Dependency Manual Fallback:** If no AI API key is configured (or if the AI endpoint fails/times out), the app must never error out — it seamlessly operates in pure manual mode.

---

### Group H: Privacy, Access Control & Future Growth

- **UC-H1 — Private Invite-Only Class Space:** Access is restricted to verified class members via a rotatable invite code. Members can manage their own posts; Admins can manage timetable/schedule overrides, pin school FAQs, and moderate any post.
- **UC-H2 — Clean Start & Multi-Class Readiness:** The database starts empty with a guided first-time admin setup flow. All domain tables include a `class_id` foreign key so the application can expand from one pilot section to multiple classes/grades without schema rewrites.
