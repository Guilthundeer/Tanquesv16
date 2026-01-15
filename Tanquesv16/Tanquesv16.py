"""
================================================================================
SISTEMA DE VALIDAÇÃO DE MEDIÇÕES DE TANQUES - VERSÃO 9.0
Arquitetura: Clean Architecture + DDD
Melhorias: Consolidação de código, tratamento de erros aprimorado
================================================================================
"""

# =============================================================================
# ARQUIVO: core/dominio.py
# =============================================================================

from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional
import datetime

class StatusValidacao(Enum):
    OK = "OK"
    ALERTA = "ALERTA"
    CRITICO = "CRITICO"
    ERRO_LEITURA = "ERRO_LEITURA"

class FonteMedicao(Enum):
    MANUAL = "MANUAL"
    OCR = "OCR"
    TEAMS = "TEAMS"
    SISTEMA = "SISTEMA"
    IMPORTACAO = "IMPORTACAO"

class Turno(Enum):
    MANHA = "MANHA"
    TARDE = "TARDE"
    NOITE = "NOITE"

    @classmethod
    def obter_atual(cls) -> 'Turno':
        h = datetime.datetime.now().hour
        if 6 <= h < 14: return cls.MANHA
        if 14 <= h < 22: return cls.TARDE
        return cls.NOITE

@dataclass(frozen=True)
class Tanque:
    id: str
    posto_id: str
    combustivel: str
    capacidade: float
    
    def __post_init__(self):
        if self.capacidade <= 0:
            raise ValueError(f"Capacidade inválida para tanque {self.id}: {self.capacidade}")

@dataclass
class ExplicacaoValidacao:
    """Feedback didático para operador/gerente."""
    motivo_principal: str
    acao_recomendada: str
    possiveis_causas: List[str]
    severidade_texto: str

    def formatar_observacao_planilha(self) -> str:
        return f"[{self.severidade_texto}] {self.motivo_principal}. Ação: {self.acao_recomendada}"
    
    def formatar_completo(self) -> str:
        causas = ", ".join(self.possiveis_causas) if self.possiveis_causas else "N/A"
        return (f"{self.motivo_principal}\n"
                f"Ação: {self.acao_recomendada}\n"
                f"Causas possíveis: {causas}")

@dataclass
class MedicaoContexto:
    """Dados brutos da medição com contexto completo."""
    tanque: Tanque
    leitura_atual: float
    leitura_anterior: float
    turno: Turno
    operador: str
    fonte: FonteMedicao
    data_hora: datetime.datetime = field(default_factory=datetime.datetime.now)
    source_image_path: Optional[str] = None
    ocr_confidence: float = 0.0
    vendas_periodo: float = 0.0  # Preparado para integração futura
    descargas_periodo: float = 0.0

    @property
    def volume_esperado(self) -> float:
        """Calcula volume esperado baseado em movimentações."""
        return self.leitura_anterior + self.descargas_periodo - self.vendas_periodo

    @property
    def diferenca(self) -> float:
        return self.leitura_atual - self.volume_esperado
    
    def validar_consistencia(self) -> bool:
        """Valida consistência dos dados de entrada."""
        if self.leitura_atual < 0:
            return False
        if self.leitura_anterior < 0:
            return False
        if self.ocr_confidence < 0 or self.ocr_confidence > 1:
            return False
        return True

@dataclass
class ResultadoValidacao:
    """Resultado processado e imutável."""
    contexto: MedicaoContexto
    status: StatusValidacao
    diferenca_apurada: float
    explicacao: ExplicacaoValidacao
    id_validacao: str = field(default_factory=lambda: f"VAL-{int(datetime.datetime.now().timestamp())}")
    timestamp_validacao: datetime.datetime = field(default_factory=datetime.datetime.now)
    
    def to_dict(self) -> dict:
        """Serializa para dict (útil para logs/exports)."""
        return {
            'id': self.id_validacao,
            'timestamp': self.timestamp_validacao.isoformat(),
            'tanque_id': self.contexto.tanque.id,
            'posto_id': self.contexto.tanque.posto_id,
            'status': self.status.value,
            'leitura_atual': self.contexto.leitura_atual,
            'diferenca': self.diferenca_apurada,
            'observacao': self.explicacao.formatar_observacao_planilha()
        }

@dataclass
class EstoqueConsolidadoCombustivel:
    """Agregado por tipo de combustível."""
    posto_id: str
    combustivel: str
    volume_total: float
    capacidade_total: float
    tanques_contribuintes: List[str]
    status_geral: StatusValidacao
    
    @property
    def ocupacao_percentual(self) -> float:
        if self.capacidade_total <= 0:
            return 0.0
        return (self.volume_total / self.capacidade_total * 100)
    
    @property
    def volume_disponivel(self) -> float:
        return max(0, self.capacidade_total - self.volume_total)
    
    def necessita_abastecimento(self, limite_percentual: float = 20.0) -> bool:
        """Verifica se está abaixo do limite crítico."""
        return self.ocupacao_percentual < limite_percentual


# =============================================================================
# ARQUIVO: core/interfaces.py
# =============================================================================

from typing import Protocol, List
from core.dominio import ResultadoValidacao, Tanque

class RepositorioDados(Protocol):
    """Contrato para persistência de dados."""
    
    def conectar(self) -> bool:
        """Estabelece conexão com a fonte de dados."""
        ...
    
    def obter_ultima_leitura(self, posto_id: str, tanque_id: str) -> float:
        """Recupera última leitura válida do tanque."""
        ...
    
    def obter_configuracao_tanque(self, posto_id: str, tanque_id: str) -> Tanque:
        """Recupera metadados do tanque."""
        ...
    
    def salvar_medicao(self, resultado: ResultadoValidacao) -> bool:
        """Persiste medição validada."""
        ...
    
    def listar_tanques(self, posto_id: str) -> List[Tanque]:
        """Lista todos os tanques de um posto."""
        ...

