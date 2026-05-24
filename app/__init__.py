from flask import Flask, request, session # <-- NOVO: request e session adicionados
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_migrate import Migrate
from flask_babel import Babel  # <-- NOVO: Importação do Babel

# Tenta importar config, se não existir usa padrão
try:
    from config import Config
except ImportError:
    Config = None

# 1. CRIAÇÃO DAS EXTENSÕES (GLOBAIS)
db = SQLAlchemy()
login_manager = LoginManager()
limiter = Limiter(key_func=get_remote_address)
migrate = Migrate()
babel = Babel()  # <-- NOVO: Instância do Babel

def create_app():
    app = Flask(__name__)
    
    # Configurações
    if Config:
        app.config.from_object(Config)
    else:
        app.config['SECRET_KEY'] = 'chave_secreta_padrao'
        app.config['SQLALCHEMY_DATABASE_URI'] = 'postgresql+psycopg2://postgres.pfrxrwsojbdmdkojyfzr:FinanceFlowLSL103KI@aws-1-sa-east-1.pooler.supabase.com:6543/postgres'
        app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

    # --- NOVO: Configurações do Babel ---
    app.config['BABEL_DEFAULT_LOCALE'] = 'pt'
    app.config['BABEL_SUPPORTED_LOCALES'] = ['pt', 'jp']

    def get_locale():
        # Tenta procurar na sessão o idioma escolhido, senão usa o padrão do navegador
        return session.get('idioma', request.accept_languages.best_match(app.config['BABEL_SUPPORTED_LOCALES']))
    # ------------------------------------

    # 2. INICIALIZAÇÃO DAS EXTENSÕES COM O APP
    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    limiter.init_app(app)
    babel.init_app(app, locale_selector=get_locale) # <-- NOVO: Inicializa o Babel com o app
    
    # Define qual é a página de login para redirecionamento
    login_manager.login_view = 'login'

    # --- USER LOADER ---
    # Importamos o modelo DENTRO da função para evitar erro circular
    from .models import Usuario

    @login_manager.user_loader
    def load_user(user_id):
        # Busca o usuário pelo ID armazenado na sessão
        return Usuario.query.get(int(user_id))
    # -----------------------------------------

    # 3. IMPORTAÇÃO E REGISTRO DAS ROTAS
    from . import routes
    
    # Passamos o 'limiter' para as rotas usarem
    routes.init_routes(app, limiter)

    return app