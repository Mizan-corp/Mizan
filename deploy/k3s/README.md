# Mizan on the k3s cluster (ADR-011)

**Removed on 2026-12-30: k3s is no longer on homie, `pg-bridge` is gone with it, and there is no standby.
Nothing here can be applied today.** What follows is how it was, kept for the day a cluster comes back.
What happens now when homie fails: [`deploy/failover/README.md`](../failover/README.md).

`latitude-e6530` runs the k3s control plane and `homie` is a worker; cluster traffic goes over
Tailscale. Production runs on homie's compose (`deploy/server`). The cluster was built to run a
second copy of the apps and APIs on latitude, behind the same Cloudflare tunnel, so either machine
keeps Mizan up. It is not doing that today (2026-12-10): see "The cluster is not in the release
path" below.

| Piece | Where | Notes |
|---|---|---|
| `api`, `web` | latitude | Same images and settings as compose; Services named like compose's (`api:8000`, `web:8080`), which the tunnel routes to |
| `tunnel` | latitude | A connector of the `mizan-homie` tunnel (`TUNNEL_TOKEN`). Live 2026-11-14 until 2026-12-10, when it was scaled to 0 |
| `pg-bridge` → Service `postgres` | homie | The database stays on homie's compose, published on `127.0.0.1:15432`; the bridge listens on homie's Tailscale address only |
| Uploads | homie's disk over NFS | `/srv/data/mizan/{uploads,private_uploads}` exported to latitude's Tailscale address only (`/etc/exports.d/mizan.exports`) |

Set up outside this repo:
- Secret `mizan-env` (namespace `mizan`): homie's `/srv/mizan/mizan.env`, quotes stripped as compose
  does. Recreate it after changing `mizan.env`.
- `~/.kube/mizan-k3s` on homie, for whoever operates the cluster; the join token is in homie's
  `~/SECRETS.txt`.

## The cluster is not in the release path

The release (`.github/workflows/deploy-server.yml`) has three jobs - build the images, refuse
anything but green master, deploy to homie over SSH - and none of them touches the cluster: there is
no kubectl step in the workflow, and `mizan.yaml` still carries the literal `:MIZAN_TAG` placeholder
that only a hand apply replaces. So a release never reaches the cluster, nothing in the repo records
which commit it was last given, and its images carry `imagePullPolicy: IfNotPresent`.

On 2026-12-10 the workloads were not serving either: `tunnel` and `api` were at 0 replicas (their
pods left behind as Completed or ContainerStatusUnknown, with no Service endpoints) and `web` had
one replica that never became ready. With no connector, homie's compose is the only thing answering
for the `mizan-homie` tunnel - which is why the cutover to slots on homie is the whole site, not half
of it.

Since 2026-12-25 (ADR-011, "Automatic promotion turned off") this is the recorded state, not an
accident: production stays on homie, latitude's watchdog no longer promotes by itself, and
`mizan.yaml` carries `api`, `web` and `tunnel` at 0 replicas, so applying it never puts an untracked
release behind the tunnel. `pg-bridge` stays at 1: it is how latitude's standby streams from homie.

The manifest stays because it is how the cluster comes back if homie is lost, and that is a hand
operation, not a release (the whole sequence, with the promotion and the DNS change, is "Manual
failover" in `deploy/failover/README.md`):

```bash
export KUBECONFIG=~/.kube/mizan-k3s          # on homie (or a copy of latitude's k3s.yaml)
kubectl -n mizan get deploy,pods -o wide
sed "s/:MIZAN_TAG/:<commit>/" deploy/k3s/mizan.yaml | kubectl apply -f -   # the tag is a hand choice
kubectl -n mizan scale deploy/api deploy/web --replicas=1
kubectl -n mizan rollout status deploy/api
kubectl -n mizan scale deploy/tunnel --replicas=1    # only then is latitude a connector again
```

Until that is done, the cluster serves nothing and no release depends on it. If it is brought back,
remember that migrations only ever run on homie: the cluster's API is only safe on the same commit as
homie's, and nothing enforces that but the person applying it.

```bash
kubectl -n mizan logs deploy/api --tail=50
kubectl -n mizan scale deploy/tunnel --replicas=0   # take latitude out of the tunnel at once
```
