# AI-powered Linux Disk Capacity Predictor

Estimate when a Linux filesystem will run out of usable space, even on a network with no internet access. Built for a single Linux host or a Kubernetes workload with mounted storage. A small Python agent samples filesystem counters, fits a robust regression locally and exports Prometheus metrics. Streamlit shows observations, forecasts and validation error. No cloud credentials, hosted models or remote inference.

**Example.** A filesystem has 24 GiB available and loses 1 GiB per hour. The model estimates 24 hours remaining. A 48-hour Prometheus rule fires if that condition persists for ten minutes. The tool never deletes files or expands disks.

## Choose a deployment

| Target | Transfer into the isolated environment | Required locally |
| --- | --- | --- |
| Metrics and forecasting only | agent.py and capacity.py | Python 3.10+ with SQLite |
| Dashboard plus collector | capacity-offline-linux-x86_64.tar | CPython 3.12 with venv, pip and SQLite, glibc 2.28+ x86-64 Linux |
| Docker or Kubernetes | Image archive, checksum and deployment YAML | Compatible Linux container runtime and preloaded image |

Keep the software staging host separate from monitored systems. Verify artifacts through your normal approved transfer process. A checksum detects changes only when the expected digest comes from a trusted source. No online package install is required on the target.

## Offline Python installation

On the isolated host, verify the archive against the separately supplied digest. Extract under a writable directory on an approved filesystem. Allow about 1 GiB for installation.

```sh
sha256sum capacity-offline-linux-x86_64.tar
tar -xf capacity-offline-linux-x86_64.tar
cd capacity
sh scripts/install-offline.sh
export CAPACITY_PATHS='{"root":"/","logs":"/var/log"}'
export CAPACITY_DB="$PWD/history.sqlite"
.venv/bin/python run.py
```

Run from this directory so Streamlit reads its local configuration. Browse to http://127.0.0.1:8501 on the host, or use an approved internal tunnel. Select **Synthetic demo** for immediate results. Local mode takes at least six hours to learn. Run these checks from a second terminal in the same directory.

```sh
.venv/bin/python health.py
curl -fsS http://127.0.0.1:9108/metrics
```

For metrics alone, copy the two Python files, set the same variables and run `python3 agent.py`. For systemd, install into /opt/capacity before creating the virtual environment, review scripts/capacity.service and its mount paths, then install that unit under /etc/systemd/system and enable it. The sample unit restricts IP traffic to loopback on hosts supporting systemd IP filtering. Keep the host firewall in place.

### Sampling and access

- Check mount points first with `findmnt -T /var/log`. Paths on the same filesystem report the same capacity. A path in a missing mount can resolve to the underlying filesystem. Validate mounts after restarts. Use a new label when replacing a volume.
- The agent uses statvfs, including unprivileged available bytes. It reads counters, never file contents. It does not measure directory size, inode exhaustion or per-tenant quotas. Store SQLite history on separate local storage with free space when monitoring a critical disk.
- CAPACITY_PATHS is a JSON map of unique labels to absolute paths. SAMPLE_SECONDS defaults to 300 (10–1800 supported). The database retains 30 days per active label. Run one writer per database. Use stable system time.
- Both native services bind to loopback. There is no built-in login. Keep them private. Use approved access controls and deny outbound traffic at the network layer. METRICS_HOST controls the exporter bind address. Remote monitoring needs an authorized internal route.
- The display warning slider only affects the dashboard. Adjust monitoring/alerts.yml separately, including its 1200-second stale threshold if you change the interval.

## Model and limitations

Theil–Sen regression learns the median pairwise slope of available bytes over elapsed hours. At most 168 evenly indexed observations from the last seven days bound compute cost. A resize, a collection gap over six hours or a large reserved-space change resets the window. The minimum is 12 observations over six hours. A recent sample with zero available bytes triggers immediate full status.

The first 80% of the window trains a validation model. The last 20% measures mean absolute error in bytes. Error over 5% of total capacity suppresses the forecast. A final fit uses all window points. Time to full equals the latest available bytes divided by positive consumption per hour. Forecasts beyond 30 days, flat or declining consumption, stale samples and insufficient data yield no numeric ETA. The collector marks outdated data via sample timestamp and health status. A synthetic demo never enters SQLite or Prometheus.

