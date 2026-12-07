import os, json, sqlite3, re, time, threading, urllib.request, unicodedata
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs
from pathlib import Path
DB=os.getenv("DB_PATH",str(Path(__file__).parent/"central-scores.sqlite3"))
DSN=os.getenv("DATABASE_URL","")
ORIGINS={"https://nates-studieportal.onrender.com","https://expedition-rymden.onrender.com","https://nate.edanius.se","https://edanius.se"}
GAMES={"tech-lab":{"learn":(1200,12),"challenge":(1440,12),"expert":(2730,15)},"expedition-rymden":{"quiz":(100,100)}}
lock=threading.Lock()
climate_cache={"time":0,"scores":[]}
def db():
 if DSN:
  import psycopg
  return psycopg.connect(DSN)
 return sqlite3.connect(DB,timeout=10)
def query(c,sql,args=()):
 return c.execute(sql.replace("?", "%s") if DSN else sql,args)
with db() as c:
 query(c,"CREATE TABLE IF NOT EXISTS central_scores (game TEXT NOT NULL, mode TEXT NOT NULL, nickname TEXT NOT NULL, points INTEGER NOT NULL, correct INTEGER NOT NULL, total INTEGER NOT NULL, played BIGINT NOT NULL, PRIMARY KEY(game,mode,nickname))")
def leaderboard(game,mode):
 if game=="klimat-quest":
  with lock:
   if time.time()-climate_cache["time"]>60:
    try:
     with urllib.request.urlopen("https://nates-klimat-quest-arcade.onrender.com/api/leaderboard",timeout=8) as response:
      rows=json.load(response)["scores"]
     climate_cache.update(time=time.time(),scores=[dict(name=str(r["name"])[:18],points=int(r["points"]),accuracy=int(r["accuracy"])) for r in rows[:30]])
    except Exception:
     if not climate_cache["time"]:raise RuntimeError("Klimat Quests topplista är tillfälligt otillgänglig")
  return climate_cache["scores"]
 if game not in GAMES or mode not in GAMES[game]:raise ValueError("Okänt spel eller nivå")
 with db() as c:
  rows=query(c,"SELECT nickname,points,correct,total FROM central_scores WHERE game=? AND mode=? ORDER BY points DESC,correct DESC,played ASC LIMIT 30",(game,mode)).fetchall()
 return [dict(name=n,points=p,correct=r,total=t) for n,p,r,t in rows]
class App(BaseHTTPRequestHandler):
 def log_message(self,*a):pass
 def reply(self,status,data):
  body=json.dumps(data,ensure_ascii=False).encode()
  self.send_response(status)
  origin=self.headers.get("Origin","")
  if origin in ORIGINS:self.send_header("Access-Control-Allow-Origin",origin)
  self.send_header("Vary","Origin")
  self.send_header("Access-Control-Allow-Methods","GET, POST, OPTIONS")
  self.send_header("Access-Control-Allow-Headers","Content-Type")
  self.send_header("Cache-Control","no-store")
  self.send_header("Content-Type","application/json; charset=utf-8")
  self.send_header("Content-Length",str(len(body)))
  self.end_headers();self.wfile.write(body)
 def do_OPTIONS(self):self.reply(200,{})
 def do_GET(self):
  u=urlsplit(self.path);q=parse_qs(u.query)
  if u.path=="/health":return self.reply(200,{"ok":True,"persistent":bool(DSN or os.getenv("DB_PATH"))})
  if u.path!="/api/leaderboard":return self.reply(404,{"error":"Okänd adress"})
  try:return self.reply(200,{"scores":leaderboard(q.get("game",[""])[0],q.get("mode",[""])[0]),"persistent":bool(DSN or os.getenv("DB_PATH"))})
  except ValueError as e:return self.reply(400,{"error":str(e)})
  except Exception:return self.reply(503,{"error":"Topplistan är tillfälligt otillgänglig"})
 def do_POST(self):
  if self.path!="/api/score":return self.reply(404,{"error":"Okänd adress"})
  if self.headers.get("Origin") not in ORIGINS:return self.reply(403,{"error":"Otillåten webbsida"})
  try:
   length=int(self.headers.get("Content-Length","0"))
   if not 0<length<=2048:raise ValueError("Ogiltig storlek")
   d=json.loads(self.rfile.read(length));g=d["game"];m=d["mode"]
   maxp,maxt=GAMES[g][m]
   name=unicodedata.normalize("NFC",str(d["name"])).strip()
   if not re.fullmatch(r"[\w -]{2,18}",name,re.UNICODE):raise ValueError("Använd ett smeknamn på 2–18 tecken")
   p,r,t=d["points"],d["correct"],d["total"]
   if any(type(x)!=int for x in (p,r,t)) or not (0<=r<=t<=maxt and t>0 and 0<=p<=maxp):raise ValueError("Ogiltigt resultat")
   if g=="expedition-rymden" and (t<10 or p!=r):raise ValueError("Ogiltigt resultat")
   if g=="tech-lab" and t!=(15 if m=="expert" else 12):raise ValueError("Spela en hel runda med alla ämnen")
   with db() as c:
    query(c,"INSERT INTO central_scores(game,mode,nickname,points,correct,total,played) VALUES(?,?,?,?,?,?,?) ON CONFLICT(game,mode,nickname) DO UPDATE SET points=excluded.points,correct=excluded.correct,total=excluded.total,played=excluded.played WHERE excluded.points>central_scores.points OR (excluded.points=central_scores.points AND excluded.correct>central_scores.correct)",(g,m,name,p,r,t,int(time.time())))
   self.reply(200,{"ok":True})
  except (ValueError,TypeError,KeyError) as e:self.reply(400,{"error":"Ogiltigt resultat"})
  except Exception:self.reply(503,{"error":"Kunde inte spara resultatet"})
if __name__=="__main__":
 ThreadingHTTPServer(("0.0.0.0",int(os.getenv("PORT","8000"))),App).serve_forever()
