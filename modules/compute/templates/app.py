#!/usr/bin/env python3
"""Cloud5 Live Ops - demo app of the web tier.

Shows which instance and AZ served each request, stores every request in
RDS PostgreSQL, and lets the presenter simulate a failure or a CPU load.
Standard library only, plus psycopg2 for PostgreSQL.
"""
import json
import multiprocessing
import os
import socket
import subprocess
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CONFIG = json.load(open("/etc/cloud5/config.json"))
FAIL_FLAG = "/run/cloud5-failed"
STARTED = time.time()


def imds(path):
    """Instance metadata through IMDSv2 (IMDSv1 is disabled)."""
    try:
        req = urllib.request.Request(
            "http://169.254.169.254/latest/api/token", method="PUT",
            headers={"X-aws-ec2-metadata-token-ttl-seconds": "60"})
        token = urllib.request.urlopen(req, timeout=2).read().decode()
        req = urllib.request.Request(
            "http://169.254.169.254/latest/meta-data/" + path,
            headers={"X-aws-ec2-metadata-token": token})
        return urllib.request.urlopen(req, timeout=2).read().decode()
    except Exception:
        return "unknown"


ME = {
    "instance": imds("instance-id"),
    "az": imds("placement/availability-zone"),
    "ip": imds("local-ipv4"),
    "type": imds("instance-type"),
    "version": CONFIG["version"],
}

# ---------------------------------------------------------------- database
_db = {"conn": None, "creds": None, "error": None, "server": None}
_db_lock = threading.Lock()


def _credentials():
    """DB credentials read at runtime from Secrets Manager (never in code)."""
    if _db["creds"] is None:
        out = subprocess.run(
            ["aws", "secretsmanager", "get-secret-value",
             "--secret-id", CONFIG["secret_arn"], "--region", CONFIG["region"],
             "--query", "SecretString", "--output", "text"],
            capture_output=True, text=True, timeout=15)
        if out.returncode != 0:
            raise RuntimeError("secret not readable: " + out.stderr.strip()[-160:])
        _db["creds"] = json.loads(out.stdout)
    return _db["creds"]


def _connect():
    import psycopg2
    creds = _credentials()
    conn = psycopg2.connect(
        host=CONFIG["db_host"], port=CONFIG["db_port"], dbname=CONFIG["db_name"],
        user=creds["username"], password=creds["password"],
        sslmode="require", connect_timeout=3)  # rds.force_ssl=1 on the server
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute("""CREATE TABLE IF NOT EXISTS hits (
            id BIGSERIAL PRIMARY KEY, ts TIMESTAMPTZ NOT NULL DEFAULT now(),
            instance TEXT, az TEXT, version TEXT)""")
        cur.execute("SHOW server_version")
        _db["server"] = cur.fetchone()[0]
    return conn


def db_state():
    """Record this request, return what the database knows."""
    with _db_lock:
        try:
            if _db["conn"] is None or _db["conn"].closed:
                _db["conn"] = _connect()
            with _db["conn"].cursor() as cur:
                cur.execute("INSERT INTO hits (instance, az, version) VALUES (%s,%s,%s)",
                            (ME["instance"], ME["az"], ME["version"]))
                cur.execute("SELECT count(*) FROM hits")
                total = cur.fetchone()[0]
                cur.execute("""SELECT instance, az, version, count(*),
                                      extract(epoch FROM now() - max(ts))::int
                               FROM hits WHERE ts > now() - interval '10 minutes'
                               GROUP BY instance, az, version
                               ORDER BY max(ts) DESC""")
                fleet = [{"instance": r[0], "az": r[1], "version": r[2],
                          "hits": r[3], "last_seen_s": r[4]} for r in cur.fetchall()]
            _db["error"] = None
            return {"ok": True, "server": "PostgreSQL " + str(_db["server"]),
                    "host": CONFIG["db_host"], "total_hits": total, "fleet": fleet}
        except Exception as exc:  # keep serving even if the DB is down
            _db["error"] = str(exc)[-200:]
            if _db["conn"] is not None:
                try:
                    _db["conn"].close()
                except Exception:
                    pass
            _db["conn"] = None
            reachable = False
            try:
                socket.create_connection((CONFIG["db_host"], CONFIG["db_port"]), 2).close()
                reachable = True
            except OSError:
                pass
            return {"ok": False, "error": _db["error"], "tcp_reachable": reachable,
                    "host": CONFIG["db_host"], "fleet": []}


# ---------------------------------------------------------------- load test
def _burn(seconds):
    end = time.time() + seconds
    while time.time() < end:
        pass


def start_stress(seconds=300):
    for _ in range(multiprocessing.cpu_count()):
        multiprocessing.Process(target=_burn, args=(seconds,), daemon=True).start()


