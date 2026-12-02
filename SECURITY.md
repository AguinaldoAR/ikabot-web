# Segurança

O ikabot-web guarda senhas de contas do jogo, proxies e tokens. Uma falha aqui pode expor contas de
outras pessoas, por isso o aviso precisa ser privado.

*English summary at the end.*

## Como avisar

**Não abra issue, discussão nem pull request público sobre a falha.**

Use o aviso privado do GitHub: na página do repositório, aba **Security**, botão
**Report a vulnerability**. Só o mantenedor vê o que você enviar.

Conte, se puder:

- o que encontrou e onde (arquivo, página, endpoint ou serviço);
- como reproduzir, passo a passo;
- o que alguém conseguiria fazer com isso;
- a versão do hub (no título das páginas do painel) e a do agente (na página Atualizações).

## O que acontece depois

O mantenedor confirma o recebimento assim que possível, avalia, corrige e publica a correção antes
de qualquer detalhe público. Quem avisou recebe o crédito, se quiser.

Só a versão mais recente recebe correções de segurança. Mantenha sua instalação atualizada
(`docker compose pull && docker compose up -d`).

## O que entra

- o hub (painel, API, fila de tarefas), o agente, o supervisor, o gateway de controle manual;
- o instalador, os arquivos do Docker Compose e as imagens publicadas.

Fora daqui:

- o próprio Ikariam e os servidores da Gameforge;
- o [ikabot](https://github.com/Ikabot-Collective/ikabot) e o IkabotAPI originais: avise nos projetos
  deles;
- falhas que só existem numa instalação com configuração insegura feita à mão (por exemplo, `.env`
  exposto na internet).

## Ao testar

- Teste só na sua própria instalação, com as suas contas.
- Não acesse, altere nem apague dados de outras pessoas, e não tente derrubar serviços.
- Pare assim que confirmar a falha e avise.

---

## English summary

Do not report security problems in public issues, discussions or pull requests. Use GitHub's
private reporting: the repository's **Security** tab, **Report a vulnerability**. Include what you
found, where, how to reproduce it, the impact, and the hub and agent versions. The maintainer
acknowledges as soon as possible and publishes a fix before any public detail; reporters are
credited if they wish. Only the latest version receives security fixes. In scope: hub, agent,
supervisor, manual-control gateway, installer, compose files and published images. Out of scope:
Ikariam itself, the upstream ikabot and IkabotAPI projects, and insecure hand-made setups. Test only
on your own installation and accounts, never touch other people's data, and do not attempt denial of
service.
