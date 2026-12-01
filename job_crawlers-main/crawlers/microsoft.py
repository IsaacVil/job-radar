"""Microsoft has its own crawler because its careers API rate limits hard.

It runs on Eightfold like Boston Scientific, but GitHub's shared runners get "429 Too Many Requests"
from it in roughly 4 of every 10 cron runs, and a failed run used to be silent. This crawler opens
the careers page first like a browser and keeps retrying (see http_retry) instead of giving up.
"""
import asyncio
import os

from crawlers.common import get_country, get_searches, publish_new_jobs
from crawlers.eightfold_crawler import PAGE_SIZE, fetch_jobs
from crawlers.http_retry import RetryingSession

COMPANY = "Microsoft"
# How long one run keeps retrying before giving up. The workflow's timeout leaves room for it.
RETRY_BUDGET_SECONDS = int(os.environ.get("MICROSOFT_RETRY_BUDGET", 300))


def page_fetcher(client):
    def search_page(search, country, start):
        params = {
            "domain": search["domain"],
            "query": search.get("query", ""),
            "location": search.get("location", country),
            "start": start,
            "num": PAGE_SIZE
        }
        answer = client.request_json(
            "GET", f"https://{search['host']}/api/pcsx/search",
            params=params,
            headers={"Accept": "application/json", "Referer": f"https://{search['host']}/careers"}
        )
        return answer.get("data") or {}
    return search_page


async def run_crawler_for_microsoft(receiverEmail=None):
    country = get_country()
    searches = get_searches(COMPANY)
    if not searches:
        return []

    first = searches[0]
    client = RetryingSession(
        COMPANY, RETRY_BUDGET_SECONDS,
        warmup_url=f"https://{first['host']}/careers",
        warmup_params={"domain": first["domain"], "location": first.get("location", country)}
    )

    all_jobs = []
    # One search at a time: parallel requests are exactly what trips the rate limit
    for search in searches:
        try:
            jobs = await asyncio.to_thread(fetch_jobs, COMPANY, search, country, page_fetcher(client))
        except Exception as error:
            print(f"{COMPANY}: search failed: {error}")
            continue
        all_jobs.extend(jobs)
        publish_new_jobs(COMPANY, jobs, receiverEmail)

    return all_jobs


if __name__ == "__main__":
    asyncio.run(run_crawler_for_microsoft())
