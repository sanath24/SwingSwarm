"""Local Sunday scheduler. Keep this process running for scheduled scans."""
import logging
import sys
import traceback
from datetime import datetime

from apscheduler.schedulers.blocking import BlockingScheduler

from .config import get_settings
from .models import DEFAULT_ROLE_MODELS
from .pricing import prices_for_roles
from .risk import DEFAULT_EXECUTION_COST_ALLOWANCE
from .store import Store
from .workflow import run_weekly

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


def run_once():
    cfg = get_settings()
    store = Store(cfg.db_path)
    risk_cap = float(store.get_setting("risk_cap", cfg.default_risk_cap))
    approval = store.get_setting("option_approval", cfg.option_approval)
    model_config = store.get_setting("model_config", DEFAULT_ROLE_MODELS)
    cost_allowance = float(store.get_setting("execution_cost_allowance", DEFAULT_EXECUTION_COST_ALLOWANCE))
    try:
        result = run_weekly(risk_cap, settings=cfg, model_pricing=prices_for_roles(model_config),
                            option_approval=approval, model_config=model_config,
                            execution_cost_allowance=cost_allowance)
        run_id = store.add_run("Draft\n" + result.get("candidate", "") + "\n\nCritique\n" + result.get("review", ""),
                               transcript=result.get("transcript", []))
        for item in result.get("telemetry", []):
            store.add_telemetry(run_id=run_id, **item)
        logging.info("Weekly research run saved (id=%s)", run_id)
    except Exception:
        logging.exception("Weekly research run failed")
        store.add_run("FAILED\n" + "".join(traceback.format_exception(*sys.exc_info())))


def main():
    now = datetime.now().astimezone()
    scheduler = BlockingScheduler(timezone=now.tzinfo)
    scheduler.add_job(run_once, "cron", day_of_week="sun", hour=9, minute=0, id="weekly_research", replace_existing=True)
    logging.info("Scheduled local Sunday research for 09:00 %s; keep this process running.", now.tzname())
    scheduler.start()


if __name__ == "__main__":
    main()
