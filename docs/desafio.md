# Placar do desafio convidado

O placar público tem as abas **Mês** e **Ano** e usa o mesmo cálculo do GymRats. O build é `frontend/dist-desafio/` e o workflow é **Atualizar novo desafio**, com execução diária às 00h07 em São Paulo e disparo manual pelo GitHub Actions. O cadastro começa com bônus de calorias desativado.

## Validar o grupo

1. Use uma conta GymRats autorizada pela organizadora para o novo grupo. Entre pelo convite no app e confirme o nome, o período, o cadastro e a autorização para divulgar os nomes de perfil e os resultados.
2. Na raiz deste repositório, execute `PYTHONPATH=backend python3 -m gymrats.desafio.access login`. Em seguida, use `PYTHONPATH=backend python3 -m gymrats.desafio.access groups` para obter o ID numérico do grupo em `.local/desafio/groups.json`. O código de convite é diferente desse ID. Use `PYTHONPATH=backend python3 -m gymrats.desafio.access members ID` para consultar os IDs das contas. Confira a lista completa no app.
3. Crie `.local/desafio/challenge.json` com os campos abaixo. Substitua os valores pelos confirmados, use `end: null` se for um clube contínuo e cadastre cada conta aprovada em `participants` com valor `false`.

   ```json
   {
     "challenge_id": 123456,
     "name": "Nome do desafio",
     "start": "2027-01-01",
     "end": null,
     "timezone": "America/Sao_Paulo",
     "participants": {
       "123": false
     }
   }
   ```

4. Execute `PYTHONPATH=backend python3 -m gymrats.desafio.refresh --include-today --require-results`. Compare os recortes de `.local/desafio/snapshots.json` com as cinco métricas do mês e os acumulados de distância e duração do app. Confira datas-limite, nomes e unidades, sobretudo duração em minutos.
5. Para abrir a prévia local, execute `npm ci --prefix frontend` e `npm run dev:desafio --prefix frontend`. Para gerar o build de publicação, use `npm run build:desafio --prefix frontend`.

A API interna pode mudar. Uma tabela vazia, uma conta sem aprovação, divergências nas sete consultas ou o sumiço de uma conta em um recorte já coletado interrompem a atualização. Nomes iguais também exigem conferência dos perfis antes de publicar. A comparação no app é necessária para detectar omissões idênticas em todas as tabelas.

## Ativar a publicação

1. Depois de aprovar o endereço, crie um projeto **Direct Upload** no Cloudflare Pages com branch de produção `master`. Confirme o endereço `https://<projeto>.pages.dev`. Crie um bucket **privado** no R2 para este desafio e envie a primeira coleta validada para o objeto `snapshots.json`. Use o token de R2 dedicado nesta operação. [Cloudflare Pages](https://developers.cloudflare.com/pages/get-started/direct-upload/) · [Cloudflare R2](https://developers.cloudflare.com/r2/objects/upload-objects/)

   ```sh
   npx --yes wrangler@4.169.0 r2 object put NOME-DO-BUCKET/snapshots.json \
     --file=.local/desafio/snapshots.json --content-type=application/json --remote
   ```

2. Configure no GitHub as variáveis de repositório `GYMRATS_DESAFIO_CF_ACCOUNT`, `GYMRATS_DESAFIO_PAGES_PROJECT` e `GYMRATS_DESAFIO_R2_BUCKET`. Crie o ambiente `desafio` com deploy restrito a `master`. Cadastre nele os secrets `GYMRATS_DESAFIO_PAGES_TOKEN` e `GYMRATS_DESAFIO_R2_TOKEN`, com permissões dedicadas para o Pages e o R2 desta conta, respectivamente. Cadastre também a configuração e a sessão por stdin.

   ```sh
   gh secret set GYMRATS_DESAFIO_CONFIG_JSON --env desafio < .local/desafio/challenge.json
   gh secret set GYMRATS_DESAFIO_SESSION_JSON --env desafio < .local/desafio/session.json
   ```

3. Ative `GYMRATS_DESAFIO_ENABLED=true` e dispare **Atualizar novo desafio**. Confirme o resultado das duas abas no endereço novo. O workflow consulta o R2, apura, valida o build e atualiza o estado privado antes do deploy. Se o deploy falhar, uma nova execução pode publicar o estado já validado. Se a sessão expirar, repita o login e substitua o secret deste desafio.

A configuração e os recortes identificáveis ficam no ambiente privado do Actions, no bucket privado ou em `.local/desafio/`. Os JSONs destinados ao placar ficam em `frontend/desafio/public/data/`, ignorada pelo Git. O deploy do desafio envia somente `frontend/dist-desafio/` ao Cloudflare Pages.
