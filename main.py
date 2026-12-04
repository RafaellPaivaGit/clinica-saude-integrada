"""CLI interativo da Clínica Saúde Integrada.

Uso:
    python main.py              # conversa normal
    python main.py --verbose    # mostra chamadas de ferramentas e transferências
    python main.py --log        # salva a transcrição em logs/sessao_<data>.log
    python main.py --reset      # recria a agenda (data/agenda.json) antes de começar

Comandos durante a conversa: "sair" encerra, "/estado" mostra a memória da sessão.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from google.adk.runners import Runner  # noqa: E402
from google.adk.sessions import InMemorySessionService  # noqa: E402
from google.genai import types  # noqa: E402

from clinica_agent import database  # noqa: E402
from clinica_agent.agent import root_agent  # noqa: E402

APP_NAME = "clinica_saude_integrada"
USER_ID = "paciente_cli"


class Transcricao:
    def __init__(self, ativo: bool, verbose: bool):
        self.verbose = verbose
        self.arquivo = None
        if ativo:
            pasta = Path(__file__).parent / "logs"
            pasta.mkdir(exist_ok=True)
            caminho = pasta / f"sessao_{datetime.now():%Y%m%d_%H%M%S}.log"
            self.arquivo = caminho.open("w", encoding="utf-8")
            print(f"[log] gravando em {caminho}")

    def escrever(self, linha: str, sempre: bool = True) -> None:
        if sempre or self.verbose:
            print(linha)
        if self.arquivo:
            self.arquivo.write(linha + "\n")
            self.arquivo.flush()

    def fechar(self) -> None:
        if self.arquivo:
            self.arquivo.close()


async def processar_turno(runner: Runner, session_id: str, texto: str, t: Transcricao) -> None:
    mensagem = types.Content(role="user", parts=[types.Part(text=texto)])
    async for evento in runner.run_async(user_id=USER_ID, session_id=session_id,
                                         new_message=mensagem):
        autor = evento.author
        for chamada in evento.get_function_calls() or []:
            args = json.dumps(dict(chamada.args or {}), ensure_ascii=False)
            if chamada.name == "transfer_to_agent":
                t.escrever(f"   [transferência] {autor} -> {chamada.args.get('agent_name')}", False)
            else:
                t.escrever(f"   [tool] {autor} chamou {chamada.name}({args})", False)
        for resposta in evento.get_function_responses() or []:
            if resposta.name != "transfer_to_agent":
                conteudo = json.dumps(resposta.response, ensure_ascii=False, default=str)
                if len(conteudo) > 400:
                    conteudo = conteudo[:400] + "..."
                t.escrever(f"   [retorno] {resposta.name} -> {conteudo}", False)
        if evento.content and evento.content.parts:
            texto_resp = "".join(p.text for p in evento.content.parts if getattr(p, "text", None))
            if texto_resp.strip() and evento.author != "user":
                t.escrever(f"\n{autor}: {texto_resp.strip()}\n")


async def main() -> None:
    parser = argparse.ArgumentParser(description="Recepcionista virtual - Clínica Saúde Integrada")
    parser.add_argument("--verbose", action="store_true", help="mostra tools e transferências")
    parser.add_argument("--log", action="store_true", help="salva a transcrição em logs/")
    parser.add_argument("--reset", action="store_true", help="recria a agenda simulada")
    args = parser.parse_args()

    logging.basicConfig(level=logging.WARNING, format="   [%(name)s] %(message)s")

    if args.reset:
        database.resetar()
        print("[agenda] agenda recriada.")

    session_service = InMemorySessionService()
    runner = Runner(agent=root_agent, app_name=APP_NAME, session_service=session_service)
    sessao = await session_service.create_session(app_name=APP_NAME, user_id=USER_ID)

    t = Transcricao(args.log, args.verbose)
    t.escrever("=" * 64)
    t.escrever(" Clínica Saúde Integrada - Atendimento virtual")
    t.escrever(" Em caso de emergência ligue 192 (SAMU). Digite 'sair' para encerrar.")
    t.escrever("=" * 64)

    try:
        while True:
            try:
                texto = input("Você: ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if not texto:
                continue
            if texto.lower() in {"sair", "exit", "quit"}:
                break
            if texto == "/estado":
                atual = await session_service.get_session(app_name=APP_NAME, user_id=USER_ID,
                                                          session_id=sessao.id)
                print(json.dumps(atual.state, ensure_ascii=False, indent=2))
                continue
            if t.arquivo:
                t.arquivo.write(f"Você: {texto}\n")
            await processar_turno(runner, sessao.id, texto, t)
    finally:
        t.escrever("Atendimento encerrado. Até logo!")
        t.fechar()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        sys.exit(0)
