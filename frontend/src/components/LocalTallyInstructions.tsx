export function LocalTallyInstructions() {
  return (
    <section aria-labelledby="local-tally-title">
      <h2 id="local-tally-title" className="subtitle">Apurar no computador</h2>
      <p>Para rodar agora, abra dois terminais na pasta do GymRats:</p>
      <ol className="local-tally-steps">
        <li>
          No primeiro, inicie a API:
          <pre><code>uv run --extra api python -m gymrats.serve --host 127.0.0.1 --port 8000</code></pre>
        </li>
        <li>
          No segundo, instale as dependências e inicie o site local:
          <pre><code>{`npm ci --prefix frontend
npm run dev:local --prefix frontend -- --host 127.0.0.1 --port 5173 --strictPort`}</code></pre>
        </li>
        <li>
          Deixe os dois terminais abertos. Entre em{" "}
          <a href="http://127.0.0.1:5173/#/admin" target="_blank" rel="noopener noreferrer">
            Apurar no computador
          </a> e escolha o mês.
          <p>
            <strong>Se o GymRats pedir conexão:</strong> informe o e-mail da sua conta,
            clique em <strong>Solicitar código</strong>, digite o código recebido e
            clique em <strong>Conectar</strong>.
          </p>
          <p>Clique em <strong>Buscar dados do GymRats</strong>.</p>
        </li>
        <li>
          Clique em <strong>Conferir / retomar</strong>, revise os dados e selecione{" "}
          <strong>Ver o resultado</strong>. Para o mês atual, use{" "}
          <strong>Salvar prévia do mês</strong>. Para um mês encerrado, use{" "}
          <strong>Fechar o mês</strong>.
        </li>
      </ol>
      <p>
        <strong>Depois de salvar:</strong> a apuração fica gravada no seu computador.
        Para publicar esse resultado no placar, abra um PR com os arquivos da
        apuração e faça o merge.
      </p>
    </section>
  );
}
