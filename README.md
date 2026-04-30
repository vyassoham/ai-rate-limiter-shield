# AI Rate Limiter + API Shield

![Security](https://img.shields.io/badge/Security-Strict-red.svg)
![Python](https://img.shields.io/badge/Python-3.10%2B-blue.svg)
![FastAPI](https://img.shields.io/badge/FastAPI-Production-green.svg)
![Redis](https://img.shields.io/badge/Redis-Storage-red.svg)

A complete production-style backend security tool that protects APIs from spam, bots, abuse, brute force, and high-frequency requests using **ONLY Python and Redis**.

This project avoids traditional databases (like PostgreSQL or MongoDB) and uses Redis data structures (Sorted Sets, Hashes, Lists, Strings, and Sets) for extreme high-performance state management.

## 🚀 Core Features

1. **Sliding Window Rate Limiter**: Highly accurate rate limiting using Redis Sorted Sets (`ZSET`).
2. **Per-IP Rate Limiting**: Global anonymous limits.
3. **Per-API Key Quotas**: Tiered limits (Free: 20/min, Pro: 100/min, Enterprise: 1000/min).
4. **Burst Protection**: Blocks sudden spikes in traffic (e.g., 20 requests in 5 seconds).
5. **Auto-Block System**: Automatically blocks abusive IPs for 10 minutes after repeated violations.
6. **Suspicious Behavior Detection**: Tracks anomalies like excessive 404 requests or brute force login attempts.
7. **Metrics Dashboard**: Gathers real-time statistics (total requests, endpoint hits, active keys).
8. **Security Audit Logging**: Maintains a capped Redis List of recent security events.

---

## 📸 Screenshots
*(Placeholder for UI/Dashboard screenshots)*
* [Demo Dashboard UI]
* [cURL Block Output]

---

## 🛠️ Project Structure

```
ai-rate-limiter/
│
├── app/
│   ├── main.py            # FastAPI app & endpoints
│   ├── redis_client.py    # Redis connection setup
│   ├── config.py          # Environment settings
│   ├── limiter.py         # Sliding window logic (ZSET)
│   ├── api_keys.py        # API key management (Hash, Set)
│   ├── shield.py          # Burst/Block protection logic
│   └── metrics.py         # Analytics & Logging (List, Hash)
│
├── tests/
│   ├── test_limiter.py    # Pytest for sliding window
│   └── test_api_keys.py   # Pytest for API keys
│
├── requirements.txt       # Dependencies
├── .env.example           # Environment variables
├── README.md              # Documentation
└── run.py                 # Uvicorn entry point
```

---

## 🐳 Quickstart with Docker (Recommended)

The easiest way to get the Rate Limiter + API Shield running is using Docker Compose. You don't need Python or Redis installed locally!

```bash
# Clone the repository (if applicable)
# git clone https://github.com/yourusername/ai-rate-limiter-shield.git
# cd ai-rate-limiter-shield

# Copy environment variables
cp .env.example .env

# Start the application and Redis in the background
docker-compose up -d --build
```
The server will now be available at `http://localhost:8000`.

---

## 📦 Setup & Installation (Local / Manual)

### 1. Start Redis
Make sure you have Redis running locally.
If your Redis is in `D:\redis`:
```powershell
cd D:\redis
.\redis-server.exe
```

### 2. Install Python Dependencies
```powershell
# Create virtual environment
python -m venv venv
.\venv\Scripts\Activate.ps1

# Install requirements
pip install -r requirements.txt
```

### 3. Environment Variables
Copy the example config:
```powershell
cp .env.example .env
```
*(Optionally change the `ADMIN_TOKEN` or Redis settings inside `.env`)*

### 4. Run the Server
```powershell
python run.py
```
The server will start at `http://localhost:8000`.

---

## ⚙️ Configuration

All security thresholds are fully customizable via the `.env` file without changing any Python code:

| Variable | Default | Description |
|---|---|---|
| `GLOBAL_RATE_LIMIT` | `10` | Default requests allowed globally |
| `GLOBAL_RATE_WINDOW` | `60` | Time window in seconds for the global limit |
| `BURST_LIMIT` | `20` | Max requests allowed in a tiny window to detect bursts |
| `BURST_WINDOW` | `5` | Time window in seconds for burst detection |
| `VIOLATION_LIMIT` | `3` | Number of rate limit strikes before an IP is blocked |
| `BLOCK_DURATION` | `600` | How long an abusive IP stays blocked (in seconds) |

---

## 🧪 Testing with cURL

### 1. Test Public Rate Limiting
Hit the public endpoint quickly multiple times. It allows 10 requests per minute.
```powershell
for ($i=1; $i -le 12; $i++) { curl http://localhost:8000/public }
```
*Expected: The 11th request will return a `429 Too Many Requests`.*

### 2. Generate an API Key (Admin)
```powershell
curl -X POST http://localhost:8000/generate-key `
  -H "x-admin-token: super-secret-admin-token-123" `
  -H "Content-Type: application/json" `
  -d '{"owner": "Alice", "plan": "pro"}'
```
*Expected: Returns a JSON with `"api_key": "sk_..."`*

### 3. Access Protected Endpoint
```powershell
curl http://localhost:8000/protected -H "X-API-Key: sk_YOUR_KEY_HERE"
```

### 4. Trigger Burst Protection & Auto-Block
Send requests incredibly fast (more than 20 in 5 seconds).
*Expected: Returns `403 Forbidden` and you will be blocked for 10 minutes.*

### 5. Check Admin Stats
```powershell
curl http://localhost:8000/admin/stats -H "x-admin-token: super-secret-admin-token-123"
```

---

## 🔍 How Redis Data Types Are Used

- **Strings (`SETEX`, `INCR`)**: Simple counters like `metrics:total_requests` and `violations:ip:<ip>`. `SETEX` is used for auto-expiring blocks (`blocked:ip:<ip>`).
- **Sorted Sets (`ZADD`, `ZREMRANGEBYSCORE`, `ZCARD`)**: Used heavily in `rate_limit:ip:<ip>` for the Sliding Window algorithm. Timestamps act as scores, letting us cleanly drop old requests out of the window.
- **Hashes (`HSET`, `HGETALL`, `HINCRBY`)**: Stores structured metadata for API keys (`apikey:<key>`) and fast-lookup endpoint analytics (`metrics:endpoints`).
- **Sets (`SADD`, `SREM`, `SISMEMBER`)**: Maintains a unique collection of all active API keys (`apikeys:active`).
- **Lists (`LPUSH`, `LTRIM`)**: Stores chronological security audit logs. `LTRIM` ensures the list never exceeds 1000 items, preventing memory bloat.

---

## 🛡️ Verifying Data with Redis CLI

Open `redis-cli` and run:

```bash
# Check all keys
KEYS *

# See active API keys
SMEMBERS apikeys:active

# Inspect an API Key's Hash data
HGETALL apikey:sk_...

# View the last 5 security logs
LRANGE security:logs 0 5

# Check if your IP is blocked
GET blocked:ip:127.0.0.1
```

---

## ⚠️ Security Notes & Limitations
- **Trusting Client IP**: Currently `request.client.host` is used. If deployed behind a proxy/load balancer (like Nginx), you MUST configure FastAPI `TrustedHostMiddleware` or extract the real IP from the `X-Forwarded-For` header.
- **Single Node Redis**: This logic is not atomic without LUA scripts. In a heavily distributed environment with high concurrency, you should wrap the sliding window `ZADD/ZREMRANGEBYSCORE/ZCARD` logic into a Redis Lua script to prevent race conditions.

---

## 🔮 Future Improvements
- **Redis Lua Scripts**: Implement atomic transactions for rate limit evaluation.
- **Redis Cluster Support**: Adapt keys with hash tags (`{ip}`) to support Redis clusters.
- **Web UI**: Build a React dashboard to visualize the `/admin/stats` data.
- **Geo-Blocking**: Integrate IP geolocation and block specific high-risk countries.

---

*Built with ♥ using Python & Redis.*
