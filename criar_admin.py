from app import create_app, db
from app.models import Usuario, Permissao

app = create_app()

with app.app_context():
    print("--- INICIANDO PROCESSO DE SUPER ADMIN ---")

    # 1. Garantir que as Permissões existam
    permissoes_padrao = [
        ('ADMIN', 'Acesso total a usuários e configurações'),
        ('UPLOAD', 'Pode importar planilhas Excel'),
        ('EXCLUIR_DADOS', 'Pode limpar a base de dados'),
        ('VER_BRIDGE', 'Pode ver o Dashboard Executivo (Bridge)'),
        ('VER_TABELA', 'Pode ver a Tabela Detalhada'),
        ('VER_VISAO_GERAL', 'Pode ver a Visão Geral (Mapa)')
    ]

    print("1. Verificando lista de permissões...")
    for cod, desc in permissoes_padrao:
        if not Permissao.query.filter_by(nome=cod).first():
            p = Permissao(nome=cod, descricao=desc)
            db.session.add(p)
            print(f"   [+] Permissão criada: {cod}")
    db.session.commit()

    # 2. Criar ou Recuperar o Usuário 'admin'
    print("\n2. Configurando usuário 'admin'...")
    usuario_admin = Usuario.query.filter_by(username='admin').first()

    if not usuario_admin:
        usuario_admin = Usuario(username='admin', unidade_acesso='Todas')
        usuario_admin.set_senha('admin1234') # <--- SENHA INICIAL AQUI
        db.session.add(usuario_admin)
        print("   [+] Usuário 'admin' criado com senha 'admin1234'.")
    else:
        print("   [.] Usuário 'admin' já existe. Atualizando permissões...")

    # 3. Dar TODAS as permissões para ele (Super Poderes)
    todas_permissoes = Permissao.query.all()
    
    # Limpa as atuais para não duplicar e adiciona todas
    usuario_admin.permissoes = [] 
    for p in todas_permissoes:
        usuario_admin.permissoes.append(p)
    
    db.session.commit()
    print(f"   [OK] O usuário 'admin' agora tem {len(todas_permissoes)} permissões (Acesso Total).")
    
    print("\n--- CONCLUÍDO! ---")
    print("Use: admin / admin1234")