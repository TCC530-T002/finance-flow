from app import create_app, db
from app.models import Usuario, Permissao

app = create_app()

with app.app_context():
    print("\n--- INICIANDO ATUALIZAÇÃO DE PERMISSÕES E ADMIN ---")

    # 1. LISTA COMPLETA DE PERMISSÕES DO SISTEMA
    todas_permissoes = [
        # Acessos Gerais
        ('ADMIN', 'Acesso total a usuários e configurações'),
        ('UPLOAD', 'Pode importar planilhas Excel'),
        ('EXCLUIR_DADOS', 'Pode limpar a base de dados'),
        
        # Dashboards
        ('VER_VISAO_GERAL', 'Pode visualizar o Mapa e KPIs Nacionais'),
        ('VER_BRIDGE', 'Pode ver o Dashboard Executivo (Bridge)'),
        ('VER_TABELA', 'Pode ver a Tabela Detalhada'),
        
        # Simulador de Horas Extras
        ('SIMULADOR', 'Acesso ao Simulador de Viabilidade de Horas Extras'),
        ('CONFIG_SIMULADOR', 'Pode gerenciar Cargos, Atividades e Parâmetros')
    ]

    print(f"1. Verificando {len(todas_permissoes)} permissões no banco...")
    
    # Cria as permissões que ainda não existem
    for cod, desc in todas_permissoes:
        perm = Permissao.query.filter_by(nome=cod).first()
        if not perm:
            novo_perm = Permissao(nome=cod, descricao=desc)
            db.session.add(novo_perm)
            print(f"   [+] Permissão CRIADA: {cod}")
        else:
            # Opcional: Atualiza a descrição se mudou
            perm.descricao = desc 
            print(f"   [OK] Permissão já existe: {cod}")
    
    db.session.commit()

    # 2. CONFIGURAR SUPER ADMIN
    print("\n2. Configurando usuário 'admin'...")
    usuario_admin = Usuario.query.filter_by(username='admin').first()

    if not usuario_admin:
        # Se não existe, cria do zero
        usuario_admin = Usuario(username='admin', unidade_acesso='Todas')
        usuario_admin.set_senha('admin1234') # Senha Padrão
        db.session.add(usuario_admin)
        print("   [+] Usuário 'admin' CRIADO com senha 'admin1234'.")
    else:
        print("   [.] Usuário 'admin' encontrado.")

    # 3. DAR PODER TOTAL AO ADMIN
    # Pega todas as permissões do banco agora que garantimos que elas existem
    perms_banco = Permissao.query.all()
    
    # Limpa as permissões atuais dele para evitar duplicação e garante que tenha todas
    usuario_admin.permissoes = [] 
    
    for p in perms_banco:
        usuario_admin.permissoes.append(p)
    
    db.session.commit()
    
    print(f"\n   [SUCESSO] O usuário 'admin' agora possui {len(usuario_admin.permissoes)} permissões (Acesso Total).")
    print("--- FIM DO PROCESSO ---\n")