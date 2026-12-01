"""`python -m worker` — run the background worker (digest fallback chain,
session reaper, stalled-report reaper). Entry point: worker.main.main."""

from worker.main import main

main()
