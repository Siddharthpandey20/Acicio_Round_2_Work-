"""Runtime configuration. Everything is read from the environment once."""

import os
import re
import sys
import traceback
from dataclasses import dataclass, field


def _phones(listed: str) -> tuple[str, ...]:
    """ "98765 43210, +91-..." as people write them, in the one form that is dialled. Anything else is left out."""
    numbers = (re.sub(r"\D", "", n) for n in listed.split(","))
    return tuple(
        f"+91{n[-10:]}" for n in numbers if len(n) == 10 or (len(n) in (11, 12) and n[:-10] in ("0", "91"))
    )


def _hours(raw: str) -> tuple[int, int]:
    """ "10-19": from 10:00 up to 19:00. Anything that is not a span within one day keeps the safe default."""
    m = re.fullmatch(r"\s*(\d{1,2})\s*-\s*(\d{1,2})\s*", raw)
    first, last = (int(m[1]), int(m[2])) if m else (10, 19)
    return (first, last) if first < last <= 24 else (10, 19)


def _flag(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    return default if raw is None else raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class Settings:
    tms_base_url: str = field(
        default_factory=lambda: os.getenv("TMS_BASE_URL", "https://d2fx6o52qv8n2b.cloudfront.net").rstrip("/")
    )
    # The sandbox has run on two addresses, each with its own keys. A key the first one does not know is
    # tried on the second, so a conversation works with a key from either.
    tms_fallback_url: str = field(default_factory=lambda: os.getenv("TMS_FALLBACK_URL", "").rstrip("/"))
    tms_api_key: str = field(default_factory=lambda: os.getenv("TMS_API_KEY", ""))
    # The TMS allows 30/min per key. We stay under it and split it, so polling cannot keep a
    # customer waiting and a busy chat hour cannot stop new NDRs from coming in.
    tms_rate_limit: int = field(default_factory=lambda: int(os.getenv("TMS_RATE_LIMIT", "28")))
    tms_background_limit: int = field(default_factory=lambda: int(os.getenv("TMS_BACKGROUND_LIMIT", "16")))
    tms_background_reserve: int = field(default_factory=lambda: int(os.getenv("TMS_BACKGROUND_RESERVE", "6")))
    tms_timeout_s: float = field(default_factory=lambda: float(os.getenv("TMS_TIMEOUT_S", "12")))
    tms_deadline_s: float = field(default_factory=lambda: float(os.getenv("TMS_DEADLINE_S", "52")))

    store: str = field(default_factory=lambda: os.getenv("STORE", "sqlite"))
    sqlite_path: str = field(default_factory=lambda: os.getenv("SQLITE_PATH", ".data/rescue.db"))
    dynamo_table: str = field(default_factory=lambda: os.getenv("DYNAMO_TABLE", "rescue-desk"))
    aws_region: str = field(default_factory=lambda: os.getenv("AWS_REGION", "ap-south-1"))
    encryption_key: str = field(default_factory=lambda: os.getenv("APP_ENCRYPTION_KEY", ""))

    enable_eval_api: bool = field(default_factory=lambda: _flag("ENABLE_EVAL_API", True))
    ops_passcode: str = field(default_factory=lambda: os.getenv("OPS_PASSCODE", ""))
    webhook_secret: str = field(default_factory=lambda: os.getenv("WEBHOOK_SECRET", ""))
    public_url: str = field(default_factory=lambda: os.getenv("PUBLIC_URL", "").rstrip("/"))

    # auto | gemini | openai | none
    llm_provider: str = field(default_factory=lambda: os.getenv("LLM_PROVIDER", "auto"))
    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", ""))
    gemini_model: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-flash-lite-latest"))
    gemini_api_version: str = field(default_factory=lambda: os.getenv("GEMINI_API_VERSION", "v1beta"))
    openai_api_key: str = field(default_factory=lambda: os.getenv("OPENAI_API_KEY", ""))
    openai_base_url: str = field(
        default_factory=lambda: os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    )
    openai_model: str = field(default_factory=lambda: os.getenv("OPENAI_MODEL", ""))
    llm_timeout_s: float = field(default_factory=lambda: float(os.getenv("LLM_TIMEOUT_S", "6")))
    # Every public chat may reach the model, so all of them together get a ceiling. Rules answer beyond it.
    llm_hourly_limit: int = field(default_factory=lambda: int(os.getenv("LLM_HOURLY_LIMIT", "1500")))
    # Used only for the cost-per-rescue estimate. Set these from your provider's price list.
    llm_input_inr_per_mtok: float = field(
        default_factory=lambda: float(os.getenv("LLM_INPUT_INR_PER_MTOK", "25"))
    )
    llm_output_inr_per_mtok: float = field(
        default_factory=lambda: float(os.getenv("LLM_OUTPUT_INR_PER_MTOK", "150"))
    )
    message_cost_inr: float = field(default_factory=lambda: float(os.getenv("MESSAGE_COST_INR", "0.15")))

    # Voice calls. Without an account nothing is dialled. Only numbers on the list can be called: the pilot file holds
    # phone numbers nobody has confirmed as test numbers.
    twilio_account_sid: str = field(default_factory=lambda: os.getenv("TWILIO_ACCOUNT_SID", ""))
    twilio_auth_token: str = field(default_factory=lambda: os.getenv("TWILIO_AUTH_TOKEN", ""))
    voice_from: str = field(default_factory=lambda: os.getenv("VOICE_FROM", ""))
    voice_allowed: tuple[str, ...] = field(default_factory=lambda: _phones(os.getenv("VOICE_ALLOWED", "")))
    voice_daily_limit: int = field(default_factory=lambda: int(os.getenv("VOICE_DAILY_LIMIT", "20")))

    # The switch for real calls. An account alone rings nobody: turn this on only when the provider signs its requests.
    voice_live: bool = field(default_factory=lambda: _flag("VOICE_LIVE", False))
    # IST, for the client's legal team to confirm. Wider hours are for tests on the owner's own phone.
    voice_hours: tuple[int, int] = field(default_factory=lambda: _hours(os.getenv("VOICE_HOURS", "10-19")))
    # A trial account takes only the basic call options, waits 5 seconds for an answer and follows 10 links.
    voice_trial: bool = field(default_factory=lambda: _flag("VOICE_TRIAL", False))

    run_worker: bool = field(default_factory=lambda: _flag("RUN_WORKER", True))
    worker_interval_s: float = field(default_factory=lambda: float(os.getenv("WORKER_INTERVAL_S", "20")))
    sync_pages_per_tick: int = field(default_factory=lambda: int(os.getenv("SYNC_PAGES_PER_TICK", "6")))
    # Lets a signed-in operator play demo customer replies on pilot shipments. Only for the sandbox.
    demo_replies: bool = field(default_factory=lambda: _flag("DEMO_REPLIES", False))
    auto_outreach: bool = field(default_factory=lambda: _flag("AUTO_OUTREACH", True))
    static_dir: str = field(default_factory=lambda: os.getenv("STATIC_DIR", ""))


settings = Settings()


def log_failure(log, what: str) -> None:
    """The error's type and place. Its message may quote a customer, so it is left out."""
    kind, _, trace = sys.exc_info()
    last = traceback.extract_tb(trace)[-1] if trace else None
    log.error(
        "%s: %s at %s:%s", what, kind.__name__ if kind else "?", last and last.name, last and last.lineno
    )
