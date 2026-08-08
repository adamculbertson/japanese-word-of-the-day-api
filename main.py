import logging
import os
import sys
import json
import random
import secrets
import copy
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, APIRouter, Depends, HTTPException, status, Request, Response, Query
from fastapi.security import OAuth2PasswordBearer
from uvicorn.logging import DefaultFormatter

import japanese

"""
/word/random - GET
/word/wotd - GET
/word/wotd/correct - PUT/GET (GET will request all correct words; PUT marks the current word as correct)
/word/wotd/incorrect - PUT/GET (GET will request all correct words; PUT marks the current word as correct)
"""

LOG_LEVEL = os.getenv("LOG_LEVEL", "DEBUG")

# Create a handler that writes to stderr
ch = logging.StreamHandler(sys.stderr)

# Use Uvicorn's formatter
formatter = DefaultFormatter(
    fmt="%(levelprefix)s %(message)s",
    use_colors=True
)
ch.setFormatter(formatter)

logger = logging.getLogger("japanese-wotd")
logger.addHandler(ch)
logger.setLevel(LOG_LEVEL)

@dataclass
class AppPaths:
    cache_dir: str
    data_dir: str
    dictionary: str
    wotd_list: str
    correct_list: str
    incorrect_list: str
    token_list: str
    source_dir: str

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")

def get_sources(path: str) -> list[str]:
    resolved = Path(path).resolve()
    return list({p.stem for p in resolved.glob("*.json") if p.is_file()})

def setup_paths(cache_root=None, data_root=None, source_dir=None) -> AppPaths:
    home = os.getenv("XDG_DATA_HOME") or os.path.expanduser("~")

    # Use provided overrides or fall back to standard XDG paths
    final_cache_dir = cache_root or os.path.join(home, ".cache", "japanese-wotd")
    final_data_dir = data_root or os.path.join(home, ".local", "share", "japanese-wotd")
    final_source_dir = source_dir or os.path.join(os.path.dirname(__file__), "sources")

    os.makedirs(final_cache_dir, exist_ok=True)
    os.makedirs(final_data_dir, exist_ok=True)
    os.makedirs(final_source_dir, exist_ok=True)

    return AppPaths(
        cache_dir=final_cache_dir,
        data_dir=final_data_dir,
        dictionary=os.path.join(final_cache_dir, "dictionary.json"),
        wotd_list=os.path.join(final_data_dir, "wotd.json"),
        correct_list=os.path.join(final_data_dir, "correct.json"),
        incorrect_list=os.path.join(final_data_dir, "incorrect.json"),
        token_list=os.path.join(final_data_dir, "tokens.json"),
        source_dir=final_source_dir
    )

