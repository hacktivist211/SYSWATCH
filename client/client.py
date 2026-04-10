import socket
import ssl
import json
import time
import hmac
import hashlib
import logging
import os
import platform
import uuid
import sys

try:
    import psutil
except ImportError:
    print("psutil not installed. Run: pip install psutil")
    sys.exit(1)

SERVER_HOST    = os.environ.get("MONITOR_SERVER",   "192.168.1.100")
SERVER_PORT    = int(os.environ.get("MONITOR_PORT", "8080"))
INTERVAL       = int(os.environ.get("MONITOR_INTERVAL", "10"))
SHARED_SECRET  = os.environ.get("MONITOR_SECRET",  "cn_project_secret_2025")
CLIENT_ID      = os.environ.get("CLIENT_ID", str(uuid.uuid4())[:8] + "-" + platform.node())
SSL_ENABLED    = True

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler("client.log"),
        logging.StreamHandler()
    ]
)
log = logging.getLogger(__name__)


def collect_metrics():
    cpu  = psutil.cpu_percent(interval=1)
    mem  = psutil.virtual_memory()
    disk = psutil.disk_usage("/")
    net  = psutil.net_io_counters()
    try:
        load1, load5, load15 = os.getloadavg()
    except (AttributeError, OSError):
        load1 = load5 = load15 = 0.0
    return {
        "client_id":       CLIENT_ID,
        "hostname":        platform.node(),
        "os":              platform.system() + " " + platform.release(),
        "timestamp":       time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()),
        "cpu_percent":     round(cpu, 2),
        "mem_percent":     round(mem.percent, 2),
        "mem_used_mb":     round(mem.used / (1024 * 1024), 1),
        "mem_total_mb":    round(mem.total / (1024 * 1024), 1),
        "disk_percent":    round(disk.percent, 2),
        "disk_used_gb":    round(disk.used / (1024 ** 3), 2),
        "disk_total_gb":   round(disk.total / (1024 ** 3), 2),
        "net_bytes_sent":  net.bytes_sent,
        "net_bytes_recv":  net.bytes_recv,
        "net_packets_sent": net.packets_sent,
        "net_packets_recv": net.packets_recv,
        "load_avg_1":      round(load1, 3),
        "load_avg_5":      round(load5, 3),
        "load_avg_15":     round(load15, 3),
    }


def sign(data_bytes):
    return hmac.new(
        SHARED_SECRET.encode("utf-8"),
        data_bytes,
        hashlib.sha256
    ).hexdigest()


def recv_line(sock, buf):
    while "\n" not in buf:
        chunk = sock.recv(4096).decode("utf-8")
        if not chunk:
            raise ConnectionError("Server closed connection")
        buf += chunk
    line, buf = buf.split("\n", 1)
    return line.strip(), buf


def connect_with_retry():
    backoff = 2
    while True:
        try:
            log.info(f"Connecting to {SERVER_HOST}:{SERVER_PORT}")
            raw = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            raw.settimeout(10)
            if SSL_ENABLED:
                ctx = ssl.create_default_context()
                ctx.check_hostname = False
                ctx.verify_mode = ssl.CERT_NONE
                s = ctx.wrap_socket(raw, server_hostname=SERVER_HOST)
            else:
                s = raw
            s.connect((SERVER_HOST, SERVER_PORT))
            s.settimeout(None)

            buf = ""
            line, buf = recv_line(s, buf)
            msg = json.loads(line)
            challenge = msg["challenge"]
            log.info(f"Received challenge: {challenge}")

            response_sig = sign(challenge.encode("utf-8"))
            s.sendall((json.dumps({"hmac": response_sig}) + "\n").encode("utf-8"))

            line, buf = recv_line(s, buf)
            auth_resp = json.loads(line)
            if auth_resp.get("auth") != "ok":
                log.error("Authentication FAILED -- wrong shared secret")
                s.close()
                sys.exit(1)

            log.info(f"Authenticated. Client ID: {CLIENT_ID}")
            backoff = 2
            return s, buf

        except (ConnectionRefusedError, OSError, ssl.SSLError) as e:
            log.warning(f"Connection failed: {e}. Retrying in {backoff}s")
            time.sleep(backoff)
            backoff = min(backoff * 2, 60)


def run():
    log.info(f"Agent starting | Server: {SERVER_HOST}:{SERVER_PORT} | Interval: {INTERVAL}s")
    log.info(f"SSL: {'ENABLED' if SSL_ENABLED else 'DISABLED'} | HMAC auth: ENABLED")
    sock = None
    buf  = ""

    while True:
        try:
            if sock is None:
                sock, buf = connect_with_retry()

            metrics = collect_metrics()
            payload = json.dumps(metrics) + "\n"
            sock.sendall(payload.encode("utf-8"))

            sock.settimeout(5)
            try:
                line, buf = recv_line(sock, buf)
                wrapper = json.loads(line)
                payload_str = wrapper.get("payload", "{}")
                server_sig  = wrapper.get("hmac", "")
                if not hmac.compare_digest(sign(payload_str.encode("utf-8")), server_sig):
                    log.warning("Server response HMAC mismatch -- possible tampering")
                else:
                    resp   = json.loads(payload_str)
                    alerts = resp.get("alerts", [])
                    for a in alerts:
                        log.warning(f"ALERT: {a}")
                    if not alerts:
                        log.info(
                            f"Sent | CPU:{metrics['cpu_percent']}% "
                            f"MEM:{metrics['mem_percent']}% "
                            f"DISK:{metrics['disk_percent']}%"
                        )
            except socket.timeout:
                pass
            sock.settimeout(None)
            time.sleep(INTERVAL)

        except (BrokenPipeError, ConnectionResetError, OSError, ConnectionError) as e:
            log.warning(f"Connection lost: {e}. Reconnecting...")
            if sock:
                try:
                    sock.close()
                except Exception:
                    pass
            sock = None
            buf  = ""
            time.sleep(2)

        except KeyboardInterrupt:
            log.info("Agent stopped.")
            if sock:
                sock.close()
            break

        except Exception as e:
            log.error(f"Unexpected error: {e}")
            if sock:
                try:
                    sock.close()
                except Exception:
                    pass
            sock = None
            buf  = ""
            time.sleep(5)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        SERVER_HOST = sys.argv[1]
    if len(sys.argv) > 2:
        SERVER_PORT = int(sys.argv[2])
    run()
