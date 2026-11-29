"""Microsoft has its own crawler because its careers API rate limits hard.

It runs on Eightfold like Boston Scientific, but GitHub's shared runners get "429 Too Many Requests"
from it in roughly 4 of every 10 cron runs, and a failed run used to be silent. This crawler keeps
retrying instead: it looks like a browser (it opens the careers page first to get its cookies),
honors Retry-After, backs off with jitter, starts a fresh session when the block persists, and
only gives up once its time budget is spent. The next cron run then simply tries again.
"""
import asyncio
import os
import random
import time

import requests

from crawlers.common import get_country, get_searches, publish_new_jobs
from crawlers.eightfold_crawler import PAGE_SIZE, fetch_jobs

COMPANY = "Microsoft"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
# How long one run keeps retrying before giving up. The workflow's timeout leaves room for it.
RETRY_BUDGET_SECONDS = int(os.environ.get("MICROSOFT_RETRY_BUDGET", 360))
MAX_WAIT_SECONDS = 60
RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class MicrosoftClient:
    def __init__(self, budget_seconds=RETRY_BUDGET_SECONDS):
        self.deadline = time.monotonic() + budget_seconds
        self.session = None

    def _new_session(self, search):
        """A fresh session with the cookies a browser gets when it opens the careers page."""
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"})
        try:
            self.session.get(
                f"https://{search['host']}/careers",
                params={"domain": search["domain"], "location": search.get("location", "")},
                timeout=30
            )
        except requests.RequestException as error:
            print(f"{COMPANY}: could not open the careers page first ({error}), trying the API anyway")

    def _wait_time(self, attempt, response):
        retry_after = response.headers.get("Retry-After") if response is not None else None
        if retry_after and retry_after.isdigit():
            return min(int(retry_after), MAX_WAIT_SECONDS)
        return min(5 * 2 ** attempt, MAX_WAIT_SECONDS) + random.uniform(0, 3)

    def search_page(self, search, country, start):
        params = {
            "domain": search["domain"],
            "query": search.get("query", ""),
            "location": search.get("location", country),
            "start": start,
            "num": PAGE_SIZE
        }
        attempt = 0
        while True:
            if self.session is None:
                self._new_session(search)

            response = None
            try:
                response = self.session.get(
                    f"https://{search['host']}/api/pcsx/search",
                    params=params,
                    headers={"Accept": "application/json", "Referer": f"https://{search['host']}/careers"},
                    timeout=30
                )
                if response.status_code == 200:
                    data = response.json().get("data")
                    if data is not None:
                        if attempt:
                            print(f"{COMPANY}: got through after {attempt} retr{'y' if attempt == 1 else 'ies'}")
                        time.sleep(1)  # A short pause between pages keeps us under the limit
                        return data
                    problem = "an answer without data"
                elif response.status_code in RETRYABLE_STATUS:
                    problem = f"HTTP {response.status_code}"
                else:
                    response.raise_for_status()  # 4xx other than 429 will not fix itself by retrying
                    problem = f"HTTP {response.status_code}"
            except (requests.ConnectionError, requests.Timeout, ValueError) as error:
                problem = type(error).__name__

            wait = self._wait_time(attempt, response)
            if time.monotonic() + wait > self.deadline:
                raise RuntimeError(f"still {problem} after {attempt + 1} attempt(s), giving up until the next run")

            print(f"{COMPANY}: {problem}, retrying in {wait:.0f}s (attempt {attempt + 1})")
            time.sleep(wait)
            attempt += 1
            if attempt % 3 == 0:
                self.session = None  # A persistent block: start over with fresh cookies


async def run_crawler_for_microsoft(receiverEmail=None):
    country = get_country()
    client = MicrosoftClient()

    all_jobs = []
    # One search at a time: parallel requests are exactly what trips the rate limit
    for search in get_searches(COMPANY):
        try:
            jobs = await asyncio.to_thread(fetch_jobs, COMPANY, search, country, client.search_page)
        except Exception as error:
            print(f"{COMPANY}: search failed: {error}")
            continue
        all_jobs.extend(jobs)
        publish_new_jobs(COMPANY, jobs, receiverEmail)

    return all_jobs


if __name__ == "__main__":
    asyncio.run(run_crawler_for_microsoft())
