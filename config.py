import os
from datetime import timedelta
from dotenv import load_dotenv

# Carrega as variáveis do arquivo .env (O Cofre)
load_dotenv()

class Config:
    # 1. SECRET_KEY
    # Busca no .env. Se não achar, usa a string padrão (fallback)
    SECRET_KEY = os.getenv('SECRET_KEY', 'chave-padrao-desenvolvimento')
    
    # 2. Banco de Dados
    SQLALCHEMY_DATABASE_URI = os.getenv('DATABASE_URL', 'sqlite:///finflow.db')
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # 3. Segurança de Cookies
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    
    # AQUI ESTÁ O PULO DO GATO:
    # O .env retorna texto. Precisamos verificar se o texto é 'True'.
    # Se no .env estiver escrito False (ou não existir), isso vira False (permite HTTP).
    SESSION_COOKIE_SECURE = os.getenv('SESSION_COOKIE_SECURE', 'False').lower() == 'true'
    
    # 4. Tempo de Sessão
    PERMANENT_SESSION_LIFETIME = timedelta(minutes=30)