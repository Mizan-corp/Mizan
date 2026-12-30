import warnings
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env")

    DATABASE_URL: str
    SECRET_KEY: str
    # The connection pool and what one statement may do (app/db/base.py explains the numbers and the
    # 2026-12-30 outage they answer). Sized for one API process: production runs one uvicorn worker
    # per slot, two slots are up only during a release, and Postgres on the box allows 40.
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 5
    # Above DB_STATEMENT_TIMEOUT_MS, so a request waiting for a connection outlives one stuck query.
    DB_POOL_TIMEOUT: int = 20
    DB_POOL_RECYCLE: int = 300
    # 0 turns each limit off (a database that does not accept the setting, or an on-site install).
    DB_STATEMENT_TIMEOUT_MS: int = 15000
    DB_IDLE_IN_TRANSACTION_TIMEOUT_MS: int = 300000
    APP_ENV: str = "development"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480
    UPLOAD_DIR: str = "./uploads"
    # Files only an authenticated route may serve (clinical images, signatures): never mounted.
    PRIVATE_UPLOAD_DIR: str = "./private_uploads"
    # Each API overrides this with its own production origins (Vercel env CORS_ORIGINS).
    CORS_ORIGINS: list[str] = [
        "http://localhost:5173",  # system (dev)
        "http://localhost:5174",  # website (dev)
        "http://localhost:5175",  # admin (dev)
        "http://localhost:5176",  # owner panel (dev)
        "http://localhost:3000",
        "http://localhost",
        "https://mizan-co.vercel.app",
        "https://mizan-co-app.vercel.app",
        "https://mizan-co-admin.vercel.app",
        "https://mizan-co-owner.vercel.app",
    ]
    # Vercel deployment URLs of this team's Mizan projects (previews, per-commit URLs).
    # Vercel preview deployments, and the one domain with its workspace subdomains (ADR-008).
    CORS_ORIGIN_REGEX: str = r"^https:\/\/(mizan(-[a-z0-9]+)*-ammar0xfs-projects\.vercel\.app|([a-z0-9-]+\.)?allmizan\.live)$"
    IS_PRODUCTION: bool = False

    # Owner panel: public addresses used in payment redirects and callbacks.
    OWNER_APP_URL: str = "http://localhost:5176"
    OWNER_API_URL: str = "http://localhost:8003"

    # Paymob (Accept). Online payment is off until the keys are set.
    PAYMOB_BASE_URL: str = "https://accept.paymob.com"
    PAYMOB_SECRET_KEY: str = ""
    PAYMOB_PUBLIC_KEY: str = ""
    PAYMOB_HMAC_SECRET: str = ""
    # Comma-separated integration ids to offer (card, wallet, …).
    PAYMOB_INTEGRATION_IDS: str = ""
    # "intention" (Unified Checkout, the default) or "accept" (the Accept API: orders and
    # payment keys, a card page (our iframe, owner/paymob/) and wallet payments). The
    # accept flow uses the dashboard's API key and one integration per method.
    PAYMOB_FLOW: str = "intention"
    PAYMOB_API_KEY: str = ""
    PAYMOB_CARD_INTEGRATION_ID: str = ""
    PAYMOB_WALLET_INTEGRATION_ID: str = ""
    PAYMOB_IFRAME_ID: str = ""
    # While set (comma-separated owner logins), only these owners may pay online: for
    # running production against Paymob's test mode without letting anyone else in.
    PAYMOB_TEST_OWNERS: str = ""

    # Visitor runtime V1: the registered public host this deployment answers
    # /site/{slug}/{page_path} for. Empty (default) disables the route
    # server-side, regardless of activation rows.
    PUBLIC_SITE_HOST: str = ""
    # The Simple Studio (ADR-017 D6): comma-separated workspace slugs it is on for, or "*" for
    # every workspace. Empty (default) keeps it off everywhere: its endpoints answer 404.
    SIMPLE_STUDIO_WORKSPACES: str = ""

    # Licences for single-device and LAN installs (ADR-005). The private key is set
    # only on the owner API; installs verify with the public key.
    LICENSE_SIGNING_KEY: str = ""
    LICENSE_PUBLIC_KEY: str = ""

    # Server mode: "cloud" (default), or "desktop" / "lan" for on-premise installs.
    MIZAN_MODE: str = "cloud"
    # On-premise: the licence key, the built ERP to serve, and where Mizan Cloud is.
    MIZAN_LICENCE: str = ""
    MIZAN_WEB_DIR: str = ""
    MIZAN_DATA_DIR: str = "./mizan-data"
    MIZAN_CLOUD_URL: str = "https://owner-api.allmizan.live/api"
    # Mizan's own details on the receipts it issues to owners (#69): lines such as the legal
    # name, commercial registration, tax number and address, separated by "|". Optional.
    MIZAN_COMPANY_DETAILS: str = ""
    # The Egyptian tax authority's e-receipt (app/integrations/eta_einvoice): comma-separated workspace
    # slugs it is on for, or "*" for every one. Empty (default) keeps it off: its routes answer 404.
    ETA_WORKSPACES: str = ""
    # Encrypts workspaces' secrets for other services (app/framework/tenant_secrets.py). Its own key, so
    # changing SECRET_KEY doesn't lose them. 32 characters or more. To change it, put the new one first: "new,old".
    TENANT_SECRETS_KEY: str = ""
    # The scheduler (.github/workflows/jobs.yml) runs platform jobs with this shared secret.
    CRON_SECRET: str = ""
    # Email to owners (verification codes, password reset, receipts, reminders: #71, #72).
    # Production sends through Brevo's SMTP relay; without a host, mail is only logged.
    EMAIL_SMTP_HOST: str = ""
    EMAIL_SMTP_PORT: int = 587
    EMAIL_SMTP_USER: str = ""
    EMAIL_SMTP_PASSWORD: str = ""
    # STARTTLS on the SMTP connection; off only for a local catcher such as Mailpit.
    EMAIL_SMTP_TLS: bool = True
    EMAIL_FROM: str = "Mizan <no-reply@allmizan.live>"
    EMAIL_REPLY_TO: str = "support@allmizan.live"
    # Storefront sign-in codes: which sender carries them (design D5). The default
    # keeps the code in the Website tab's panel for the merchant to read out;
    # "whatsapp" posts it to the self-hosted OpenWA gateway and needs all three
    # values below. It stays off until a dedicated number exists.
    OTP_SENDER: str = "merchant_visible"
    # Whether cookies are marked Secure (app/core/cookies.py). "always" on the cloud, where TLS ends
    # at Cloudflare (deploy/server/compose.yaml). "auto" follows the visitor's scheme, for local
    # development and on-site installs on a plain-http network.
    COOKIE_SECURE: Literal["auto", "always"] = "auto"
    OPENWA_BASE_URL: str = ""
    OPENWA_SESSION_ID: str = ""
    OPENWA_API_KEY: str = ""
    # The most sign-in codes sent for one shop in an hour, so nobody can run up the message bill
    # through its sign-in form. The codes after it wait in the shop's own list, as without a sender.
    OTP_SENDS_PER_SHOP_HOUR: int = 60
    # ⚠️ CORS_ORIGINS must NOT contain wildcard ("*") when credentials are enabled

    @property
    def is_production(self) -> bool:
        return self.APP_ENV == "production"

    def model_post_init(self, __context):
        if self.SECRET_KEY in ("change-this-in-production-use-random-32-chars", "super-secret-inventory-erp-key-2026-change-in-production"):
            if self.is_production:
                raise RuntimeError("SECRET_KEY must be set to a random value in production! Run: openssl rand -hex 32")
            warnings.warn("SECRET_KEY is still a placeholder! Set a real key via SECRET_KEY env var for production.", stacklevel=2)



settings = Settings()