class ServicoNotificacao(Protocol):
    """Contrato para envio de alertas."""
    
    def enviar_alerta(self, resultado: ResultadoValidacao) -> None:
        """Envia notificação de alerta."""
        ...
    
    def enviar_relatorio_consolidado(self, posto_id: str, dados: dict) -> None:
        """Envia relatório consolidado."""
        ...

class ServicoOCR(Protocol):
    """Contrato para extração de texto/números de imagens."""
    
    def extrair_texto(self, caminho_imagem: str) -> str:
        """Extrai texto completo da imagem."""
        ...
    
    def extrair_numero(self, caminho_imagem: str) -> float:
        """Extrai valor numérico específico."""
        ...
    
    def validar_qualidade_imagem(self, caminho_imagem: str) -> tuple[bool, float]:
        """Verifica se imagem tem qualidade adequada. Retorna (é_válida, confiança)."""
        ...


# =============================================================================
# ARQUIVO: core/validacao.py
# =============================================================================

import logging
from typing import Dict, Optional, List
from core.dominio import (
    MedicaoContexto, ResultadoValidacao, StatusValidacao, 
    ExplicacaoValidacao, Turno, FonteMedicao, EstoqueConsolidadoCombustivel, Tanque
)
from core.interfaces import RepositorioDados, ServicoNotificacao

logger = logging.getLogger("CoreValidacao")

class ErroValidacao(Exception):
    """Exceção customizada para erros de validação."""
    pass

