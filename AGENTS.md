# Project Rules for AI Agents
- Build this app using Python (Flask) and SQLite for storage, with a clean HTML/CSS/Chart.js frontend.
- Keep all secret Yahoo keys in environment variables (YAHOO_CLIENT_ID, YAHOO_CLIENT_SECRET, YAHOO_REFRESH_TOKEN). Never write them into the code.
- Always write automated tests using pytest and run them before finishing.
- Folder structure:
  - `yahoo_api/` (handles Yahoo login and downloading league data)
  - `database/` (saves and calculates all-time league stats)
  - `static/index.html` (the visual webpage dashboard)
  - `app.py` (connects the database to the webpage)
  - 
