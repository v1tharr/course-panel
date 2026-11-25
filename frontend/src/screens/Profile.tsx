import { useState } from "react";
import { api, ApiError, tzLabel } from "../api";
import type { Connection } from "../api";
import { Glass } from "../components";

const ZONES = ["Asia/Tomsk", "Europe/Moscow", "Asia/Yekaterinburg", "Asia/Novosibirsk", "Asia/Krasnoyarsk", "Asia/Irkutsk", "Asia/Vladivostok", "UTC"];

export function Profile({ conn, onChange, onReconnect }: { conn: Connection; onChange: () => void; onReconnect: () => void }) {
  const [confirm, setConfirm] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const disconnect = async () => {
    try { await api.disconnect(); onChange(); } catch (e) { setErr(e instanceof ApiError ? e.message : "Ошибка"); }
  };

  return (
    <div className="page pad-top">
      <h2 className="page-title">Профиль</h2>

      <Glass className="card stack gap-10">
        <Row label="Moodle" value={conn.demo ? "Демо-режим" : conn.base_url} />
        <Row label="Сайт" value={conn.site_name || "—"} />
        <Row label="Аккаунт" value={conn.fullname || conn.username || "—"} />
        <Row label="Состояние" value={conn.status === "active" ? "Подключено" : "Доступ истёк"} accent={conn.status !== "active"} />
      </Glass>

      <Glass className="card stack gap-10">
        <div className="strong">Часовой пояс</div>
        <div className="muted small">В нём показываются запланированные сообщения.</div>
        <select
          value={conn.timezone}
          onChange={async (e) => { try { await api.setTimezone(e.target.value); onChange(); } catch { setErr("Не удалось изменить пояс"); } }}
        >
          {[...new Set([conn.timezone, ...ZONES])].map((z) => <option key={z} value={z}>{tzLabel(z)}</option>)}
        </select>
      </Glass>

      {err && <div className="inline-error">{err}</div>}

      <button className="btn btn-ghost" onClick={onReconnect}>Переподключить аккаунт</button>
      {!confirm
        ? <button className="btn btn-danger-ghost" onClick={() => setConfirm(true)}>Отключить аккаунт</button>
        : (
          <Glass className="card stack gap-10">
            <div className="small">Токен Moodle и очередь сообщений будут удалены. Переписка в Moodle не пострадает.</div>
            <div className="row gap-8">
              <button className="btn btn-danger" onClick={disconnect}>Отключить</button>
              <button className="btn btn-ghost" onClick={() => setConfirm(false)}>Оставить</button>
            </div>
          </Glass>
        )}
      <div className="muted tiny center pad-bottom">{conn.demo ? "Демо-данные не связаны с реальным Moodle" : "Пароль не хранится. Только зашифрованный токен на сервере."}</div>
    </div>
  );
}

function Row({ label, value, accent }: { label: string; value: string; accent?: boolean }) {
  return (
    <div className="row between gap-12">
      <span className="muted small">{label}</span>
      <span className={`small ellipsis ${accent ? "accent-warn" : ""}`}>{value}</span>
    </div>
  );
}
