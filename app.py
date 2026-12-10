from flask import Flask, request, jsonify, Response
import asyncio
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
from google.protobuf.json_format import MessageToJson
import binascii, aiohttp, requests, json
import like_pb2, like_count_pb2, uid_generator_pb2
import time, random, os, jwt, threading
from collections import defaultdict
from datetime import datetime, timezone, timedelta
import urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# ===== CREDITS =====
CHANNEL = "@ECHOSTRICX"
CREDIT  = "@SABBIR_ZAYAN"
GROUP   = "@ECHO_STRICX_CHAT"

# ===== API KEY =====
LIKE_API_KEY = "KHUSHBU"

TOKEN_CACHE = {}
app = Flask(__name__)

app.config["JSONIFY_PRETTYPRINT_REGULAR"] = True
app.config["JSON_SORT_KEYS"] = False
try:
    app.json.ensure_ascii = False
    app.json.sort_keys = False
except Exception:
    pass

CLIENT_URL = "https://clientbp.ppmainecoonghj.com"
URLS = {"BD": CLIENT_URL}
TOKEN_FILES = {"BD": "tokenBD.json"}
ACCOUNT_FILES = {"BD": "accountBD.txt"}

JWT_API = "https://es-jwt-token.vercel.app/token"
UA = "UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)"
XGA_SV = "1789556611"
UNITY_V = "2018.4.12f1"
REL_V = "OB55"

JWT_CONCURRENCY     = 50
LIKE_CONCURRENCY    = 50
JWT_TIMEOUT         = 30

CHECK_INTERVAL_MIN  = 30
TOKEN_MIN_VALIDITY  = 1800

# ===================================================================
#  AUTO-DELETE SYSTEM (NEW)
# ===================================================================

# Track dead accounts per server so we don't delete mid-run
DEAD_ACCOUNT_LOG = defaultdict(set)   # server -> set of dead uids
DEAD_LOCK = threading.Lock()


def remove_dead_accounts(server, dead_uids, reason=""):
   
    if not dead_uids:
        return 0

    fname = ACCOUNT_FILES.get(server)
    if not fname or not os.path.exists(fname):
        return 0

    dead_set = set(str(u) for u in dead_uids)

    # Read all lines, keep only non-dead ones
    kept_lines = []
    removed_count = 0
    try:
        with open(fname, "r", encoding="utf-8") as f:
            for line in f:
                raw = line.rstrip("\n")
                stripped = raw.strip()

                # Keep comments / blanks untouched
                if not stripped or stripped.startswith("#"):
                    kept_lines.append(raw)
                    continue

                if ":" in stripped:
                    uid = stripped.split(":", 1)[0].strip()
                    if uid in dead_set:
                        removed_count += 1
                        continue
                kept_lines.append(raw)
    except Exception as e:
        print(f"⚠️ FAILED TO READ {fname} FOR CLEANUP : {e}")
        return 0

    # Rewrite file atomically
    try:
        tmp = fname + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            for l in kept_lines:
                f.write(l + "\n")
        os.replace(tmp, fname)
    except Exception as e:
        print(f"⚠️ FAILED TO REWRITE {fname} : {e}")
        return 0

    # Purge from cache + dead log
    with DEAD_LOCK:
        for uid in dead_set:
            TOKEN_CACHE.pop(uid, None)
            DEAD_ACCOUNT_LOG[server].add(uid)

    # Also purge from token file
    purge_tokens_for_server(server, dead_set)

    print(f"🗑️ [{server}] REMOVED {removed_count} DEAD ACCOUNTS FROM {fname} ({reason})")
    return removed_count


