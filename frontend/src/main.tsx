import React, { createContext, lazy, Suspense, useContext, useEffect, useState } from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter, Link, Navigate, Route, Routes, useNavigate } from "react-router-dom";
import "./index.css";
import { api } from "./api";
import LoginPage from "./pages/LoginPage";
import LibraryPage from "./pages/LibraryPage";
import DocumentPage from "./pages/DocumentPage";
import ChangePasswordPage from "./pages/ChangePasswordPage";
const ReaderPage = lazy(() => import("./pages/ReaderPage"));

type Me = { email: string; must_change_password?: boolean } | null;
const AuthCtx = createContext<{ me: Me; setMe: (m: Me) => void }>({ me: null, setMe: () => {} });
export const useAuth = () => useContext(AuthCtx);

function App() {
  const nav = useNavigate();
  const [me, setMe] = useState<Me>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api("/api/auth/me")
      .then((m) => setMe(m))
      .catch(() => setMe(null))
      .finally(() => setLoading(false));
    const onExpire = () => setMe(null);
    window.addEventListener("sessao-expirada", onExpire);
    return () => window.removeEventListener("sessao-expirada", onExpire);
  }, []);

  if (loading) return <p className="p-8" role="status">Carregando…</p>;

  return (
    <AuthCtx.Provider value={{ me, setMe }}>
      {!me ? (
        <LoginPage />
      ) : me.must_change_password ? (
        <main className="px-4 py-12">
          <ChangePasswordPage forced onDone={() => setMe({ ...me, must_change_password: false })} />
        </main>
      ) : (
        <>
          <a href="#conteudo" className="sr-only focus:not-sr-only focus:absolute focus:p-2 focus:bg-white">
            Pular para o conteúdo
          </a>
          <header className="border-b bg-white">
            <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-3">
              <Link to="/" className="text-lg font-semibold">
                Biblioteca Referencial
              </Link>
              <div className="flex items-center gap-3 text-sm">
                <span className="hidden text-slate-600 sm:inline">{me.email}</span>
                <button className="btn-secondary" onClick={() => nav("/conta/senha")}>
                  Alterar senha
                </button>
                <button
                  className="btn-secondary"
                  onClick={async () => {
                    await api("/api/auth/logout", { method: "POST" }).catch(() => {});
                    setMe(null);
                  }}
                >
                  Sair
                </button>
              </div>
            </div>
          </header>
          <main id="conteudo" className="mx-auto max-w-6xl px-4 py-6">
            <Routes>
              <Route path="/" element={<LibraryPage />} />
              <Route path="/documentos/:id" element={<DocumentPage />} />
              <Route path="/documentos/:id/ler" element={<Suspense fallback={<p role="status">Carregando o leitor…</p>}><ReaderPage /></Suspense>} />
              <Route path="/conta/senha" element={<ChangePasswordPage forced={false} onDone={() => nav("/")} />} />
              <Route path="*" element={<Navigate to="/" />} />
            </Routes>
          </main>
        </>
      )}
    </AuthCtx.Provider>
  );
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </React.StrictMode>,
);
