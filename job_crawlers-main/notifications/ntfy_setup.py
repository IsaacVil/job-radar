import os

import requests

from notifications.labels import is_special, is_super_special, label_batch, label_title, sort_by_tier

# ntfy needs no account and no token: the topic name is the whole address.
# Pick an unguessable one and subscribe to it from the ntfy app.
NTFY_SERVER = os.environ.get("NTFY_SERVER", "https://ntfy.sh")
NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "")
MAX_JOBS_IN_MESSAGE = 8  # ntfy caps a message at 4KB, so long batches are summarized


def send_push(jobs):
    if not NTFY_TOPIC:
        print("No NTFY_TOPIC set, skipping the push notification.")
        return

    jobs = sort_by_tier(jobs)
    company = jobs[0]["company"]
    super_special = any(is_super_special(job) for job in jobs)
    lines = [f"{label_title(job)} - {job.get('location', '')}\n{job['link']}" for job in jobs[:MAX_JOBS_IN_MESSAGE]]
    remaining = len(jobs) - MAX_JOBS_IN_MESSAGE
    if remaining > 0:
        lines.append(f"...and {remaining} more")

    try:
        response = requests.post(
            f"{NTFY_SERVER}/{NTFY_TOPIC}",
            data="\n\n".join(lines).encode("utf-8"),
            # The title goes in the query string: HTTP headers are latin-1 and cannot carry the emoji
            params={"title": label_batch(jobs, f"{len(jobs)} new {company} job(s)")},
            headers={
                # "urgent" is ntfy's top priority: the phone keeps vibrating and shows a pop-over
                "Priority": "urgent" if super_special or is_special(company) else "default",
                # Super special batches also get a siren icon, so they stand out from the other urgent ones
                **({"Tags": "rotating_light,star"} if super_special else {}),
                "Click": jobs[0]["link"]
            },
            timeout=30
        )
        response.raise_for_status()
        print(f"Push notification sent for {len(jobs)} {company} job(s).")
    except requests.RequestException as error:
        print(f"Could not send the push notification: {error}")