class ProcessadorValidacao:
    """
    Orquestrador central de validação.
    Não acopla com tecnologias específicas.
    """
    
    # Configurações de regras de negócio
    TOLERANCIA_PADRAO_LITROS = 500.0
    TOLERANCIA_CRITICA_MULTIPLICADOR = 2.0
    LIMITE_CRITICO_ESTOQUE_PERCENTUAL = 15.0
    LIMITE_ALERTA_ESTOQUE_PERCENTUAL = 25.0
    
    def __init__(self, repositorio: RepositorioDados, 
                 notificador: Optional[ServicoNotificacao] = None, 
                 modo_auditoria: bool = False):
        self.repo = repositorio
        self.notificador = notificador
        self.modo_auditoria = modo_auditoria
        self._memoria_tanques: Dict[str, ResultadoValidacao] = {}
        self._historico_sessao: List[ResultadoValidacao] = []

    def processar_medicao(self, posto_id: str, tanque_id: str, leitura: float, 
                         operador: str, fonte: FonteMedicao, 
                         img_path: Optional[str] = None,
                         ocr_confidence: float = 0.0) -> ResultadoValidacao:
        """Fluxo principal de processamento."""
        
        try:
            # 1. Recuperar Metadados e Histórico
            tanque = self._obter_tanque_seguro(posto_id, tanque_id)
            leitura_anterior = self._obter_leitura_anterior_segura(posto_id, tanque_id)
            
            # 2. Montar Contexto
            ctx = MedicaoContexto(
                tanque=tanque,
                leitura_atual=leitura,
                leitura_anterior=leitura_anterior,
                turno=Turno.obter_atual(),
                operador=operador,
                fonte=fonte,
                source_image_path=img_path,
                ocr_confidence=ocr_confidence
            )
            
            # 3. Validar consistência
            if not ctx.validar_consistencia():
                raise ErroValidacao(f"Dados inconsistentes para tanque {tanque_id}")
            
            # 4. Aplicar Regras de Negócio
            resultado = self._aplicar_regras(ctx)
            
            # 5. Armazenar em cache
            key = f"{posto_id}_{tanque_id}"
            self._memoria_tanques[key] = resultado
            self._historico_sessao.append(resultado)
            
            # 6. Persistência
            self._persistir_resultado(resultado)
            
            # 7. Notificação
            self._notificar_se_necessario(resultado)
            
            return resultado
            
        except Exception as e:
            logger.error(f"Erro ao processar medição {tanque_id}: {e}")
            raise

    def _obter_tanque_seguro(self, posto_id: str, tanque_id: str) -> Tanque:
        """Recupera configuração do tanque com tratamento de erro."""
        try:
            return self.repo.obter_configuracao_tanque(posto_id, tanque_id)
        except Exception as e:
            logger.error(f"Erro ao buscar configuração do tanque {tanque_id}: {e}")
            # Retorna configuração padrão (fallback)
            return Tanque(
                id=tanque_id, 
                posto_id=posto_id, 
                combustivel="DESCONHECIDO", 
                capacidade=30000.0
            )

    def _obter_leitura_anterior_segura(self, posto_id: str, tanque_id: str) -> float:
        """Recupera última leitura com tratamento de erro."""
        try:
            return self.repo.obter_ultima_leitura(posto_id, tanque_id)
        except Exception as e:
            logger.warning(f"Erro ao buscar leitura anterior de {tanque_id}: {e}. Usando 0.")
            return 0.0

    def _aplicar_regras(self, ctx: MedicaoContexto) -> ResultadoValidacao:
        """Aplica as regras de negócio puras."""
        diff = ctx.diferenca
        abs_diff = abs(diff)
        
        # Regra 1: Volume Negativo
        if ctx.leitura_atual < 0:
            return self._criar_resultado(
                ctx, StatusValidacao.CRITICO, diff,
                "Volume negativo detectado",
                "Verificar calibração do sensor ou erro de digitação",
                ["Falha no sensor", "Erro humano", "Tanque vazio com leitura incorreta"]
            )
        
        # Regra 2: Transbordo
        if ctx.leitura_atual > ctx.tanque.capacidade:
            excesso = ctx.leitura_atual - ctx.tanque.capacidade
            return self._criar_resultado(
                ctx, StatusValidacao.CRITICO, diff,
                f"Volume acima da capacidade ({ctx.tanque.capacidade}L) em {excesso:.1f}L",
                "INTERROMPER DESCARGAS IMEDIATAMENTE. Verificar vazamento",
                ["Descarga excessiva", "Erro no cadastro da capacidade", "Sensor descalibrado"]
            )
        
        # Regra 3: Variação fora da Tolerância
        tolerancia = self.TOLERANCIA_PADRAO_LITROS
        tolerancia_critica = tolerancia * self.TOLERANCIA_CRITICA_MULTIPLICADOR
        
        if abs_diff > tolerancia:
            tipo = "Sobra" if diff > 0 else "Falta"
            severidade = StatusValidacao.CRITICO if abs_diff > tolerancia_critica else StatusValidacao.ALERTA
            
            return self._criar_resultado(
                ctx, severidade, diff,
                f"{tipo} física de {abs_diff:.1f}L (tolerância: {tolerancia}L)",
                f"Auditar {'descargas' if diff > 0 else 'vendas'} do período. Verificar {'calibração' if diff > 0 else 'vazamento'}",
                [
                    "Venda não registrada" if diff < 0 else "Descarga não lançada",
                    "Vazamento" if diff < 0 else "Erro de medição anterior",
                    "Furto" if diff < 0 else "Dilatação térmica"
                ]
            )
        
        # Regra 4: Alerta de Estoque Baixo
        ocupacao = (ctx.leitura_atual / ctx.tanque.capacidade) * 100
        if ocupacao < self.LIMITE_CRITICO_ESTOQUE_PERCENTUAL:
            return self._criar_resultado(
                ctx, StatusValidacao.ALERTA, diff,
                f"Estoque crítico: {ocupacao:.1f}% da capacidade",
                "Programar reabastecimento urgente",
                ["Vendas acima do previsto", "Atraso no cronograma de entregas"]
            )
        
        # Tudo OK
        return self._criar_resultado(
            ctx, StatusValidacao.OK, diff,
            "Variação dentro da normalidade",
            "Nenhuma ação necessária",
            []
        )

    def _criar_resultado(self, ctx: MedicaoContexto, status: StatusValidacao, 
                        diff: float, motivo: str, acao: str, causas: List[str]) -> ResultadoValidacao:
        """Factory method para criar ResultadoValidacao."""
        severidade_map = {
            StatusValidacao.OK: "NORMAL",
            StatusValidacao.ALERTA: "ALERTA",
            StatusValidacao.CRITICO: "CRÍTICO",
            StatusValidacao.ERRO_LEITURA: "ERRO"
        }
        
        return ResultadoValidacao(
            contexto=ctx,
            status=status,
            diferenca_apurada=diff,
            explicacao=ExplicacaoValidacao(
                motivo_principal=motivo,
                acao_recomendada=acao,
                possiveis_causas=causas,
                severidade_texto=severidade_map[status]
            )
        )

    def _persistir_resultado(self, resultado: ResultadoValidacao) -> None:
        """Persiste ou registra em auditoria."""
        if self.modo_auditoria:
            logger.info(f"[AUDITORIA] {resultado.id_validacao}: {resultado.status.value}")
        else:
            try:
                sucesso = self.repo.salvar_medicao(resultado)
                if sucesso:
                    logger.info(f"✓ Medição salva: {resultado.contexto.tanque.id}")
                else:
                    logger.error(f"✗ Falha ao salvar: {resultado.contexto.tanque.id}")
            except Exception as e:
                logger.error(f"Erro crítico ao persistir {resultado.contexto.tanque.id}: {e}")

    def _notificar_se_necessario(self, resultado: ResultadoValidacao) -> None:
        """Envia notificações para casos de alerta ou crítico."""
        if not self.notificador:
            return
        
        if resultado.status in [StatusValidacao.ALERTA, StatusValidacao.CRITICO]:
            try:
                self.notificador.enviar_alerta(resultado)
                logger.info(f"📢 Alerta enviado para {resultado.contexto.tanque.id}")
            except Exception as e:
                logger.error(f"Erro ao enviar notificação: {e}")

    def consolidar_estoque(self, posto_id: str) -> Dict[str, EstoqueConsolidadoCombustivel]:
        """Gera relatório consolidado por combustível."""
        agrupamento = {}
        
        for res in self._memoria_tanques.values():
            if res.contexto.tanque.posto_id != posto_id:
                continue
            
            comb = res.contexto.tanque.combustivel
            if comb not in agrupamento:
                agrupamento[comb] = {
                    "vol": 0.0, "cap": 0.0, "tanques": [], 
                    "status_pior": StatusValidacao.OK
                }
            
            dados = agrupamento[comb]
            dados["vol"] += res.contexto.leitura_atual
            dados["cap"] += res.contexto.tanque.capacidade
            dados["tanques"].append(res.contexto.tanque.id)
            
            # Degradação de status
            if res.status == StatusValidacao.CRITICO:
                dados["status_pior"] = StatusValidacao.CRITICO
            elif res.status == StatusValidacao.ALERTA and dados["status_pior"] != StatusValidacao.CRITICO:
                dados["status_pior"] = StatusValidacao.ALERTA
        
        # Monta objetos finais
        resultado = {}
        for comb, d in agrupamento.items():
            resultado[comb] = EstoqueConsolidadoCombustivel(
                posto_id=posto_id,
                combustivel=comb,
                volume_total=d["vol"],
                capacidade_total=d["cap"],
                tanques_contribuintes=d["tanques"],
                status_geral=d["status_pior"]
            )
        
        return resultado
    
    def obter_estatisticas_sessao(self) -> dict:
        """Retorna estatísticas da sessão atual."""
        total = len(self._historico_sessao)
        if total == 0:
            return {"total": 0}
        
        por_status = {}
        for res in self._historico_sessao:
            status = res.status.value
            por_status[status] = por_status.get(status, 0) + 1
        
        return {
            "total": total,
            "por_status": por_status,
            "taxa_critico": (por_status.get("CRITICO", 0) / total) * 100,
            "taxa_alerta": (por_status.get("ALERTA", 0) / total) * 100
        }


