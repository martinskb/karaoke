from pathlib import Path

import uvicorn

from karaoke.app import create_app
from karaoke.jobs import Jobs
from karaoke.library import Library

library = Library(Path(__file__).resolve().parents[1] / "data" / "songs")
jobs = Jobs(library)
jobs.start()
uvicorn.run(create_app(library, jobs), host="127.0.0.1", port=8000)
