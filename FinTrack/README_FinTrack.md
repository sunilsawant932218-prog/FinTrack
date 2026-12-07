# FinTrack – Smart Expense & Analytics Dashboard

## About the Project

FinTrack is a personal finance management web application developed as my BCA major project. The main idea behind this project is to make it easier for people to record their income and expenses, understand their spending habits, and manage their monthly budget.

While developing FinTrack, I wanted to build more than a basic expense tracker. I included a dashboard, financial analytics, budget planning, savings goals, recurring bill management, and a simple financial assistant so that users can manage their money from one place.

The application is built using Python and Flask. It uses SQLite to store user accounts and financial records.

## What Can FinTrack Do?

- **User account management:** Users can register, log in, log out, and use the password reset flow.
- **Dashboard:** Displays important financial information such as balance, income, expenses, savings, charts, recent transactions, and budget information.
- **Income and expense tracking:** Users can add, edit, delete, search, filter, and organise their financial transactions.
- **Financial analytics:** Provides category-wise expense analysis and monthly charts to help users understand their spending.
- **Budget management:** Users can set an overall budget and category-wise limits. The application also displays alerts when spending reaches configured thresholds.
- **Savings goals:** Users can create savings goals, track progress, and view how much they may need to save each month.
- **Bill management:** Users can manage recurring payments, check upcoming due dates, and mark bills as paid or skipped.
- **Smart transaction entry:** Users can type a simple expense description, such as "spent 250 on lunch yesterday". FinTrack prepares a transaction draft for the user to review.
- **Financial assistant:** The built-in rule-based assistant can answer common questions using the user's recorded financial information. An optional Claude API integration is also available when configured and enabled by the user.
- **Reports:** Users can generate and download financial reports in PDF and Excel formats.
- **Settings:** Users can update profile details, select a currency, change the theme, and manage account settings.

## Technologies Used

| Technology | Purpose |
|---|---|
| Python | Main programming language |
| Flask | Backend web framework |
| SQLite | Database |
| HTML | Web page structure |
| CSS | Styling and responsive layout |
| JavaScript | Frontend interactions and charts |
| Chart.js | Data visualisation |
| Pandas | Not currently listed as a project dependency |
| ReportLab | PDF report generation |
| OpenPyXL | Excel report generation |
| Jinja2 | Dynamic HTML templates through Flask |

## Project Structure

```text
FinTrack/
│
├── app.py
├── requirements.txt
├── README.md
├── .gitignore
│
├── static/
│   ├── css/
│   │   └── style.css
│   ├── js/
│   │   └── script.js
│   └── images/
│       └── logo.svg
│
├── templates/
│   ├── dashboard.html
│   ├── login.html
│   ├── register.html
│   ├── income.html
│   ├── expenses.html
│   ├── analytics.html
│   ├── reports.html
│   ├── assistant.html
│   ├── bills.html
│   ├── plan.html
│   ├── settings.html
│   └── other shared templates
│
└── utils/
    ├── analytics.py
    ├── advisor.py
    ├── assistant.py
    ├── notify.py
    ├── recurring.py
    ├── reports.py
    └── smart.py
```

## How to Run the Project

Follow these steps to run FinTrack on a Windows computer.

### 1. Install Python

Install Python 3.10 or later and make sure Python is added to the system PATH.

### 2. Open the Project

Extract the project ZIP file. Open the `FinTrack` folder in Visual Studio Code.

### 3. Create a Virtual Environment

Open the VS Code terminal and run:

```bash
python -m venv .venv
```

### 4. Activate the Virtual Environment

For Windows Command Prompt:

```bash
.venv\Scripts\activate
```

For Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
```

### 5. Install Required Packages

```bash
pip install -r requirements.txt
```

### 6. Start the Application

```bash
python app.py
```

### 7. Open FinTrack in Your Browser

Visit:

```text
http://127.0.0.1:5000
```

Create a new account and log in to start using the application.

## Database

FinTrack uses SQLite for storing user and finance-related information. The database file, `database.db`, is created automatically when the application starts.

The database stores information such as user accounts, transactions, budgets, savings goals, and recurring bills.

## Security and Privacy

The project includes password hashing, CSRF protection for forms, parameterised SQL queries, and user-specific data access.

The external Claude assistant is optional. It requires an API key and user consent. The application is designed to send a limited financial summary to the API rather than account names, email addresses, or transaction notes. The built-in assistant can still handle supported questions without the external API.

For a real deployment, the application should be configured with a secure secret key, HTTPS, a production web server, and appropriate email and hosting settings.

## Optional Integrations

Some features need additional configuration:

- **Claude assistant:** Requires an Anthropic API key and user opt-in in the application settings.
- **Email reminders and email-based password reset:** Require SMTP server settings.
- **Scheduled bill processing:** The `run-scheduled` Flask command can be run daily using Windows Task Scheduler or another scheduler. Without it, due automatic bill records are processed when the user next opens the application.

## Future Improvements

There are several features that could make FinTrack even better in the future:

- Add mobile application support.
- Improve financial insights with more advanced data analysis.
- Add more customisable charts and dashboard widgets.
- Add secure cloud backup and data export options.
- Improve automated testing and deployment.
- Add multi-language support.

## Conclusion

FinTrack helped me understand how a complete web application works, from frontend design and backend development to database integration and report generation. It also gave me practical experience with Python, Flask, SQLite, and JavaScript.

The project is intended to provide a simple and organised way to track personal finances and make better day-to-day financial decisions.

---

**Project Name:** FinTrack – Smart Expense & Analytics Dashboard  
**Project Type:** BCA Major Project  
**Developed using:** Python, Flask, SQLite, HTML, CSS and JavaScript
