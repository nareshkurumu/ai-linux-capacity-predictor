import http.client


def get(port, path):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        conn.request("GET", path)
        resp = conn.getresponse()
        if resp.status != 200:
            raise RuntimeError(f"{path}: {resp.status}")
        return resp.read()
    finally:
        conn.close()


if __name__ == "__main__":
    get(8501, "/_stcore/health")
    get(9108, "/healthz")
    if b"disk_capacity_available_bytes{" not in get(9108, "/metrics"):
        raise RuntimeError("No volume data")
