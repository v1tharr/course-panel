import { useState } from "react";
import { Award, Bell, BookOpen, ChevronRight, Mail, Moon, Sun } from "lucide-react";
import { Glass } from "../components";
import type { Connection } from "../api";
import { getTheme, toggleTheme } from "../tg";
import type { Theme } from "../tg";

type Props = {
  conn: Connection;
  unread: number | null;
  notifUnread: number | null;
  showCourses: boolean;
  showGrades: boolean;
  showNotifications: boolean;
  onOpenMessages: () => void;
  onOpenNotifications: () => void;
  onOpenCourses: () => void;
  onOpenGrades: () => void;
};

export function Home({
  conn,
  unread,
  notifUnread,
  showCourses,
  showGrades,
  showNotifications,
  onOpenMessages,
  onOpenNotifications,
  onOpenCourses,
  onOpenGrades,
}: Props) {
  const [theme, setTheme] = useState<Theme>(() => getTheme());

  return (
    <div className="page pad-top">
      <div className="hero left notif-hero">
        <div className="grow">
          <div className="muted small">Ваш вуз</div>
          <h1>{conn.site_name || "Moodle"}</h1>
          <div className="muted">{conn.fullname || conn.username}</div>
        </div>
        <div className="row gap-8 notif-hero-actions">
          <button
            type="button"
            className="icon-btn notif-bell"
            onClick={() => setTheme(toggleTheme())}
            aria-label={theme === "dark" ? "Включить светлую тему" : "Включить тёмную тему"}
            title={theme === "dark" ? "Светлая тема" : "Тёмная тема"}
          >
            {theme === "dark" ? <Sun size={19} strokeWidth={1.7} /> : <Moon size={19} strokeWidth={1.7} />}
          </button>
          {showNotifications && (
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
          )}
        </div>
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
          <ChevronRight size={18} strokeWidth={1.7} className="muted" />
        </div>
      </Glass>

      {showCourses && (
        <Glass className="card tap" role="button" tabIndex={0} onClick={onOpenCourses} onKeyDown={(e) => e.key === "Enter" && onOpenCourses()}>
          <div className="row gap-12">
            <div className="tile-icon"><BookOpen size={20} strokeWidth={1.6} /></div>
            <div className="grow">
              <div className="strong">Мои курсы</div>
              <div className="muted small">Список курсов, поиск и запись</div>
            </div>
            <ChevronRight size={18} strokeWidth={1.7} className="muted" />
          </div>
        </Glass>
      )}

      {showGrades && (
        <Glass className="card tap" role="button" tabIndex={0} onClick={onOpenGrades} onKeyDown={(e) => e.key === "Enter" && onOpenGrades()}>
          <div className="row gap-12">
            <div className="tile-icon"><Award size={20} strokeWidth={1.6} /></div>
            <div className="grow">
              <div className="strong">Оценки</div>
              <div className="muted small">Итоговая таблица по курсам</div>
            </div>
            <ChevronRight size={18} strokeWidth={1.7} className="muted" />
          </div>
        </Glass>
      )}
    </div>
  );
}
