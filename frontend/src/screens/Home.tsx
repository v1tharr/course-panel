import { Bell, Mail } from "lucide-react";
import { Glass } from "../components";
import type { Connection } from "../api";

type Props = {
  conn: Connection;
  unread: number | null;
  notifUnread: number | null;
  onOpenMessages: () => void;
  onOpenNotifications: () => void;
};

export function Home({ conn, unread, notifUnread, onOpenMessages, onOpenNotifications }: Props) {
  return (
    <div className="page pad-top">
      <div className="hero left notif-hero">
        <div className="grow">
          <div className="muted small">Ваш вуз</div>
          <h1>{conn.site_name || "Moodle"}</h1>
          <div className="muted">{conn.fullname || conn.username}</div>
        </div>
        <button
          type="button"
          className="icon-btn notif-bell"
          onClick={onOpenNotifications}
          aria-label="Уведомления"
        >
          <Bell size={20} strokeWidth={1.7} />
          {!!notifUnread && (
            <span className="notif-bell-badge">{notifUnread > 99 ? "99+" : notifUnread}</span>
          )}
        </button>
      </div>

      {conn.status !== "active" && (
        <Glass className="card warn-card">Доступ к Moodle истёк. Откройте «Профиль» и переподключите аккаунт.</Glass>
      )}

      <Glass className="card tap" role="button" tabIndex={0} onClick={onOpenMessages} onKeyDown={(e) => e.key === "Enter" && onOpenMessages()}>
        <div className="row gap-12">
          <div className="tile-icon"><Mail size={20} strokeWidth={1.6} /></div>
          <div className="grow">
            <div className="strong">Непрочитанные сообщения</div>
            <div className="muted small">{unread === null ? "Загружаю…" : unread === 0 ? "Всё прочитано" : "Нажмите, чтобы перейти"}</div>
          </div>
          {!!unread && <div className="badge">{unread}</div>}
        </div>
      </Glass>
    </div>
  );
}
