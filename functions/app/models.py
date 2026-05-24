from . import db
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
import pyotp 
from datetime import datetime # <- NOVO: Importação necessária para registrar a data do cenário
import pytz # <- NOVO: Importação para lidar com o fuso horário

def hora_brasilia():
    """Retorna a data e hora atual no fuso do Brasil"""
    fuso_br = pytz.timezone('America/Sao_Paulo')
    return datetime.now(fuso_br)

# Tabela de Associação (Muitos-para-Muitos)
usuario_permissoes = db.Table('usuario_permissoes',
    db.Column('usuario_id', db.Integer, db.ForeignKey('usuario.id')),
    db.Column('permissao_id', db.Integer, db.ForeignKey('permissao.id'))
)

class Permissao(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(50), unique=True)
    descricao = db.Column(db.String(100))
    def __repr__(self): return self.nome

class Usuario(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100), unique=True, nullable=False)
    senha_hash = db.Column(db.String(200), nullable=False)
    unidade_acesso = db.Column(db.String(100))
    totp_secret = db.Column(db.String(32))
    permissoes = db.relationship('Permissao', secondary=usuario_permissoes, backref='usuarios')

    def set_senha(self, senha): self.senha_hash = generate_password_hash(senha)
    def verificar_senha(self, senha): return check_password_hash(self.senha_hash, senha)
    def get_totp_uri(self): return pyotp.totp.TOTP(self.totp_secret).provisioning_uri(name=self.username, issuer_name='FinFlow')
    def verify_totp(self, token): return pyotp.totp.TOTP(self.totp_secret).verify(token, valid_window=1)
    def tem_permissao(self, permissao_nome): return any(p.nome == permissao_nome for p in self.permissoes)

class LancamentoFinanceiro(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    unidade = db.Column(db.String(100))
    codigo_contabil = db.Column(db.String(50))
    nivel = db.Column(db.String(50))
    descricao_conta = db.Column(db.String(200))
    jan_o = db.Column(db.Float); jan_r = db.Column(db.Float)
    fev_o = db.Column(db.Float); fev_r = db.Column(db.Float)
    mar_o = db.Column(db.Float); mar_r = db.Column(db.Float)
    abr_o = db.Column(db.Float); abr_r = db.Column(db.Float)
    mai_o = db.Column(db.Float); mai_r = db.Column(db.Float)
    jun_o = db.Column(db.Float); jun_r = db.Column(db.Float)
    jul_o = db.Column(db.Float); jul_r = db.Column(db.Float)
    ago_o = db.Column(db.Float); ago_r = db.Column(db.Float)
    set_o = db.Column(db.Float); set_r = db.Column(db.Float)
    out_o = db.Column(db.Float); out_r = db.Column(db.Float)
    nov_o = db.Column(db.Float); nov_r = db.Column(db.Float)
    dez_o = db.Column(db.Float); dez_r = db.Column(db.Float)
    total_o = db.Column(db.Float); total_r = db.Column(db.Float)

# --- TABELAS PARA O SIMULADOR ---

class ParametrosSimulador(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    divisor_horas = db.Column(db.Float, default=212.5)
    encargos_percentual = db.Column(db.Float, default=76.70)
    dsr_dias_uteis = db.Column(db.Float, default=21.0)
    dsr_dias_dsr = db.Column(db.Float, default=8.0)
    custo_taxi = db.Column(db.Float, default=0.0) # Valor unitário do taxi

class Cargo(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(100), nullable=False)
    salario_base = db.Column(db.Float, nullable=False) # Agora guardamos o Salário Mensal

class Atividade(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(100), nullable=False)
    valor_unitario = db.Column(db.Float, nullable=False)

# --- NOVAS TABELAS: GESTÃO DE CENÁRIOS E PDCA ---

class CenarioTurno(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(150), nullable=False)
    data_criacao = db.Column(db.DateTime, default=hora_brasilia)
    status = db.Column(db.String(20), default='Pendente') # Pode ser 'Pendente' (só plan) ou 'Fechado' (com real)
    
    # Relação: Um cenário possui vários itens (linhas da tabela)
    itens = db.relationship('ItemCenario', backref='cenario', lazy=True, cascade="all, delete-orphan")

class ItemCenario(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    cenario_id = db.Column(db.Integer, db.ForeignKey('cenario_turno.id'), nullable=False)
    
    atividade_nome = db.Column(db.String(100), nullable=False)
    
    # Colunas de SIMULAÇÃO (O Plano)
    volume_plan = db.Column(db.Float, default=0.0)
    pessoas_plan = db.Column(db.Integer, default=0)
    receita_plan = db.Column(db.Float, default=0.0)
    custo_plan = db.Column(db.Float, default=0.0)
    lucro_plan = db.Column(db.Float, default=0.0)
    equipe_plan = db.Column(db.Text, nullable=True) # NOVO: Guarda a lista da equipa planeada em JSON
    
    # Colunas de FECHAMENTO (O Real)
    volume_real = db.Column(db.Float, nullable=True)
    pessoas_real = db.Column(db.Integer, nullable=True)
    receita_real = db.Column(db.Float, nullable=True)
    custo_real = db.Column(db.Float, nullable=True)
    lucro_real = db.Column(db.Float, nullable=True)
    equipe_real = db.Column(db.Text, nullable=True) # NOVO: Guarda a lista da equipa que realmente trabalhou
    
    # --- NOVA TABELA: GESTÃO DE PESSOAS (HEADCOUNT) ---

class Headcount(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    unidade = db.Column(db.String(50), nullable=False) # Sumaré, Jaboatão, Manaus
    mes = db.Column(db.String(10), nullable=False) # Ex: 'jan', 'fev', 'mar'
    cenario = db.Column(db.String(20), nullable=False) # 'Orçado' ou 'Real'
    
    # Dados da Planilha
    matricula = db.Column(db.String(50))
    nome_completo = db.Column(db.String(150))
    contrato = db.Column(db.String(50)) # Efetivo, Temporário, etc.
    centro_custo = db.Column(db.String(100))
    turno = db.Column(db.String(50))
    setor = db.Column(db.String(100))
    cargo = db.Column(db.String(100))
    segmento = db.Column(db.String(100))
    
    # Data de registro no sistema
    data_upload = db.Column(db.DateTime, default=hora_brasilia)