# =============================================================================
# ARQUIVO: infra/sheets_client.py
# =============================================================================

import gspread
from oauth2client.service_account import ServiceAccountCredentials
import logging
from typing import List
from core.interfaces import RepositorioDados
from core.dominio import ResultadoValidacao, Tanque

logger = logging.getLogger("GoogleSheets")

class GoogleSheetsClient(RepositorioDados):
    """Implementação concreta para Google Sheets."""
    
    SCOPE = [
        "https://spreadsheets.google.com/feeds",
        "https://www.googleapis.com/auth/drive"
    ]
    
    def __init__(self, credentials_path: str, sheet_id: str):
        self.creds_path = credentials_path
        self.sheet_id = sheet_id
        self.client = None
        self.workbook = None
        self._conectado = False

    def conectar(self) -> bool:
        """Estabelece conexão com Google Sheets."""
        try:
            creds = ServiceAccountCredentials.from_json_keyfile_name(
                self.creds_path, self.SCOPE
            )
            self.client = gspread.authorize(creds)
            self.workbook = self.client.open_by_key(self.sheet_id)
            self._conectado = True
            logger.info("✓ Conectado ao Google Sheets")
            return True
        except FileNotFoundError:
            logger.error(f"❌ Arquivo de credenciais não encontrado: {self.creds_path}")
            return False
        except Exception as e:
            logger.error(f"❌ Erro ao conectar Google Sheets: {e}")
            return False

    def obter_configuracao_tanque(self, posto_id: str, tanque_id: str) -> Tanque:
        """Busca configuração do tanque na aba 'Config'."""
        if not self._conectado:
            raise ConnectionError("Google Sheets não conectado")
        
        try:
            sheet = self.workbook.worksheet("Config")
            records = sheet.get_all_records()
            
            for row in records:
                if (str(row.get('Posto', '')).upper() == posto_id.upper() and 
                    str(row.get('Tanque', '')).upper() == tanque_id.upper()):
                    return Tanque(
                        id=tanque_id,
                        posto_id=posto_id,
                        combustivel=str(row.get('Combustivel', 'DESCONHECIDO')).upper(),
                        capacidade=float(row.get('Capacidade', 30000))
                    )
            
            # Não encontrado - log e retorna padrão
            logger.warning(f"Tanque {tanque_id} não encontrado na Config. Usando padrão.")
            return Tanque(
                id=tanque_id,
                posto_id=posto_id,
                combustivel="DESCONHECIDO",
                capacidade=30000.0
            )
            
        except gspread.exceptions.WorksheetNotFound:
            logger.error("Aba 'Config' não encontrada na planilha")
            raise
        except Exception as e:
            logger.error(f"Erro ao buscar configuração: {e}")
            raise

    def obter_ultima_leitura(self, posto_id: str, tanque_id: str) -> float:
        """Recupera última leitura da aba 'Medicoes'."""
        if not self._conectado:
            raise ConnectionError("Google Sheets não conectado")
        
        try:
            sheet = self.workbook.worksheet("Medicoes")
            all_values = sheet.get_all_values()
            
            if len(all_values) < 2:  # Apenas cabeçalho
                logger.info(f"Nenhuma medição anterior para {tanque_id}")
                return 0.0
            
            # Busca de trás para frente (mais eficiente)
            for row in reversed(all_values[1:]):  # Pula cabeçalho
                if len(row) >= 6:
                    try:
                        posto = str(row[2]).upper()
                        tanque = str(row[3]).upper()
                        
                        if posto == posto_id.upper() and tanque == tanque_id.upper():
                            # Coluna 5 = Medição Atual (índice 5)
                            valor_str = str(row[5]).replace(',', '.')
                            return float(valor_str)
                    except (ValueError, IndexError):
                        continue
            
            logger.info(f"Primeira medição para {tanque_id}")
            return 0.0
            
        except gspread.exceptions.WorksheetNotFound:
            logger.warning("Aba 'Medicoes' não encontrada. Criando...")
            self._criar_aba_medicoes()
            return 0.0
        except Exception as e:
            logger.error(f"Erro ao buscar última leitura: {e}")
            return 0.0

    def salvar_medicao(self, res: ResultadoValidacao) -> bool:
        """Salva medição validada na planilha."""
        if not self._conectado:
            logger.error("Não conectado ao Sheets")
            return False
        
        try:
            sheet = self.workbook.worksheet("Medicoes")
            
            linha = [
                res.contexto.data_hora.strftime("%Y-%m-%d %H:%M:%S"),
                res.contexto.turno.value,
                res.contexto.tanque.posto_id,
                res.contexto.tanque.id,
                res.contexto.tanque.combustivel,
                self._formatar_numero_br(res.contexto.leitura_atual),
                self._formatar_numero_br(res.contexto.leitura_anterior),
                self._formatar_numero_br(res.diferenca_apurada),
                res.status.value,
                res.explicacao.formatar_observacao_planilha(),
                res.contexto.fonte.value,
                res.contexto.operador
            ]
            
            sheet.append_row(linha, value_input_option='USER_ENTERED')
            logger.info(f"✓ Linha salva: {res.contexto.tanque.id}")
            return True
            
        except Exception as e:
            logger.error(f"❌ Erro ao salvar medição: {e}")
            return False

    def listar_tanques(self, posto_id: str) -> List[Tanque]:
        """Lista todos os tanques de um posto."""
        if not self._conectado:
            raise ConnectionError("Google Sheets não conectado")
        
        try:
            sheet = self.workbook.worksheet("Config")
            records = sheet.get_all_records()
            
            tanques = []
            for row in records:
                if str(row.get('Posto', '')).upper() == posto_id.upper():
                    tanques.append(Tanque(
                        id=str(row.get('Tanque', '')),
                        posto_id=posto_id,
                        combustivel=str(row.get('Combustivel', 'DESCONHECIDO')).upper(),
                        capacidade=float(row.get('Capacidade', 30000))
                    ))
            
            return tanques
            
        except Exception as e:
            logger.error(f"Erro ao listar tanques: {e}")
            return []

    def _criar_aba_medicoes(self):
        """Cria aba Medicoes com cabeçalhos."""
        try:
            sheet = self.workbook.add_worksheet(title="Medicoes", rows=1000, cols=12)
            cabecalhos = [
                "Data", "Turno", "Posto", "Tanque", "Combustível",
                "Medição Atual", "Medição Anterior", "Diferença",
                "Status", "Observações", "Fonte", "Operador"
            ]
            sheet.append_row(cabecalhos)
            logger.info("Aba 'Medicoes' criada com sucesso")
        except Exception as e:
            logger.error(f"Erro ao criar aba Medicoes: {e}")

    @staticmethod
    def _formatar_numero_br(valor: float) -> str:
        """Formata número no padrão brasileiro (vírgula decimal)."""
        return f"{valor:.2f}".replace('.', ',')


