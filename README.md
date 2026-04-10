# SYSWATCH
### Remote System Health Monitoring Service
**CN Mini Project | PES University | UE24CS341A**

---

## Team

| Name | SRN | Role |
|---|---|---|
| Huma | PES2UG24AM066 | Dashboard & Data Layer |
| Niraj Kumar | PES2UG24AM046 | Server Core, SSL & Security |
| Dhruv Jagadeesh | PES2UG24AM053 | Client Agent & Protocol Design |

---

## What it does

Monitors CPU, memory, disk, and network metrics from multiple remote Linux/macOS/Windows machines in real time over a TCP connection. A central server collects metrics from all connected clients, stores them in SQLite, checks thresholds, and serves a live web dashboard.

---

## Architecture

```
Client Laptop 1 ──┐
Client Laptop 2 ──┼──► TCP:8080 (TLS) ──► Server ──► SQLite ──► Flask:5000 ──► Browser
Client Laptop N ──┘                         │
                                            └──► Threshold Alerts
```

- Transport: TCP with TLS 1.2/1.3 (ssl module, self-signed cert)
- Auth: HMAC-SHA256 challenge-response on every connection
- Framing: newline-delimited JSON over TCP byte stream
- Storage: SQLite (metrics + alerts tables)
- Dashboard: Flask REST API + Chart.js polling every 5s

---

## Project Structure

```
health-monitor/
    run_server.py               # Launcher: starts server + dashboard
    requirements.txt
    server/
        server.py               # TCP server, SSL, HMAC auth, DoS defense, throughput logging
        server.crt              # Self-signed TLS certificate (RSA-2048)
        server.key              # Private key
        metrics.db              # SQLite database (created at runtime)
        server.log              # Server log (created at runtime)
    client/
        client.py               # Metric agent: SSL + HMAC + RTT measurement
        dos_sim.py              # DoS simulator (4 attack modes)
    dashboard/
        app.py                  # Flask REST API
        templates/
            index.html          # Live dashboard (Chart.js, monospace flat UI)
```

---

## Setup

### Requirements

```bash
pip install flask psutil
```

Python 3.10+ required.

---

### Running the Server (your laptop)

```bash
python run_server.py
```

Output:

```
LAN IP     : 192.168.x.x
TCP Server : 192.168.x.x:8080
Dashboard  : http://192.168.x.x:5000

On each client laptop run:
    python client.py 192.168.x.x
```

Open `http://192.168.x.x:5000` in a browser.

---

### Running a Client (each monitored laptop)

Copy `client/client.py` to the target machine.

```bash
pip install psutil
python client.py <SERVER_IP>
```

Example:

```bash
python client.py 192.168.137.152
```

The client will:
1. Connect to the server over TLS
2. Complete HMAC challenge-response authentication
3. Send CPU/memory/disk/network metrics every 10 seconds
4. Auto-reconnect with exponential backoff if the connection drops
5. Log round-trip time and server processing latency on every send

---

### Environment Variables (optional)

| Variable | Default | Description |
|---|---|---|
| `MONITOR_SERVER` | `192.168.1.100` | Server IP |
| `MONITOR_PORT` | `8080` | Server TCP port |
| `MONITOR_INTERVAL` | `10` | Seconds between sends |
| `MONITOR_SECRET` | `cn_project_secret_2025` | Shared HMAC secret |
| `CLIENT_ID` | auto (uuid + hostname) | Unique client identifier |

Both server and client must use the same `MONITOR_SECRET`.

---

## DoS Simulation

```bash
cd client/

# Message flood (50 threads, 30 seconds)
python dos_sim.py <SERVER_IP> 8080 --mode message_flood --threads 50 --duration 30

# Connection flood
python dos_sim.py <SERVER_IP> 8080 --mode connection_flood --threads 30 --duration 20

# Slowloris (hold connections open with partial data)
python dos_sim.py <SERVER_IP> 8080 --mode slowloris --threads 20 --duration 30

# Large payload
python dos_sim.py <SERVER_IP> 8080 --mode large_payload --threads 10 --duration 20
```

### Demo sequence

1. Start server normally (`python run_server.py`)
2. Connect 2 legitimate clients
3. Restart server with defenses off: `python server/server.py --no-defense --no-ssl`
4. Run flood -- server log fills, dashboard becomes unresponsive
5. Restart server normally -- defenses block the flood, legitimate clients unaffected

---

## DoS Defense Layer

| Defense | Value | Blocks |
|---|---|---|
| Per-IP connection limit | 10 concurrent | Connection flood |
| Global connection cap | 50 total | Distributed flood |
| Message rate limiter | 10 msg/sec/IP | Message flood |
| Payload size cap | 64KB per message | Large payload |
| Socket timeout | 30s auth, 60s data | Slowloris |
| SSL rejection | on accept() | Plain TCP flood |
| HMAC auth failure | terminates immediately | Rogue clients |

---

## Performance Metrics

Logged automatically. In the server terminal every 5 seconds:

```
[THROUGHPUT] 0.2 msg/s | active_clients=2 | dos_blocked_total=0
```

In the client terminal on every send:

```
CPU:12.3% MEM:61.2% DISK:10.3% | RTT:4.2ms proc:1.1ms net:3.1ms
```

- **RTT**: client-measured round-trip time (sendall to response received)
- **proc_ms**: server-measured processing time (SQLite write + threshold check)
- **net_ms**: RTT minus proc_ms -- pure network latency

---

## Alert Thresholds

Configured at the top of `server/server.py`:

```python
CPU_THRESHOLD  = 80.0   # percent
MEM_THRESHOLD  = 85.0   # percent
DISK_THRESHOLD = 90.0   # percent
```

Alerts are written to the `alerts` table in SQLite and displayed on the dashboard.

---

## CN Concepts Demonstrated

| Concept | Where |
|---|---|
| TCP socket lifecycle (bind, listen, accept, connect, send, recv) | server.py, client.py |
| TCP byte stream framing problem + newline delimiter solution | handle_client() buffer loop |
| Multi-threaded concurrent connection handling | threading.Thread per client |
| TLS 1.2/1.3 over raw TCP | ssl.SSLContext, wrap_socket |
| HMAC-SHA256 challenge-response authentication | handle_client() auth block |
| Application-layer protocol design (JSON over TCP) | payload structure |
| HTTP as application-layer protocol | Flask dashboard |
| DoS attack vectors and application-layer defenses | DoS defense layer |
| Throughput, latency, RTT measurement | server log, client log |
| Client-server architecture | entire system |

---

## Syllabus Alignment (UE24CS341A)

- Unit 1: TCP/IP layering, delay/throughput, network edge
- Unit 2: Socket programming with TCP, HTTP, client-server architecture, multiplexing/demultiplexing
- Unit 3: TCP connection lifecycle, reliable data transfer

---

## Notes

- `server.crt` and `server.key` are self-signed (RSA-2048, 365-day validity). Client uses `CERT_NONE` mode -- connection is encrypted but cert is not CA-verified. Acceptable for LAN demo; production deployment requires a CA-signed certificate.
- `dos_sim.py` sends plain TCP without SSL/HMAC -- with SSL enabled, floods are rejected at the TLS layer before reaching application code.
- Dashboard polls SQLite directly -- no WebSocket, no shared memory between server process and Flask process.
