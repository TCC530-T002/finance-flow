from app import create_app, db
import os

app = create_app()
with app.app_context():
    db.drop_all()
    db.create_all()
    print("Banco recriado com novas tabelas!")
    # Lembre-se de rodar criar_admin.py e atualizar_permissoes.py depois!