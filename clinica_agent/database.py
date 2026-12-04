"""Banco de dados simulado da Clínica Saúde Integrada.

A agenda fica em um arquivo JSON local (data/agenda.json). Na primeira
execução o arquivo é gerado com os próximos 5 dias úteis. Todo acesso
passa por um lock para evitar escrita concorrente (ex.: adk web com
várias abas abertas).
"""

from __future__ import annotations

import json
import os
import threading
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

FORMATO_DATA_HORA = "%Y-%m-%d %H:%M"

_RAIZ = Path(__file__).resolve().parent.parent
_lock = threading.RLock()

MEDICOS_BASE: list[dict[str, Any]] = [
    {"id": "M01", "nome": "Dra. Ana Ribeiro", "especialidade": "Cardiologia",
     "convenios": ["Unimed", "Bradesco Saúde", "Particular"],
     "horas": ["08:00", "09:00", "10:00", "14:00", "15:00"]},
    {"id": "M02", "nome": "Dr. Carlos Mendes", "especialidade": "Cardiologia",
     "convenios": ["SulAmérica", "Particular"],
     "horas": ["13:00", "14:00", "15:00", "16:00"]},
    {"id": "M03", "nome": "Dra. Beatriz Lima", "especialidade": "Clínica Geral",
     "convenios": ["Unimed", "SulAmérica", "Amil", "Particular"],
     "horas": ["07:00", "08:00", "09:00", "10:00", "11:00"]},
    {"id": "M04", "nome": "Dr. Eduardo Rocha", "especialidade": "Clínica Geral",
     "convenios": ["Bradesco Saúde", "Particular"],
     "horas": ["14:00", "15:00", "16:00", "17:00"]},
    {"id": "M05", "nome": "Dra. Fernanda Costa", "especialidade": "Dermatologia",
     "convenios": ["Unimed", "Amil", "Particular"],
     "horas": ["08:00", "09:00", "10:00"]},
    {"id": "M06", "nome": "Dr. Gustavo Alves", "especialidade": "Ortopedia",
     "convenios": ["Unimed", "Bradesco Saúde", "SulAmérica", "Particular"],
     "horas": ["08:00", "10:00", "14:00", "16:00"]},
    {"id": "M07", "nome": "Dra. Helena Duarte", "especialidade": "Pediatria",
     "convenios": ["Unimed", "Amil", "Particular"],
     "horas": ["08:00", "09:00", "10:00", "11:00"]},
    {"id": "M08", "nome": "Dr. Igor Martins", "especialidade": "Neurologia",
     "convenios": ["SulAmérica", "Particular"],
     "horas": ["09:00", "11:00", "15:00"]},
    {"id": "M09", "nome": "Dra. Juliana Prado", "especialidade": "Ginecologia",
     "convenios": ["Unimed", "Bradesco Saúde", "Amil", "Particular"],
     "horas": ["08:00", "09:00", "14:00", "15:00"]},
    {"id": "M10", "nome": "Dr. Lucas Ferreira", "especialidade": "Otorrinolaringologia",
     "convenios": ["Unimed", "Particular"],
     "horas": ["10:00", "11:00", "16:00"]},
    {"id": "M11", "nome": "Dra. Marina Souza", "especialidade": "Gastroenterologia",
     "convenios": ["Amil", "SulAmérica", "Particular"],
     "horas": ["08:00", "13:00", "14:00"]},
    {"id": "M12", "nome": "Dr. Rafael Nunes", "especialidade": "Oftalmologia",
     "convenios": ["Unimed", "Bradesco Saúde", "Particular"],
     "horas": ["09:00", "10:00", "15:00", "16:00"]},
]