def purge_tokens_for_server(server, dead_uids):
    """Remove dead UIDs from the saved token JSON file too."""
    fname = TOKEN_FILES.get(server)
    if not fname or not os.path.exists(fname):
        return
    try:
        with open(fname, "r", encoding="utf-8") as f:
            data = json.load(f)
        tokens = data.get("tokens") or {}
        before = len(tokens)
        for uid in dead_uids:
            tokens.pop(str(uid), None)
        data["tokens"] = tokens
        data["total"] = len(tokens)
        data["updated_at"] = datetime.now(timezone.utc).isoformat()
        with open(fname, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        removed = before - len(tokens)
        if removed:
            print(f"🧹 [{server}] PURGED {removed} DEAD TOKENS FROM {fname}")
    except Exception as e:
        print(f"⚠️ FAILED TO PURGE TOKENS : {e}")


# ===================================================================
#  Existing helpers
# ===================================================================

def is_placeholder(u, p):
    bad = {"uid", "password", "user", "pass", "your_uid", "your_password"}
    return u.lower() in bad or p.lower() in bad


def load_file(fn):
    accs = []
    seen = set()
    if not os.path.exists(fn):
        return accs
    try:
        with open(fn) as f:
            for l in f:
                l = l.strip()
                if not l or l.startswith('#'):
                    continue
                if ':' in l:
                    u, p = l.split(':', 1)
                    u, p = u.strip(), p.strip()
                    if not u or not p or is_placeholder(u, p):
                        continue
                    if u not in seen:
                        seen.add(u)
                        accs.append({"uid": u, "password": p})
    except Exception:
        pass
    return accs


def load_accounts(s):
    fn = ACCOUNT_FILES.get("BD", "accountBD.txt")
    a = load_file(fn)
    if a:
        print(f"LOADED {len(a)} ACCOUNTS FROM {fn}")
    return a


def load_accounts_by_file():
    result = {}
    for srv, fn in ACCOUNT_FILES.items():
        a = load_file(fn)
        if a:
            result[srv] = a
    return result


def save_tokens_for_server(server, uids):
    fname = TOKEN_FILES.get(server)
    if not fname:
        return False
    try:
        tokens = {}
        for uid in uids:
            c = TOKEN_CACHE.get(uid)
            if not c:
                continue
            tokens[uid] = {
                "token": c.get("token"),
                "expires_at": c["expires_at"].isoformat() if isinstance(c.get("expires_at"), datetime) else str(c.get("expires_at")),
                "login_url": c.get("login_url"),
                "region": c.get("region"),
                "fetched_at": c.get("fetched_at"),
            }
        data = {
            "server": server,
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "total": len(tokens),
            "tokens": tokens,
        }
        with open(fname, "w") as f:
            json.dump(data, f, indent=2)
        print(f"💾 SAVED {len(tokens)} TOKENS → {fname}")
        return True
    except Exception as e:
        print(f"⚠️ FAILED TO SAVE {fname} : {e}")
        return False


def load_tokens_from_file(server):
    fname = TOKEN_FILES.get(server)
    if not fname or not os.path.exists(fname):
        return 0
    try:
        with open(fname) as f:
            data = json.load(f)
        now = datetime.now(timezone.utc)
        loaded = 0
        skipped = 0
        for uid, c in (data.get("tokens") or {}).items():
            try:
                exp = datetime.fromisoformat(c["expires_at"])
                if (exp - now).total_seconds() > TOKEN_MIN_VALIDITY:
                    TOKEN_CACHE[uid] = {
                        "token": c["token"],
                        "expires_at": exp,
                        "login_url": c.get("login_url"),
                        "region": c.get("region"),
                        "fetched_at": c.get("fetched_at", time.time()),
                    }
                    loaded += 1
                else:
                    skipped += 1
            except Exception:
                continue
        print(f"📂 LOADED {loaded} TOKENS FROM {fname} (SKIPPED {skipped} EXPIRED)")
        return loaded
    except Exception as e:
        print(f"⚠️ FAILED TO LOAD {fname} : {e}")
        return 0


def load_all_tokens_from_files():
    total = 0
    for srv in TOKEN_FILES.keys():
        total += load_tokens_from_file(srv)
    return total


async def fetch_raw(session, uid, pwd):
    try:
        url = f"{JWT_API}?uid={uid}&password={pwd}"
        async with session.get(url, timeout=JWT_TIMEOUT) as r:
            if r.status != 200:
                return None
            d = await r.json()
            if not isinstance(d, dict) or not d.get("status", False):
                return None
            return d
    except Exception:
        return None


def token_is_valid(uid):
    c = TOKEN_CACHE.get(uid)
    if not c:
        return False
    try:
        remaining = (c["expires_at"] - datetime.now(timezone.utc)).total_seconds()
        return remaining > TOKEN_MIN_VALIDITY
    except Exception:
        return False


def token_time_left(uid):
    c = TOKEN_CACHE.get(uid)
    if not c:
        return -1
    try:
        return (c["expires_at"] - datetime.now(timezone.utc)).total_seconds()
    except Exception:
        return -1


REGION_LOGIN_URL = {"BD": "https://clientbp.ppmainecoonghj.com"}


async def get_valid_token(session, uid, pwd, force=False):
    if not force and token_is_valid(uid):
        return TOKEN_CACHE[uid]["token"]

    d = await fetch_raw(session, uid, pwd)
    if not d:
        return None

    t = d.get("jwtToken") or d.get("Jwt_Token") or d.get("jwt_token") or d.get("token")
    if not t or t == "N/A":
        return None

    try:
        p = jwt.decode(t, options={"verify_signature": False})
        exp = datetime.fromtimestamp(p["exp"], tz=timezone.utc)
        region = p.get("noti_region") or p.get("lock_region") or d.get("region")
    except Exception:
        exp = datetime.now(timezone.utc) + timedelta(hours=8)
        region = d.get("region")

    login_url = d.get("Login_url")
    if not login_url and region:
        login_url = REGION_LOGIN_URL.get(str(region).upper())

    TOKEN_CACHE[uid] = {
        "token": t,
        "expires_at": exp,
        "login_url": login_url,
        "region": region,
        "fetched_at": time.time(),
    }
    return t


def encrypt_msg(pt):
    c = AES.new(b'Yg&tc%DEuh6%Zc^8', AES.MODE_CBC, b'6oyZDr22E3ychjM%')
    return binascii.hexlify(c.encrypt(pad(pt, AES.block_size))).decode()


def make_pb(uid, region):
    m = like_pb2.like()
    m.uid = int(uid)
    m.region = region
    return m.SerializeToString()


async def send_like(session, enc_uid, token, url):
    try:
        h = {
            'User-Agent': UA, 'Accept': "*/*", 'Accept-Encoding': "deflate, gzip",
            'X-GA-SV': XGA_SV, 'Authorization': f"Bearer {token}", 'X-GA': "v1 1",
            'ReleaseVersion': REL_V, 'Content-Type': "application/x-www-form-urlencoded",
            'X-Unity-Version': UNITY_V
        }
        async with session.post(url, data=bytes.fromhex(enc_uid), headers=h, timeout=10) as r:
            return r.status
    except Exception:
        return 500


def region_of(login_url, region_field):
    if region_field:
        r = str(region_field).upper()
        if r in URLS:
            return r
    if not login_url:
        return None
    l = login_url.lower()
    if "clientbp" in l or "client.bd" in l:
        return "BD"
    return None


def region_matches(acc_region, target):
    if not acc_region:
        return True
    if target == "BD":
        return acc_region == "BD"
    return True


# ===================================================================
#  PREWARM (now auto-deletes failures)
# ===================================================================

async def prewarm_tokens(accs, server=None, force=False, auto_delete=True):
    need_fetch = []
    already_valid = []
    for a in accs:
        if not force and token_is_valid(a['uid']):
            already_valid.append(a)
        else:
            need_fetch.append(a)

    tag = server or "BD"
    print(f"🔎 PREWARM [{tag}]: {len(already_valid)} CACHED VALID, {len(need_fetch)} NEED FETCH")

    valid_fetched = []
    dead_uids = []

    if need_fetch:
        sem = asyncio.Semaphore(JWT_CONCURRENCY)
        connector = aiohttp.TCPConnector(limit=JWT_CONCURRENCY * 2, force_close=False)
        timeout = aiohttp.ClientTimeout(total=JWT_TIMEOUT)
        async with aiohttp.ClientSession(connector=connector, timeout=timeout) as session:
            async def one(a):
                async with sem:
                    t = await get_valid_token(session, a['uid'], a['password'], force=force)
                    if not t:
                        return ("dead", a['uid'])
                    return ("ok", a)
            results = await asyncio.gather(*[one(a) for a in need_fetch], return_exceptions=True)

        for r in results:
            if isinstance(r, tuple):
                kind, payload = r
                if kind == "ok":
                    valid_fetched.append(payload)
                elif kind == "dead":
                    dead_uids.append(payload)
            elif isinstance(r, Exception):
                # exception during fetch → treat as dead
                pass

    # AUTO-DELETE DEAD ACCOUNTS
    if auto_delete and dead_uids:
        srv = server or "BD"
        remove_dead_accounts(srv, dead_uids, reason=f"PREWARM FAIL ({len(dead_uids)})")

    combined = already_valid + valid_fetched

    if server is not None:
        filtered = []
        for a in combined:
            c = TOKEN_CACHE.get(a['uid']) or {}
            if region_matches(region_of(c.get("login_url"), c.get("region")), server):
                filtered.append(a)
        combined = filtered

    print(f"✅ PREWARM [{tag}]: {len(combined)}/{len(accs)} VALID")
    return combined


# ===================================================================
#  BROADCAST LIKES
# ===================================================================

async def broadcast_likes(target, server, url, valid_accs):
    pb = make_pb(target, server)
    enc_uid = encrypt_msg(pb)
    done = liked_cache.get(target, set())
    fresh = [a for a in valid_accs if a['uid'] not in done]
    if not fresh:
        return {"success": 0, "failed": 0}
    random.shuffle(fresh)
    sem = asyncio.Semaphore(LIKE_CONCURRENCY)
    connector = aiohttp.TCPConnector(limit=LIKE_CONCURRENCY * 2, force_close=False)
    timeout = aiohttp.ClientTimeout(total=15)
    async with aiohttp.ClientSession(connector=connector, timeout=timeout) as session:
        async def one(a):
            async with sem:
                c = TOKEN_CACHE.get(a['uid']) or {}
                ep = f"{c['login_url'].rstrip('/')}/LikeProfile" if c.get("login_url") else url
                tok = c.get("token")
                if not tok:
                    return 500
                st = await send_like(session, enc_uid, tok, ep)
                if st == 200:
                    liked_cache[target].add(a['uid'])
                return st
        results = await asyncio.gather(*[one(a) for a in fresh], return_exceptions=True)
    ok = sum(1 for r in results if r == 200)
    return {"success": ok, "failed": len(results) - ok}


liked_cache = defaultdict(set)


def enc(uid):
    m = uid_generator_pb2.uid_generator()
    fs = list(m.DESCRIPTOR.fields)
    setattr(m, fs[0].name, int(uid))
    if len(fs) > 1:
        setattr(m, fs[1].name, 1)
    return encrypt_msg(m.SerializeToString())


def decode(b):
    try:
        i = like_count_pb2.Info()
        i.ParseFromString(b)
        return i
    except Exception:
        return None


def get_info(enc_uid, server, token):
    url = URLS.get(server, URLS["BD"])
    h = {
        'User-Agent': UA, 'Accept': "*/*", 'Accept-Encoding': "deflate, gzip",
        'X-GA-SV': XGA_SV, 'Authorization': f"Bearer {token}", 'X-GA': "v1 1",
        'ReleaseVersion': REL_V, 'Content-Type': "application/x-www-form-urlencoded",
        'X-Unity-Version': UNITY_V
    }
    try:
        r = requests.post(f"{url}/GetPlayerPersonalShow", data=bytes.fromhex(enc_uid), headers=h, verify=False, timeout=10)
        return decode(r.content)
    except Exception:
        return None


# ===================================================================
#  REFRESH + SCHEDULER
# ===================================================================

def refresh_expired_tokens():
    grouped = load_accounts_by_file()
    if not grouped:
        print("⚠️ NO ACCOUNT FILES FOUND")
        return 0

    total_refreshed = 0
    for srv, accs in grouped.items():
        expired = [a for a in accs if not token_is_valid(a['uid'])]
        if not expired:
            print(f"✅ {srv} : ALL {len(accs)} TOKENS VALID — SKIP")
            continue

        truly_expired = [a for a in expired if token_time_left(a['uid']) <= 0]
        near_expiry   = [a for a in expired if 0 < token_time_left(a['uid']) <= TOKEN_MIN_VALIDITY]
        print(f"🔄 {srv} : {len(truly_expired)} EXPIRED, {len(near_expiry)} EXPIRING SOON — REFRESHING {len(expired)}")

        t0 = time.time()
        valid = asyncio.run(prewarm_tokens(expired, server=None, force=False, auto_delete=True))
        dt = round(time.time() - t0, 2)
        print(f"✅ {srv} REFRESHED — {len(valid)}/{len(expired)} VALID IN {dt}S")

        # reload accounts (dead ones already removed)
        accs_now = load_accounts(srv)
        uids = [a['uid'] for a in accs_now if a['uid'] in TOKEN_CACHE]
        save_tokens_for_server(srv, uids)
        total_refreshed += len(valid)
    return total_refreshed


def scheduler_loop():
    loaded = load_all_tokens_from_files()
    print(f"📂 TOTAL LOADED FROM FILES : {loaded}")

    if loaded == 0:
        print("⚠️ NO CACHED TOKENS — INITIAL FETCH NEEDED")
        try:
            refresh_expired_tokens()
        except Exception as e:
            print(f"⚠️ INITIAL FETCH FAILED : {e}")

    while True:
        time.sleep(CHECK_INTERVAL_MIN * 60)
        try:
            print(f"⏰ {CHECK_INTERVAL_MIN}MIN CHECK — SCANNING FOR EXPIRED TOKENS...")
            refresh_expired_tokens()
        except Exception as e:
            print(f"⚠️ SCHEDULED CHECK FAILED : {e}")


# ===================================================================
#  RESPONSE HELPERS
# ===================================================================

def pretty(obj, status=200):
    text = json.dumps(
        obj,
        indent=4,
        ensure_ascii=False,
        sort_keys=False,
        separators=(",", ": ")
    )
    text = text.replace("\\/", "/")
    return Response(text, status=status, mimetype="application/json")


def resp_success(uid, nickname, region, given, after, before, tokens_used):
    return pretty({
        "status": True,
        "message": "LIKE SEND SUCCESSFUL",
        "UID": uid,
        "PlayerNickname": nickname,
        "region": region,
        "LikesGivenByAPI": given,
        "LikesafterCommand": after,
        "LikesbeforeCommand": before,
    }, 200)


def resp_failed(uid, nickname, region, tokens_used):
    return pretty({
        "status": False,
        "message": "LIKE SEND FAILED",
        "UID": uid,
        "PlayerNickname": nickname,
        "region": region,
    }, 200)


def resp_error(message, status=200):
    return pretty({
        "status": False,
        "message": message,
    }, status)


# ===================================================================
#  HEALTH CHECK (now with auto-delete)
# ===================================================================

async def health_check_all():
    """Force-validate every account. Dead ones are auto-removed."""
    accs = load_accounts("BD")
    total = len(accs)
    if total == 0:
        return {"total": 0, "active": 0, "dead": 0, "removed": 0}

    active = 0
    dead_uids = []

    sem = asyncio.Semaphore(JWT_CONCURRENCY)
    connector = aiohttp.TCPConnector(limit=JWT_CONCURRENCY * 2, force_close=False)
    timeout = aiohttp.ClientTimeout(total=JWT_TIMEOUT)

    async with aiohttp.ClientSession(connector=connector, timeout=timeout) as session:
        async def one(a):
            async with sem:
                t = await get_valid_token(session, a['uid'], a['password'], force=True)
                return (a['uid'], t is not None)

        results = await asyncio.gather(*[one(a) for a in accs], return_exceptions=True)

    for r in results:
        if isinstance(r, tuple):
            uid, ok = r
            if ok:
                active += 1
            else:
                dead_uids.append(uid)
        else:
            pass

    removed = remove_dead_accounts("BD", dead_uids, reason="health_check") if dead_uids else 0

    return {
        "total": total,
        "active": active,
        "dead": len(dead_uids),
        "removed": removed,
    }


# ===================================================================
#  ROUTES
# ===================================================================

@app.route('/es-like')
def like():
    key = request.args.get("key")
    if not key or key != LIKE_API_KEY:
        return resp_error("INVALID OR MISSING API KEY", 401)

    uid = request.args.get("uid")
    server = request.args.get("server_name", "BD").upper()

    if not uid:
        return resp_error("UID REQUIRED", 400)

    if server != "BD":
        return resp_error("INVALID SERVER. ONLY 'BD' IS SUPPORTED", 400)

    accs = load_accounts(server)
    if not accs:
        return resp_error(f"NO VALID {server} ACCOUNTS", 200)

    valid_accs = asyncio.run(prewarm_tokens(accs, server=server, force=False, auto_delete=True))
    if not valid_accs:
        return resp_error(f"NO VALID {server} ACCOUNTS", 200)

    tok = TOKEN_CACHE[valid_accs[0]['uid']]['token']
    enc_uid = enc(uid)

    b = get_info(enc_uid, server, tok)
    if b is None:
        return resp_error("INVALID UID OR SERVER MISMATCH", 200)

    try:
        bd = json.loads(MessageToJson(b))
        bl = int(bd['AccountInfo'].get('Likes', 0))
        pn = str(bd['AccountInfo'].get('PlayerNickname', ''))
        pid = int(bd['AccountInfo'].get('UID', uid))
    except Exception:
        return resp_error("INVALID UID OR SERVER MISMATCH", 200)

    like_url = f"{URLS[server]}/LikeProfile"
    stats = asyncio.run(broadcast_likes(uid, server, like_url, valid_accs))

    a = get_info(enc_uid, server, tok)
    if a is None:
        return resp_error("LIKE SEND FAILED", 200)

    try:
        ad = json.loads(MessageToJson(a))
        al = int(ad['AccountInfo']['Likes'])
        pid = int(ad['AccountInfo']['UID'])
        pn = str(ad['AccountInfo']['PlayerNickname'])
        given = al - bl

        if given > 0:
            return resp_success(
                uid=pid,
                nickname=pn,
                region=server,
                given=given,
                after=al,
                before=bl,
                tokens_used=stats.get("success", 0),
            )
        else:
            return resp_failed(pid, pn, server, stats.get("success", 0))
    except Exception:
        return resp_error("LIKE SEND FAILED", 200)


@app.route('/es-health')
def es_health():
    key = request.args.get("key")
    if not key or key != LIKE_API_KEY:
        return resp_error("INVALID OR MISSING API KEY", 401)

    t0 = time.time()
    result = asyncio.run(health_check_all())
    duration = round(time.time() - t0, 2)

    # Reload survivors and save tokens
    accs = load_accounts("BD")
    uids = [a['uid'] for a in accs if a['uid'] in TOKEN_CACHE]
    save_tokens_for_server("BD", uids)

    return pretty({
        "status": True,
        "message": "ECHO STRICX HEALTH CHECK (AUTO-CLEAN ENABLED)",
        "server": "BD",
        "TotalAccount": result["total"],
        "TotalActiveAccount": result["active"],
        "TotalDeadAccount": result["dead"],
        "AutoRemoved": result.get("removed", 0),
        "DurationSec": duration,
    }, 200)


@app.route('/es-clean')
def es_clean():
    """
    Force a full scan and physically delete all dead accounts.
    Returns how many were removed.
    """
    key = request.args.get("key")
    if not key or key != LIKE_API_KEY:
        return resp_error("INVALID OR MISSING API KEY", 401)

    t0 = time.time()
    result = asyncio.run(health_check_all())
    duration = round(time.time() - t0, 2)

    accs = load_accounts("BD")
    uids = [a['uid'] for a in accs if a['uid'] in TOKEN_CACHE]
    save_tokens_for_server("BD", uids)

    return pretty({
        "status": True,
        "message": "ECHO STRICX AUTO-CLEAN COMPLETE",
        "server": "BD",
        "ScannedAccount": result["total"],
        "ActiveAccount": result["active"],
        "DeadAccount": result["dead"],
        "RemovedFromFile": result.get("removed", 0),
        "DurationSec": duration,
    }, 200)


@app.route('/es-dead-log')
def es_dead_log():
    """View all UIDs that have been auto-deleted (per server)."""
    key = request.args.get("key")
    if not key or key != LIKE_API_KEY:
        return resp_error("INVALID OR MISSING API KEY", 401)

    with DEAD_LOCK:
        snapshot = {srv: sorted(list(uids)) for srv, uids in DEAD_ACCOUNT_LOG.items()}

    total = sum(len(v) for v in snapshot.values())
    return pretty({
        "status": True,
        "message": "DEAD ACCOUNT LOG",
        "totalDeleted": total,
        "byServer": snapshot,
    }, 200)


@app.route('/')
def home():
    all_accounts = load_accounts_by_file()
    total_accounts = sum(len(accs) for accs in all_accounts.values())
    total_active_tokens = sum(1 for uid in TOKEN_CACHE if token_is_valid(uid))

    return pretty({
        "status": True,
        "message": "ECHO STRICX LIKE API",
        "channel": CHANNEL,
        "servers": ["BD"],
        "totalActiveTokens": total_active_tokens,
    }, 200)


if __name__ == '__main__':
    print("Server starting")
    print(f"Channel: {CHANNEL} | Credit: {CREDIT} | Group: {GROUP}")
    print(f"Supported servers: ['BD']")
    print(f"Client URL: {CLIENT_URL}")
    print(f"JWT API: {JWT_API}")
    print(f"Speed: JWT={JWT_CONCURRENCY}x, LIKE={LIKE_CONCURRENCY}x")
    print(f"Token check: every {CHECK_INTERVAL_MIN} min")
    print(f"🔪 Auto-delete dead accounts: ENABLED")
    threading.Thread(target=scheduler_loop, daemon=True).start()
    app.run(host='0.0.0.0', port=5001, debug=False, use_reloader=False)