import { useState } from "react";
import { api, ApiError, localTimezone } from "../api";
import type { Connection } from "../api";
import { Glass } from "../components";
import { haptic } from "../tg";

type Props = {
  allowedHosts: string[];
  demoAvailable: boolean;
  reconnectUrl?: string;
  onDone: (c: Connection, warning?: string) => void;
};

export function Connect({ allowedHosts, demoAvailable, reconnectUrl, onDone }: Props) {
  const [url, setUrl] = useState(reconnectUrl || (allowedHosts.length === 1 ? `https://${allowedHosts[0]}` : ""));
  const [site, setSite] = useState<{ base_url: string; site_name: string; maintenance: boolean } | null>(null);
  const [user, setUser] = useState("");
  const [pass, setPass] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<{ code: string; message: string } | null>(null);

  const fail = (e: unknown) => {
    haptic("error");
    if (e instanceof ApiError) setErr({ code: e.code, message: e.message });
    else setErr({ code: "error", message: "Что-то пошло не так" });
  };

  const check = async () => {
    setBusy(true); setErr(null);
    try { setSite(await api.check(url)); haptic("light"); } catch (e) { fail(e); } finally { setBusy(false); }
  };

  const connect = async () => {
    if (!site) return;
    setBusy(true); setErr(null);
    try {
      const r = await api.connect({ base_url: site.base_url, username: user.trim(), password: pass, timezone: localTimezone() });
      setPass("");
      haptic("success");
      onDone(r.connection, r.warning);
    } catch (e) { fail(e); } finally { setBusy(false); }
  };

  const demo = async () => {
    setBusy(true); setErr(null);
    try { const r = await api.connect({ demo: true, timezone: localTimezone() }); onDone(r.connection); } catch (e) { fail(e); } finally { setBusy(false); }
  };

  return (
    <div className="page pad-top">
      <div className="hero">
        <img className="hero-badge" src="/icon.svg" alt="" />
        <h1>Course Panel</h1>
        <p className="muted">Независимый клиент для Moodle™: личные сообщения вашего вуза. Пароль не сохраняется; токен хранится зашифрованным на вашем сервере.</p>
      </div>

      <Glass className="card stack gap-12">
        <label className="field">
          <span>Адрес Moodle</span>
          <input
            inputMode="url" autoCapitalize="off" autoCorrect="off" spellCheck={false}
            placeholder="https://moodle.university.ru"
            value={url} onChange={(e) => { setUrl(e.target.value); setSite(null); }}
            onKeyDown={(e) => e.key === "Enter" && !busy && url && !site && check()}
          />
        </label>

        {!site && (
          <button className="btn btn-primary" disabled={busy || !url.trim()} onClick={check}>
            {busy ? "Проверяю…" : "Проверить подключение"}
          </button>
        )}

        {site && (
          <>
            <div className="site-ok">
              <span className="ok-dot" /> <b>{site.site_name || site.base_url}</b>
              <div className="muted small">Мобильный доступ включён</div>
              {site.maintenance && <div className="warn small">На сайте идут технические работы</div>}
            </div>
            <label className="field">
              <span>Логин</span>
              <input autoCapitalize="off" autoCorrect="off" spellCheck={false} autoComplete="username" value={user} onChange={(e) => setUser(e.target.value)} />
            </label>
            <label className="field">
              <span>Пароль</span>
              <input type="password" autoComplete="current-password" value={pass} onChange={(e) => setPass(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && !busy && user && pass && connect()} />
            </label>
            <button className="btn btn-primary" disabled={busy || !user.trim() || !pass} onClick={connect}>
              {busy ? "Подключаю…" : "Подключить аккаунт"}
            </button>
          </>
        )}

        {err && <div className="inline-error" role="alert">{explain(err)}</div>}
      </Glass>

      {demoAvailable && (
        <button className="btn btn-ghost demo-btn" disabled={busy} onClick={demo}>Открыть демо с тестовыми данными</button>
      )}
    </div>
  );
}

function explain(e: { code: string; message: string }): string {
  switch (e.code) {
    case "invalid_credentials": return "Неверный логин или пароль. Проверьте раскладку и регистр.";
    case "auth_expired": return "Доступ истёк. Введите данные заново.";
    case "mobile_api_disabled": return "Мобильный API Moodle отключён администратором вуза. Подключиться таким способом нельзя.";
    case "server_unreachable": return e.message || "Сервер Moodle недоступен.";
    case "not_allowed": return e.message;
    case "offline": return e.message;
    default: return e.message;
  }
}
