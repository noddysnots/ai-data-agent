# Deploying the AI Data Agent

## Option A: Docker (Recommended)

### Prerequisites
- [Docker Desktop](https://www.docker.com/products/docker-desktop/) installed and running

### Step 1: Get the project files

Copy the entire `data_agent` folder to the target machine.

### Step 2: Set up API key

```bash
cd data_agent
copy .env.example .env
```

Open `.env` and paste your Gemini API key:

```
GOOGLE_API_KEY=AIzaSy...your-key-here...
```

Get a free key at: https://aistudio.google.com/apikey

### Step 3: Place your data

- If you already have an ingested database (`data.duckdb`), put it in `data/processed/`.
- If you want to ingest fresh CSV files, put them in `data/raw/`.

### Step 4: Build and run

```bash
docker-compose up --build
```

First build takes 3-5 minutes (downloads Python packages). After that it starts in seconds.

### Step 5: Open the app

Go to: **http://localhost:8501**

You'll see the Streamlit dashboard with:
- Chat interface for natural language queries
- Visual dashboard with charts
- Automated insights report
- Schema browser

### Ingesting data from inside the container

If you placed a CSV file in `data/raw/`, run:

```bash
docker exec -it data-agent python main.py ingest "data/raw/yourfile.csv"
```

Then refresh the Streamlit page.

### Stopping

```bash
docker-compose down
```

### Sharing over the network

Other people on the same Wi-Fi/network can access it at:

```
http://YOUR-IP-ADDRESS:8501
```

Find your IP with `ipconfig` (Windows) or `ifconfig` (Mac/Linux).

---

## Option B: Without Docker (Manual Setup)

### Prerequisites
- Python 3.10+ installed

### Steps

```bash
cd data_agent
python -m venv .venv

# Windows
.venv\Scripts\activate

# Mac/Linux
source .venv/bin/activate

pip install -r requirements.txt

# Set up API key
copy .env.example .env
# Edit .env and add your GOOGLE_API_KEY

# Ingest data
python main.py ingest "path/to/your/file.csv"

# Run the UI
streamlit run app.py
```

---

## Sharing Tips

| Method | How |
|--------|-----|
| **Same network** | Share your IP + port 8501 |
| **Anywhere (free)** | Use [ngrok](https://ngrok.com): `ngrok http 8501` -- gives a public URL |
| **Cloud deploy** | Push Docker image to a cloud VM (AWS EC2, GCP, Azure) |
| **Streamlit Cloud** | Push code to GitHub, deploy at [share.streamlit.io](https://share.streamlit.io) (free) |

---

## Quick Reference

| Command | What it does |
|---------|-------------|
| `docker-compose up --build` | Build and start the agent |
| `docker-compose up -d` | Start in background |
| `docker-compose down` | Stop the agent |
| `docker-compose logs -f` | View live logs |
| `docker exec -it data-agent python main.py ingest "data/raw/file.csv"` | Ingest a CSV |
| `docker exec -it data-agent python main.py query "your question"` | CLI query |
| `docker exec -it data-agent python main.py schema` | View database schema |
| `docker exec -it data-agent python main.py insights` | Generate insights report |
