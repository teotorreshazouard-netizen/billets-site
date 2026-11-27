import os
from contextlib import contextmanager

import psycopg2
import psycopg2.extras
from flask import Flask, request, redirect, render_template_string, abort, url_for

app = Flask(__name__)
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "change-moi")
app.secret_key = os.getenv("SECRET_KEY", "change-cette-cle")
MAX_PAR_COMMANDE = 10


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
            CREATE TABLE IF NOT EXISTS billets (
                id SERIAL PRIMARY KEY,
                artiste TEXT NOT NULL,
                date_concert DATE NOT NULL,
                salle TEXT NOT NULL,
                categorie TEXT NOT NULL,
                prix NUMERIC(10,2) NOT NULL,
                quantite_dispo INTEGER NOT NULL,
                actif BOOLEAN NOT NULL DEFAULT TRUE
            )
        """)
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


BASE = """<!doctype html>
<html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{{ titre }}</title>
<style>
body{font-family:Arial,sans-serif;max-width:850px;margin:auto;padding:20px;background:#f7f7f9;color:#222}
a{color:#5865F2}
.card{display:block;background:#fff;padding:16px;border-radius:10px;margin-bottom:12px;box-shadow:0 1px 4px #0001;text-decoration:none;color:#222}
.prix{font-size:1.1em;font-weight:bold;color:#2e7d32}
.form{background:#fff;padding:16px;border-radius:10px;box-shadow:0 1px 4px #0001}
.form label{display:block;margin-bottom:10px}
.form input,.form select{display:block;width:100%;padding:8px;margin-top:4px;box-sizing:border-box}
button{background:#5865F2;color:#fff;border:0;padding:10px 18px;border-radius:6px;cursor:pointer;font-size:1em}
.note{font-size:.9em;color:#555}
table{width:100%;border-collapse:collapse;background:#fff;margin-bottom:24px}
th,td{padding:8px;border-bottom:1px solid #eee;text-align:left;font-size:.92em;vertical-align:top}
</style></head>
<body>{{ contenu|safe }}</body></html>"""


def render_page(page_titre, corps, **ctx):
    contenu = render_template_string(corps, **ctx)
    return render_template_string(BASE, titre=page_titre, contenu=contenu)

INDEX = """
<h1>🎟️ Billets disponibles</h1>
{% for b in billets %}
<a class="card" href="{{ url_for('billet', bid=b.id) }}">
  <h2>{{ b.artiste }}</h2>
  <p>📅 {{ b.date_concert.strftime('%d/%m/%Y') }} · 📍 {{ b.salle }} · {{ b.categorie }}</p>
  <p class="prix">{{ b.prix }} € · {{ b.quantite_dispo }} place(s) restante(s)</p>
</a>
{% else %}
<p>Aucun billet disponible pour le moment.</p>
{% endfor %}
"""

BILLET = """
<p><a href="{{ url_for('index') }}">← Retour aux billets</a></p>
<div class="card">
  <h2>{{ b.artiste }}</h2>
  <p>📅 {{ b.date_concert.strftime('%d/%m/%Y') }} · 📍 {{ b.salle }} · {{ b.categorie }}</p>
  <p class="prix">{{ b.prix }} € par place · {{ b.quantite_dispo }} place(s) disponible(s)</p>
</div>
{% if maxq > 0 %}
<h3>Réserver</h3>
<form method="post" action="{{ url_for('reserver', bid=b.id) }}" class="form">
  <label>Nom et prénom<input name="nom" required></label>
  <label>Email<input name="email" type="email" required></label>
  <label>Téléphone<input name="telephone" required></label>
  <label>Nombre de places
    <select name="quantite">
      {% for i in range(1, maxq + 1) %}<option value="{{ i }}">{{ i }}</option>{% endfor %}
    </select>
  </label>
  <p class="note">Ta réservation bloque les places. Le paiement se fait directement avec le vendeur, qui te contactera par email ou téléphone pour finaliser.</p>
  <button>Réserver</button>
</form>
{% else %}
<p>Plus de places disponibles pour ce concert.</p>
{% endif %}
"""

MESSAGE = """
<div class="card">
  <h2>{{ titre }}</h2>
  <p>{{ texte }}</p>
</div>
<p><a href="{{ url_for('index') }}">← Retour aux billets</a></p>
"""

ADMIN = """
<h1>Administration</h1>
<h2>Ajouter un billet</h2>
<form method="post" action="{{ url_for('ajouter') }}" class="form">
  <input type="hidden" name="pwd" value="{{ pwd }}">
  <label>Artiste<input name="artiste" required></label>
  <label>Date du concert<input name="date_concert" type="date" required></label>
  <label>Salle<input name="salle" required></label>
  <label>Catégorie (ex : Fosse, Gradin)<input name="categorie" required></label>
  <label>Prix par place (€)<input name="prix" required placeholder="ex : 85.00"></label>
  <label>Nombre de places<input name="quantite_dispo" type="number" min="1" required></label>
  <button>Ajouter</button>
</form>

<h2>Billets</h2>
<table>
  <tr><th>Artiste</th><th>Date</th><th>Salle</th><th>Prix</th><th>Places</th><th>État</th><th></th></tr>
  {% for b in billets %}
  <tr>
    <td>{{ b.artiste }}</td>
    <td>{{ b.date_concert.strftime('%d/%m/%Y') }}</td>
    <td>{{ b.salle }}</td>
    <td>{{ b.prix }} €</td>
    <td>{{ b.quantite_dispo }}</td>
    <td>{{ 'En vente' if b.actif else 'Retiré' }}</td>
    <td><a href="{{ url_for('toggle', bid=b.id, pwd=pwd) }}">{{ 'Retirer' if b.actif else 'Remettre en vente' }}</a></td>
  </tr>
  {% endfor %}
</table>

<h2>Réservations</h2>
<table>
  <tr><th>N°</th><th>Billet</th><th>Client</th><th>Contact</th><th>Places</th><th>Statut</th><th>Actions</th></tr>
  {% for r in reservations %}
  <tr>
    <td>#{{ r.id }}</td>
    <td>{{ r.artiste }}<br>{{ r.date_concert.strftime('%d/%m/%Y') }}</td>
    <td>{{ r.nom }}</td>
    <td>{{ r.email }}<br>{{ r.telephone }}</td>
    <td>{{ r.quantite }}</td>
    <td>{{ r.statut }}</td>
    <td>
      {% if r.statut == 'en_attente' %}<a href="{{ url_for('confirmer', rid=r.id, pwd=pwd) }}">Confirmer</a><br>{% endif %}
      {% if r.statut != 'annulee' %}<a href="{{ url_for('annuler', rid=r.id, pwd=pwd) }}">Annuler</a>{% endif %}
    </td>
  </tr>
  {% else %}
  <tr><td colspan="7">Aucune réservation pour le moment.</td></tr>
  {% endfor %}
</table>
"""


@app.route("/")
def index():
    with db() as conn:
        cur = cursor(conn)
        cur.execute("""
            SELECT * FROM billets
            WHERE actif AND quantite_dispo > 0
            ORDER BY date_concert
        """)
        billets = cur.fetchall()
    return render_page("Billets disponibles", INDEX, billets=billets)


@app.route("/billet/<int:bid>")
def billet(bid):
    with db() as conn:
        cur = cursor(conn)
        cur.execute("SELECT * FROM billets WHERE id=%s AND actif", (bid,))
        b = cur.fetchone()
    if not b:
        abort(404)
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
            "Formulaire incomplet",
            MESSAGE,
            titre="Formulaire incomplet",
            texte="Remplis tous les champs. Le nombre de places doit être entre 1 et 10.",
        ), 400

    with db() as conn:
        cur = cursor(conn)
        cur.execute("SELECT * FROM billets WHERE id=%s AND actif FOR UPDATE", (bid,))
        b = cur.fetchone()
        if not b or b["quantite_dispo"] < quantite:
            return render_page(
                "Places indisponibles",
                MESSAGE,
                titre="Places indisponibles",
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

    return render_page(
        "Réservation enregistrée",
        MESSAGE,
        titre="Réservation enregistrée ✅",
        texte=f"Référence : #{res_id}. Le vendeur te contactera par email ou téléphone pour le paiement et la remise des billets.",
    )


@app.route("/admin")
def admin():
    pwd = check_admin()
    with db() as conn:
        cur = cursor(conn)
        cur.execute("SELECT * FROM billets ORDER BY date_concert, id")
        billets = cur.fetchall()
        cur.execute("""
            SELECT r.*, b.artiste, b.date_concert
            FROM reservations r JOIN billets b ON b.id = r.billet_id
            ORDER BY r.created_at DESC
        """)
        reservations = cur.fetchall()
    return render_page("Administration", ADMIN, pwd=pwd, billets=billets, reservations=reservations)


@app.route("/admin/ajouter", methods=["POST"])
def ajouter():
    pwd = check_admin()
    try:
        prix = float(request.form["prix"].replace(",", "."))
        quantite = int(request.form["quantite_dispo"])
    except (ValueError, KeyError):
        abort(400)
    with db() as conn:
        cur = cursor(conn)
        cur.execute(
            """INSERT INTO billets (artiste, date_concert, salle, categorie, prix, quantite_dispo)
               VALUES (%s, %s, %s, %s, %s, %s)""",
            (
                request.form["artiste"].strip(),
                request.form["date_concert"],
                request.form["salle"].strip(),
                request.form["categorie"].strip(),
                prix,
                quantite,
            ),
        )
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
            # Rend les places au stock
            cur.execute(
                "UPDATE billets SET quantite_dispo = quantite_dispo + %s WHERE id=%s",
                (r["quantite"], r["billet_id"]),
            )
    return redirect(url_for("admin", pwd=pwd))


if __name__ == "__main__":
    app.run(debug=True)
