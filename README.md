# API to obtain a random Japanese word a day
A way for me to learn a random Japanese word via an API.

## Introduction
I wanted a way to combine programming and Japanese learning, and I wanted it to be done in a way that I could use the result on my phone, computer, and other places. This is the result.

## Information
The API provides a way to retrieve a current word of the day. It will do so by downloading a list, by JLPT level, and caching the dictionary. It does so by retrieving the data from [here](https://jlpt-vocab-api.vercel.app/). The user can quiz themselves, and the API will keep track of whether they marked their answer as correct or incorrect (using the `/word/wotd/correct` and `/word/wotd/incorrect` endpoints).

## Caveats
This API is only really intended for one person to use, so if multiple people were to use it, their correct/incorrect answers will be mixed together.

## Getting started
1. Clone the repo: `git clone https://github.com/adamculbertson/japanese-word-of-the-day-api.git`
2. Enter into the directory: `cd japanese-word-of-the-day-api`
3. Install the requirements: `pip install -r requirements.txt`
4. Generate a token: `python main.py --new-token` (make note of the token output)
5. Start the server: `python main.py` (optionally, provide an IP and port to bind to)
6. Use the API! The API is available at `localhost:8080` at `/api/v1/japanese/` by default.

## Endpoints
- `/api/v1/japanese/word/random` - GET - Get a random Japanese word
- `/api/v1/japanese/word/wotd` - GET - Get the current word of the day
- `/api/v1/japanese/word/wotd/correct` - PUT/GET - GET will request all correct words; PUT marks the current word as correct
- `/api/v1/japanese/word/wotd/incorrect` - PUT/GET - GET will request all correct words; PUT marks the current word as correct

All endpoints require a token, which you can provide via an `Authorization` header, like so: `Authorization: Bearer your-token-here`