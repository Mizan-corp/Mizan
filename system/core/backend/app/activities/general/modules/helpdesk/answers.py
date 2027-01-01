"""Help Desk: what other modules may ask it (app/framework/questions.py)."""
from app.activities.general.modules.helpdesk import service

ANSWERS = {"services.priced": service.priced}
