"""The settings' page of the ready messages (settings.json) is there while a module that has some is on."""
from app.framework.messages import senders


def here(active: list[str]) -> bool:
    return any(module_id in active for module_id, _ in senders())
