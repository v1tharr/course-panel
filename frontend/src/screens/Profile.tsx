import { useState } from "react";
import { api, ApiError, tzLabel } from "../api";
import type { Connection, ModuleId } from "../api";
import { Glass } from "../components";

const ZONES = ["Asia/Tomsk", "Europe/Moscow", "Asia/Yekaterinburg", "Asia/Novosibirsk", "Asia/Krasnoyarsk", "Asia/Irkutsk", "Asia/Vladivostok", "UTC"];

const MODULE_META: { id: ModuleId; label: string; hint: string }[] = [
  { id: "courses", label: "Мои курсы", hint: "Список курсов, задания, поиск и запись." },
  { id: "grades", label: "Оценки", hint: "Итоговая таблица и оценки по элементам." },
  { id: "notifications", label: "Уведомления", hint: "Колокольчик с лентой уведомлений Moodle." },
];

type Props = {
  conn: Connection;
  disabledModules: ModuleId[];
  hiddenModules: ModuleId[];
  onToggleModule: (id: ModuleId, visible: boolean) => void;
  onChange: () => void;
  onReconnect: () => void;
};

export function Profile({ conn, disabledModules, hiddenModules, onToggleModule, onChange, onReconnect }: Props) {
  const [confirm, setConfirm] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const availableModules = MODULE_META.filter((m) => !disabledModules.includes(m.id));

  const toggle = async (body: { notify_new?: boolean; notify_failures?: boolean; notify_moodle?: boolean }) => {
    try { await api.setSettings(body); onChange(); } catch (e) { setErr(e instanceof ApiError ? e.message : "Не удалось сохранить"); }
  };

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

      <Glass className="card stack gap-12">
        <div className="strong">Уведомления в боте</div>
        <Toggle
          label="Новые сообщения"
          hint="Одна фраза «новое сообщение», без текста. Проверка раз в несколько минут."
          on={conn.notify_new}
          onChange={(v) => toggle({ notify_new: v })}
        />
        <Toggle
          label="Новые уведомления Moodle"
          hint="Кратко о новых событиях, оценках и сроках сдачи в чат бота."
          on={conn.notify_moodle}
          onChange={(v) => toggle({ notify_moodle: v })}
        />
        <Toggle
          label="Сбои отложенной отправки"
          hint="Если запланированное сообщение не ушло."
          on={conn.notify_failures}
          onChange={(v) => toggle({ notify_failures: v })}
        />
      </Glass>

      {availableModules.length > 0 && (
        <Glass className="card stack gap-12">
          <div className="strong">Разделы на Главной</div>
          {availableModules.map((m) => (
            <Toggle
              key={m.id}
              label={m.label}
              hint={m.hint}
              on={!hiddenModules.includes(m.id)}
              onChange={(v) => onToggleModule(m.id, v)}
            />
          ))}
        </Glass>
      )}

      {err && <div className="inline-error">{err}</div>}

      <div className="stack gap-6">
        <button className="btn btn-ghost" onClick={onReconnect}>Войти заново</button>
        <div className="muted tiny">Нужно, если сессия Moodle истекла или сменился пароль. Токен обновится, переписка и запланированные сообщения останутся.</div>
      </div>
      {!confirm
        ? (
          <div className="stack gap-6">
            <button className="btn btn-danger-ghost" onClick={() => setConfirm(true)}>Отвязать от Moodle</button>
            <div className="muted tiny">Удаляет сохранённый токен и очередь запланированных сообщений из приложения. Переписка в самом Moodle останется.</div>
          </div>
        )
        : (
          <Glass className="card stack gap-10">
            <div className="small">Токен Moodle и очередь запланированных сообщений будут удалены из приложения. Переписка в Moodle не пострадает.</div>
            <div className="row gap-8">
              <button className="btn btn-danger" onClick={disconnect}>Да, отвязать</button>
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

function Toggle({ label, hint, on, onChange }: { label: string; hint: string; on: boolean; onChange: (v: boolean) => void }) {
  return (
    <div className="row between gap-12">
      <div className="grow">
        <div className="small strong">{label}</div>
        <div className="muted tiny">{hint}</div>
      </div>
      <button className={`switch ${on ? "on" : ""}`} role="switch" aria-checked={on} aria-label={label} onClick={() => onChange(!on)}>
        <i />
      </button>
    </div>
  );
}
