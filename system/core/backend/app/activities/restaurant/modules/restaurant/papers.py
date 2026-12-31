"""Where the restaurant prints by itself (platform/printing/papers.py): each station that gets its orders on paper."""
from app.activities.restaurant.modules.restaurant.services.paper import places
from app.platform.printing.papers import Papers

PAPERS = Papers(places)
