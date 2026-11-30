# Atendimento compartilhado de previsão

Um serviço atende @previsaomg, @previsaopr, @previsaors, @otemposp,
@previsaobsb e @previsaovr. Comentário reconhecido recebe a previsão de
hoje e amanhã no direct, seguida de confirmação no comentário. DMs com texto
recebem a previsão no direct. RJ e Sul Flu têm seus webhooks próprios.

## Configuração no Render

- Build: `pip install -r atendimento-rede/requirements.txt`
- Start: `gunicorn --chdir atendimento-rede --bind 0.0.0.0:$PORT --workers 1 --threads 4 app:app`
- Saúde: `/ping`
- `MET_USER_AGENT`: identificador do serviço e contato do responsável.
- `INSTAGRAM_CONTAS`: objeto JSON secreto. Adicione uma entrada por perfil
  com as chaves `instagram_id`, `access_token`, `app_secret` e `verify_token`.
  Use a chave de assinatura do app Meta vinculado ao perfil. A chave externa
  do objeto é o handle em minúsculas, sem @.
- `META_GRAPH_VERSION`: opcional, padrão `v27.0`.
- `ATENDIMENTO_DB`: opcional, caminho do SQLite para deduplicação. Por padrão
  fica em /tmp. Reinício em serviço sem disco persistente pode perder o
  registro de eventos. A fila de entregas é mantida em memória.

## Autorizar cada conta no app da Meta

1. Em Instagram Login, autorize a conta profissional com
   `instagram_business_basic`, `instagram_business_manage_comments` e
   `instagram_business_manage_messages`. Gere um token com os escopos e
   confira se o ID retornado corresponde à conta que vai responder.
2. Configure `https://<servico>/webhook/<perfil>` como callback do app e use
   o verify token dessa entrada. Se várias contas forem autorizadas no
   mesmo app, configure um único callback usando um dos perfis do app.
   O serviço usa o ID da conta no evento e aceita apenas contas associadas
   à mesma chave de assinatura.
3. Assine `comments` e `messages` no app e na inscrição da conta profissional.
4. Teste com outra conta comentando uma localidade atendida em um Reel recente,
   depois envie a mesma localidade por DM. Confira previsão, origem da resposta
   e confirmação pública. Compare também com um comentário sem localidade.

## Atualizar localidades

`catalogos.json` contém os pontos editoriais dos seis canais. Para atualizar,
baixe os arquivos listados em `gerar_catalogos.py` numa pasta com uma subpasta
por repositório, instale PyYAML e rode:

```sh
python atendimento-rede/gerar_catalogos.py /caminho/fontes > atendimento-rede/catalogos.json
```

As previsões consultam MET Norway Locationforecast com cache de três horas.
A resposta usa horário de Brasília e mostra temperaturas das horas disponíveis.


## Expansão segura — novembro de 2026

- Limites conservadores: 10 atendimentos/dia por seguidor confirmado; 3 por
  não seguidor ou status desconhecido; 100 por janela móvel de uma hora e
  1.000 por dia por perfil. São limites de tentativas, não garantias de entrega.
- Somente interações recebidas. Comentários devem nomear uma localidade
  (isoladamente ou com intenção meteorológica); a confirmação pública vem
  apenas depois de a API aceitar o Direct. Não há campanhas em massa.
- `SENDER_PAUSED`: lista de handles separados por vírgula. `SENDER_ENABLE_NEW`:
  autorizar expressamente tempobsb/previsaoba após pausa de quatro dias,
  credenciais e teste. O handle antigo previsaobsb fica desativado.
- MET Norway é o padrão. `OPEN_METEO_NONCOMMERCIAL=1` habilita Open-Meteo
  somente quando o uso for elegível ao plano não comercial. Pedido “7 dias”
  ou “semana” amplia a resposta; não preencher valores ausentes.
- /ping informa perfis habilitados e se a base está em /tmp. O SQLite em
  Render Free perde deduplicação e quotas após reinício: não é persistente.
  Antes de ativar toda a rede, provisionar armazenamento durável e validar
  comportamento de reinício, concorrência, janela de atendimento e falhas.
- Catálogos atualizados nesta branch: RS 497 pontos, BA 417, DF 35.
  PR/MG/SP/VR ainda usam os catálogos editoriais anteriores. O gerador original
  deverá ser atualizado para não sobrescrever as novas entradas.
- Testes: `cd atendimento-rede && python -m unittest -v test_sender`.
- Checklist antes do rollout: verificar tokens Meta por conta, assinatura
  comments/messages e callback, testar comentário e Direct com conta externa,
  renovar credenciais do serviço sem logar valores, verificar limites/filas
  e persistência, ampliar catálogos, integrar alertas oficiais e só então
  incluir CTA nos respectivos vídeos. Manter RJ/SulFlu no serviço original.


## Atualização de fechamento

- MG: 853 municípios; PR: 399; RS: 497; BA: 417; SP: 645 municípios mais 58 pontos editoriais (703 registros); DF: 36 pontos; VR: 5 pontos. Catálogo e códigos IBGE usam dados dos pipelines e kelvins/municipios-brasileiros (MIT); pontos homônimos da capital paulista são desambiguados.
- `SENDER_DATABASE_URL`: URL PostgreSQL secreta; o backend cria as tabelas e usa lock transacional. `SENDER_REQUIRE_PERSISTENCE=1` impede envios sem banco durável. Não provisionar banco temporário como se fosse permanente: Render Free expira em 30 dias. Testar PostgreSQL real antes do rollout.
- `avisos.py` consulta CAP IDAP e INMET quando o usuário solicita avisos; exige código IBGE explícito e vigência. Falhas e cobertura incompleta são sinalizadas.
- `renovar_tokens.py`: verificação de identidade sem mostrar credenciais; execução padrão apenas diagnóstica. `--apply` exige RENDER_API_KEY e SENDER_DATABASE_URL, valida a conta antes e depois do refresh e atualiza apenas INSTAGRAM_CONTAS. Não foi executado com credenciais reais. OAuth 190 de token revogado/expirado requer novo login.
- O workflow Monitor Sender em main consulta os três endpoints /ping diariamente, às 09:17 BRT, sem enviar DMs. Não comprova entrega.
- CTA somente depois do teste real individual: "Quer a previsão da sua cidade? Mande o nome do município no Direct." Para comentários: "Comente sua cidade para receber a previsão no Direct." Não ativar CTAs em canais sem atendimento validado.
- Pré-produção: confirmar persistência real, cadastrar contas com consentimento Meta, validar permissões e assinaturas, teste com conta controlada, verificar carga, só então liberar perfis e CTAs. RJ e SulFlu permanecem como estão.