This is a trend estimate, not a guarantee. Backups, log rotation, cleanup jobs and sudden bursts can change the slope. Check headroom, inodes, mount status and recent workload changes before taking action. Validate locally against historical incidents before relying on alerts.

## Prometheus

Use an existing internal Prometheus. Merge the scrape job and rule file from monitoring/ into your approved configuration. The default target assumes the agent and Prometheus share a host network. For Kubernetes in the same namespace use capacity:9108. Set up an internal Alertmanager separately if notifications are needed. No Prometheus binary is bundled.

```sh
promtool check config monitoring/prometheus.yml
promtool check rules monitoring/alerts.yml
```

Track disk_capacity_available_bytes, disk_capacity_used_ratio, disk_capacity_growth_bytes_per_hour, disk_capacity_hours_to_full, disk_capacity_validation_mae_bytes and disk_capacity_state by volume. Monitor collection failures even when a forecast is unavailable.

## Build on a connected staging host only

Use CPython 3.12 on matching Linux x86-64 and Docker for the container route.

```sh
bash scripts/pack-python.sh
bash scripts/build-image.sh
```

The first command produces the offline Python tar in dist/. The second stages wheels and the Python base image, builds with network disabled, starts the image with no network and verifies both services before saving dist/capacity-image.tar.gz and dist/image.sha256. To rebuild from the offline tar on an isolated Docker machine with the exact base image already loaded, use the extracted wheels and run `docker build --network=none --pull=false -t nareshkurumu/ai-linux-capacity-predictor:1.0.0 .`. Prefer importing the prebuilt image.

## Docker on an isolated server

Transfer the image and trusted checksum, then run in that directory. This example monitors a dedicated empty directory on the target filesystem. Create it first with suitable permissions. The container can see everything in that directory, so keep it empty. Avoid mounting the host root.

```sh
sha256sum -c image.sha256
docker load -i capacity-image.tar.gz
docker network create --internal capacity-private
docker run -d --name capacity --pull=never --network capacity-private \
  --read-only --tmpfs /tmp -v capacity-history:/data \
  --mount type=bind,src=/var/log/capacity-probe,dst=/probe,readonly \
  -e 'CAPACITY_PATHS={"logs":"/probe"}' \
  -p 127.0.0.1:8501:8501 -p 127.0.0.1:9108:9108 \
  nareshkurumu/ai-linux-capacity-predictor:1.0.0
docker exec capacity python health.py
```

Validate loopback publishing with your runtime and firewall. For a disconnected smoke test use --network none without published ports and run health.py via docker exec.

## Kubernetes

Import the image into the actual runtime on **each eligible node**. For containerd with the k8s.io namespace, use `gzip -dc capacity-image.tar.gz | sudo ctr -n k8s.io images import -` after checksum verification. Check the exact image tag. Docker load alone does not provision a separate containerd runtime.

```sh
kubectl apply -f k8s/capacity.yaml
kubectl rollout status deployment/capacity
kubectl port-forward service/capacity 8501:8501 9108:9108
```

The example uses one replica, a 1 GiB history PVC, a ClusterIP Service, imagePullPolicy Never and deny-all egress. Requires a default StorageClass or matching PV, an egress-policy enforcing CNI and compatible volume permissions. Restrict ingress using your namespace policy. By default it measures **the history PVC only**. To monitor another filesystem, mount an approved volume read-only at /probe and update CAPACITY_PATHS. Confirm the storage driver reports filesystem capacity. No node-wide host access is requested.

## Tests and GitHub

From the project root with dependencies installed and ports 8501 and 9108 free, run:

```sh
CHECK_OFFLINE=1 .venv/bin/python -m unittest discover -s tests -v
```

The integration test blocks non-loopback Python socket operations in service subprocesses. CI runs tests, validates manifests and Prometheus configuration, smoke tests the network-isolated container and uploads the image archive with its checksum. GitHub Actions runs on connected runners. There is no workflow deploying into the isolated environment.

To publish the **source ZIP** to an empty repository from a connected workstation, extract it, change into the project root and run:

```sh
git init -b main
git add .
git commit -m "Build offline Linux capacity predictor and monitoring stack"
git remote add origin https://github.com/nareshkurumu/ai-linux-capacity-predictor.git
git push -u origin main
```

Keep wheels, local observations and image archives out of Git. Review dependency versions and verify transferred software against internal policy before deployment.
