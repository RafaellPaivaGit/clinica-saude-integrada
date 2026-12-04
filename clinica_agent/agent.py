"""Definição dos agentes da Clínica Saúde Integrada.

Arquitetura:

    agente_triagem (root / orquestrador)
        ├── tools: registrar_dados_paciente
        ├── before_model_callback: guardrail_emergencia
        └── sub_agents:
              agente_agenda
                  ├── tools: consultar_especialistas, agendar_consulta,
                  │          cancelar_consulta, buscar_consultas_paciente
                  └── before_model_callback: guardrail_emergencia

A troca entre agentes usa o mecanismo nativo de transferência do ADK
(transfer_to_agent). O contexto passa pelo estado da sessão (session.state).
"""

from __future__ import annotations

import os
from datetime import date

from dotenv import load_dotenv
from google.adk.agents import LlmAgent
from google.adk.agents.callback_context import CallbackContext

from .guardrails import guardrail_emergencia
from .prompts import AGENDA_INSTRUCTION, TRIAGEM_INSTRUCTION
from .tools import (
    agendar_consulta,
    buscar_consultas_paciente,
    cancelar_consulta,
    consultar_especialistas,
    registrar_dados_paciente,
)

load_dotenv()

MODELO = os.getenv("CLINICA_MODEL", "gemini-2.5-flash")

_DIAS = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira",
         "sexta-feira", "sábado", "domingo"]


def preparar_estado(callback_context: CallbackContext) -> None:
    """Garante que as variáveis usadas nos prompts existam no estado."""
    hoje = date.today()
    callback_context.state["data_hoje"] = f"{_DIAS[hoje.weekday()]}, {hoje:%d/%m/%Y}"
    return None


agente_agenda = LlmAgent(
    name="agente_agenda",
    model=MODELO,
    description=(
        "Gerencia a agenda da clínica: consulta médicos e horários livres por "
        "especialidade e convênio, agenda, remarca e cancela consultas."
    ),
    instruction=AGENDA_INSTRUCTION,
    tools=[consultar_especialistas, agendar_consulta, cancelar_consulta,
           buscar_consultas_paciente],
    before_agent_callback=preparar_estado,
    before_model_callback=guardrail_emergencia,
    disallow_transfer_to_peers=True,
)

agente_triagem = LlmAgent(
    name="agente_triagem",
    model=MODELO,
    description=(
        "Recepção e pré-triagem: acolhe o paciente, coleta dados, sugere a "
        "especialidade, aplica o guardrail de emergência e encaminha para a agenda."
    ),
    instruction=TRIAGEM_INSTRUCTION,
    tools=[registrar_dados_paciente],
    sub_agents=[agente_agenda],
    before_agent_callback=preparar_estado,
    before_model_callback=guardrail_emergencia,
)

# Nome exigido pelo `adk web` / `adk run`.
root_agent = agente_triagem
