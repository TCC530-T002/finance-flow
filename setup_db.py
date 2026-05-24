from app import create_app, db
from app.models import Usuario

app = create_app()

def setup():
    with app.app_context():
        # Cria as tabelas se não existirem
        db.create_all()

        # Lista de usuários para criar
        usuarios = [
            # Admin: Acesso total (Financeiro / Sênior)
            {"user": "financeiro_adm", "pass": "admin123", "perfil": "admin", "unidade": "Todas"},
            
            # Gerentes de Unidade: Acesso restrito
            {"user": "gerente_sumare", "pass": "sumare2026", "perfil": "gerente", "unidade": "Sumaré"},
            {"user": "gerente_jaboatao", "pass": "jaboatao2026", "perfil": "gerente", "unidade": "Jaboatão"},
            {"user": "gerente_manaus", "pass": "manaus2026", "perfil": "gerente", "unidade": "Manaus"}
        ]

        for u in usuarios:
            # Verifica se o usuário já existe para não duplicar
            if not Usuario.query.filter_by(username=u["user"]).first():
                novo_usuario = Usuario(
                    username=u["user"],
                    senha=u["pass"], # Nota: Em produção usaríamos hash de senha
                    perfil=u["perfil"],
                    unidade_acesso=u["unidade"]
                )
                db.session.add(novo_usuario)
        
        db.session.commit()
        print("Base de dados configurada e usuários criados com sucesso!")

if __name__ == "__main__":
    setup()