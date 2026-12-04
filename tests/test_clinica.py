"""Testes das ferramentas, do guardrail e da montagem dos agentes (sem chamar o LLM)."""

from datetime import date

import pytest

from clinica_agent import database as db
from clinica_agent import tools
from clinica_agent.guardrails import detectar_emergencia


class FakeToolContext:
    """Imita o ToolContext do ADK: só precisamos do state."""

    def __init__(self):
        self.state = {}


@pytest.fixture(autouse=True)
def agenda_temporaria(tmp_path, monkeypatch):
    monkeypatch.setenv("CLINICA_DATA_FILE", str(tmp_path / "agenda.json"))
    db.resetar(a_partir_de=date.today())
    yield


def _primeiro_horario(medico: str, especialidade: str, convenio: str) -> str:
    lista = tools.consultar_especialistas(especialidade, convenio)
    return next(m for m in lista if m["medico"] == medico)["horarios_livres"][0]


def test_consultar_filtra_por_especialidade_e_convenio():
    resultado = tools.consultar_especialistas("Cardiologia", "Unimed")
    assert [m["medico"] for m in resultado] == ["Dra. Ana Ribeiro"]
    assert resultado[0]["horarios_livres"]


def test_consultar_aceita_sinonimos_e_acentos():
    assert tools.consultar_especialistas("clinico geral", "sulamerica")
    assert tools.consultar_especialistas("cardiologista", "bradesco")


def test_consultar_convenio_nao_aceito_retorna_lista_vazia():
    assert tools.consultar_especialistas("Neurologia", "Unimed") == []
    assert tools.consultar_especialistas("Neurologia", "Particular")


def test_agendar_grava_e_retorna_protocolo():
    ctx = FakeToolContext()
    horario = _primeiro_horario("Dra. Beatriz Lima", "Clínica Geral", "Amil")
    r = tools.agendar_consulta("Maria Souza", "Dra. Beatriz Lima", horario, "Amil", ctx)
    assert r["sucesso"] is True
    assert r["protocolo"].startswith("CSI-")
    assert ctx.state["ultimo_protocolo"] == r["protocolo"]
    livres = tools.consultar_especialistas("Clínica Geral", "Amil")[0]["horarios_livres"]
    assert horario not in livres


def test_horario_ocupado_sugere_proximo_do_mesmo_medico():
    horario = _primeiro_horario("Dr. Gustavo Alves", "Ortopedia", "Unimed")
    tools.agendar_consulta("Paciente A", "Dr. Gustavo Alves", horario, "Unimed")
    r = tools.agendar_consulta("Paciente B", "Gustavo Alves", horario, "Unimed")
    assert r["sucesso"] is False
    assert r["erro"] == "HORARIO_OCUPADO"
    assert r["medico"] == "Dr. Gustavo Alves"
    assert r["proximo_horario_disponivel"] > horario


def test_horario_demo_ja_vem_ocupado():
    banco = db.carregar()
    demo = banco["consultas"]["CSI-DEMO-0001"]["data_hora"]
    r = tools.agendar_consulta("Fulano", "Dra. Ana Ribeiro", demo, "Unimed")
    assert r["erro"] == "HORARIO_OCUPADO"
    assert r["proximo_horario_disponivel"]


def test_convenio_nao_aceito_no_agendamento():
    horario = _primeiro_horario("Dr. Igor Martins", "Neurologia", "Particular")
    r = tools.agendar_consulta("Fulano", "Dr. Igor Martins", horario, "Unimed")
    assert r["erro"] == "CONVENIO_NAO_ACEITO"
    assert "SulAmérica" in r["convenios_aceitos"]


def test_formato_de_data_invalido():
    r = tools.agendar_consulta("Fulano", "Dra. Ana Ribeiro", "amanhã cedo", "Unimed")
    assert r["erro"] == "FORMATO_DATA_INVALIDO"


def test_cancelar_libera_horario():
    horario = _primeiro_horario("Dra. Fernanda Costa", "Dermatologia", "Unimed")
    r = tools.agendar_consulta("João", "Dra. Fernanda Costa", horario, "Unimed")
    assert tools.cancelar_consulta(r["protocolo"]) is True
    assert tools.cancelar_consulta(r["protocolo"]) is False  # já cancelada
    assert tools.cancelar_consulta("CSI-NAO-EXISTE") is False
    livres = tools.consultar_especialistas("Dermatologia", "Unimed")[0]["horarios_livres"]
    assert horario in livres


def test_buscar_consultas_paciente():
    horario = _primeiro_horario("Dr. Rafael Nunes", "Oftalmologia", "Unimed")
    tools.agendar_consulta("Carla Mendes", "Dr. Rafael Nunes", horario, "Unimed")
    assert len(tools.buscar_consultas_paciente("carla")) == 1


def test_registrar_dados_nao_apaga_o_que_ja_existe():
    ctx = FakeToolContext()
    tools.registrar_dados_paciente("Rafael", "Unimed", tool_context=ctx)
    tools.registrar_dados_paciente("Rafael", especialidade_sugerida="Ortopedia", tool_context=ctx)
    assert ctx.state[tools.K_CONVENIO] == "Unimed"
    assert ctx.state[tools.K_ESPECIALIDADE] == "Ortopedia"


@pytest.mark.parametrize("texto", [
    "Estou com uma dor forte no peito",
    "minha mãe está com falta de ar severa",
    "Não consigo respirar direito",
    "meu pai está com a boca torta",
    "ele desmaiou agora",
])
def test_guardrail_detecta_emergencias(texto):
    assert detectar_emergencia(texto) is not None


@pytest.mark.parametrize("texto", [
    "Quero marcar um dermatologista",
    "Estou com dor no joelho há uma semana",
    "tenho rinite e o nariz entupido",
])
def test_guardrail_nao_dispara_em_casos_comuns(texto):
    assert detectar_emergencia(texto) is None


def test_agentes_montados_corretamente():
    from clinica_agent.agent import root_agent

    assert root_agent.name == "agente_triagem"
    assert [a.name for a in root_agent.sub_agents] == ["agente_agenda"]
    nomes_tools = {t.__name__ for t in root_agent.sub_agents[0].tools}
    assert {"consultar_especialistas", "agendar_consulta", "cancelar_consulta"} <= nomes_tools
    assert "NUNCA prescreva" in root_agent.instruction
    assert "NUNCA feche diagnóstico" in root_agent.instruction