# Sinônimos comuns que o paciente (ou o LLM) pode usar.
ALIASES_ESPECIALIDADE = {
    "cardiologista": "cardiologia", "cardio": "cardiologia",
    "clinico geral": "clinica geral", "clinico": "clinica geral",
    "clinica medica": "clinica geral", "generalista": "clinica geral",
    "dermatologista": "dermatologia", "dermato": "dermatologia",
    "ortopedista": "ortopedia", "pediatra": "pediatria",
    "neurologista": "neurologia", "neuro": "neurologia",
    "ginecologista": "ginecologia", "gineco": "ginecologia",
    "otorrino": "otorrinolaringologia", "otorrinolaringologista": "otorrinolaringologia",
    "gastro": "gastroenterologia", "gastroenterologista": "gastroenterologia",
    "oftalmologista": "oftalmologia", "oftalmo": "oftalmologia",
}

ALIASES_CONVENIO = {
    "": "particular", "nenhum": "particular", "sem convenio": "particular",
    "nao tenho": "particular", "particular": "particular",
    "bradesco": "bradesco saude", "sul america": "sulamerica",
}


def normalizar(texto: str | None) -> str:
    """Minúsculas, sem acentos e sem espaços duplicados."""
    texto = unicodedata.normalize("NFKD", texto or "")
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return " ".join(texto.lower().strip().split())


def normalizar_especialidade(especialidade: str) -> str:
    chave = normalizar(especialidade)
    return ALIASES_ESPECIALIDADE.get(chave, chave)


def normalizar_convenio(convenio: str | None) -> str:
    chave = normalizar(convenio)
    return ALIASES_CONVENIO.get(chave, chave)


def caminho_dados() -> Path:
    return Path(os.getenv("CLINICA_DATA_FILE", _RAIZ / "data" / "agenda.json"))


def _proximos_dias_uteis(qtd: int, a_partir_de: date | None = None) -> list[date]:
    dia = a_partir_de or date.today()
    dias: list[date] = []
    while len(dias) < qtd:
        dia += timedelta(days=1)
        if dia.weekday() < 5:
            dias.append(dia)
    return dias


def gerar_agenda_inicial(a_partir_de: date | None = None) -> dict[str, Any]:
    dias = _proximos_dias_uteis(5, a_partir_de)
    medicos = []
    for base in MEDICOS_BASE:
        agenda = {
            f"{d.isoformat()} {h}": None for d in dias for h in base["horas"]
        }
        medicos.append({k: v for k, v in base.items() if k != "horas"} | {"agenda": agenda})

    banco = {"gerado_em": datetime.now().isoformat(timespec="seconds"),
             "medicos": medicos, "consultas": {}}

    # Um horário já ocupado para demonstrar o tratamento de conflito.
    primeiro = f"{dias[0].isoformat()} 08:00"
    protocolo = "CSI-DEMO-0001"
    banco["medicos"][0]["agenda"][primeiro] = protocolo
    banco["consultas"][protocolo] = {
        "protocolo": protocolo, "paciente": "Paciente Demonstração",
        "medico": "Dra. Ana Ribeiro", "medico_id": "M01",
        "especialidade": "Cardiologia", "data_hora": primeiro,
        "convenio": "Unimed", "status": "agendada",
        "criado_em": banco["gerado_em"],
    }
    return banco


def carregar() -> dict[str, Any]:
    with _lock:
        arquivo = caminho_dados()
        if not arquivo.exists():
            banco = gerar_agenda_inicial()
            salvar(banco)
            return banco
        return json.loads(arquivo.read_text(encoding="utf-8"))


def salvar(banco: dict[str, Any]) -> None:
    with _lock:
        arquivo = caminho_dados()
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        tmp = arquivo.with_suffix(".tmp")
        tmp.write_text(json.dumps(banco, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(arquivo)


def resetar(a_partir_de: date | None = None) -> dict[str, Any]:
    with _lock:
        banco = gerar_agenda_inicial(a_partir_de)
        salvar(banco)
        return banco


def lock():
    """Lock reentrante para operações de leitura-modificação-escrita."""
    return _lock