# ---------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    server_version = "Cloud5"

    def log_message(self, *args):
        pass

    def _send(self, code, body, ctype="application/json"):
        data = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Served-By", ME["instance"])
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _failed(self):
        if os.path.exists(FAIL_FLAG):
            self._send(503, json.dumps({"error": "simulated failure", **ME}))
            return True
        return False

    def do_GET(self):
        if self.path == "/health":
            if not self._failed():
                self._send(200, "ok", "text/plain")
        elif self._failed():
            return
        elif self.path.startswith("/api/state"):
            state = {"served_by": ME, "uptime_s": int(time.time() - STARTED),
                     "load": os.getloadavg()[0], "project": CONFIG["project"],
                     "environment": CONFIG["environment"], "db": db_state()}
            self._send(200, json.dumps(state))
        elif self.path in ("/", "/index.html"):
            self._send(200, PAGE, "text/html")
        else:
            self._send(404, json.dumps({"error": "not found"}))

    def do_POST(self):
        if self._failed():
            return
        if self.path == "/api/fail":
            open(FAIL_FLAG, "w").close()
            self._send(200, json.dumps({"failed": ME["instance"], "az": ME["az"]}))
        elif self.path == "/api/stress":
            start_stress()
            self._send(200, json.dumps({"stressing": ME["instance"], "seconds": 300}))
        else:
            self._send(404, json.dumps({"error": "not found"}))


