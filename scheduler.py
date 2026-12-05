import logging
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from dotenv import load_dotenv
import os

from market_engine import generate_report, init_db

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

timezone = os.getenv("APP_TIMEZONE", "Africa/Johannesburg")
scheduler = BlockingScheduler(timezone=timezone)

def run_job():
    logging.info("Starting scheduled market intelligence report.")
    try:
        report = generate_report()
        logging.info("Report completed at %s", report["data"]["generated_at"])
    except Exception:
        logging.exception("Scheduled report failed.")

init_db()
scheduler.add_job(run_job, CronTrigger(hour=7, minute=0, timezone=timezone),
                  id="morning_report", replace_existing=True, max_instances=1)
scheduler.add_job(run_job, CronTrigger(hour=18, minute=0, timezone=timezone),
                  id="evening_report", replace_existing=True, max_instances=1)

logging.info("Scheduler running in %s. Reports at 07:00 and 18:00.", timezone)
scheduler.start()
