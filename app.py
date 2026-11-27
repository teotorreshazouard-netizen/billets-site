import os
from flask import Flask, request, redirect, render_template_string, abort

app = Flask(__name__)
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "change-moi")
app.secret_key = os.getenv("SECRET_KEY", "change-cette-cle")

# Stock en mémoire pour commencer. Plus tard : base de données.
billets = [
    {"id": 1, "artiste": "Exemple Artiste", "date": "2027-03-15",
     "salle": "Zénith de Paris", "categorie": "Fosse", "prix": 85,
     "quantite": 2, "disponible": True},
]
next_id = 2

PAGE = """
<!doctype html>
<html lang="fr"><head><meta charset="utf-8">
<title>Billets disponibles</title>
<style>
body{font-family:Arial;max-width:800px;margin:auto;padding:20px;background:#f7f7f9}
.card{background:#fff;padding:16px;border-radius:10px;margin-bottom:12px;box-shadow:0 1px 4px #0001}
.prix{font-size:1.2em;font-weight:bold;color:#2e7d32}
.vendu{opacity:.5}
</style></head><body>
<h1>🎟️ Billets disponibles</h1>
{% for b in billets if b.disponible and b.quantite > 0 %}
  <div class="card">
    <h2>{{ b.artiste }}</h2>
    <p>📅 {{ b.date }} · 📍 {{ b.salle }} · {{ b.categorie }}</p>
    <p class="prix">{{ b.prix }} € · {{ b.quantite }} place(s)</p>
  </div>
{% else %}
  <p>Aucun billet disponible pour le moment.</p>
{% endfor %}
</body></html>
"""

ADMIN = """
<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><title>Admin</title></head>
<body style="font-family:Arial;max-width:800px;margin:auto;padding:20px">
<h1>Gestion des billets</h1>
<form method="post" action="/admin/ajouter">
  <input type="hidden" name="pwd" value="{{ pwd }}">
  <input name="artiste" placeholder="Artiste" required>
  <input name="date" type="date" required>
  <input name="salle" placeholder="Salle" required>
  <input name="categorie" placeholder="Catégorie (ex: Fosse)" required>
  <input name="prix" type="number" step="0.01" placeholder="Prix €" required>
  <input name="quantite" type="number" min="1" value="1" required>
  <button>Ajouter</button>
</form>
<h2>Stock</h2>
<ul>
{% for b in billets %}
  <li>{{ b.artiste }} · {{ b.date }} · {{ b.prix }} € · {{ b.quantite }} place(s)
    {% if b.disponible %}<a href="/admin/toggle/{{ b.id }}?pwd={{ pwd }}">Retirer de la vente</a>
    {% else %}<em>(retiré)</em>{% endif %}
  </li>
{% endfor %}
</ul>
</body></html>
"""


@app.route("/")
def index():
    return render_template_string(PAGE, billets=billets)


@app.route("/admin")
def admin():
    pwd = request.args.get("pwd", "")
    if pwd != ADMIN_PASSWORD:
        abort(403)
    return render_template_string(ADMIN, billets=billets, pwd=pwd)


@app.route("/admin/ajouter", methods=["POST"])
def ajouter():
    global next_id
    if request.form.get("pwd") != ADMIN_PASSWORD:
        abort(403)
    billets.append({
        "id": next_id,
        "artiste": request.form["artiste"],
        "date": request.form["date"],
        "salle": request.form["salle"],
        "categorie": request.form["categorie"],
        "prix": float(request.form["prix"]),
        "quantite": int(request.form["quantite"]),
        "disponible": True,
    })
    next_id += 1
    return redirect(f"/admin?pwd={request.form['pwd']}")


@app.route("/admin/toggle/<int:bid>")
def toggle(bid):
    if request.args.get("pwd") != ADMIN_PASSWORD:
        abort(403)
    for b in billets:
        if b["id"] == bid:
            b["disponible"] = not b["disponible"]
    return redirect(f"/admin?pwd={request.args.get('pwd')}")


if __name__ == "__main__":
    app.run(debug=True)