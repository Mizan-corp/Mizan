"""Website: what keeps a sample record in use, for framework/samples.py. A record the site's settings or
pages name is on the site; what a visitor left in a cart or a wishlist isn't the owner's work."""
from app.framework.samples import Samples

SAMPLES = Samples(
    passive=("site_carts", "site_customer_wishlist_items"),
    mentions=("SELECT value::text FROM site_settings WHERE tenant_id = :t",
              "SELECT concat(draft_tree::text, published_tree::text) FROM site_pages WHERE tenant_id = :t"),
)
