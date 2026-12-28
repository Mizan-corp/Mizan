"""Only the ERP's own pages may ask for the camera (Permissions-Policy).

Every host sent camera=(), so the browser refused the camera to the ERP before asking anyone, and
barcodes could not be scanned with a phone. The website, the panels and the shops' public hosts
keep it closed, and no host gets the microphone or the location.
"""
import re
import subprocess
from pathlib import Path

SERVER = Path(__file__).resolve().parents[1]
NGINX = (SERVER / "nginx.conf").read_text()
COMMON = (SERVER / "mizan-common.conf").read_text()
PANEL_HEADERS = (SERVER / "mizan-panel-headers.conf").read_text()
STOREFRONT = (SERVER / "mizan-storefront.conf").read_text()

CLOSED = "camera=(), microphone=(), geolocation=()"
ERP = "camera=(self), microphone=(), geolocation=()"


def permissions_lines(text: str) -> list[str]:
    return re.findall(r"^add_header Permissions-Policy (.+?) always;", text, re.M)


def test_only_the_erp_may_ask_for_the_camera():
    block = re.search(r"map \$host \$mizan_permissions \{(.*?)\n\}", NGINX, re.S)
    assert block, "no map for $mizan_permissions in nginx.conf"
    hosts = dict(re.findall(r'^\s*(\S+)\s+"([^"]+)";', block.group(1), re.M))
    assert hosts == {"allmizan.live": CLOSED, "dev.allmizan.live": CLOSED, "default": ERP}
    assert permissions_lines(COMMON) == ["$mizan_permissions"]


def test_the_panels_and_the_shops_never_get_it():
    assert permissions_lines(PANEL_HEADERS) == [f'"{CLOSED}"']
    assert permissions_lines(STOREFRONT) == [f'"{CLOSED}"']
    # A shop's host must not take the shared file: it would fall to the map's default, the ERP's.
    shop = subprocess.run(["sh", str(SERVER / "storefront-hosts.sh"), "{slug}-c.allmizan.live"],
                          capture_output=True, text=True, check=True).stdout
    assert "include /etc/nginx/mizan-common.conf" not in shop
