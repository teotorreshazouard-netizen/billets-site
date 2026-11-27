import os
import json
import urllib.request
from contextlib import contextmanager
from datetime import date

import psycopg2
import psycopg2.extras
from flask import Flask, request, redirect, render_template_string, abort, url_for, Response

SITE_NAME = "Front Row"
CONTACT_EMAIL = os.getenv("CONTACT_EMAIL", "teotorreshazouard@gmail.com")
RESEND_API_KEY = os.getenv("RESEND_API_KEY", "")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "change-moi")
MAX_PAR_COMMANDE = 10
IMAGES_AUTORISEES = {"image/jpeg", "image/png", "image/webp"}

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "change-cette-cle")
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024  # 5 Mo max par envoi


@contextmanager
def db():
    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def cursor(conn):
    return conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)


def init_db():
    with db() as conn:
        cur = cursor(conn)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS images (
                id SERIAL PRIMARY KEY,
                mimetype TEXT NOT NULL,
                data BYTEA NOT NULL
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS billets (
                id SERIAL PRIMARY KEY,
                artiste TEXT NOT NULL,
                date_concert DATE NOT NULL,
                salle TEXT NOT NULL,
                ville TEXT NOT NULL DEFAULT '',
                categorie TEXT NOT NULL,
                prix NUMERIC(10,2) NOT NULL,
                quantite_dispo INTEGER NOT NULL,
                actif BOOLEAN NOT NULL DEFAULT TRUE,
                image_id INTEGER
            )
        """)
        cur.execute("ALTER TABLE billets ADD COLUMN IF NOT EXISTS ville TEXT NOT NULL DEFAULT ''")
        cur.execute("ALTER TABLE billets ADD COLUMN IF NOT EXISTS image_id INTEGER")
        cur.execute("""
            CREATE TABLE IF NOT EXISTS reservations (
                id SERIAL PRIMARY KEY,
                billet_id INTEGER NOT NULL REFERENCES billets(id) ON DELETE CASCADE,
                nom TEXT NOT NULL,
                email TEXT NOT NULL,
                telephone TEXT NOT NULL,
                quantite INTEGER NOT NULL,
                statut TEXT NOT NULL DEFAULT 'en_attente',
                created_at TIMESTAMP NOT NULL DEFAULT NOW()
            )
        """)


init_db()


def check_admin():
    pwd = request.values.get("pwd", "")
    if pwd != ADMIN_PASSWORD:
        abort(403)
    return pwd


def enrich(rows):
    today = date.today()
    for r in rows:
        r["jours"] = (r["date_concert"] - today).days
    return rows


def save_image(file_storage):
    if not file_storage or not file_storage.filename:
        return None
    if file_storage.mimetype not in IMAGES_AUTORISEES:
        raise ValueError("Format non accepté : utilise une image JPG, PNG ou WebP.")
    data = file_storage.read()
    with db() as conn:
        cur = cursor(conn)
        cur.execute(
            "INSERT INTO images (mimetype, data) VALUES (%s, %s) RETURNING id",
            (file_storage.mimetype, psycopg2.Binary(data)),
        )
        return cur.fetchone()["id"]


def notify_contact(res_id, b, nom, email, telephone, quantite):
    """Envoie un email via l'API Resend (Railway bloque le SMTP)."""
    if not RESEND_API_KEY:
        return

    texte = (
        f"Réservation #{res_id}\n\n"
        f"Artiste : {b['artiste']}\n"
        f"Date : {b['date_concert']:%d/%m/%Y}\n"
        f"Salle : {b['salle']} {b['ville']}\n"
        f"Catégorie : {b['categorie']}\n"
        f"Places : {quantite}\n"
        f"Total : {b['prix'] * quantite} €\n\n"
        f"Client : {nom}\n"
        f"Email : {email}\n"
        f"Téléphone : {telephone}\n\n"
        "Pense à confirmer la réservation dans l'espace vendeur après paiement."
    )
    payload = {
        "from": f"{SITE_NAME} <onboarding@resend.dev>",
        "to": [CONTACT_EMAIL],
        "reply_to": email,
        "subject": f"[{SITE_NAME}] Nouvelle réservation #{res_id}",
        "text": texte,
    }
    req = urllib.request.Request(
        "https://api.resend.com/emails",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {RESEND_API_KEY}",
            "Content-Type": "application/json",
            "User-Agent": "front-row/1.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10):
            pass
    except Exception as exc:
        app.logger.warning("Envoi de l'email échoué : %s", exc)


BASE = """<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{{ page_titre }} · Front Row</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600;800;900&display=swap" rel="stylesheet">
<style>
:root{--bg:#0b0b12;--card:#15151f;--line:rgba(255,255,255,.08);--txt:#f4f4f8;--mute:#9a9ab0;--acc:#ff3d7f;--acc2:#7c5cff;--ok:#2ee59d}
*{box-sizing:border-box}
body{margin:0;font-family:Inter,system-ui,sans-serif;background:radial-gradient(1200px 600px at 10% -10%,#2a1038 0,transparent 60%),radial-gradient(900px 500px at 110% 10%,#10203a 0,transparent 60%),var(--bg);color:var(--txt);min-height:100vh}
a{color:inherit;text-decoration:none}
.wrap{max-width:1180px;margin:0 auto;padding:0 20px}
header{position:sticky;top:0;z-index:10;backdrop-filter:blur(14px);background:rgba(11,11,18,.7);border-bottom:1px solid var(--line)}
.nav{display:flex;align-items:center;justify-content:space-between;height:70px}
.logo{font-weight:900;font-size:1.4rem;letter-spacing:-.5px}
.logo span{background:linear-gradient(90deg,var(--acc),var(--acc2));-webkit-background-clip:text;background-clip:text;color:transparent}
.navlink{font-size:.9rem;color:var(--mute)}
.navlink:hover{color:var(--txt)}
.hero{padding:70px 0 40px;text-align:center}
.hero h1{font-size:clamp(2.2rem,6vw,4rem);font-weight:900;letter-spacing:-2px;margin:0 0 12px;line-height:1.05}
.hero h1 em{font-style:normal;background:linear-gradient(90deg,var(--acc),var(--acc2));-webkit-background-clip:text;background-clip:text;color:transparent}
.hero p{color:var(--mute);font-size:1.1rem;margin:0 0 26px}
.trust{display:flex;justify-content:center;gap:18px;flex-wrap:wrap;color:var(--mute);font-size:.9rem;margin-bottom:28px}
.search{max-width:520px;margin:0 auto;display:flex;background:var(--card);border:1px solid var(--line);border-radius:999px;padding:6px 6px 6px 22px}
.search input{flex:1;background:none;border:0;color:var(--txt);font:inherit;outline:none}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(290px,1fr));gap:22px;padding-bottom:60px}
.ticket{background:var(--card);border:1px solid var(--line);border-radius:22px;overflow:hidden;transition:transform .25s,box-shadow .25s,border-color .25s;display:flex;flex-direction:column}
.ticket:hover{transform:translateY(-6px);box-shadow:0 20px 50px -15px rgba(255,61,127,.35);border-color:rgba(255,61,127,.4)}
.cover{height:200px;background:linear-gradient(135deg,#3b1d5c,#1d3a6b);background-size:cover;background-position:center;position:relative}
.cover .badge{position:absolute;top:14px;left:14px}
.badge{display:inline-block;padding:6px 12px;border-radius:999px;font-size:.75rem;font-weight:800;background:rgba(0,0,0,.55);backdrop-filter:blur(6px);color:#fff}
.badge.urgent{background:var(--acc)}
.body{padding:18px 20px 20px;display:flex;flex-direction:column;gap:8px;flex:1}
.body h2{margin:0;font-size:1.25rem;font-weight:800}
.meta{color:var(--mute);font-size:.9rem;line-height:1.5}
.foot{margin-top:auto;display:flex;justify-content:space-between;align-items:center;padding-top:14px}
.price{font-size:1.4rem;font-weight:900;color:var(--ok)}
.left{font-size:.85rem;color:var(--mute)}
.btn{display:inline-block;background:linear-gradient(90deg,var(--acc),var(--acc2));color:#fff;border:0;padding:13px 22px;border-radius:14px;font:inherit;font-weight:800;cursor:pointer;box-shadow:0 10px 30px -10px rgba(255,61,127,.6);transition:transform .2s;text-align:center}
.btn:hover{transform:translateY(-2px)}
.detail{display:grid;grid-template-columns:1.1fr 1fr;gap:30px;padding:30px 0 60px}
@media(max-width:820px){.detail{grid-template-columns:1fr}}
.big{border-radius:26px;min-height:380px;background:linear-gradient(135deg,#3b1d5c,#1d3a6b);background-size:cover;background-position:center;border:1px solid var(--line)}
.panel{background:var(--card);border:1px solid var(--line);border-radius:26px;padding:28px}
.panel h1{margin:14px 0 0;font-size:2rem;font-weight:900;letter-spacing:-1px}
.facts{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:20px 0}
.fact{background:#0e0e17;border:1px solid var(--line);border-radius:14px;padding:12px}
.fact small{display:block;color:var(--mute);font-size:.72rem;text-transform:uppercase;letter-spacing:1px;margin-bottom:4px}
.fact b{font-size:1rem}
form.res label{display:block;margin-bottom:14px;font-size:.9rem;color:var(--mute);font-weight:600}
form.res input,form.res select{display:block;width:100%;margin-top:6px;padding:13px 14px;background:#0e0e17;border:1px solid var(--line);border-radius:12px;color:var(--txt);font:inherit}
form.res input:focus,form.res select:focus{outline:none;border-color:var(--acc)}
.note{font-size:.85rem;color:var(--mute);line-height:1.5}
.msg{max-width:560px;margin:60px auto;text-align:center}
.msg h1{font-size:2.4rem;font-weight:900}
.stats{display:flex;justify-content:center;gap:24px;color:var(--mute);font-size:.95rem;margin-top:22px}
.admin h1{font-weight:900;font-size:2rem}
.admin h2{margin-top:40px;font-weight:900}
.admin table{width:100%;border-collapse:collapse;background:var(--card);border-radius:16px;overflow:hidden;margin-bottom:20px}
.admin th,.admin td{padding:12px;border-bottom:1px solid var(--line);text-align:left;font-size:.88rem;vertical-align:middle}
.admin th{color:var(--mute);font-weight:700;font-size:.75rem;text-transform:uppercase;letter-spacing:1px}
.thumb{width:60px;height:44px;border-radius:8px;object-fit:cover;background:#222;display:block}
.link{color:var(--acc);font-weight:700}
.admin-form{background:var(--card);border:1px solid var(--line);border-radius:20px;padding:24px;display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:14px}
.admin-form label{font-size:.85rem;color:var(--mute);font-weight:600;display:block}
.admin-form input{display:block;width:100%;margin-top:6px;padding:11px;background:#0e0e17;border:1px solid var(--line);border-radius:10px;color:var(--txt);font:inherit}
.full{grid-column:1/-1}
footer{border-top:1px solid var(--line);padding:30px 0;margin-top:20px;color:var(--mute);text-align:center;font-size:.9rem;line-height:1.7}
footer a{color:var(--acc)}
</style>
</head>
<body>
<header><div class="wrap nav">
  <a class="logo" href="/">Front<span>Row</span></a>
  <a class="navlink" href="mailto:{{ contact }}">Nous contacter</a>
</div></header>
<main class="wrap">{{ contenu|safe }}</main>
<footer><div class="wrap">
  © Front Row · Billets revendus entre particuliers<br>
  Contact : <a href="mailto:{{ contact }}">{{ contact }}</a><br>
  Les places sont réglées directement avec le vendeur après confirmation.
</div></footer>
<script>
function filtrer(v){
  v = v.toLowerCase();
  document.querySelectorAll('.ticket').forEach(function(t){
    t.style.display = t.dataset.s.indexOf(v) !== -1 ? '' : 'none';
  });
}
</script>
</body>
</html>"""


def render_page(page_titre, corps, **ctx):
    contenu = render_template_string(corps, **ctx)
    return render_template_string(BASE, page_titre=page_titre, contact=CONTACT_EMAIL, contenu=contenu)


INDEX = """
<section class="hero">
  <h1>Des billets.<br><em>Au premier rang.</em></h1>
  <p>Concerts, stades et salles de France. Réserve tes places en quelques clics.</p>
  <div class="trust">
    <span>✅ Billets vérifiés avant publication</span>
    <span>🔒 Places bloquées à la réservation</span>
    <span>💬 Réponse rapide par email ou téléphone</span>
  </div>
  <div class="search">
    <input type="search" placeholder="Rechercher un artiste, une ville, une salle…" oninput="filtrer(this.value)">
  </div>
  <div class="stats">
    <span>🎫 {{ billets|length }} concert(s)</span>
    <span>✨ {{ places }} place(s) disponible(s)</span>
  </div>
</section>

<div class="grid">
{% for b in billets %}
  <a class="ticket" href="{{ url_for('billet', bid=b.id) }}"
     data-s="{{ (b.artiste ~ ' ' ~ b.salle ~ ' ' ~ b.ville)|lower }}">
    <div class="cover" style="{% if b.image_id %}background-image:url('{{ url_for('image', iid=b.image_id) }}'){% endif %}">
      {% if b.jours <= 7 %}
        <span class="badge urgent">🔥 Dans {{ b.jours }} j</span>
      {% elif b.quantite_dispo <= 2 %}
        <span class="badge urgent">⚡ Plus que {{ b.quantite_dispo }} place(s)</span>
      {% else %}
        <span class="badge">📅 {{ b.date_concert.strftime('%d/%m/%Y') }}</span>
      {% endif %}
    </div>
    <div class="body">
      <h2>{{ b.artiste }}</h2>
      <div class="meta">📍 {{ b.salle }}{% if b.ville %} · {{ b.ville }}{% endif %}<br>🎫 {{ b.categorie }} · {{ b.date_concert.strftime('%d/%m/%Y') }}</div>
      <div class="foot">
        <span class="price">{{ "%.2f"|format(b.prix) }} €</span>
        <span class="left">{{ b.quantite_dispo }} place(s)</span>
      </div>
    </div>
  </a>
{% else %}
  <div class="msg" style="grid-column:1/-1">
    <h2>Aucun billet pour le moment</h2>
    <p class="note">Reviens très vite, de nouvelles places arrivent.</p>
  </div>
{% endfor %}
</div>
"""

BILLET = """
<div class="detail">
  <div class="big" style="{% if b.image_id %}background-image:url('{{ url_for('image', iid=b.image_id) }}'){% endif %}"></div>
  <div class="panel">
    <span class="badge{% if b.jours <= 7 %} urgent{% endif %}">
      {{ '🔥 Bientôt' if b.jours <= 7 else '📅 À venir' }} · J-{{ b.jours }}
    </span>
    <h1>{{ b.artiste }}</h1>
    <div class="facts">
      <div class="fact"><small>Date</small><b>{{ b.date_concert.strftime('%d/%m/%Y') }}</b></div>
      <div class="fact"><small>Salle</small><b>{{ b.salle }}</b></div>
      <div class="fact"><small>Ville</small><b>{{ b.ville or '—' }}</b></div>
      <div class="fact"><small>Catégorie</small><b>{{ b.categorie }}</b></div>
      <div class="fact"><small>Prix par place</small><b style="color:#2ee59d">{{ "%.2f"|format(b.prix) }} €</b></div>
      <div class="fact"><small>Restant</small><b>{{ b.quantite_dispo }} place(s)</b></div>
    </div>

    {% if maxq > 0 %}
    <h3 style="margin:0 0 14px">Réserver mes places</h3>
    <form method="post" action="{{ url_for('reserver', bid=b.id) }}" class="res">
      <label>Nom et prénom<input name="nom" required></label>
      <label>Email<input name="email" type="email" required></label>
      <label>Téléphone<input name="telephone" type="tel" required></label>
      <label>Nombre de places
        <select name="quantite">
          {% for i in range(1, maxq + 1) %}<option value="{{ i }}">{{ i }}</option>{% endfor %}
        </select>
      </label>
      <p class="note">✨ Tes places sont bloquées dès la réservation. Le paiement se fait directement avec le vendeur, qui te répond par email ou téléphone.</p>
      <button class="btn" style="width:100%;margin-top:8px">Réserver maintenant</button>
    </form>
    {% else %}
    <p class="note">😔 Plus de places disponibles pour ce concert.</p>
    {% endif %}
  </div>
</div>
"""

MESSAGE = """
<div class="msg">
  <h1>{{ titre }}</h1>
  <p class="note" style="font-size:1.05rem">{{ texte }}</p>
  <p style="margin-top:30px"><a class="btn" href="{{ url_for('index') }}">Retour aux billets</a></p>
</div>
"""

ADMIN = """
<div class="admin">
  <h1>Espace vendeur 🎛️</h1>

  <h2>Ajouter un billet</h2>
  <form method="post" action="{{ url_for('ajouter') }}" enctype="multipart/form-data" class="admin-form">
    <input type="hidden" name="pwd" value="{{ pwd }}">
    <label>Artiste<input name="artiste" required></label>
    <label>Date du concert<input name="date_concert" type="date" required></label>
    <label>Salle<input name="salle" required placeholder="Zénith de Paris"></label>
    <label>Ville<input name="ville" placeholder="Paris"></label>
    <label>Catégorie<input name="categorie" required placeholder="Fosse, Gradin..."></label>
    <label>Prix par place (€)<input name="prix" required placeholder="85.00"></label>
    <label>Nombre de places<input name="quantite_dispo" type="number" min="1" required></label>
    <label class="full">Photo (salle, artiste...) — JPG, PNG ou WebP, 5 Mo max
      <input type="file" name="image" accept="image/jpeg,image/png,image/webp">
    </label>
    <button class="btn full">Publier le billet</button>
  </form>

  <h2>Mes billets</h2>
  <table>
    <tr><th>Photo</th><th>Artiste</th><th>Date</th><th>Salle</th><th>Prix</th><th>Places</th><th>État</th><th>Actions</th></tr>
    {% for b in billets %}
    <tr>
      <td>{% if b.image_id %}<img class="thumb" src="{{ url_for('image', iid=b.image_id) }}" alt="">{% else %}<span class="thumb"></span>{% endif %}</td>
      <td>{{ b.artiste }}</td>
      <td>{{ b.date_concert.strftime('%d/%m/%Y') }}</td>
      <td>{{ b.salle }}</td>
      <td>{{ "%.2f"|format(b.prix) }} €</td>
      <td>{{ b.quantite_dispo }}</td>
      <td>{{ 'En vente' if b.actif else 'Retiré' }}</td>
      <td>
        <a class="link" href="{{ url_for('toggle', bid=b.id, pwd=pwd) }}">{{ 'Retirer' if b.actif else 'Remettre en vente' }}</a>
        <form method="post" action="{{ url_for('changer_image', bid=b.id) }}" enctype="multipart/form-data" style="margin-top:8px">
          <input type="hidden" name="pwd" value="{{ pwd }}">
          <input type="file" name="image" accept="image/jpeg,image/png,image/webp" style="width:150px;font-size:.75rem">
          <button class="btn" style="padding:6px 10px;font-size:.78rem">Changer la photo</button>
        </form>
      </td>
    </tr>
    {% endfor %}
  </table>

  <h2>Réservations</h2>
  <table>
    <tr><th>N°</th><th>Concert</th><th>Client</th><th>Contact</th><th>Places</th><th>Total</th><th>Statut</th><th>Actions</th></tr>
    {% for r in reservations %}
    <tr>
      <td>#{{ r.id }}</td>
      <td>{{ r.artiste }}<br><small>{{ r.date_concert.strftime('%d/%m/%Y') }}</small></td>
      <td>{{ r.nom }}</td>
      <td>{{ r.email }}<br><small>{{ r.telephone }}</small></td>
      <td>{{ r.quantite }}</td>
      <td>{{ "%.2f"|format(r.prix * r.quantite) }} €</td>
      <td>{{ r.statut }}</td>
      <td>
        {% if r.statut == 'en_attente' %}<a class="link" href="{{ url_for('confirmer', rid=r.id, pwd=pwd) }}">Confirmer</a><br>{% endif %}
        {% if r.statut != 'annulee' %}<a class="link" href="{{ url_for('annuler', rid=r.id, pwd=pwd) }}">Annuler</a>{% endif %}
      </td>
    </tr>
    {% else %}
    <tr><td colspan="8">Aucune réservation pour le moment.</td></tr>
    {% endfor %}
  </table>
</div>
"""


@app.route("/")
def index():
    with db() as conn:
        cur = cursor(conn)
        cur.execute("""
            SELECT * FROM billets
            WHERE actif AND quantite_dispo > 0 AND date_concert >= CURRENT_DATE
            ORDER BY date_concert
        """)
        billets = enrich(cur.fetchall())
    places = sum(b["quantite_dispo"] for b in billets)
    return render_page("Billets disponibles", INDEX, billets=billets, places=places)


@app.route("/billet/<int:bid>")
def billet(bid):
    with db() as conn:
        cur = cursor(conn)
        cur.execute("SELECT * FROM billets WHERE id=%s AND actif", (bid,))
        b = cur.fetchone()
    if not b:
        abort(404)
    b = enrich([b])[0]
    maxq = min(b["quantite_dispo"], MAX_PAR_COMMANDE)
    return render_page(b["artiste"], BILLET, b=b, maxq=maxq)


@app.route("/billet/<int:bid>/reserver", methods=["POST"])
def reserver(bid):
    nom = request.form.get("nom", "").strip()
    email = request.form.get("email", "").strip()
    telephone = request.form.get("telephone", "").strip()
    try:
        quantite = int(request.form.get("quantite", "0"))
    except ValueError:
        quantite = 0

    if not nom or not email or not telephone or not 1 <= quantite <= MAX_PAR_COMMANDE:
        return render_page(
            "Formulaire incomplet", MESSAGE,
            titre="Formulaire incomplet",
            texte="Remplis tous les champs. Le nombre de places doit être entre 1 et 10.",
        ), 400

    with db() as conn:
        cur = cursor(conn)
        cur.execute("SELECT * FROM billets WHERE id=%s AND actif FOR UPDATE", (bid,))
        b = cur.fetchone()
        if not b or b["quantite_dispo"] < quantite:
            return render_page(
                "Places indisponibles", MESSAGE,
                titre="Oups, plus assez de places",
                texte="Il ne reste pas assez de places pour cette demande. Choisis un autre nombre ou un autre concert.",
            ), 409

        cur.execute(
            "UPDATE billets SET quantite_dispo = quantite_dispo - %s WHERE id=%s",
            (quantite, bid),
        )
        cur.execute(
            """INSERT INTO reservations (billet_id, nom, email, telephone, quantite)
               VALUES (%s, %s, %s, %s, %s) RETURNING id""",
            (bid, nom, email, telephone, quantite),
        )
        res_id = cur.fetchone()["id"]

    notify_contact(res_id, b, nom, email, telephone, quantite)

    return render_page(
        "Réservation enregistrée", MESSAGE,
        titre="Réservation enregistrée ✅",
        texte=f"Référence #{res_id}. Le vendeur te contactera par email ou téléphone pour le paiement et la remise des billets.",
    )


@app.route("/image/<int:iid>")
def image(iid):
    with db() as conn:
        cur = cursor(conn)
        cur.execute("SELECT mimetype, data FROM images WHERE id=%s", (iid,))
        row = cur.fetchone()
    if not row:
        abort(404)
    resp = Response(bytes(row["data"]), mimetype=row["mimetype"])
    resp.headers["Cache-Control"] = "public, max-age=86400"
    return resp


@app.route("/admin")
def admin():
    pwd = check_admin()
    with db() as conn:
        cur = cursor(conn)
        cur.execute("SELECT * FROM billets ORDER BY date_concert, id")
        billets = cur.fetchall()
        cur.execute("""
            SELECT r.*, b.artiste, b.date_concert, b.prix
            FROM reservations r JOIN billets b ON b.id = r.billet_id
            ORDER BY r.created_at DESC
        """)
        reservations = cur.fetchall()
    return render_page("Espace vendeur", ADMIN, pwd=pwd, billets=billets, reservations=reservations)


@app.route("/admin/ajouter", methods=["POST"])
def ajouter():
    pwd = check_admin()
    try:
        prix = float(request.form.get("prix", "").replace(",", "."))
        quantite = int(request.form.get("quantite_dispo", "0"))
        if prix <= 0 or quantite < 1:
            raise ValueError("Le prix et le nombre de places doivent être positifs.")
        image_id = save_image(request.files.get("image"))
    except ValueError as exc:
        return render_page("Erreur", MESSAGE, titre="Erreur", texte=str(exc)), 400

    with db() as conn:
        cursor(conn).execute(
            """INSERT INTO billets (artiste, date_concert, salle, ville, categorie, prix, quantite_dispo, image_id)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
            (
                request.form["artiste"].strip(),
                request.form["date_concert"],
                request.form["salle"].strip(),
                request.form.get("ville", "").strip(),
                request.form["categorie"].strip(),
                prix,
                quantite,
                image_id,
            ),
        )
    return redirect(url_for("admin", pwd=pwd))


@app.route("/admin/billet/<int:bid>/image", methods=["POST"])
def changer_image(bid):
    pwd = check_admin()
    try:
        image_id = save_image(request.files.get("image"))
    except ValueError as exc:
        return render_page("Erreur", MESSAGE, titre="Erreur", texte=str(exc)), 400
    if image_id:
        with db() as conn:
            cursor(conn).execute("UPDATE billets SET image_id=%s WHERE id=%s", (image_id, bid))
    return redirect(url_for("admin", pwd=pwd))


@app.route("/admin/billet/<int:bid>/toggle")
def toggle(bid):
    pwd = check_admin()
    with db() as conn:
        cursor(conn).execute("UPDATE billets SET actif = NOT actif WHERE id=%s", (bid,))
    return redirect(url_for("admin", pwd=pwd))


@app.route("/admin/reservation/<int:rid>/confirmer")
def confirmer(rid):
    pwd = check_admin()
    with db() as conn:
        cursor(conn).execute(
            "UPDATE reservations SET statut='confirmee' WHERE id=%s AND statut='en_attente'",
            (rid,),
        )
    return redirect(url_for("admin", pwd=pwd))


@app.route("/admin/reservation/<int:rid>/annuler")
def annuler(rid):
    pwd = check_admin()
    with db() as conn:
        cur = cursor(conn)
        cur.execute("SELECT * FROM reservations WHERE id=%s FOR UPDATE", (rid,))
        r = cur.fetchone()
        if r and r["statut"] != "annulee":
            cur.execute("UPDATE reservations SET statut='annulee' WHERE id=%s", (rid,))
            cur.execute(
                "UPDATE billets SET quantite_dispo = quantite_dispo + %s WHERE id=%s",
                (r["quantite"], r["billet_id"]),
            )
    return redirect(url_for("admin", pwd=pwd))


if __name__ == "__main__":
    app.run(debug=True)
