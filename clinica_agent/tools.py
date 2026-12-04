"""Ferramentas (tools) expostas aos agentes via ADK.

Cada função é registrada como FunctionTool pelo ADK: o nome, a docstring
e as anotações de tipo viram a declaração que o LLM enxerga. O parâmetro
`tool_context` é injetado pelo ADK (não aparece para o modelo) e dá acesso
ao estado da sessão, usado para compartilhar dados entre os agentes.
"""

from __future__ import annotations

import logging
import secrets
from datetime import datetime
from typing import Any, Optional

from google.adk.tools import ToolContext

from . import database as db

log = logging.getLogger("clinica.tools")

# Chaves de estado da sessão compartilhadas entre os agentes.
K_NOME = "paciente_nome"
K_CONVENIO = "paciente_convenio"
K_ESPECIALIDADE = "especialidade_sugerida"
K_SINTOMAS = "sintomas_relatados"
K_PROTOCOLOS = "protocolos_sessao"

_FORMATOS_ENTRADA = ("%Y-%m-%d %H:%M", "%d/%m/%Y %H:%M", "%d/%m/%Y %Hh%M",
                     "%Y-%m-%dT%H:%M", "%d/%m/%Y %Hh")


# --------------------------------------------------------------------------
# Auxiliares
# --------------------------------------------------------------------------
def _parse_data_hora(valor: str) -> Optional[str]:
    valor = (valor or "").strip()
    for fmt in _FORMATOS_ENTRADA:
        try:
            return datetime.strptime(valor, fmt).strftime(db.FORMATO_DATA_HORA)
        except ValueError:
            continue
    return None


def _encontrar_medico(banco: dict[str, Any], nome: str) -> Optional[dict[str, Any]]:
    alvo = db.normalizar(nome)
    for prefixo in ("dra. ", "dr. ", "dra ", "dr "):
        if alvo.startswith(prefixo):
            alvo = alvo[len(prefixo):]
    exatos, parciais = [], []
    for m in banco["medicos"]:
        nome_m = db.normalizar(m["nome"]).split(" ", 1)[1]  # sem "dr."/"dra."
        if nome_m == alvo or m["id"].lower() == alvo:
            exatos.append(m)
        elif alvo and alvo in nome_m:
            parciais.append(m)
    if exatos:
        return exatos[0]
    return parciais[0] if len(parciais) == 1 else None


def _aceita_convenio(medico: dict[str, Any], convenio: str) -> bool:
    alvo = db.normalizar_convenio(convenio)
    return any(db.normalizar(c) == alvo for c in medico["convenios"])


def _nome_convenio_oficial(medico: dict[str, Any], convenio: str) -> str:
    alvo = db.normalizar_convenio(convenio)
    return next((c for c in medico["convenios"] if db.normalizar(c) == alvo), convenio)


def _horarios_livres(medico: dict[str, Any], depois_de: str | None = None) -> list[str]:
    agora = datetime.now().strftime(db.FORMATO_DATA_HORA)
    livres = sorted(h for h, ocupante in medico["agenda"].items()
                    if ocupante is None and h > agora)
    if depois_de:
        livres = [h for h in livres if h > depois_de]
    return livres


def _gerar_protocolo(banco: dict[str, Any]) -> str:
    while True:
        protocolo = f"CSI-{datetime.now():%Y%m%d}-{secrets.token_hex(2).upper()}"
        if protocolo not in banco["consultas"]:
            return protocolo


def _state(tool_context: Optional[ToolContext]):
    return tool_context.state if tool_context is not None else None


