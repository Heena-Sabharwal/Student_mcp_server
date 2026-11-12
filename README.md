# Student AI Assistant

A student-focused AI assistant built using Python, SQLite, Ollama, and the Model Context Protocol (MCP).

## Features

- Manage student profiles and subjects
- Record attendance and calculate attendance percentages
- Manage assignments and deadlines
- Record and view academic marks
- Calculate average marks percentage
- Save and search personal study notes
- Manage study files and study sessions

## Technology Stack

- Python 3.12
- SQLite
- Ollama (Llama 3.2 1B)
- Model Context Protocol (MCP)
- FastMCP
- Streamlit
- Pytest

## Setup

### 1. Clone the repository

```bash
git clone https://github.com/purvasoni691-web/Student_mcp_server.git
cd Student_mcp_server
```

### 2. Create and activate virtual environment

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

### 3. Install dependencies

```powershell
python -m pip install -r requirements.txt
```

### 4. Run tests

```powershell
python -m pytest tests -v
```

### 5. Start the application

```powershell
streamlit run app.py
```

## Limitations

- Authentication and per-student authorization are not implemented yet.
- Average marks percentage is not official CGPA.
- Use synthetic data during development.

## Future Scope

- Fine-tuning Llama 3.2 1B
- Integration with external study files and applications
- Improved AI-powered academic assistance

## Author

Developed as a Student AI Assistant project using MCP and local AI.