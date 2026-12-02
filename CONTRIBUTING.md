# Como contribuir

Obrigado por querer ajudar o ikabot-web. Correções, ideias e melhorias são bem-vindas. Este guia
explica como preparar o ambiente e enviar uma mudança, e traz o **Acordo de Contribuição**, que todo
pull request precisa aceitar antes de entrar.

*English summary at the end.*

## Antes de começar

- **Ideia grande, conversa primeiro.** Para uma ação nova do jogo, uma mudança de fluxo ou de banco
  de dados, abra uma issue contando o que quer fazer. Assim ninguém perde tempo com algo que não
  vai entrar.
- **Correção pequena** (texto, bug, ajuste visual): pode mandar o pull request direto.
- **Falha de segurança: não abra issue nem PR público.** Siga o [SECURITY.md](SECURITY.md).

## Preparar o ambiente

Para rodar tudo, siga o [README](README.md) (`install.sh` ou `install.ps1`).

Para mexer no código e rodar os testes sem subir os containers, use Python 3.12:

```bash
# hub (painel, API e fila)
cd hub_v2
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
TEST_MARIADB=0 python manage.py test apps.game.tests_n144 --settings=config.settings.test

# agente (executa as tarefas no jogo)
cd agent_v2
pip install -r requirements.txt
PYTHONPATH=. python -m unittest discover -s tests -p test_login_diagnostics.py
```

Troque `apps.game.tests_n144` e `test_login_diagnostics.py` pelos testes da parte que você mexeu.

## Como enviar uma mudança

1. Faça um fork e crie um branch a partir do `main`.
2. **Uma mudança por pull request.** Duas correções sem relação são dois PRs.
3. **Testes:** escreva ou ajuste um teste que mostre a correção ou a função nova.
4. **Sem segredos.** Nada de `.env`, senhas, tokens, proxies, endereços de servidores ou dados de
   contas reais do jogo: nem no código, nem nos testes, nem em prints.
5. **Não mexa nos arquivos `VERSION`.** O mantenedor sobe a versão quando publica.
6. Abra o pull request preenchendo o modelo e marque o aceite do Acordo de Contribuição.

O CI roda testes e verificações de interface (inclusive no celular) em todo pull request, e ele
precisa passar. O mantenedor revisa, pode pedir ajustes e decide o que entra. Uma mudança aceita
pode ser ajustada antes de ser publicada.

## Padrões do projeto

- **Textos da interface em português do Brasil**, curtos e diretos.
- **Comentários e nomes no código em inglês**, explicando o porquê, não o óbvio.
- **Uma ação nova do jogo** entra no catálogo de ações e no fluxo padrão de job (página Ações do
  Jogo), com as escolhas por conta e cidade no formulário.
- **O CSS do hub é pré-compilado:** use as classes que já existem ou estilo no próprio template;
  não recompile o `output.css`.
- **Mensagens de commit** dizem o que mudou e por quê, em português ou inglês.

## Acordo de Contribuição

Versão 1.0.

O ikabot-web é distribuído sob a licença [PolyForm Noncommercial 1.0.0](LICENSE). Para que o projeto
possa continuar sendo mantido, publicado e licenciado, inclusive em outras condições no futuro, cada
contribuição precisa deste acordo. Abrir um pull request e marcar o aceite (ou comentar no PR
"Li e aceito o Acordo de Contribuição, versão 1.0") significa concordar com os termos abaixo para
aquela contribuição.

**Termos usados.** "Você" é quem envia a contribuição. "Mantenedor" é o titular do projeto ikabot-web
(conta `rdgweb` no GitHub) e quem vier a sucedê-lo na titularidade do projeto. "Contribuição" é
qualquer código, texto, imagem ou outro material que você envia ao projeto.

1. **Autoria.** Você declara que a contribuição é sua, ou que tem o direito de enviá-la nestes
   termos. Se ela inclui material de terceiros, você indica no pull request de onde veio e qual é a
   licença dele.
2. **Seus direitos continuam seus.** Você mantém os direitos autorais sobre a sua contribuição e
   pode usá-la como quiser em qualquer outro lugar.
3. **Licença ao mantenedor.** Você concede ao mantenedor uma licença mundial, perpétua,
   irrevogável, gratuita e não exclusiva para usar, copiar, modificar, distribuir, sublicenciar e
   licenciar a contribuição, junto com o projeto ou não, sob a licença atual do projeto ou sob
   qualquer outra, **inclusive para uso comercial**.
4. **Patentes.** Se você tiver patentes que a contribuição use, concede ao mantenedor e a quem
   recebe o projeto uma licença de patente nas mesmas condições do item 3, limitada ao que a
   contribuição precisa para funcionar.
5. **Sem garantia.** A contribuição é enviada como está, sem garantia de qualquer tipo.
6. **Sem obrigação.** O mantenedor não é obrigado a aceitar, usar ou manter a contribuição.
7. **Créditos.** O histórico do git guarda a autoria de cada contribuição.

## Dúvidas

Abra uma issue com a sua pergunta.

---

## English summary

**Contributing.** Discuss large changes in an issue first; small fixes can go straight to a pull
request. Report security problems privately as described in [SECURITY.md](SECURITY.md), never in a
public issue. Fork, branch from `main`, keep one change per pull request, add or update tests, never
commit secrets or real game account data, and leave the `VERSION` files alone. CI runs on every pull
request and must pass. UI text is Brazilian Portuguese; code comments and names are English.

**Contribution Agreement (version 1.0).** Every pull request must accept the agreement above, by
ticking the box in the pull request template or commenting "I have read and accept the Contribution
Agreement, version 1.0". In short: you confirm the contribution is yours to give; you keep your
copyright; you grant the project's maintainer (the `rdgweb` GitHub account and successors) a
worldwide, perpetual, irrevocable, royalty-free, non-exclusive license, plus a matching patent
license, to use, modify, distribute, sublicense and relicense it, including commercially; it comes
with no warranty; and the maintainer is not obliged to accept or keep it. The Portuguese text above
is the one that applies.
