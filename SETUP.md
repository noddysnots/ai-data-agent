# Data Agent — Step-by-Step Setup

Follow these steps in order. All commands are for **Windows (PowerShell)** unless noted.

---

## Step 1: Install Python (if needed)

1. **Check if Python is installed**
   ```powershell
   py --version
   ```
   or
   ```powershell
   python --version
   ```
   You should see something like `Python 3.10.x` or `3.11.x`. **Python 3.10 or 3.11+** is recommended.

2. **If Python is not found**, install it:
   - Go to [python.org/downloads](https://www.python.org/downloads/)
   - Download **Python 3.11** or **3.12** (Windows installer, 64-bit)
   - Run the installer
   - **Important:** check **"Add python.exe to PATH"**
   - Click "Install Now" (or "Customize" and ensure "Add to PATH" is checked)
   - Close and reopen PowerShell/terminal after installing

3. **Verify again**
   ```powershell
   py --version
   ```

---

## Step 2: Open the project folder

```powershell
cd "c:\python agent\data_agent"
```

(Or use your actual path to the `data_agent` folder.)

---

## Step 3: Create a virtual environment (recommended)

Using a venv keeps this project’s packages separate from the rest of your system.

```powershell
# Create a venv named .venv in the current folder
py -m venv .venv
```

If `py` doesn’t work, try:

```powershell
python -m venv .venv
```

---

## Step 4: Activate the virtual environment

**PowerShell:**

```powershell
.\.venv\Scripts\Activate.ps1
```

If you get an execution policy error:

```powershell
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
```

Then run the activate command again.

**Command Prompt (cmd):**

```cmd
.venv\Scripts\activate.bat
```

You should see `(.venv)` at the start of your prompt.

---

## Step 5: Upgrade pip (recommended)

```powershell
python -m pip install --upgrade pip
```

---

## Step 6: Install project dependencies

From the `data_agent` folder, with the venv activated:

```powershell
pip install -r requirements.txt
```

This installs Dask, DuckDB, LangChain, OpenAI, Streamlit, and the rest. It may take a couple of minutes.

---

## Step 7: Verify the installation

```powershell
python -c "import dask, duckdb, langchain_community, streamlit; print('OK')"
```

If you see `OK`, the main dependencies are installed.

---

## Step 8: (Optional) Configure environment variables

For **natural language queries** you need an OpenAI API key.

1. Copy the example env file:
   ```powershell
   copy .env.example .env
   ```

2. Edit `.env` and set your key:
   ```
   OPENAI_API_KEY=sk-your-actual-key-here
   ```

Save the file. The app will read it automatically.

---

## Step 9: Quick test run

1. **Ingest the sample data**
   ```powershell
   python main.py ingest data/raw/sample.csv
   ```

2. **Print table schema**
   ```powershell
   python main.py schema
   ```

3. **Generate insights report** (no API key needed)
   ```powershell
   python main.py insights --output report.md
   ```

4. **Optional: Streamlit UI**
   ```powershell
   streamlit run app.py
   ```
   Then open the URL shown in the browser (usually http://localhost:8501).

5. **Optional: Natural language query** (needs `.env` with `OPENAI_API_KEY`)
   ```powershell
   python main.py query "What is the average value by category?"
   ```

---

## Troubleshooting

| Issue | What to do |
|--------|------------|
| `py` / `python` not found | Reinstall Python and check "Add to PATH", then restart the terminal. |
| `pip` not found | Run `python -m pip` instead of `pip`. |
| Activation script won’t run | Run `Set-ExecutionPolicy RemoteSigned -Scope CurrentUser` in PowerShell. |
| Install fails on a package | Try upgrading pip: `python -m pip install --upgrade pip`, then run `pip install -r requirements.txt` again. |
| "No module named 'X'" | Make sure the venv is activated (you see `(.venv)` in the prompt) and you ran `pip install -r requirements.txt` from `data_agent`. |

---

## Summary checklist

- [ ] Python 3.10+ installed and on PATH
- [ ] In project folder: `cd "c:\python agent\data_agent"`
- [ ] Virtual environment created: `py -m venv .venv`
- [ ] Virtual environment activated: `.\.venv\Scripts\Activate.ps1`
- [ ] Dependencies installed: `pip install -r requirements.txt`
- [ ] Verification passed: `python -c "import dask, duckdb, langchain_community, streamlit; print('OK')"`
- [ ] (Optional) `.env` created with `OPENAI_API_KEY` for NL queries

After this, you can use `python main.py ...` and `streamlit run app.py` from the `data_agent` folder whenever the venv is activated.
