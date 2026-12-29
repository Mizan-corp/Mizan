#!/bin/sh
# Emit the per-workspace public storefront server block for nginx.
#
# Usage: storefront-hosts.sh '<PUBLIC_SITE_HOST_PATTERN>'
#
# {slug} marks the workspace label in the pattern. The block goes to stdout so
# the image can append it to the nginx config; build notes go to stderr. A
# pattern with no {slug} emits nothing, so per-workspace hosts keep the ERP shell.
#
# The storefront host is rendered by the API, so this proxies to `api:8000` - the name the edge
# carries (deploy/server/compose.yaml). It names no slot on purpose: the edge holds whichever
# slot is serving, so a release moves traffic without this block changing.
set -eu
pattern="${1:-}"
if ! printf '%s' "$pattern" | grep -q '{slug}'; then
  echo "public storefront hosts: none (PUBLIC_SITE_HOST_PATTERN has no {slug})" >&2
  exit 0
fi
before=$(printf '%s' "${pattern%%\{slug\}*}" | sed 's/\./\\./g')
after=$(printf '%s' "${pattern#*\{slug\}}" | sed 's/\./\\./g')
cat <<EOF
# Generated at build time from PUBLIC_SITE_HOST_PATTERN.
server {
    listen 8080;
    server_name ~^${before}[a-z0-9][a-z0-9-]*${after}\$;
    resolver 127.0.0.11 valid=10s ipv6=off;
    set \$mizan_api api:8000;
    # gzip, Referrer-Policy and Permissions-Policy, as every other Mizan host has them.
    include /etc/nginx/mizan-storefront.conf;

    # The Studio illustrations a storefront page points at by a root-relative
    # path (/studio-assets/<name>.svg) live in the ERP static root, which this
    # host does not serve: without this block the proxy hands them to the API
    # and they 404, so every storefront image renders as a broken icon. Static
    # wins over the proxy (^~) and a missing file is a real 404, never the app
    # shell.
    location ^~ /studio-assets/ {
        root /srv/web/system;
        try_files \$uri =404;
        expires 7d;
    }

    # Uploaded files live on the shared uploads volume the API writes. Serve them
    # as bytes: the proxy would hand them to the API and the app shell would come
    # back instead of the image.
    location ^~ /uploads/ {
        alias /data/uploads/;
        try_files \$uri =404;
        expires 7d;
        # Papers, not pictures: the app opens them at /api/uploads/, which asks who is reading (tests/test_file_kinds.py).
        location ~ ^/uploads/t/[^/]+/po_invoice/ { return 404; }
    }

    # The public runtime's modules and the page styles (ADR-021 D10), laid out in the image under
    # /srv/web/_m/<hash>/ (app/platform/site/runtime_files.py). An address carries its content's
    # hash, so it is kept for a year. What the image does not hold - the styles of a release
    # whose web image is not out yet - comes from the API, which builds the same files.
    location ^~ /_m/ {
        root /srv/web;
        try_files \$uri @mizan_api;
        # An add_header here replaces the server's, so the snippet comes again.
        include /etc/nginx/mizan-storefront.conf;
        add_header Cache-Control "public, max-age=31536000, immutable" always;
        add_header X-Content-Type-Options "nosniff" always;
    }

    location / {
        proxy_set_header Host \$host;
        proxy_set_header X-Forwarded-Proto \$mizan_forwarded_proto;   # the visitor's: nginx.conf
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_pass http://\$mizan_api;
    }

    location @mizan_api {
        proxy_set_header Host \$host;
        proxy_set_header X-Forwarded-Proto \$mizan_forwarded_proto;   # the visitor's: nginx.conf
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_pass http://\$mizan_api;
    }
}
EOF
echo "public storefront hosts: ${before}[a-z0-9][a-z0-9-]*${after}" >&2