# =============================================================================
# ARQUIVO: infra/ocr_service.py
# =============================================================================

import pytesseract
from PIL import Image
import cv2
import numpy as np
import re
import logging
from pathlib import Path
from core.interfaces import ServicoOCR

logger = logging.getLogger("OCRService")

class TesseractOCRService(ServicoOCR):
    """Serviço de OCR usando Tesseract com pré-processamento."""
    
    # Configuração do caminho do Tesseract (Windows)
    # pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'
    
    def __init__(self, debug_mode: bool = False):
        self.debug_mode = debug_mode
        self._verificar_instalacao()

    def _verificar_instalacao(self):
        """Verifica se Tesseract está instalado."""
        try:
            pytesseract.get_tesseract_version()
            logger.info("✓ Tesseract OCR detectado")
        except Exception as e:
            logger.warning(f"⚠️  Tesseract não encontrado: {e}")

    def validar_qualidade_imagem(self, caminho_imagem: str) -> tuple[bool, float]:
        """Verifica qualidade da imagem antes do OCR."""
        try:
            img = cv2.imread(caminho_imagem)
            if img is None:
                return False, 0.0
            
            # Verifica resolução mínima
            altura, largura = img.shape[:2]
            if altura < 100 or largura < 100:
                logger.warning(f"Imagem muito pequena: {largura}x{altura}")
                return False, 0.3
            
            # Verifica nitidez (variance of Laplacian)
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            variance = cv2.Laplacian(gray, cv2.CV_64F).var()
            
            # Threshold de nitidez
            nitidez_ok = variance > 100
            confianca = min(variance / 500, 1.0)
            
            return nitidez_ok, confianca
            
        except Exception as e:
            logger.error(f"Erro ao validar imagem: {e}")
            return False, 0.0

    def _pre_processar(self, caminho_imagem: str) -> Image.Image:
        """Pipeline de pré-processamento otimizado."""
        img = cv2.imread(caminho_imagem)
        
        # 1. Escala de cinza
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        
        # 2. Redução de ruído
        denoised = cv2.fastNlMeansDenoising(gray, None, 10, 7, 21)
        
        # 3. Aumento de contraste (CLAHE)
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        contraste = clahe.apply(denoised)
        
        # 4. Binarização adaptativa
        binary = cv2.adaptiveThreshold(
            contraste, 255, 
            cv2.ADAPTIVE_THRESH_GAUSSIAN_C, 
            cv2.THRESH_BINARY, 11, 2
        )
        
        # Salva debug se necessário
        if self.debug_mode:
            debug_path = Path(caminho_imagem).with_suffix('.debug.png')
            cv2.imwrite(str(debug_path), binary)
            logger.debug(f"Imagem processada salva em: {debug_path}")
        
        return Image.fromarray(binary)

    def extrair_texto(self, caminho_imagem: str) -> str:
        """Extrai texto completo da imagem."""
        try:
            img_processada = self._pre_processar(caminho_imagem)
            
            # Configuração otimizada para números
            config = '--psm 6 -c tessedit_char_whitelist=0123456789.,'
            texto = pytesseract.image_to_string(img_processada, config=config)
            
            return texto.strip()
            
        except Exception as e:
            logger.error(f"Erro no OCR: {e}")
            return ""

    def extrair_numero(self, caminho_imagem: str) -> float:
        """Extrai valor numérico específico."""
        texto = self.extrair_texto(caminho_imagem)
        
        if not texto:
            logger.warning("OCR não retornou texto")
            return -1.0
        
        # Limpeza: mantém apenas dígitos, ponto e vírgula
        limpo = re.sub(r'[^\d.,]', '', texto)
        limpo = limpo.replace(',', '.')
        
        # Remove pontos extras (mantém apenas o último como decimal)
        partes = limpo.split('.')
        if len(partes) > 2:
            limpo = ''.join(partes[:-1]) + '.' + partes[-1]
        
        try:
            valor = float(limpo)
            logger.info(f"OCR extraiu: {valor}")
            return valor
        except ValueError:
            logger.error(f"Não foi possível converter '{limpo}' em número")
            return -1.0


