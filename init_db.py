from app import create_app, db
from app.models import Usuario
import os

# Inicializa o sistema para que o banco de dados reconheça o contexto
app = create_app()

with app.app_context():
    # Caminho do banco de dados (geralmente fica na pasta 'instance')
    # Se quiser garantir que comece do zero, o comando abaixo apaga o anterior
    db_path = os.path.join(app.instance_path, 'database.db')
    if os.path.exists(db_path):
        os.remove(db_path)
        print("Banco de dados antigo removido.")

    # Cria as tabelas com a nova coluna 'senha_hash'
    db.create_all()
    
    # Cria o seu novo usuário de acesso profissional
    # Username: admin | Senha: admin123
    if not Usuario.query.filter_by(username='admin').first():
        usuario = Usuario(username='admin', unidade_acesso='Todas')
        usuario.set_senha('admin123') 
        db.session.add(usuario)
        db.session.commit()
        print("-" * 30)
        print("SUCESSO!")
        print("Banco de dados criado com a nova estrutura.")
        print("Usuário 'admin' cadastrado com senha criptografada.")
        print("-" * 30)