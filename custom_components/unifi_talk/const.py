"""Constants for UniFi Talk."""
from datetime import timedelta

DOMAIN = "unifi_talk"
CONF_VERIFY_SSL = "verify_ssl"
DEFAULT_SCAN_INTERVAL = timedelta(seconds=30)
# Talk records must be absent from consecutive successful refreshes before removal.
MISSING_RECORD_CONFIRMATIONS = 3
PLATFORMS = ["sensor"]
CONF_SERVICE_KIND = "service_kind"
CONF_PARENT_ENTRY_ID = "parent_entry_id"
SERVICE_PHONES = "phones"
SERVICE_USERS = "users"
SERVICE_CALL_LOGS = "call_logs"
SUBENTRY_PHONE = "phone"
SUBENTRY_USER = "talk_user"
