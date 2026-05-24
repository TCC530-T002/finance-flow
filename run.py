import sys
import os

# Força o Python a reconhecer a pasta atual
base_path = os.path.abspath(os.path.dirname(__file__))
sys.path.insert(0, base_path)

from app import create_app

app = create_app()

if __name__ == "__main__":
    # O host='0.0.0.0' libera o acesso para outros dispositivos na rede
    app.run(host='0.0.0.0', port=5000, debug=True)
    
from config import Config
app.config.from_object(Config)