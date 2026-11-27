import { FormEvent, useState } from "react";
import { api } from "../api";

export default function ChangePasswordPage({ forced, onDone }: { forced: boolean; onDone: () => void }) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState("");
  const [ok, setOk] = useState(false);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError("");
    if (next !== confirm) return setError("A confirmação não confere com a nova senha.");
    if (next.length < 12) return setError("A nova senha precisa ter pelo menos 12 caracteres.");
    setBusy(true);
    try {
      await api("/api/auth/password", { method: "POST", json: { current_password: current, new_password: next } });
      setOk(true);
      setTimeout(onDone, 1200);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Não foi possível alterar a senha.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="mx-auto max-w-sm space-y-4 rounded-lg border bg-white p-6 shadow-sm" aria-labelledby="titulo-senha">
      <h1 id="titulo-senha" className="text-xl font-semibold">Alterar senha</h1>
      {forced && (
        <p className="rounded bg-amber-50 p-2 text-sm text-amber-900">
          Você entrou com uma senha provisória. Crie agora a sua senha pessoal para continuar.
        </p>
      )}
      <div>
        <label htmlFor="atual" className="label">{forced ? "Senha provisória" : "Senha atual"}</label>
        <input id="atual" type="password" autoComplete="current-password" required className="input" value={current} onChange={(e) => setCurrent(e.target.value)} />
      </div>
      <div>
        <label htmlFor="nova" className="label">Nova senha (mínimo 12 caracteres)</label>
        <input id="nova" type="password" autoComplete="new-password" required minLength={12} className="input" value={next} onChange={(e) => setNext(e.target.value)} />
        <p className="mt-1 text-xs text-slate-500">Dica: uma frase com quatro ou mais palavras é forte e fácil de lembrar.</p>
      </div>
      <div>
        <label htmlFor="confirma" className="label">Confirme a nova senha</label>
        <input id="confirma" type="password" autoComplete="new-password" required className="input" value={confirm} onChange={(e) => setConfirm(e.target.value)} />
      </div>
      {error && <p role="alert" className="rounded bg-red-50 p-2 text-sm text-red-800">{error}</p>}
      {ok && <p role="status" className="rounded bg-green-50 p-2 text-sm text-green-900">Senha alterada.</p>}
      <div className="flex gap-2">
        <button type="submit" className="btn-primary" disabled={busy}>{busy ? "Salvando…" : "Salvar nova senha"}</button>
        {!forced && <button type="button" className="btn-secondary" onClick={onDone}>Cancelar</button>}
      </div>
    </form>
  );
}