class APIv1:
    app: FastAPI
    router: APIRouter
    version: str = "v1"
    words: dict
    wotd: dict
    correct: dict  # Words that have been correctly learned so far
    incorrect: dict # Words that have been incorrectly learned
    level: int
    tokens: list[str]
    sources: list[str] # Sources found in the "sources" directory
    api_path: str

    def __init__(self, app: FastAPI, paths: AppPaths, level: int = 5) -> None:
        self.app = app
        self.level = level
        self.paths = paths
        self.router = APIRouter()

        self.tokens = []
        self.wotd = {}
        self.words = {}
        self.correct = {}
        self.incorrect = {}

        self.api_path = f"/api/{self.version}/japanese"

        self.app.openapi_url = f"{self.api_path}/openapi.json"
        self.app.openapi_schema = None
        self.app.setup()

        if not self.level:
            level_msg = "all levels"
        else:
            level_msg = f"N{self.level}"

        if os.path.exists(self.paths.token_list):
            with open(self.paths.token_list, "rt") as f:
                self.tokens = json.load(f)

        # Fetch the dictionary for the given level if it doesn't exist
        if not os.path.exists(self.paths.dictionary):
            logger.info(f"No dictionary file found, fetching dictionary for {level_msg}")
            self.words['default'] = japanese.get_words(self.level)
            if self.words['default']:
                logger.debug(f"Writing dictionary to {self.paths.dictionary}")
                with open(self.paths.dictionary, "wt") as f:
                    json.dump(self.words['default'], f)
        else:
            logger.debug(f"Reading dictionary from {self.paths.dictionary}")
            with open(self.paths.dictionary, "rt") as f:
                self.words['default'] = json.load(f)

        if os.path.exists(self.paths.wotd_list):
            logger.debug(f"Loading word of the day list from {self.paths.wotd_list}")
            with open(self.paths.wotd_list, "rt") as f:
                self.wotd = json.load(f)

        if os.path.exists(self.paths.correct_list):
            logger.debug(f"Loading correct list from {self.paths.correct_list}")
            with open(self.paths.correct_list, "rt") as f:
                self.correct = json.load(f)

        if os.path.exists(self.paths.incorrect_list):
            logger.debug(f"Loading incorrect list from {self.paths.incorrect_list}")
            with open(self.paths.incorrect_list, "rt") as f:
                self.incorrect  = json.load(f)

        # Some upgrade checks
        if "default" not in self.wotd:
            logger.warning("Old word of the day list detected. Upgrading...")
            wotd = copy.deepcopy(self.wotd)
            del self.wotd
            self.wotd = {"default": wotd}
            self.save_list(self.paths.wotd_list, self.wotd)

        if "default" not in self.correct:
            logger.warning("Old correct list detected. Upgrading...")
            correct = copy.deepcopy(self.correct)
            del self.correct
            self.correct = {"default": correct}
            self.save_list(self.paths.correct_list, self.correct)

        if "default" not in self.incorrect:
            logger.warning("Old incorrect list detected. Upgrading...")
            incorrect = copy.deepcopy(self.incorrect)
            del self.incorrect
            self.incorrect = {"default": incorrect}
            self.save_list(self.paths.incorrect_list, self.incorrect)

        self.correct.setdefault('default', [])
        self.incorrect.setdefault('default', [])
        self.wotd.setdefault('default', {})

        self.sources = get_sources(self.paths.source_dir)
        self.load_sources()

        self.router.add_api_route("/word/sources", self.get_sources, methods=["GET"],
                                  dependencies=[Depends(self.verify_token)],
                                  description="Get a list of available sources for the word of the day")

        self.router.add_api_route("/word/wotd", self.get_wotd, methods=["GET"],
                                  dependencies=[Depends(self.verify_token)],
                                  description="Get the current Japanese word of the day")

        self.router.add_api_route("/word/wotd/correct", self.set_correct, methods=["PUT", "GET"],
                                  dependencies=[Depends(self.verify_token)],
                                  description="Get a list of correct words via GET, or set the current word as correct via PUT")

        self.router.add_api_route("/word/wotd/incorrect", self.set_incorrect, methods=["PUT", "GET"],
                                  dependencies=[Depends(self.verify_token)],
                                  description="Get a list of incorrect words via GET, or set the current word as incorrect via PUT")


        self.app.include_router(self.router, prefix=self.api_path)

    def load_sources(self):
        for path in self.sources:
            fname = os.path.join(self.paths.source_dir, f"{path}.json")
            if not os.path.exists(fname): continue
            logger.debug(f"Loading source {path}")
            with open(fname, "rt") as f:
                try:
                    # Support commented JSON files by simply removing them
                    # This assumes that the comment is the ONLY thing on the line
                    clean_lines = [
                        line for line in f
                        if line.strip() and not line.strip().startswith("//")
                    ]
                    self.words[path] = json.loads("".join(clean_lines))
                except json.JSONDecodeError:
                    logger.error(f"Failed to load source {path}: Invalid JSON")
                    continue  # Skip this source but keep the API running
                self.correct.setdefault(path, [])
                self.incorrect.setdefault(path, [])
                self.wotd.setdefault(path, {})

    def save_list(self, path, data):
        with open(path, "wt") as f:
            json.dump(data, f)

    def get_sources(self):
        return self.sources

    def get_wotd(self, source: str | None = Query(None, description="The name of the source to load the word from")) -> dict:
        now = datetime.now()
        year = str(now.year)
        month = str(now.month)
        day = str(now.day)

        if source is None or source not in self.sources:
            source = "default"

        source_data = self.wotd.setdefault(source, {})

        # Initializes the year and month entries if not set already
        month_data = source_data.setdefault(year, {}).setdefault(month, {})

        # If there's already an entry, just return it
        if day in month_data and month_data[day]:
            return month_data[day]

        # Get a list of used words for the month
        used_words = {entry['word'] for d, entry in month_data.items() if entry}
        candidates = [w for w in self.words[source] if w['word'] not in used_words]

        # Use all words if there were none available for whatever reason
        if not candidates:
            candidates = self.words[source]

        if not candidates:
            # There are no available words in the source
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"The source {source} contains no words!",
            )

        # Select the random word and save it
        selected_word = random.choice(candidates)
        month_data[day] = selected_word
        self.save_list(self.paths.wotd_list, self.wotd)

        return selected_word

    def set_correct(self, request: Request, response: Response, source: str | None = Query(None, description="The name of the source to load the word from")) -> list[dict] | None:
        if source is None or source not in self.sources:
            source = "default"

        if request.method == "GET":
            return self.correct[source]

        elif request.method == "PUT":
            word = self.get_wotd(source=source)
            if not any(w['word'] == word['word'] for w in self.correct[source]):
                self.correct[source].append(word)
                self.save_list(self.paths.correct_list, self.correct)
                response.status_code = status.HTTP_204_NO_CONTENT

            else:
                response.status_code = status.HTTP_304_NOT_MODIFIED

            return None

        raise HTTPException(
            status_code=status.HTTP_405_METHOD_NOT_ALLOWED,
            detail="Method Not Allowed",
        )

    def set_incorrect(self, request: Request, response: Response, source: str | None = Query(None, description="The name of the source to load the word from")) -> list[dict] | None:
        if source is None or source not in self.sources:
            source = "default"

        if request.method == "GET":
            return self.incorrect[source]

        elif request.method == "PUT":
            word = self.get_wotd(source=source)
            if not any(w['word'] == word['word'] for w in self.incorrect[source]):
                self.incorrect[source].append(word)
                self.save_list(self.paths.incorrect_list, self.incorrect)
                response.status_code = status.HTTP_204_NO_CONTENT

            else:
                response.status_code = status.HTTP_304_NOT_MODIFIED

            return None

        raise HTTPException(
            status_code=status.HTTP_405_METHOD_NOT_ALLOWED,
            detail="Method Not Allowed",
        )

    def verify_token(self, token: str = Depends(oauth2_scheme)) -> None:
        # For endpoints that are only available to those with read access
        if not token in self.tokens:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Forbidden"
            )

    def create_token(self) -> str:
        token = secrets.token_hex(16)
        self.tokens.append(token)

        with open(self.paths.token_list, "wt") as f:
            json.dump(self.tokens, f)

        return token