# =============================================================================
# ARQUIVO: infra/teams_bot.py
# =============================================================================

import requests
import json
import logging
from typing import Dict
from core.interfaces import ServicoNotificacao
from core.dominio import ResultadoValidacao, StatusValidacao

logger = logging.getLogger("TeamsBot")

class TeamsBot(ServicoNotificacao):
    """Cliente para envio de notificações via Microsoft Teams Webhook."""
    
    def __init__(self, webhook_url: str, timeout: int = 10):
        self.webhook_url = webhook_url
        self.timeout = timeout
        self._validar_webhook()

    def _validar_webhook(self):
        """Verifica se a URL do webhook é válida."""
        if not self.webhook_url or not self.webhook_url.startswith('https://'):
            logger.warning("⚠️  Webhook do Teams não configurado ou inválido")

    def enviar_alerta(self, res: ResultadoValidacao) -> None:
        """Envia alerta individual formatado."""
        if not self.webhook_url:
            logger.debug("Webhook não configurado, pulando notificação")
            return
        
        try:
            payload = self._montar_card_alerta(res)
            response = requests.post(
                self.webhook_url, 
                json=payload, 
                timeout=self.timeout
            )
            
            if response.status_code == 200:
                logger.info(f"📢 Alerta enviado: {res.contexto.tanque.id}")
            else:
                logger.error(f"Teams retornou status {response.status_code}")
                
        except requests.exceptions.Timeout:
            logger.error("Timeout ao enviar para Teams")
        except Exception as e:
            logger.error(f"Erro ao enviar alerta: {e}")

    def enviar_relatorio_consolidado(self, posto_id: str, dados: Dict) -> None:
        """Envia relatório consolidado do posto."""
        if not self.webhook_url:
            return
        
        try:
            payload = self._montar_card_relatorio(posto_id, dados)
            response = requests.post(
                self.webhook_url, 
                json=payload, 
                timeout=self.timeout
            )
            
            if response.status_code == 200:
                logger.info(f"📊 Relatório consolidado enviado: {posto_id}")
            else:
                logger.error(f"Falha ao enviar relatório: {response.status_code}")
                
        except Exception as e:
            logger.error(f"Erro ao enviar relatório: {e}")

    def _montar_card_alerta(self, res: ResultadoValidacao) -> dict:
        """Monta Adaptive Card para alerta individual."""
        cor = "FF0000" if res.status == StatusValidacao.CRITICO else "FFA500"
        icone = "🔴" if res.status == StatusValidacao.CRITICO else "⚠️"
        
        return {
            "@type": "MessageCard",
            "@context": "http://schema.org/extensions",
            "themeColor": cor,
            "summary": f"Alerta em {res.contexto.tanque.id}",
            "sections": [{
                "activityTitle": f"{icone} ALERTA: {res.contexto.tanque.posto_id}",
                "activitySubtitle": f"Tanque: {res.contexto.tanque.id} | {res.contexto.tanque.combustivel}",
                "facts": [
                    {"name": "Status", "value": res.status.value},
                    {"name": "Medição Atual", "value": f"{res.contexto.leitura_atual:.2f} L"},
                    {"name": "Diferença", "value": f"{res.diferenca_apurada:+.2f} L"},
                    {"name": "Turno", "value": res.contexto.turno.value},
                    {"name": "Operador", "value": res.contexto.operador},
                    {"name": "Motivo", "value": res.explicacao.motivo_principal},
                    {"name": "Ação Recomendada", "value": res.explicacao.acao_recomendada}
                ],
                "markdown": True
            }],
            "potentialAction": [{
                "@type": "OpenUri",
                "name": "Ver Planilha",
                "targets": [{
                    "os": "default",
                    "uri": f"https://docs.google.com/spreadsheets/d/YOUR_SHEET_ID"
                }]
            }]
        }

    def _montar_card_relatorio(self, posto_id: str, dados: Dict) -> dict:
        """Monta card para relatório consolidado."""
        facts = []
        
        for combustivel, info in dados.items():
            facts.append({
                "name": f"🔹 {combustivel}",
                "value": f"{info.get('volume', 0):.0f}L ({info.get('ocupacao', 0):.1f}%)"
            })
        
        return {
            "@type": "MessageCard",
            "@context": "http://schema.org/extensions",
            "themeColor": "0078D4",
            "summary": f"Relatório de Estoque - {posto_id}",
            "sections": [{
                "activityTitle": f"📊 Relatório de Estoque: {posto_id}",
                "activitySubtitle": f"Gerado em {dados.get('timestamp', 'N/A')}",
                "facts": facts,
                "markdown": True
            }]
        }


# =============================================================================
# ARQUIVO: infra/auditoria_service.py
# =============================================================================

import logging
import json
from pathlib import Path
from datetime import datetime
from typing import List
from core.dominio import ResultadoValidacao

logger = logging.getLogger("Auditoria")

