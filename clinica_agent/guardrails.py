"""Guardrail determinístico de emergência.

Roda como `before_model_callback`: antes de qualquer chamada ao LLM, olha a
última mensagem do paciente. Se ela tiver um sinal de alerta, devolve
direto uma resposta de encaminhamento ao pronto-socorro e o modelo nem é
chamado. Assim a regra de segurança não depende do LLM "lembrar" do prompt.
"""

from __future__ import annotations

import logging
import re
from typing import Optional

from google.adk.agents.callback_context import CallbackContext
from google.adk.models import LlmRequest, LlmResponse
from google.genai import types

from .database import normalizar

log = logging.getLogger("clinica.guardrail")

# Padrões aplicados ao texto normalizado (minúsculo, sem acento).
SINAIS_EMERGENCIA: dict[str, str] = {
    r"dor\s+(forte\s+|intensa\s+|muito forte\s+|aguda\s+)?(no|na regiao do)\s+peito": "dor no peito",
    r"aperto\s+no\s+peito": "aperto no peito",
    r"falta\s+de\s+ar\s+(forte|severa|intensa|grave|muito forte)": "falta de ar severa",
    r"(nao\s+consigo|dificuldade\s+(grave\s+|severa\s+)?(para|de))\s+respirar": "dificuldade para respirar",
    r"infarto|ataque\s+cardiaco": "suspeita de infarto",
    r"\bavc\b|derrame|boca\s+torta|rosto\s+torto": "sinais de AVC",
    r"perda\s+(subita\s+)?de\s+forca|lado\s+do\s+corpo\s+(dormente|paralisado)": "perda de força / dormência",
    r"desmai(ei|ou|o)|perdi\s+a\s+consciencia|inconsciente": "desmaio / perda de consciência",
    r"convuls(ao|ionando|ionou)": "convulsão",
    r"sangramento\s+(intenso|forte|que\s+nao\s+para)|vomitando\s+sangue": "sangramento intenso",
    r"reacao\s+alergica\s+(grave|forte)|garganta\s+fechando|anafila": "reação alérgica grave",
    r"me\s+matar|suicid|tirar\s+a\s+minha\s+vida": "risco à vida",
}

MENSAGEM_EMERGENCIA = (
    "⚠️ Pelo que você descreveu ({motivo}), isso pode ser uma emergência e não deve "
    "esperar por uma consulta agendada.\n\n"
    "• Procure AGORA o pronto-socorro mais próximo, ou\n"
    "• Ligue para o SAMU: 192.\n"
    "{extra}"
    "Se estiver sozinho(a), peça ajuda a alguém por perto. Não dirija até o hospital "
    "se estiver passando mal.\n\n"
    "Quando estiver bem e quiser marcar um acompanhamento, é só me chamar."
)

EXTRA_CVV = "• Se precisar conversar com alguém agora, o CVV atende 24h pelo 188.\n"


def detectar_emergencia(texto: str) -> Optional[str]:
    """Retorna o motivo da emergência se o texto tiver um sinal de alerta."""
    alvo = normalizar(texto)
    for padrao, motivo in SINAIS_EMERGENCIA.items():
        if re.search(padrao, alvo):
            return motivo
    return None


def _ultimo_texto_do_paciente(llm_request: LlmRequest) -> Optional[str]:
    """Texto da última mensagem, só se ela for do paciente (e não resposta de tool)."""
    if not llm_request.contents:
        return None
    ultimo = llm_request.contents[-1]
    if ultimo.role != "user" or not ultimo.parts:
        return None
    textos = [p.text for p in ultimo.parts if getattr(p, "text", None)]
    return " ".join(textos) if textos else None


def guardrail_emergencia(
    callback_context: CallbackContext, llm_request: LlmRequest
) -> Optional[LlmResponse]:
    texto = _ultimo_texto_do_paciente(llm_request)
    if not texto:
        return None
    motivo = detectar_emergencia(texto)
    if motivo is None:
        return None

    log.warning("GUARDRAIL acionado (%s) no agente %s", motivo, callback_context.agent_name)
    callback_context.state["alerta_emergencia"] = motivo
    extra = EXTRA_CVV if motivo == "risco à vida" else ""
    return LlmResponse(
        content=types.Content(
            role="model",
            parts=[types.Part(text=MENSAGEM_EMERGENCIA.format(motivo=motivo, extra=extra))],
        )
    )
