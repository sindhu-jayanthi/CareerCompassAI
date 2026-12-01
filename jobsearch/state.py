import json
from pathlib import Path
from datetime import datetime
from jobsearch.config import IST, REGION_SLOT_IST

# Find the main project directory
BASE_DIR = Path(__file__).resolve().parent.parent

# Location of the company memory file
COMPANIES_FILE = BASE_DIR / "data" / "companies_done.json"

"""Path(__file__).resolve()
- __file__ refers to the current Python file (state.py).
- .resolve() gets its absolute path.
4. .parent.parent

Our state.py is inside jobsearch/.
- First .parent takes us to jobsearch/.
- Second .parent takes us to CareerCompassAI/."""
RUNS_DIR = BASE_DIR / "data" / "runs"


def get_run_file():
    """Get the current month's run-history file path."""

    current_month = datetime.now(IST).strftime("%Y-%m") #gets the current date and time in IST.formats it as year-month

    return RUNS_DIR / f"{current_month}.json"

def load_companies():
    """Loads previously recommended companies from a JSON file. """
    with   COMPANIES_FILE.open('r', encoding='utf-8') as file:
        data = json.load(file)

    return data.get("companies",[])#If that key doesn't exist, it returns an empty list instead.

def save_companies(companies):
    """Save company history safely using atomic writing."""
    data = {"companies": companies} #places the list inside a dictionary, matching our JSON structure.
    temp_file=COMPANIES_FILE.with_suffix(".tmp") #with_suffix(".tmp") — creates a temporary file path named companies_done.tmp.
    with temp_file.open("w", encoding="utf-8") as file:
        json.dump(data, file, indent=2)  # writes the Python dictionary as formatted JSON. 2 spaces per leve
    temp_file.replace(COMPANIES_FILE)#replaces the original JSON file with the completed temporary file.

def load_run_history():
    """Load the current month's run history."""

    run_file = get_run_file()

    if not run_file.exists():
        return {}

    with run_file.open("r", encoding="utf-8") as file:
        return json.load(file)

def save_run_history(history):
    """Save monthly run history safely using atomic writing."""

    run_file = get_run_file()

    RUNS_DIR.mkdir(parents=True, exist_ok=True)

    temp_file = run_file.with_suffix(".tmp")

    with temp_file.open("w", encoding="utf-8") as file:
        json.dump(history, file, indent=2)

    temp_file.replace(run_file)
def regions_due_now():
    """Return regions whose briefing is due for today."""

    now = datetime.now(IST) #gets the current Indian time.
    today = now.strftime("%Y-%m-%d") #gets today's date in the format used by our JSON file.

    history = load_run_history()
    today_runs = history.get(today, {}) #retrieves today's records, or an empty dictionary if none exist.

    due_regions = []

    for region, scheduled_hour in REGION_SLOT_IST.items():

        # Check whether the scheduled time has passed
        if now.hour < scheduled_hour:
            continue #skips the current region and moves to the next one.

        region_data = today_runs.get(region, {})

        # Skip if the briefing was already sent
        if region_data.get("status") == "sent":
            continue

        attempts = region_data.get("attempts", [])

        failed_attempts = sum(      #counts how many attempts have a failed status.
            1 for attempt in attempts
            if attempt.get("status") == "failed"
        )

        # Stop after three failed attempts
        if failed_attempts >= 3:
            continue

        due_regions.append(region)  #adds eligible regions to the result.

    return due_regions

