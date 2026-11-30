# AGENTS.md

## Objetivo do projeto
Reduzir o risco de perda de gravacao em dispositivos de seguranca, detectando indisponibilidade e oscilacao com o menor atrito de implantacao.

## Decisao de arquitetura (vigente)
- Manter o projeto o mais simples possivel.
- Nao utilizar API do ACC.
- Nao depender de banco externo para runtime.
- Arquitetura minima com 1 servico:
  - `monitor` (Python/FastAPI + loop de monitoramento)

## Escopo funcional atual
- Lista de cameras estatica em `monitor/cameras.json`.
- Monitoramento ativo por dispositivo:
  - `camera`: teste de conectividade TCP na porta 554 + teste RTSP via `OPTIONS`
  - `access_control_panel`: ICMP ping (binario `ping` do sistema, sem raw socket).
    A porta do controlador costuma estar presa pela conexao do LS
    Communication Server (OnGuard), entao TCP nao serve como teste de vida.
    Validacao mais rica via OnGuard (MCP) eh fase futura.
- Persistencia local em JSON:
  - estado atual por camera (`STATE_FILE`)
  - historico de transicoes (`EVENTS_FILE`)
- Superficie HTTP atual:
  - `GET /` (dashboard HTML)
  - `GET /health`
  - `GET /report`
  - `GET /devices`
  - `POST /devices`
  - `GET /report/availability`
- Operacao assistida pelo painel:
  - cadastro de dispositivos `camera` (com `rtsp_url`) e
    `access_control_panel` (so IP, sem `rtsp_url`)
  - persistencia do cadastro em `monitor/cameras.json`
- Leitura operacional:
  - destacar dispositivos offline agora
  - destacar dispositivos oscilando com frequencia
  - sinalizar risco operacional para playback

## Convencoes de status e motivo
- `status`:
  - `O` = online
  - `F` = offline
- `reason`:
  - `ok` = dispositivo online
  - `tcp` = falha em TCP 554 (camera)
  - `rtsp` = falha na validacao RTSP (camera)
  - `auth` = credencial RTSP invalida (camera)
  - `ping` = sem resposta ao ICMP ping (access_control_panel)
- `device_type`:
  - `camera` (implementado), `access_control_panel` (implementado),
    `rf_antenna` (catalogado, ainda nao implementado)

## Arquivos principais
- `docker-compose.yml`
- `docker-compose.sim.yml`
- `monitor/.env`
- `monitor/cameras.json`
- `monitor/cameras.example.json`
- `monitor/app/config.py`
- `monitor/app/main.py`
- `monitor/tests/test_main.py`
- `monitor/pytest.ini`

## Variaveis de ambiente (monitor/.env)
- `CHECK_INTERVAL_SECONDS`
- `TCP_TIMEOUT_SECONDS`
- `RTSP_TIMEOUT_SECONDS`
- `ICMP_TIMEOUT_SECONDS`
- `MAX_CONCURRENT_CHECKS`
- `CAMERAS_FILE`
- `STATE_FILE`
- `EVENTS_FILE`
- `MAX_EVENTS`
- `ENABLE_API_DOCS`
- `APP_USERNAME`
- `APP_PASSWORD`
- `ALLOWED_DEVICE_NETWORKS`

## Regras operacionais
- Evitar reintroduzir integracao com ACC API e banco externo, salvo solicitacao explicita.
- Priorizar simplicidade de deploy e recuperacao.
- Registrar apenas transicoes de estado em eventos.
- Atualizar status atual a cada ciclo.
- Priorizar a deteccao antecipada de indisponibilidade antes que ela vire perda de gravacao.
- Nao expor `rtsp_url` em respostas HTTP nem no dashboard.
- Manter autenticacao ativa no painel e nas APIs, exceto `GET /health`.
- Limitar o monitoramento aos enderecos explicitamente configurados. O campo
  `ip` aceita IP literal **ou hostname**. `ALLOWED_DEVICE_NETWORKS`, quando
  definido, so e' aplicado a valores que sao IP literal — hostname nao da pra
  validar sem DNS e passa direto (relaxamento aceito).
- `ip` e `rtsp_url` sao **desacoplados**: o host do RTSP pode ser IP ou
  hostname e nao precisa coincidir com o `ip`. O check TCP mira `ip:554`;
  o check RTSP mira o host:porta da propria URL. Nome, IP/host e RTSP sao
  editaveis de forma independente (`PATCH /devices/{id}`).

## Testes
- Framework: `pytest` + `pytest-asyncio`.
- Rodar em `monitor/`:
  - `pip install -r requirements.txt`
  - `python -m pytest -q`
- Depois de qualquer implementacao ou alteracao de codigo, executar a suite de testes antes de considerar o trabalho concluido.

## Limites conhecidos
- Sem frontend separado; apenas dashboard embutido no backend.
- Sem deteccao de qualidade de imagem.
- Persistencia local (sem HA/replicacao).

## Proximas evolucoes (somente se solicitado)
1. Exportar relatorios diarios em CSV.
2. Adicionar endpoint de eventos recentes.
3. Adicionar envio de alerta por webhook.
4. Status real dos controladores via OnGuard (MCP lenel-onguard), em vez
   do ICMP ping atual — quando o cliente pedir e a integracao for liberada.


## Evaluation copy rules
- Preserve the fresh history and synthetic fixtures; do not import the source repository history or operational configuration.
- Missing or partial HTTP Basic credentials must deny protected requests. Only `/health` is exempt.
- Install `monitor/requirements-dev.txt` for tests and retain the existing coverage threshold.
- This copy has no deployment jobs. Do not add operational runner names, credentials, or client-specific paths.