def main():
    import argparse
    import uvicorn

    app = FastAPI()
    parser = argparse.ArgumentParser(description="Japanese Word of the Day")

    # Allow overriding the main directories
    parser.add_argument("--cache-dir", help="Override the default cache directory")
    parser.add_argument("--data-dir", help="Override the default data directory")
    parser.add_argument("--level", type=int, choices=[0, 1, 2, 3, 4, 5], default=5, help="Set the JLPT level (defaults to 5; 0 for all levels)")
    parser.add_argument("--port", type=int, default=8080, help="Override the default port number")
    parser.add_argument("--ip", type=str, default="0.0.0.0", help="Override the default IP address to bind to")
    parser.add_argument("--new-token", action="store_true", help="Create a new token")
    parser.add_argument("--auto-create-token", action="store_true", help="Auto create a new token if one does not exist")

    args = parser.parse_args()

    # Initialize paths based on CLI args
    paths = setup_paths(cache_root=args.cache_dir, data_root=args.data_dir)
    api = APIv1(app, paths=paths, level=args.level)

    if not args.new_token:
        # Determine if the auto create token parameter was passed
        if args.auto_create_token:
            # Only generate a token if there are no tokens present
            if not api.tokens:
                token = api.create_token()
                logger.error(f"AUTO GENERATED TOKEN: {token}") # Not really an error, but it is intended to attract attention

        uvicorn.run(app, host=args.ip, port=args.port)
    else:
        token = api.create_token()
        print(f"New token: {token}")
        sys.exit(0)

if __name__ == "__main__":
    main()