import { useEffect, useState, type FormEvent } from "react";
import { formatTimestamp } from "../format";
import { LocalTallyInstructions } from "./LocalTallyInstructions";
import { request, RequestError, type Run } from "./refreshApi";

type Session = { token: string; expires: number };
const endpoint = (import.meta.env.VITE_REFRESH_URL ?? "").replace(/\/$/, "");

export function runLabel(run: Run): string {
  if (run.status !== "completed") return run.status === "in_progress" ? "Atualizando dados e publicando…" : "Aguardando execução…";
  if (run.conclusion === "success") return "Atualização concluída";
  if (run.conclusion === "cancelled") return "Atualização cancelada";
  return "A atualização não foi concluída. Consulte os detalhes.";
}

export default function RefreshPanel() {
  // Credentials and session tokens never enter persistent browser storage.
  const [session, setSession] = useState<Session | null>(null);
  const [runs, setRuns] = useState<Run[]>([]);
  const [pending, setPending] = useState<Run | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [section, setSection] = useState<"refresh" | "tally">("refresh");

  function handleError(reason: unknown) {
    if (reason instanceof RequestError && reason.status === 401) setSession(null);
    setError(reason instanceof RequestError ? reason.message : "Não foi possível conectar. Confira sua conexão e o GitHub Actions antes de tentar novamente.");
  }

  useEffect(() => {
    if (!session) { setRuns([]); setPending(null); setSection("refresh"); return; }
    if (section !== "refresh") return;
    let disposed = false;
    const refresh = async () => {
      try {
        const data = await request<{ runs: Run[] }>("/runs", session.token);
        if (!disposed) { setRuns(data.runs); setError(""); }
      } catch (reason) { if (!disposed) handleError(reason); }
    };
    void refresh();
    const poll = window.setInterval(() => { void refresh(); }, 10000);
    return () => { disposed = true; clearInterval(poll); };
  }, [session, section]);

  useEffect(() => {
    if (!session) return;
    const expiry = window.setTimeout(() => { setSession(null); setError("Sessão expirada. Entre novamente."); }, Math.max(0, session.expires - Date.now()));
    return () => clearTimeout(expiry);
  }, [session]);

  async function login(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const fields = new FormData(form);
    setBusy(true); setError(""); setNotice("");
    try {
      const data = await request<{ token: string; expires_in: number }>("/login", undefined, { username: fields.get("username"), password: fields.get("password") });
      form.reset();
      setSession({ token: data.token, expires: Date.now() + data.expires_in * 1000 });
    } catch (reason) { handleError(reason); }
    finally { setBusy(false); }
  }

  async function start() {
    if (!session || busy) return;
    setBusy(true); setError(""); setNotice("");
    try {
      const data = await request<{ run: Run; existing: boolean }>("/refresh", session.token, {});
      setPending(data.run);
      setNotice(data.existing ? "Já há uma atualização em andamento. Acompanhe abaixo." : "Atualização solicitada. Você pode fechar esta página; o processo continua.");
    } catch (reason) { handleError(reason); }
    finally { setBusy(false); }
  }

  const tracked = pending ? runs.find(run => run.id === pending.id) ?? pending : null;
  const active = runs.some(run => run.status !== "completed") || !!(tracked && tracked.status !== "completed");
  const displayed = tracked ? [tracked, ...runs.filter(run => run.id !== tracked.id)] : runs;
  return <section className="refresh-panel panel" aria-labelledby="refresh-title">
    <h1 id="refresh-title">{session ? "Painel do GymRats" : "Atualizar o site"}</h1>
    {!session && <p>Consultar os rankings, validar os dados e publicar as novidades.</p>}
    {!endpoint ? <p role="status">A atualização manual ainda não foi configurada.</p>
      : !session ? <form onSubmit={login}>
        <label className="field"><span>Usuário</span><input name="username" autoComplete="username" required maxLength={200} disabled={busy} /></label>
        <label className="field"><span>Senha</span><input name="password" type="password" autoComplete="current-password" required maxLength={1000} disabled={busy} /></label>
        <button className="button" disabled={busy}>{busy ? "Entrando…" : "Entrar"}</button>
      </form> : <>
        <nav className="refresh-panel__actions" aria-label="Seções do painel">
          <button type="button" className="chip" aria-pressed={section === "refresh"} onClick={() => setSection("refresh")}>Atualizar</button>
          <button type="button" className="chip" aria-pressed={section === "tally"} onClick={() => setSection("tally")}>Apurar</button>
        </nav>
        {section === "tally" ? <LocalTallyInstructions /> : <>
          <p className="note">A atualização manual inclui as atividades de hoje, no horário de São Paulo. O dia atual aparece como parcial.</p>
          <button type="button" className="button" disabled={busy || active} onClick={() => { void start(); }}>{busy ? "Solicitando…" : active ? "Atualização em andamento" : "Atualizar agora"}</button>
          <p className="hint">O processo pode levar alguns minutos. O andamento é consultado a cada 10 segundos.</p>
          <ul className="panel__list" aria-label="Atualizações recentes">
            {displayed.map(run => <li key={run.id}>
              <strong>{run.title && `${run.title} · `}{runLabel(run)}</strong>
              <p className="note">{formatTimestamp(run.created_at)} · <a href={run.url} target="_blank" rel="noopener noreferrer">Ver execução</a></p>
              {run.status === "completed" && run.conclusion === "success" && <a href={import.meta.env.BASE_URL}>Abrir site atualizado</a>}
            </li>)}
          </ul>
          {notice && <p role="status">{notice}</p>}
        </>}
        <p><button type="button" className="button button--ghost" disabled={busy} onClick={() => { setSession(null); setNotice(""); setError(""); }}>Sair</button></p>
      </>}
    {error && (!session || section === "refresh") && <p className="status--error" role="alert">{error}</p>}
    <p><a href="#/">Voltar ao placar</a></p>
  </section>;
}
