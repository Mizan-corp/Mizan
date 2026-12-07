# Uploaded files are served by the web image

Files a workspace uploads (site images, product photos, book covers) are written
by the API into `UPLOAD_DIR`, which is `/data/uploads` inside the api container and
`/srv/data/mizan/uploads` on the host.

The web image is the only process that answers a browser, so it serves that path
itself:

- `deploy/server/nginx.conf` has `location ^~ /uploads/` in the ERP server block,
  aliased to `/data/uploads/` with `try_files $uri =404`.
- `deploy/server/storefront-hosts.sh` emits the same location in the generated
  per-workspace storefront block (`<slug>-c.allmizan.live`).
- `deploy/server/compose.yaml` mounts `/srv/data/mizan/uploads` into the `web`
  service read-only, so the files are there to serve.

## Why the static location is not optional

Without it the request falls through to the app and the browser receives the SPA
shell with a 200 for an image URL. Nothing errors in the server logs, and every
uploaded image renders as a broken icon. `try_files $uri =404` keeps a missing
file a real 404 instead of the shell.

The block is emitted through an unquoted heredoc in `storefront-hosts.sh`, so the
nginx variable is written `\$uri` there: a bare `$uri` is expanded by the shell and
fails under `set -u`.

## Checking it

`deploy/server/tests/test_uploads_static.py` pins the three parts. It runs under
pytest in CI and on its own:

    python3 deploy/server/tests/test_uploads_static.py

On a live host, fetch a file that is in the Media library and confirm the bytes and
content type come back, on the ERP host and on a storefront host:

    curl -sI https://<tenant>.allmizan.live/uploads/t/<tenant>/site_image/<file>.webp
    curl -sI https://<slug>-c.allmizan.live/uploads/t/<tenant>/site_image/<file>.webp
