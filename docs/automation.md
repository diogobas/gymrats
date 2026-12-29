# Atualização diária e execução manual

O **cron-job.org** dispara o workflow **Atualizar dados** diariamente às
**00:02 em America/Toronto** pela API do GitHub. O cron interno do GitHub foi
retirado para evitar disparos duplicados e os atrasos observados no agendador.
O fuso do agendamento acompanha o horário de verão de Toronto. O recorte dos
rankings continua usando America/Sao_Paulo. Também pode ser iniciado manualmente em:

https://github.com/diogobas/gymrats/actions/workflows/refresh-data.yml

Selecione **Run workflow → master → Run workflow**. Não é necessário abrir o
admin local ou manter o computador ligado.

Para testar também a publicação quando o placar já estiver atualizado, marque
**force_publish** na execução manual. O mesmo parâmetro pode ser enviado pelo
cron-job.org no corpo `{"ref":"master","inputs":{"force_publish":true}}`.
Ele republica os dados validados sem alterar valores ou a data de corte. Restaure
o corpo habitual `{"ref":"master"}` após o teste.

## Atualização manual no site

A aba **Atualizar** abre a página de login. Depois de entrar com usuário e senha,
use **Atualizar** para solicitar uma coleta e acompanhar as execuções recentes.
A aba **Apurar** traz os comandos para iniciar a API e o site local, conferir os
dados e salvar o resultado.

A tela precisa da configuração descrita em [manual-refresh](../manual-refresh/README.md).
Enquanto o serviço não estiver conectado, mostra que a atualização manual ainda
não foi configurada. O GitHub Pages hospeda os arquivos estáticos; o pequeno
Worker autentica o acesso e chama o Actions sem expor o token ao navegador.
O cron-job.org continua responsável pelo agendamento diário.

O botão **Atualizar agora** usa o mesmo `refresh-data.yml`, em `master`, com
`include_today=true`: inclui as atividades do dia atual em São Paulo, inclusive
no primeiro dia do mês. O último dia do recorte fica explicitamente parcial. O cron-job.org usa
`include_today=false`: coleta até ontem, exceto no primeiro dia do mês,
quando publica o dia em andamento para abrir o novo placar.
Uma solicitação aceita aparece como aguardando execução; só o workflow completo,
incluindo a publicação quando há mudanças, confirma a conclusão. A tela consulta
o andamento a cada dez segundos. Você pode fechá-la depois de solicitar: o
processo continua no GitHub. Quando não há mudanças, o workflow termina sem
republicar. A sessão dura quinze minutos e exige novo login ao recarregar a página.

O serviço reutiliza uma execução ativa quando a encontra e limita os disparos
manuais. A concorrência já configurada no workflow mantém as coletas em série,
inclusive se o agendamento diário coincidir com um disparo manual.

Uma prévia manual mais recente é preservada quando o corte diário é anterior.
Na primeira execução após a virada em São Paulo, a rotina fecha o mês anterior
com o recorte completo, recalcula **Ano** e abre o novo placar. Se já houver uma
prévia automatizada completa, suas tabelas são reaproveitadas. Um recorte parcial
do último dia exige nova coleta. A abertura e o fechamento são publicados juntos.

O acumulado público inclui os meses fechados e usa os valores anuais de
distância e duração até o fim do último mês fechado. Empates que permanecem
após todos os critérios têm posição compartilhada e aviso no placar.
Dados inconsistentes continuam bloqueando a publicação.

Se houver falha de deploy depois do commit, reexecute com
`force_publish=true` para republicar os dados fechados.

## Disparo pelo cron-job.org