# --------------------------------------------------------------------------
# Ferramenta do agente de triagem
# --------------------------------------------------------------------------
def registrar_dados_paciente(
    nome: str,
    convenio: str = "",
    especialidade_sugerida: str = "",
    sintomas: str = "",
    tool_context: Optional[ToolContext] = None,
) -> dict:
    """Salva na memória da sessão os dados coletados na triagem.

    Deve ser chamada assim que o paciente informar o nome, e de novo sempre
    que surgir convênio, sintomas ou a especialidade sugerida. Os dados ficam
    disponíveis para o agente de agenda, que não precisa perguntar de novo.

    Args:
        nome: Nome do paciente.
        convenio: Convênio informado (ex.: Unimed, Amil) ou "Particular".
        especialidade_sugerida: Especialidade médica indicada para o caso.
        sintomas: Resumo curto dos sintomas relatados, nas palavras do paciente.

    Returns:
        Dicionário com os dados atualmente salvos na sessão.
    """
    state = _state(tool_context)
    dados = {K_NOME: nome.strip() if nome else "",
             K_CONVENIO: convenio.strip() if convenio else "",
             K_ESPECIALIDADE: especialidade_sugerida.strip() if especialidade_sugerida else "",
             K_SINTOMAS: sintomas.strip() if sintomas else ""}
    if state is not None:
        for chave, valor in dados.items():
            if valor:  # não apaga um dado já coletado com string vazia
                state[chave] = valor
        dados = {k: state.get(k, "") for k in dados}
    log.info("registrar_dados_paciente -> %s", dados)
    return {"status": "ok", "dados_sessao": dados}


# --------------------------------------------------------------------------
# Ferramentas do agente de agenda
# --------------------------------------------------------------------------
def consultar_especialistas(
    especialidade: str,
    convenio: str,
    tool_context: Optional[ToolContext] = None,
) -> list:
    """Lista os médicos da especialidade que atendem o convênio e seus horários livres.

    Args:
        especialidade: Especialidade desejada (ex.: "Cardiologia", "Clínica Geral").
        convenio: Nome do convênio do paciente, ou "Particular".

    Returns:
        Lista de médicos. Cada item traz nome, especialidade, convênios aceitos
        e "horarios_livres" no formato "AAAA-MM-DD HH:MM". Lista vazia quando
        nenhum médico daquela especialidade atende o convênio informado.
    """
    banco = db.carregar()
    esp = db.normalizar_especialidade(especialidade)
    resultado = []
    for m in banco["medicos"]:
        if db.normalizar(m["especialidade"]) != esp or not _aceita_convenio(m, convenio):
            continue
        resultado.append({
            "medico": m["nome"],
            "especialidade": m["especialidade"],
            "convenios_aceitos": m["convenios"],
            "horarios_livres": _horarios_livres(m),
        })
    log.info("consultar_especialistas(%r, %r) -> %d médico(s)",
             especialidade, convenio, len(resultado))
    return resultado


