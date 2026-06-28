@echo off
cd /d "/path/to/ai_agent"
call .venv\Scripts\activate
streamlit run app.py --server.port 8502
pause 
