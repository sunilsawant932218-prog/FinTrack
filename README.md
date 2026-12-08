# 💰 FinTrack – Smart Expense & Analytics Dashboard

### Take Control of Your Money. Track, Analyze & Save Smarter.

FinTrack is a smart personal finance management web application developed as my BCA Major Project. It helps users manage their income, track daily expenses, monitor budgets, set savings goals, and understand their financial habits through interactive analytics.

The goal of FinTrack is to make personal financial management simple, organized, and insightful.

## 🚀 Key Features

- **User Authentication** – Secure registration, login, logout, and password reset.
- **Smart Dashboard** – View total balance, income, expenses, savings, and recent transactions.
- **Income & Expense Tracking** – Add, edit, delete, search, and filter transactions.
- **Financial Analytics** – Interactive charts and category-wise spending analysis.
- **Budget Management** – Set monthly budgets and category-wise spending limits.
- **Savings Goals** – Create financial goals and monitor savings progress.
- **Bill Management** – Manage recurring bills and upcoming payments.
- **Smart Transaction Entry** – Convert simple text descriptions into transaction drafts.
- **Financial Assistant** – Get financial insights using a built-in rule-based assistant, with optional Claude API integration.
- **Reports Generation** – Download financial reports in PDF and Excel formats.
- **Personalized Settings** – Customize currency, theme, and account preferences.

## 🛠️ Technologies Used

| Technology | Purpose |
|---|---|
| Python | Backend Programming |
| Flask | Web Framework |
| SQLite | Database |
| HTML5 | Structure |
| CSS3 | Styling & Responsive UI |
| JavaScript | Frontend Interactions |
| Chart.js | Data Visualization |
| ReportLab | PDF Reports |
| OpenPyXL | Excel Reports |

## 📂 Project Structure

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
│   ├── js/
│   └── images/
│
├── templates/
│   ├── dashboard.html
│   ├── login.html
│   ├── register.html
│   ├── expenses.html
│   ├── income.html
│   ├── analytics.html
│   ├── reports.html
│   ├── assistant.html
│   └── ...
│
└── utils/
    ├── advisor.py
    ├── analytics.py
    ├── assistant.py
    ├── notify.py
    ├── recurring.py
    ├── reports.py
    └── smart.py
```

## ⚙️ Installation & Setup

Follow these steps to run FinTrack locally.

**1. Clone the Repository**

```bash
git clone https://github.com/YOUR_USERNAME/FinTrack.git
```

**2. Navigate to the Project Folder**

```bash
cd FinTrack
```

**3. Create a Virtual Environment**

```bash
python -m venv .venv
```

**4. Activate the Environment**

Windows:

```bash
.venv\Scripts\activate
```

**5. Install Dependencies**

```bash
pip install -r requirements.txt
```

**6. Run the Application**

```bash
python app.py
```

**7. Open in Browser**

```text
http://127.0.0.1:5000
```

Create an account and start managing your finances!

## 🔐 Security & Privacy

- Password hashing for user authentication.
- CSRF protection for forms.
- Parameterized SQL queries.
- User-specific financial data access.
- Optional external AI integration with user consent.

For production deployment, configure a secure secret key, HTTPS, a production web server, and appropriate email settings.

## 🔮 Future Improvements

- Advanced AI-powered financial insights.
- Mobile application support.
- More customizable analytics dashboards.
- Secure cloud backup.
- Improved automated testing and deployment.
- Multi-language support.

## 🎓 About the Project

**Project Name:** FinTrack – Smart Expense & Analytics Dashboard

**Project Type:** BCA Major Project

**Developer:** Sunil Subhash Sawant

**Specialization:** Artificial Intelligence & Machine Learning

**University:** Shoolini University

## 🤝 Contributing

Suggestions, feedback, and contributions are welcome!

If you find this project useful, consider giving it a ⭐ on GitHub.

## 📜 License

This project is available for educational and learning purposes. Please contact the author before redistributing or using it commercially.

---

### Built with ❤️ using Python, Flask & SQLite.

**FinTrack – Track Better. Save Smarter.**

## 📸 FinTrack – Project Screenshots

Explore the user interface and features of FinTrack.

### 🔐 Login
![Login](FinTrack/static/screenshot/01-login.png)

### 📊 Dashboard
![Dashboard](FinTrack/static/screenshot/02-dashboard.png)

### 💰 Income Management
![Income](FinTrack/static/screenshot/03-income.png)

### 💳 Expense Management
![Expenses](FinTrack/static/screenshot/04-expenses.png)

### 📈 Analytics Dashboard
![Analytics](FinTrack/static/screenshot/05-analytics.png)

### 📑 Financial Reports
![Reports](FinTrack/static/screenshot/06-reports.png)

### 🤖 AI Financial Assistant
![AI Assistant](FinTrack/static/screenshot/07-ai-assistant.png)

### 🔔 Bills & Reminders
![Bills](FinTrack/static/screenshot/08-bills.png)

### 🎯 Budget Planning
![Budget Planning](FinTrack/static/screenshot/09-budget-planning.png)

### ⚙️ Settings
![Settings](FinTrack/static/screenshot/10-settings.png)
