import tarfile
import io
import gzip
import logging
import random

import requests

JMDICT_RELEASE_URL = "https://api.github.com/repos/scriptin/jmdict-simplified/releases/latest"
WORDS_API_URL = "https://jlpt-vocab-api.vercel.app/api/words/all" # takes an optional "level", between 1 and 5, for N1 to N5
WORDS_API_RANDOM = "https://jlpt-vocab-api.vercel.app/api/words/random" # get a random word, also takes the "level" parameter
# Word dictionary format: {"word":"毎朝","meaning":"every morning","furigana":"まいあさ","romaji":"maiasa","level":5}

logging.basicConfig(level=logging.INFO)

"""
JMDICT
https://api.github.com/repos/scriptin/jmdict-simplified/releases/latest

release file names:
jmdict-all-*version*.json.tgz
jmdict-*lang*-*version*.json.tgz

For en:
jmdict-eng-common-*version*.json.tgz
jmdict-examples-eng-*version*.json.tgz


ALTERNATIVE
f"https://jlpt-vocab-api.vercel.app/api/words/random?level={level}"
f"https://jisho.org/api/v1/search/words?keyword=%23jlpt-n{level}"

TODO
Remember previous (and current) words of the day
Quiz over word (fuzzy matching, maybe?)
Add word to Anki (implemented; unsure if it works)
Show word of the day on Stream Deck
"""


def validate_level(level: int | None) -> int | None:
    # Default to N5 if not provided
    if level is None:
        return 5
    if level < 1:
        logging.info("Level too low, defaulting to all levels")
        return None
    if level > 5:
        logging.info("Level too high, defaulting to 5")
        return 5
    return level

def add_to_anki(word: str, reading: str, meaning: str, level: int = 5) -> bool:
    # Example usage:
    # add_to_anki("読む", "よむ", "to read")
    url = "http://localhost:8765"

    level = validate_level(level)
    if level is None:
        level = 5

    # The JSON-RPC payload AnkiConnect expects
    payload = {
        "action": "addNote",
        "version": 6,
        "params": {
            "note": {
                "deckName": "Word of the Day",
                "modelName": "Basic",  # Default Anki card type
                "fields": {
                    "Front": f"{word} ({reading})",
                    "Back": meaning
                },
                "options": {
                    "allowDuplicate": False
                },
                "tags": ["programming_tool", f"n{level}"]
            }
        }
    }

    try:
        response = requests.post(url, json=payload).json()
        if response.get('error'):
            logging.error(f"Error: {response['error']}")
            return False

        else:
            logging.info(f"Added '{word}' to your Anki deck!")
            return True

    except requests.exceptions.ConnectionError:
        logging.error("Error: Anki isn't running. Card not saved.")
        return False

def get_latest_jmdict_release() -> bytes | None:
    # Get the release information from the GitHub API (no auth required)
    # Any errors with downloading are raised as an exception by Requests
    logging.debug(f"Retrieving latest JMDict release from {JMDICT_RELEASE_URL}")
    r = requests.get(JMDICT_RELEASE_URL)
    r.raise_for_status()

    release = r.json()

    # Get the version to determine the filename that we are expecting
    version = release['tag_name']
    logging.debug(f"Latest JMDict release version: {version}")
    # TODO: Support different versions of the file/languages
    expected_name = f"jmdict-eng-{version}.json.tgz"
    logging.debug(f"Searching for asset with name {expected_name}")

    url = None

    # Locate the file that we want the URL for
    for asset in release['assets']:
        if asset['name'] == expected_name:
            url = asset['browser_download_url']
            break

    if not url:
        logging.error(f"Could not find the download URL for {expected_name}")
        return None

    logging.debug(f"Found download URL for {expected_name}: {url}")
    logging.debug("Requesting file...")

    # Stream the data so that it can be fetched in chunks
    r = requests.get(url, stream=True, timeout=30)
    r.raise_for_status()

    # For some reason, it's a single-file compressed tar archive
    # Uncompress the data and save it to a BytesIO for tarfile to handle
    compressed_data = b''.join(r.iter_content(chunk_size=8192))
    raw_data = gzip.decompress(compressed_data)
    tar_io = io.BytesIO(raw_data)

    with tarfile.open(fileobj=tar_io, mode="r:") as tar:
        logging.debug("Loaded tar file")
        members = tar.getmembers()
        if not members:
            logging.error("Could not get file list from the JMDict archive")
            return None

        file_obj = tar.extractfile(members[0])
        if not file_obj:
            logging.error("Could not extract file from JMDict archive")
            return None

        return file_obj.read()

def get_words(level: int | None = None) -> list[dict] | None:
    url = WORDS_API_URL

    if level is not None:
        level = validate_level(level)

        if level and 1 <= level <= 5:
            url += f"?level={level}"

    logging.debug(f"Retrieving words from {url}")
    r = requests.get(url)
    r.raise_for_status()

    return r.json()

def get_random_word(level: int | None = None, words: list | None = None) -> dict | None:
    url = WORDS_API_RANDOM
    if not words:
        # If no word list was provided, fetch a random word from the API
        if level is not None:
            level = validate_level(level)

            if level and 1 <= level <= 5:
                url += f"?level={level}"
                logging.debug(f"Retrieving random word from {url} for level {level}")
            else:
                level = None

        if level is None:
            logging.debug(f"Retrieving random word from {url}")

        r = requests.get(url)
        r.raise_for_status()

        return r.json()

    else:
        try:
            return random.choice(words)
        except IndexError:
            logging.error("Words list is empty")
            return None