class ServicoAuditoria:
    """Serviço para logs detalhados e trilha de auditoria."""
    
    def __init__(self, diretorio_logs: str = "logs"):
        self.diretorio = Path(diretorio_logs)
        self.diretorio.mkdir(exist_ok=True)
        self._configurar_logger()

    def _configurar_logger(self):
        """Configura logger específico para auditoria."""
        arquivo_log = self.diretorio / f"auditoria_{datetime.now():%Y%m%d}.log"
        
        handler = logging.FileHandler(arquivo_log, encoding='utf-8')
        handler.setLevel(logging.INFO)
        formatter = logging.Formatter(
            '%(asctime)s | %(levelname)s | %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        handler.setFormatter(formatter)
        
        logger.addHandler(handler)
        logger.info("=== Serviço de Auditoria Iniciado ===")

    def registrar_medicao(self, res: ResultadoValidacao):
        """Registra medição em formato estruturado."""
        dados = {
            'timestamp': res.timestamp_validacao.isoformat(),
            'id_validacao': res.id_validacao,
            'posto': res.contexto.tanque.posto_id,
            'tanque': res.contexto.tanque.id,
            'combustivel': res.contexto.tanque.combustivel,
            'leitura_atual': res.contexto.leitura_atual,
            'leitura_anterior': res.contexto.leitura_anterior,
            'diferenca': res.diferenca_apurada,
            'status': res.status.value,
            'operador': res.contexto.operador,
            'fonte': res.contexto.fonte.value,
            'observacao': res.explicacao.motivo_principal
        }
        
        logger.info(json.dumps(dados, ensure_ascii=False))

    def registrar_consolidacao(self, posto_id: str, consolidado: dict):
        """Registra consolidação de estoque."""
        logger.info(f"CONSOLIDAÇÃO | Posto: {posto_id} | Dados: {json.dumps(consolidado, default=str)}")

    def gerar_relatorio_sessao(self, resultados: List[ResultadoValidacao]) -> str:
        """Gera relatório textual da sessão."""
        arquivo = self.diretorio / f"relatorio_sessao_{datetime.now():%Y%m%d_%H%M%S}.txt"
        
        with open(arquivo, 'w', encoding='utf-8') as f:
            f.write("=" * 80 + "\n")
            f.write("RELATÓRIO DE SESSÃO - SISTEMA DE GESTÃO DE TANQUES\n")
            f.write(f"Gerado em: {datetime.now():%Y-%m-%d %H:%M:%S}\n")
            f.write("=" * 80 + "\n\n")
            
            f.write(f"Total de medições processadas: {len(resultados)}\n\n")
            
            por_status = {}
            for res in resultados:
                status = res.status.value
                por_status[status] = por_status.get(status, 0) + 1
            
            f.write("Distribuição por Status:\n")
            for status, qtd in por_status.items():
                f.write(f"  {status}: {qtd} ({qtd/len(resultados)*100:.1f}%)\n")
            
            f.write("\n" + "-" * 80 + "\n")
            f.write("DETALHES DAS MEDIÇÕES:\n")
            f.write("-" * 80 + "\n\n")
            
            for res in resultados:
                f.write(f"Tanque: {res.contexto.tanque.id} | {res.contexto.tanque.combustivel}\n")
                f.write(f"Status: {res.status.value}\n")
                f.write(f"Leitura: {res.contexto.leitura_atual:.2f}L (Dif: {res.diferenca_apurada:+.2f}L)\n")
                f.write(f"Obs: {res.explicacao.motivo_principal}\n")
                f.write("-" * 40 + "\n")
        
        logger.info(f"Relatório salvo em: {arquivo}")
        return str(arquivo)


# =============================================================================
# ARQUIVO: main.py
# =============================================================================

import os
import sys
import argparse
import schedule
import time
from datetime import datetime
from dotenv import load_dotenv

# Configuração UTF-8 para Windows
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except:
        pass

# Carrega variáveis de ambiente
load_dotenv()

# Imports do sistema
from infra.sheets_client import GoogleSheetsClient
from infra.teams_bot import TeamsBot
from infra.ocr_service import TesseractOCRService
from infra.auditoria_service import ServicoAuditoria
from core.validacao import ProcessadorValidacao
from core.dominio import FonteMedicao

# Configurações
SHEET_ID = os.getenv("GOOGLE_SHEET_ID", "")
CREDENTIALS_PATH = os.getenv("GOOGLE_CREDENTIALS_PATH", "credentials.json")
TEAMS_WEBHOOK = os.getenv("TEAMS_WEBHOOK_URL", "")

def exibir_banner():
    """Exibe banner do sistema."""
    print("=" * 80)
    print("║" + " " * 78 + "║")
    print("║" + "    SISTEMA DE GESTÃO DE TANQUES v9.0".center(78) + "║")
    print("║" + "    Arquitetura Clean + DDD | Google Sheets Integrado".center(78) + "║")
    print("║" + " " * 78 + "║")
    print("=" * 80)
    print()

def configurar_ambiente():
    """Valida e configura ambiente."""
    erros = []
    
    if not SHEET_ID:
        erros.append("GOOGLE_SHEET_ID não configurado no .env")
    
    if not os.path.exists(CREDENTIALS_PATH):
        erros.append(f"Arquivo de credenciais não encontrado: {CREDENTIALS_PATH}")
    
    if erros:
        print("❌ ERROS DE CONFIGURAÇÃO:")
        for erro in erros:
            print(f"   - {erro}")
        print("\nConfigure o arquivo .env com:")
        print("  GOOGLE_SHEET_ID=seu_id_aqui")
        print("  GOOGLE_CREDENTIALS_PATH=credentials.json")
        print("  TEAMS_WEBHOOK_URL=https://...")
        return False
    
    return True

def job_rotina_automatica(processador: ProcessadorValidacao):
    """Job agendado para execução automática."""
    print(f"\n⏰ [{datetime.now():%H:%M:%S}] Executando rotina automática...")
    
    # Aqui você implementaria:
    # 1. Buscar novas imagens em pasta monitorada
    # 2. Processar via OCR
    # 3. Validar e salvar
    
    # Exemplo simulado:
    processador.processar_medicao(
        posto_id="ARAMINA",
        tanque_id="GAS-01",
        leitura=15200.0,
        operador="SISTEMA_AUTO",
        fonte=FonteMedicao.SISTEMA
    )
    
    print(f"✓ Rotina concluída às {datetime.now():%H:%M:%S}")

def modo_manual(processador: ProcessadorValidacao):
    """Modo interativo para entrada manual."""
    print("\n🔧 MODO MANUAL ATIVADO")
    print("Digite 'sair' para encerrar\n")
    
    while True:
        try:
            posto = input("Posto ID: ").strip().upper()
            if posto.lower() == 'sair':
                break
            
            tanque = input("Tanque ID: ").strip().upper()
            leitura = float(input("Leitura (litros): ").strip())
            operador = input("Operador: ").strip() or "OPERADOR"
            
            resultado = processador.processar_medicao(
                posto_id=posto,
                tanque_id=tanque,
                leitura=leitura,
                operador=operador,
                fonte=FonteMedicao.MANUAL
            )
            
            print(f"\n{'✓' if resultado.status.value == 'OK' else '⚠️'} Status: {resultado.status.value}")
            print(f"Observação: {resultado.explicacao.motivo_principal}\n")
            
        except KeyboardInterrupt:
            print("\n\nEncerrando...")
            break
        except ValueError as e:
            print(f"❌ Erro: {e}")
        except Exception as e:
            print(f"❌ Erro inesperado: {e}")

def modo_teste(processador: ProcessadorValidacao):
    """Executa bateria de testes."""
    print("\n🧪 EXECUTANDO TESTES...")
    
    testes = [
        ("ARAMINA", "GAS-01", "GASOLINA", 30000, 15000, "Teste1"),  # OK
        ("ARAMINA", "GAS-02", "GASOLINA", 30000, 28000, "Teste2"),  # Alerta
        ("ARAMINA", "DIE-01", "DIESEL", 25000, 32000, "Teste3"),    # Crítico (transbordo)
        ("ARAMINA", "ETA-01", "ETANOL", 15000, 2000, "Teste4"),     # Alerta (estoque baixo)
    ]
    
    for posto, tanque, comb, cap, leitura, op in testes:
        print(f"\n→ Testando {tanque}...")
        resultado = processador.processar_medicao(posto, tanque, leitura, op, FonteMedicao.MANUAL)
    
    # Consolidação
    print("\n📊 CONSOLIDAÇÃO:")
    estoque = processador.consolidar_estoque("ARAMINA")
    for comb, dados in estoque.items():
        print(f"  {comb}: {dados.volume_total:.0f}L / {dados.capacidade_total:.0f}L "
              f"({dados.ocupacao_percentual:.1f}%) - Status: {dados.status_geral.value}")
    
    # Estatísticas
    stats = processador.obter_estatisticas_sessao()
    print(f"\n📈 ESTATÍSTICAS:")
    print(f"  Total: {stats['total']} medições")
    print(f"  Críticos: {stats.get('taxa_critico', 0):.1f}%")
    print(f"  Alertas: {stats.get('taxa_alerta', 0):.1f}%")

def main():
    """Ponto de entrada principal."""
    parser = argparse.ArgumentParser(
        description="Sistema de Gestão de Tanques v9.0",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Exemplos de uso:
  python main.py --teste              # Executa bateria de testes
  python main.py --manual             # Modo entrada manual
  python main.py --scheduler          # Executa em loop agendado
  python main.py --auditoria --teste  # Testa sem salvar dados
        """
    )
    
    parser.add_argument("--auditoria", action="store_true",
                       help="Modo auditoria (não salva no Sheets)")
    parser.add_argument("--scheduler", action="store_true",
                       help="Executa em loop com agendamento")
    parser.add_argument("--manual", action="store_true",
                       help="Modo entrada manual interativa")
    parser.add_argument("--teste", action="store_true",
                       help="Executa bateria de testes")
    
    args = parser.parse_args()
    
    # Banner
    exibir_banner()
    
    # Validação de ambiente
    if not configurar_ambiente():
        sys.exit(1)
    
    # Inicialização de serviços
    print("🔧 Inicializando serviços...")
    
    sheets = GoogleSheetsClient(CREDENTIALS_PATH, SHEET_ID)
    if not sheets.conectar():
        print("❌ Falha crítica ao conectar Google Sheets")
        sys.exit(1)
    
    teams = TeamsBot(TEAMS_WEBHOOK) if TEAMS_WEBHOOK else None
    if teams:
        print("✓ Teams Bot configurado")
    
    auditoria = ServicoAuditoria()
    
    # Processador principal
    processador = ProcessadorValidacao(
        repositorio=sheets,
        notificador=teams,
        modo_auditoria=args.auditoria
    )
    
    if args.auditoria:
        print("🕵️  MODO AUDITORIA: Nenhuma alteração será salva no Sheets\n")
    
    # Execução baseada em argumentos
    try:
        if args.manual:
            modo_manual(processador)
        elif args.teste:
            modo_teste(processador)
        elif args.scheduler:
            print("⏳ Scheduler ativo. Agendamentos:")
            print("   - A cada 10 minutos")
            print("   - Diariamente às 22:00")
            print("   (Ctrl+C para sair)\n")
            
            schedule.every(10).minutes.do(job_rotina_automatica, processador)
            schedule.every().day.at("22:00").do(job_rotina_automatica, processador)
            
            while True:
                schedule.run_pending()
                time.sleep(60)
        else:
            # Modo padrão: execução única
            print("🚀 Execução padrão (use --help para mais opções)\n")
            modo_teste(processador)
    
    except KeyboardInterrupt:
        print("\n\n⏹️  Sistema encerrado pelo usuário")
    except Exception as e:
        print(f"\n❌ Erro fatal: {e}")
        sys.exit(1)
    finally:
        print("\n✓ Encerrando sistema...")

if __name__ == "__main__":
    main()