PAGE = r"""<!doctype html>
<html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Cloud5 Live Ops</title>
<style>
:root{--bg:#121318;--card:#1c1e25;--line:#2a2d36;--txt:#e9e7e4;--mut:#8b8f99;--or:#e8770e;--pu:#9b6bd6;--ok:#3fb27f;--ko:#e0533d}
*{box-sizing:border-box}body{margin:0;font-family:Inter,system-ui,sans-serif;background:var(--bg);color:var(--txt)}
header{display:flex;align-items:center;justify-content:space-between;padding:18px 28px;border-bottom:3px solid var(--or);background:linear-gradient(90deg,#1c1e25,#241a33)}
h1{margin:0;font-size:22px;letter-spacing:.5px}h1 b{color:var(--or)}
.tag{display:inline-block;padding:3px 10px;border-radius:12px;font-size:12px;margin-left:6px;border:1px solid var(--line);color:var(--mut)}
.tag.v{background:var(--pu);color:#fff;border:none}.tag.e{background:var(--or);color:#fff;border:none}
main{display:grid;grid-template-columns:1fr 1fr 1fr;gap:16px;padding:20px 28px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px}
.card h2{margin:0 0 12px;font-size:13px;text-transform:uppercase;letter-spacing:1.5px;color:var(--mut)}
.big{font-size:26px;font-weight:700;font-family:ui-monospace,monospace}.az{color:var(--or);font-size:18px;font-weight:600}
.kv{display:grid;grid-template-columns:auto 1fr;gap:4px 14px;font-size:14px}.kv span:nth-child(odd){color:var(--mut)}
.ok{color:var(--ok)}.ko{color:var(--ko)}.wide{grid-column:span 2}.full{grid-column:1/-1}
#feed{display:flex;flex-wrap:wrap;gap:6px}.dot{width:34px;height:34px;border-radius:7px;display:flex;align-items:center;justify-content:center;font-size:10px;font-weight:700;color:#fff}
table{width:100%;border-collapse:collapse;font-size:14px}th{text-align:left;color:var(--mut);font-weight:500;padding:6px;border-bottom:1px solid var(--line)}td{padding:6px;border-bottom:1px solid var(--line)}
.sw{display:inline-block;width:12px;height:12px;border-radius:3px;margin-right:8px;vertical-align:middle}
button{background:transparent;color:var(--txt);border:1px solid var(--line);padding:10px 16px;border-radius:8px;cursor:pointer;font-size:14px;margin:4px 8px 4px 0}
button.f{border-color:var(--ko);color:var(--ko)}button.s{border-color:var(--or);color:var(--or)}button:hover{background:#ffffff10}
#msg{color:var(--mut);font-size:13px;margin-top:8px;min-height:18px}
.stats{display:flex;gap:28px;margin-top:10px}.stats div{font-size:13px;color:var(--mut)}.stats b{display:block;font-size:24px;color:var(--txt)}
footer{padding:4px 28px 20px;color:var(--mut);font-size:12px}
</style></head><body>
<header><h1>Cloud5 <b>Live Ops</b></h1><div><span class="tag e" id="env">-</span><span class="tag v" id="ver">-</span><span class="tag" id="clock">-</span></div></header>
<main>
<div class="card"><h2>Instance qui vous r&eacute;pond</h2><div class="big" id="inst">-</div><div class="az" id="az">-</div>
<div class="kv" style="margin-top:12px"><span>IP priv&eacute;e</span><span id="ip">-</span><span>Type</span><span id="type">-</span><span>Uptime</span><span id="up">-</span><span>Charge CPU</span><span id="load">-</span></div></div>
<div class="card"><h2>Base de donn&eacute;es RDS</h2><div class="big" id="dbs">-</div>
<div class="kv" style="margin-top:12px"><span>Moteur</span><span id="dbv">-</span><span>Requ&ecirc;tes stock&eacute;es</span><span id="dbt">-</span><span>Acc&egrave;s</span><span>sous-r&eacute;seau priv&eacute;, TLS, secret lu dans Secrets Manager</span></div><div id="dberr" class="ko" style="font-size:12px;margin-top:8px"></div></div>
<div class="card"><h2>Disponibilit&eacute; vue par ce navigateur</h2>
<div class="stats"><div><b id="okc">0</b>r&eacute;ussies</div><div><b id="koc" class="ko">0</b>&eacute;chou&eacute;es</div><div><b id="pct">-</b>disponibilit&eacute;</div></div>
<div style="margin-top:14px"><button class="f" onclick="act('fail')">Simuler une panne</button><button class="s" onclick="act('stress')">Charge CPU 5 min</button></div><div id="msg"></div></div>
<div class="card full"><h2>Derni&egrave;res requ&ecirc;tes (une case = une requ&ecirc;te, couleur = instance)</h2><div id="feed"></div></div>
<div class="card full"><h2>Flotte vue par la base (10 derni&egrave;res minutes)</h2>
<table><thead><tr><th>Instance</th><th>Zone</th><th>Version</th><th>Requ&ecirc;tes</th><th>Vue il y a</th></tr></thead><tbody id="fleet"></tbody></table></div>
</main>
<footer>Infrastructure d&eacute;ploy&eacute;e par Terraform &middot; ALB &rarr; Auto Scaling Group (2 AZ) &rarr; RDS PostgreSQL priv&eacute;e</footer>
<script>
var PAL=['#e8770e','#9b6bd6','#3fb27f','#d6a21e','#e0537d','#4fb3a5','#c7c9cf'],col={},ok=0,ko=0,feed=[];
function c(id){if(!(id in col))col[id]=PAL[Object.keys(col).length%PAL.length];return col[id]}
function $(i){return document.getElementById(i)}
function short(id){return id?id.slice(-4):'?'}
function dur(s){if(s<60)return s+' s';if(s<3600)return Math.floor(s/60)+' min '+(s%60)+' s';return Math.floor(s/3600)+' h '+Math.floor(s%3600/60)+' min'}
function push(id,good){feed.unshift({id:id,good:good});if(feed.length>60)feed.pop();
 $('feed').innerHTML=feed.map(function(f){return f.good?'<div class="dot" title="'+f.id+'" style="background:'+c(f.id)+'">'+short(f.id)+'</div>':'<div class="dot" style="background:#3a1c18;border:1px solid var(--ko);color:var(--ko)">&times;</div>'}).join('');
 $('okc').textContent=ok;$('koc').textContent=ko;$('pct').textContent=(100*ok/Math.max(1,ok+ko)).toFixed(1)+' %'}
function tick(){var ctl=new AbortController();var t=setTimeout(function(){ctl.abort()},2500);
 fetch('/api/state',{cache:'no-store',signal:ctl.signal}).then(function(r){if(!r.ok)throw r;return r.json()}).then(function(s){clearTimeout(t);ok++;
  var m=s.served_by;$('inst').textContent=m.instance;$('inst').style.color=c(m.instance);$('az').textContent=m.az;$('ip').textContent=m.ip;$('type').textContent=m.type;
  $('up').textContent=dur(s.uptime_s);$('load').textContent=s.load.toFixed(2);$('env').textContent=s.project+' · '+s.environment;$('ver').textContent='app '+m.version;
  var d=s.db;if(d.ok){$('dbs').innerHTML='<span class="ok">&#9679; connect&eacute;e</span>';$('dbv').textContent=d.server;$('dbt').textContent=d.total_hits;$('dberr').textContent='';
   $('fleet').innerHTML=d.fleet.map(function(f){return '<tr><td><span class="sw" style="background:'+c(f.instance)+'"></span>'+f.instance+'</td><td>'+f.az+'</td><td>'+f.version+'</td><td>'+f.hits+'</td><td>'+dur(f.last_seen_s)+'</td></tr>'}).join('')}
  else{$('dbs').innerHTML='<span class="ko">&#9679; indisponible</span>';$('dberr').textContent=(d.tcp_reachable?'port 5432 joignable, ':'')+d.error}
  push(m.instance,true)}).catch(function(){clearTimeout(t);ko++;push(null,false)})}
function act(a){if(a=='fail'){if(!confirm("Mettre en panne l'instance qui recevra cette requete ?"))return;
 fetch('/api/fail',{method:'POST'}).then(function(r){return r.json()}).then(function(j){
  $('msg').textContent='Panne simulee sur '+j.failed+' ('+j.az+') : retiree par l\'ALB en ~30 s, remplacee par l\'ASG.'}).catch(function(){$('msg').textContent='Requete refusee (instance deja en panne ?)'});return}
 var hit={};var n=0;for(var i=0;i<6;i++){fetch('/api/stress',{method:'POST'}).then(function(r){return r.json()}).then(function(j){hit[j.stressing]=1}).catch(function(){}).then(function(){n++;if(n==6)$('msg').textContent='Charge CPU 5 min sur : '+Object.keys(hit).join(', ')+'. Le scaling reagit en quelques minutes.'})}}
setInterval(function(){$('clock').textContent=new Date().toLocaleTimeString('fr-FR')},1000);
tick();setInterval(tick,1500);
</script></body></html>"""

if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 80), Handler).serve_forever()
