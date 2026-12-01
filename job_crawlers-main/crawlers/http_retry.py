"""HTTP that keeps trying when a job site rate limits GitHub's shared runners.

Workday and Microsoft answer "429 Too Many Requests" to GitHub's runners in most cron runs, and a
crawler that gave up at the first one stayed silent while jobs went unnotified. A RetryingSession
looks like a browser (optionally opening a page first to get its cookies), honors Retry-After,
backs off with jitter, starts a fresh session when the block persists, and only gives up once its
time budget is spent. The next cron run then simply tries again: jobs are never marked as seen
until they were fetched, so none is lost.
"""
import random
import time

import requests

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
MAX_WAIT_SECONDS = 60
RETRYABLE_STATUS = {429, 500, 502, 503, 504}
PAUSE_BETWEEN_REQUESTS = 1  # Seconds. Keeps a steady crawl under the limit


class RetryingSession:
    def __init__(self, label, budget_seconds, warmup_url=None, warmup_params=None, headers=None):
        self.label = label
        self.deadline = time.monotonic() + budget_seconds
        self.warmup_url = warmup_url
        self.warmup_params = warmup_params
        self.headers = headers or {}
        self.session = None

    def _new_session(self):
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9", **self.headers})
        if self.warmup_url:
            try:
                self.session.get(self.warmup_url, params=self.warmup_params, timeout=30)
            except requests.RequestException as error:
                print(f"{self.label}: could not open {self.warmup_url} first ({error}), trying the API anyway")

    @staticmethod
    def _wait_time(attempt, response):
        retry_after = response.headers.get("Retry-After") if response is not None else None
        if retry_after and retry_after.isdigit():
            return min(int(retry_after), MAX_WAIT_SECONDS)
        return min(5 * 2 ** attempt, MAX_WAIT_SECONDS) + random.uniform(0, 3)

    def request_json(self, method, url, **kwargs):
        """The decoded JSON of a 200 answer, retrying 429, 5xx and network errors until the budget runs out."""
        attempt = 0
        while True:
            if self.session is None:
                self._new_session()

            response = None
            try:
                response = self.session.request(method, url, timeout=30, **kwargs)
                if response.status_code == 200:
                    data = response.json()
                    if attempt:
                        print(f"{self.label}: got through after {attempt} retr{'y' if attempt == 1 else 'ies'}")
                    time.sleep(PAUSE_BETWEEN_REQUESTS)
                    return data
                if response.status_code not in RETRYABLE_STATUS:
                    response.raise_for_status()  # Any other 4xx will not fix itself by retrying
                problem = f"HTTP {response.status_code}"
            except (requests.ConnectionError, requests.Timeout, ValueError) as error:
                problem = type(error).__name__

            wait = self._wait_time(attempt, response)
            if time.monotonic() + wait > self.deadline:
                raise RuntimeError(f"still {problem} after {attempt + 1} attempt(s), giving up until the next run")

            print(f"{self.label}: {problem}, retrying in {wait:.0f}s (attempt {attempt + 1})")
            time.sleep(wait)
            attempt += 1
            if attempt % 3 == 0:
                self.session = None  # A persistent block: start over with fresh cookies