def agendar_consulta(
    paciente: str,
    medico: str,
    data_hora: str,
    convenio: str,
    tool_context: Optional[ToolContext] = None,
) -> dict:
    """Agenda uma consulta, validando se o horário ainda está livre.

    Args:
        paciente: Nome completo do paciente.
        medico: Nome do médico exatamente como retornado por consultar_especialistas.
        data_hora: Data e hora no formato "AAAA-MM-DD HH:MM".
        convenio: Convênio do paciente ou "Particular".

    Returns:
        Em caso de sucesso: sucesso=True e o protocolo de confirmação.
        Em caso de erro: sucesso=False, um código em "erro" e, quando o horário
        estiver ocupado, "proximo_horario_disponivel" do mesmo médico.
    """
    data_norm = _parse_data_hora(data_hora)
    if data_norm is None:
        return {"sucesso": False, "erro": "FORMATO_DATA_INVALIDO",
                "mensagem": "Use o formato AAAA-MM-DD HH:MM (ex.: 2026-12-07 09:00)."}

    with db.lock():
        banco = db.carregar()
        med = _encontrar_medico(banco, medico)
        if med is None:
            return {"sucesso": False, "erro": "MEDICO_NAO_ENCONTRADO",
                    "mensagem": f"Médico '{medico}' não encontrado. Consulte os especialistas antes."}

        if not _aceita_convenio(med, convenio):
            return {"sucesso": False, "erro": "CONVENIO_NAO_ACEITO",
                    "mensagem": f"{med['nome']} não atende pelo convênio '{convenio}'.",
                    "convenios_aceitos": med["convenios"]}

        if data_norm not in med["agenda"]:
            livres = _horarios_livres(med, depois_de=data_norm) or _horarios_livres(med)
            return {"sucesso": False, "erro": "HORARIO_FORA_DA_AGENDA",
                    "mensagem": f"{med['nome']} não atende em {data_norm}.",
                    "proximo_horario_disponivel": livres[0] if livres else None}

        if data_norm <= datetime.now().strftime(db.FORMATO_DATA_HORA):
            return {"sucesso": False, "erro": "HORARIO_PASSADO",
                    "mensagem": "Esse horário já passou."}

        if med["agenda"][data_norm] is not None:
            livres = _horarios_livres(med, depois_de=data_norm) or _horarios_livres(med)
            proximo = livres[0] if livres else None
            log.info("agendar_consulta: conflito em %s (%s) -> sugerir %s",
                     data_norm, med["nome"], proximo)
            return {"sucesso": False, "erro": "HORARIO_OCUPADO",
                    "mensagem": f"O horário {data_norm} com {med['nome']} já está ocupado.",
                    "medico": med["nome"],
                    "proximo_horario_disponivel": proximo,
                    "outros_horarios_livres": livres[1:4]}

        protocolo = _gerar_protocolo(banco)
        consulta = {
            "protocolo": protocolo, "paciente": paciente.strip(),
            "medico": med["nome"], "medico_id": med["id"],
            "especialidade": med["especialidade"], "data_hora": data_norm,
            "convenio": _nome_convenio_oficial(med, convenio),
            "status": "agendada",
            "criado_em": datetime.now().isoformat(timespec="seconds"),
        }
        med["agenda"][data_norm] = protocolo
        banco["consultas"][protocolo] = consulta
        db.salvar(banco)

    state = _state(tool_context)
    if state is not None:
        state[K_PROTOCOLOS] = list(state.get(K_PROTOCOLOS, [])) + [protocolo]
        state["ultimo_protocolo"] = protocolo
    log.info("agendar_consulta -> %s", protocolo)
    return {"sucesso": True, **consulta}


def cancelar_consulta(protocolo: str, tool_context: Optional[ToolContext] = None) -> bool:
    """Cancela uma consulta pelo protocolo e libera o horário na agenda.

    Args:
        protocolo: Código de protocolo da consulta (ex.: CSI-20261207-A1B2).

    Returns:
        True se a consulta foi encontrada e cancelada; False se o protocolo
        não existe ou a consulta já estava cancelada.
    """
    protocolo = (protocolo or "").strip().upper()
    with db.lock():
        banco = db.carregar()
        consulta = banco["consultas"].get(protocolo)
        if consulta is None or consulta["status"] != "agendada":
            log.info("cancelar_consulta(%s) -> False", protocolo)
            return False
        for m in banco["medicos"]:
            if m["id"] == consulta["medico_id"] and m["agenda"].get(consulta["data_hora"]) == protocolo:
                m["agenda"][consulta["data_hora"]] = None
        consulta["status"] = "cancelada"
        consulta["cancelado_em"] = datetime.now().isoformat(timespec="seconds")
        db.salvar(banco)

    state = _state(tool_context)
    if state is not None:
        state["ultimo_cancelamento"] = protocolo
    log.info("cancelar_consulta(%s) -> True", protocolo)
    return True


def buscar_consultas_paciente(paciente: str, tool_context: Optional[ToolContext] = None) -> list:
    """Lista as consultas ativas de um paciente (útil para remarcar ou cancelar sem o protocolo).

    Args:
        paciente: Nome do paciente.

    Returns:
        Lista de consultas com status "agendada" cujo nome do paciente corresponde.
    """
    alvo = db.normalizar(paciente)
    banco = db.carregar()
    return [c for c in banco["consultas"].values()
            if c["status"] == "agendada" and alvo and alvo in db.normalizar(c["paciente"])]
