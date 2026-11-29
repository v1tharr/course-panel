import { useCallback, useEffect, useRef, useState } from "react";
import type { TouchEvent } from "react";
import { ArrowLeft, Bell, CheckCheck, ExternalLink, RefreshCw, X } from "lucide-react";
import { api, ApiError, fmtTime } from "../api";
import type { Notification } from "../api";
import { Empty, ErrorBox, Glass, Spinner } from "../components";
import { haptic, tg } from "../tg";

type Props = {
  tz: string;
  onBack: () => void;
  onAuthLost: () => void;
  onUnread: (unread: number) => void;
};

// Порог горизонтального свайпа в пикселях
const SWIPE_THRESHOLD = 80;

export function Notifications({ tz, onBack, onAuthLost, onUnread }: Props) {
  const [items, setItems] = useState<Notification[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [expandedId, setExpandedId] = useState<number | null>(null);
  const [offsets, setOffsets] = useState<Record<number, number>>({});

  // Состояние текущего жеста
  const touch = useRef<{
    id: number;
    x: number;
    y: number;
    dx: number;
    horizontal: boolean | null;
  } | null>(null);
  // Флаг: после свайпа игнорируем следующий клик
  const swiped = useRef(false);

  // Обработка ошибок API
  const handleError = useCallback(
    (e: unknown) => {
      if (e instanceof ApiError && e.code === "auth_expired") {
        onAuthLost();
        return;
      }
      setError(e instanceof Error ? e.message : "Не удалось выполнить запрос");
    },
    [onAuthLost]
  );

  // Загрузка списка уведомлений
  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.notifications();
      setItems(res.items);
      onUnread(res.unread);
    } catch (e) {
      handleError(e);
    } finally {
      setLoading(false);
    }
  }, [handleError, onUnread]);

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Подсчёт непрочитанных локально
  const countUnread = (list: Notification[]) =>
    list.filter((n) => !n.read).length;

  // Отметить одно уведомление прочитанным
  const markRead = async (id: number) => {
    const current = items?.find((n) => n.id === id);
    if (!current || current.read) return;
    const prev = items ?? [];
    const next = prev.map((n) => (n.id === id ? { ...n, read: true } : n));
    setItems(next);
    onUnread(countUnread(next));
    try {
      await api.readNotification(id);
    } catch (e) {
      setItems(prev);
      onUnread(countUnread(prev));
      handleError(e);
    }
  };

  // Отметить все прочитанными
  const markAll = async () => {
    const prev = items ?? [];
    if (countUnread(prev) === 0) return;
    haptic("light");
    const next = prev.map((n) => ({ ...n, read: true }));
    setItems(next);
    onUnread(0);
    try {
      await api.readAllNotifications();
    } catch (e) {
      setItems(prev);
      onUnread(countUnread(prev));
      handleError(e);
    }
  };

  // Скрыть уведомление из списка (в Moodle ничего не удаляется)
  const hide = async (id: number) => {
    const prev = items ?? [];
    const next = prev.filter((n) => n.id !== id);
    setItems(next);
    onUnread(countUnread(next));
    if (expandedId === id) setExpandedId(null);
    try {
      await api.hideNotification(id);
    } catch (e) {
      setItems(prev);
      onUnread(countUnread(prev));
      handleError(e);
    }
  };

  // Жесты свайпа
  const onTouchStart = (id: number, e: TouchEvent) => {
    const t = e.touches[0];
    touch.current = { id, x: t.clientX, y: t.clientY, dx: 0, horizontal: null };
    swiped.current = false;
  };

  const onTouchMove = (id: number, e: TouchEvent) => {
    const s = touch.current;
    if (!s || s.id !== id) return;
    const t = e.touches[0];
    const dx = t.clientX - s.x;
    const dy = t.clientY - s.y;
    if (s.horizontal === null) {
      if (Math.abs(dx) < 8 && Math.abs(dy) < 8) return;
      s.horizontal = Math.abs(dx) > Math.abs(dy);
    }
    if (!s.horizontal) return;
    s.dx = dx;
    setOffsets((o) => ({ ...o, [id]: dx }));
  };

  const onTouchEnd = (id: number) => {
    const s = touch.current;
    touch.current = null;
    setOffsets((o) => {
      const { [id]: _removed, ...rest } = o;
      return rest;
    });
    if (!s || s.id !== id || !s.horizontal) return;
    if (Math.abs(s.dx) >= SWIPE_THRESHOLD) {
      swiped.current = true;
      haptic("light");
      void markRead(id);
    }
  };

  // Тап по карточке: прочитать и раскрыть/свернуть
  const onCardClick = (n: Notification) => {
    if (swiped.current) {
      swiped.current = false;
      return;
    }
    setExpandedId((cur) => (cur === n.id ? null : n.id));
    void markRead(n.id);
  };

  const openExternal = (url: string) => {
    const w = tg();
    if (w?.openLink) w.openLink(url);
    else window.open(url, "_blank", "noopener,noreferrer");
  };

  const list = items ?? [];
  const hasUnread = countUnread(list) > 0;

  return (
    <div className="page pad-top notif-page">
      <div className="notif-head">
        <button
          type="button"
          className="icon-btn"
          onClick={onBack}
          aria-label="Назад"
        >
          <ArrowLeft size={20} strokeWidth={1.8} />
        </button>
        <h2 className="grow ellipsis">Уведомления</h2>
        <button
          type="button"
          className="icon-btn notif-read-all-btn"
          onClick={() => void markAll()}
          disabled={!hasUnread}
          aria-label="Прочитать все"
          title="Прочитать все"
        >
          <CheckCheck size={18} strokeWidth={1.8} />
        </button>
        <button
          type="button"
          className="icon-btn"
          onClick={() => void load()}
          disabled={loading}
          aria-label="Обновить"
        >
          <RefreshCw size={18} strokeWidth={1.8} className={loading ? "spin" : undefined} />
        </button>
      </div>

      {loading && items === null ? (
        <Spinner label="Загружаю уведомления…" />
      ) : error && items === null ? (
        <ErrorBox message={error} onRetry={() => void load()} />
      ) : list.length === 0 ? (
        <Empty
          icon={<Bell size={34} strokeWidth={1.4} />}
          title="Уведомлений нет"
          text="Новые события из Moodle появятся здесь."
        />
      ) : (
        <div className="notif-list">
          {error && <ErrorBox message={error} onRetry={() => void load()} />}
          {list.map((n) => {
            const expanded = expandedId === n.id;
            const offset = offsets[n.id] ?? 0;
            return (
              <Glass
                key={n.id}
                className={`notif-card${n.read ? "" : " notif-unread"}`}
              >
                <div
                  className="notif-body"
                  onClick={() => onCardClick(n)}
                  onTouchStart={(e) => onTouchStart(n.id, e)}
                  onTouchMove={(e) => onTouchMove(n.id, e)}
                  onTouchEnd={() => onTouchEnd(n.id)}
                  onTouchCancel={() => onTouchEnd(n.id)}
                  style={{
                    transform: offset ? `translateX(${offset}px)` : undefined,
                    transition: offset === 0 ? "transform 0.2s ease" : "none",
                    opacity: offset ? 1 - Math.min(Math.abs(offset) / 300, 0.4) : undefined,
                  }}
                >
                  <button
                    type="button"
                    className="notif-hide"
                    aria-label="Скрыть"
                    onClick={(e) => {
                      e.stopPropagation();
                      void hide(n.id);
                    }}
                    onTouchStart={(e) => e.stopPropagation()}
                    onTouchMove={(e) => e.stopPropagation()}
                    onTouchEnd={(e) => e.stopPropagation()}
                  >
                    <X size={16} strokeWidth={1.8} />
                  </button>

                  <div className="notif-subject">
                    {!n.read && <span className="notif-dot" aria-hidden="true" />}
                    <span className="notif-subject-text">{n.subject || "Уведомление"}</span>
                  </div>

                  {n.message && (
                    <div className={`notif-message${expanded ? " notif-expanded" : ""}`}>
                      {n.message}
                    </div>
                  )}

                  <div className="notif-meta">
                    <span className="notif-context ellipsis">{n.context_name}</span>
                    <span className="notif-time">{fmtTime(n.time_created, tz)}</span>
                  </div>

                  {expanded && n.context_url && (
                    <button
                      type="button"
                      className="btn btn-ghost small-btn notif-link"
                      onClick={(e) => {
                        e.stopPropagation();
                        openExternal(n.context_url);
                      }}
                      onTouchStart={(e) => e.stopPropagation()}
                      onTouchMove={(e) => e.stopPropagation()}
                      onTouchEnd={(e) => e.stopPropagation()}
                    >
                      <ExternalLink size={15} strokeWidth={1.8} />
                      <span>Перейти на сайт Moodle</span>
                    </button>
                  )}
                </div>
              </Glass>
            );
          })}
        </div>
      )}
    </div>
  );
}