O job **8749614**, **GymRats - atualizacao diaria**, está ativo no
[console do cron-job.org](https://console.cron-job.org/). O teste de 29/10/2026,
agendado para 10:48 de São Paulo, foi disparado cerca de três segundos depois;
o GitHub aceitou o disparo com HTTP 200. A execução correspondente está em
[Actions](https://github.com/diogobas/gymrats/actions/runs/40885282051).
O workflow terminou com sucesso; a publicação foi dispensada porque não havia
alterações nos dados públicos.
Após o teste, o horário diário de 00:07 foi restaurado e confirmado.
Em 02/11/2026, o mesmo job foi atualizado para **00:02 em America/Toronto**,
preservando o destino e as credenciais. A leitura de confirmação mostrou o job
ativo e a próxima execução em **03/11/2026 às 00:02 (-05:00)**.

Para recriar o agendamento ou renovar as credenciais:

1. Crie e confirme uma conta em <https://console.cron-job.org/>. Em **Settings**,
   gere uma **API key**.
2. Em <https://github.com/settings/personal-access-tokens/new>, crie um token
   **fine-grained** chamado `GymRats cron-job.org`, com acesso somente a
   **diogobas/gymrats** e **Actions: Read and write**. Anote a expiração para
   renová-lo antes do vencimento.
3. No terminal local, dentro deste repositório, execute:

   ```sh
   python3 scripts/setup_external_schedule.py credentials
   ```

   Cole as duas credenciais quando solicitado. A digitação fica oculta. Elas são
   gravadas em `.local/external-scheduler/credentials.json`, com permissão `0600`,
   fora do Git. Não envie os valores pelo chat.
4. Para criar ou atualizar o agendamento:

   ```sh
   python3 scripts/setup_external_schedule.py configure
   ```

   O script configura **POST**, **00:02**, **America/Toronto** e o destino
   abaixo. Ele verifica a configuração salva e reutiliza o job existente para
   evitar duplicatas. O token dedicado será armazenado no header privado do job
   no cron-job.org; a credencial pessoal do `gh` não é utilizada.
5. No console do cron-job.org, execute um teste do job e confira a execução
   correspondente no GitHub. Para consultar os horários e os últimos resultados:

   ```sh
   python3 scripts/setup_external_schedule.py status
   ```

Para alterar somente o horário do job existente, preservando as credenciais
e o corpo da requisição, execute:

```sh
python3 scripts/setup_external_schedule.py reschedule
```

O status exibe somente os campos de horário e resultado, sem headers ou tokens.
O script não dispara uma execução de coleta por conta própria. Se for necessário
restaurar o cron do GitHub como alternativa, evite manter os dois agendadores
ativos depois da validação.

Referência da integração: [API do cron-job.org](https://docs.cron-job.org/rest-api.html).

O workflow já aceita `workflow_dispatch`. Um agendador externo pode chamar a
API do GitHub diretamente; a coleta, os secrets e a publicação continuam no
Actions. Não é necessário hospedar um backend do GymRats.

A requisição diária às **00:02**, com fuso **America/Toronto**, é:

```text
POST https://api.github.com/repos/diogobas/gymrats/actions/workflows/refresh-data.yml/dispatches
Accept: application/vnd.github+json
Authorization: Bearer <token dedicado do GitHub>
Content-Type: application/json
X-GitHub-Api-Version: 2026-03-10

{"ref":"master"}
```

Use um personal access token **fine-grained**, limitado ao repositório
`diogobas/gymrats`, com **Actions: Read and write**. Guarde-o no campo de
credencial/header privado do agendador. Não reutilize a credencial pessoal do
`gh`, nem coloque tokens na URL ou em arquivos versionados. Registre a expiração
do token no serviço para renová-lo antes que o disparo pare de funcionar.

Antes de retirar o `schedule` do workflow:

1. Crie o agendamento externo e confirme o fuso e a próxima execução.
2. Execute um teste pelo próprio serviço externo.
3. Confira a execução `workflow_dispatch` correspondente no Actions e o resultado
   da publicação. Uma resposta HTTP de sucesso só confirma o aceite do disparo,
   não o sucesso da coleta.
4. Retire o bloco `schedule` do YAML somente após a validação, preservando
   `workflow_dispatch`. Isso evita duas execuções diárias.

O agendamento externo também não elimina uma eventual espera por runner no
Actions. O histórico de respostas está habilitado no cron-job.org. Acompanhe
separadamente as falhas HTTP no serviço e as falhas do workflow no GitHub.

Referências: [disparo de workflows pela API do GitHub](https://docs.github.com/en/rest/actions/workflows#create-a-workflow-dispatch-event)
e [limitações do agendador do Actions](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule).

## O que ele atualiza

- Consulta os sete rankings de cada mês que precisa de coleta.
- Valida período, valores, participantes, nomes conhecidos e desempates.
- Grava meses fechados em `data/months/`, prévias em `data/previews/` e publica os JSONs.
- Executa a regressão e o build antes de versionar os dados.
- Publica no Pages explicitamente: pushes feitos com `GITHUB_TOKEN` não disparam
  outro workflow de push.
- Não faz commit quando os dados e o corte não mudaram.

Se o job perder a virada do mês, recupera os períodos pendentes em ordem
cronológica antes de publicar qualquer alteração. Os meses já fechados e as
prévias originais são preservados para auditoria.

O mesmo desafio do GymRats é usado na virada do ano. Dezembro fecha no
acumulado do ano anterior e janeiro abre uma nova temporada. As consultas
anuais de distância e duração começam em 1º de janeiro da temporada aberta.
A primeira coleta de janeiro aceita diferenças entre os participantes já
cadastrados. Novas contas precisam ser identificadas no cadastro.

## Credenciais e respostas originais

São usados dois repository secrets:

- `GYMRATS_SESSION_JSON`: somente o token e a assinatura da sessão GymRats.
- `GYMRATS_ARCHIVE_KEY`: chave aleatória independente para criptografar os
  artefatos que preservam as respostas originais e manifestos.

As credenciais não entram no código, no build público ou nos logs. O arquivo de
sessão temporário é removido ao terminar. Somente as capturas em `collections/`
entram no arquivo de auditoria; a sessão nunca é incluída. Os artefatos são
criptografados com GPG/AES256 e retidos por 30 dias no Actions, inclusive quando
a coleta parcial exige conferência. Nunca publique as respostas originais em
texto puro ou envie a chave de descriptografia junto com os artefatos.

A chave de auditoria gerada durante a configuração fica também em
`experiments/gymrats_collector/.local/daily-archive-key`, fora do Git. Preserve
uma cópia privada para poder consultar capturas antigas. Para descriptografar
um artefato baixado, com GPG instalado:

```sh
gpg --batch --pinentry-mode loopback \
  --passphrase-file experiments/gymrats_collector/.local/daily-archive-key \
  --output captures.tar.gz --decrypt gymrats-captures.tar.gz.gpg
```

## Falhas e renovação da sessão

### Contas e nomes de perfil

`data/collection-accounts.json` vincula contas conhecidas aos participantes
canônicos por identificador estável. Uma mudança de nome de perfil não exige
novo alias. As chaves são hashes do identificador da conta e do clube; os IDs
originais continuam nas capturas privadas. O arquivo não integra o build público.
Contas desconhecidas não são vinculadas por semelhança de nome.

Substituições confirmadas ficam em `retired`, com a última competência da conta
antiga e a conta substituta. Até essa competência, os valores das duas contas
são conciliados em uma única linha. Depois dela, apenas a nova conta alimenta
os rankings mensais. Para distância e duração anuais, conserva-se o acumulado
conciliado da última competência anterior e acrescenta-se o avanço da conta
nova, descontando seus valores de abertura (`opening_values`). Esses valores
devem ser conferidos nas capturas do corte para evitar duplicação do histórico.

Em 04/11/2026, o administrador confirmou que excluiu a conta indesejada de
Ricardo do desafio no GymRats e deseja manter a conta que permaneceu. A captura
da execução `41828358890` retorna somente essa conta nos sete rankings; seu ID
continua vinculado ao participante canônico Ricardo e ao histórico existente.
A conta removida estava zerada nos sete rankings da captura anterior. Ela fica
em `ignored`, sem transferência ou ajuste artificial do acumulado. Sua ausência
é esperada e não bloqueia a rotina; caso reapareça, continua excluída. Os valores
mensais e anuais da conta que permaneceu são usados integralmente. Meses já
fechados são preservados.

As sete respostas originais continuam preservadas, inclusive as contas
excluídas. A validação de identidade, valores e posições ocorre antes do filtro;
as posições são recalculadas após a conciliação. Novas contas não reconhecidas
continuam bloqueando a publicação, com mês, tipo e quantidade de problemas no
log, sem divulgar nomes privados ou respostas da API. Os detalhes ficam no
artefato criptografado.

A atualização aceita a entrada de um participante quando a conta coletada está
vinculada explicitamente em `collection-accounts.json`. Se um participante
sumir em relação à apuração anterior, a atualização exige conferência.

Coleta incompleta, nomes novos, participantes divergentes, dados inconsistentes,
correções manuais ou falha de publicação interrompem o job. A versão anterior
do site permanece disponível. Consulte a execução no Actions para identificar
os dados que precisam de correção.

Se a sessão expirar, faça login por código no admin local e renove o secret:

```sh
gh secret set GYMRATS_SESSION_JSON --repo diogobas/gymrats \
  < experiments/gymrats_collector/.local/session.json
```

Não coloque o token em comandos, prints, comentários ou no chat. Depois execute
**Run workflow** novamente. Se a chave de auditoria for rotacionada, preserve a
anterior para abrir artefatos já gerados.

## Validação offline

O CI continua sem sessão real. Os testes sintéticos cobrem datas de São Paulo,
virada do mês, recuperação de execução perdida, correções manuais, mudanças de
participantes, falhas parciais, rollback e exclusão da sessão do arquivo cifrado.
