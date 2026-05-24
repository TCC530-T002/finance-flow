from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_migrate import Migrate  # <-- NOVO: Importação do Migrate
from werkzeug.middleware.proxy_fix import ProxyFix

# Tenta importar config, se não existir usa padrão
try:
    from config import Config
except ImportError:
    Config = None

# 1. CRIAÇÃO DAS EXTENSÕES (GLOBAIS)
db = SQLAlchemy()
login_manager = LoginManager()
limiter = Limiter(key_func=get_remote_address)
migrate = Migrate()  # <-- NOVO: Instância do Migrate

def create_app():
    app = Flask(__name__)

    # --- ESSENCIAL PARA FIREBASE/GOOGLE CLOUD ---
    # Isso faz o Flask entender que está atrás de um proxy seguro
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)
    
    # Configurações
    if Config:
        app.config.from_object(Config)
    else:
        app.config['SECRET_KEY'] = 'chave_secreta_padrao'
        app.config['SQLALCHEMY_DATABASE_URI'] = 'postgresql+pg8000://postgres.pfrxrwsojbdmdkojyfzr:FinanceFlowLSL103KI@aws-1-sa-east-1.pooler.supabase.com:6543/postgres'
        app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

    # --- NOVO: Configurações de Sessão para Firebase ---
    # Isso impede que o navegador descarte o login após o 2FA
    app.config.update(
        SESSION_COOKIE_NAME='__session',
        SESSION_COOKIE_SECURE=True,    # Obrigatório para HTTPS (Firebase)
        SESSION_COOKIE_HTTPONLY=True, 
        SESSION_COOKIE_SAMESITE='Lax', # Permite manter a sessão entre redirecionamentos
        USE_X_SENDFILE=True, # Ajuda na performance de arquivos estáticos na nuvem
        PERMANENT_SESSION_LIFETIME=1800 # Sessão dura 30 minutos
    )
    # --------------------------------------------------


    # 2. INICIALIZAÇÃO DAS EXTENSÕES COM O APP
    db.init_app(app)
    migrate.init_app(app, db)  # <-- NOVO: Inicializa o Migrate com o app e o banco
    login_manager.init_app(app)
    limiter.init_app(app)
    
    # Define qual é a página de login para redirecionamento
    login_manager.login_view = 'login'
    login_manager.session_protection = None # <-- MUDE PARA NONE TEMPORARIAMENTE
    # O 'strong' pode estar derrubando a sessão no Firebase devido ao IP rotativo do Google

    # --- USER LOADER ---
    # Importamos o modelo DENTRO da função para evitar erro circular
    from .models import Usuario

    @login_manager.user_loader
    def load_user(user_id):
        try:
            return db.session.get(Usuario, int(user_id)) # Forma mais moderna e estável
        except:
            return None

    from . import routes
    routes.init_routes(app, limiter)

    return app