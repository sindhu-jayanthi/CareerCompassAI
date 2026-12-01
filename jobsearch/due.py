"""Our due.py will call reginons_due_now from state and determine whether anything is due.It will act as a small bridge between state.py and GitHub Actions."""

import os #built-in os module allows us to interact with operating-system environment variables.

from jobsearch.state import regions_due_now
def main():

    due_regions = regions_due_now()

    due = "true" if due_regions else "false"

    print("Regions due now:", due_regions)
    print("Due status:", due)

    github_output = os.environ.get("GITHUB_OUTPUT") #Get the GitHub output location, It contains the location of a file where our Python program can write outputs for later workflow steps.

    if github_output:
        with open(github_output, "a", encoding="utf-8") as file:
            file.write(f"due={due}\n")
if __name__ == "__main__":
    main()