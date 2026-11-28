import { useCallback, useEffect, useRef, useState } from "react";
import type { TouchEvent } from "react";
import { ArrowLeft, ExternalLink, X } from "lucide-react";
import { api, ApiError } from "../api";
import type { Notification } from "../api";
import { Glass } from "../components/Glass";
import { Spinner } from "../components/Spinner";
import { ErrorBox } from "../components/ErrorBox";
import { Empty } from "../components/Empty";
import { fmtTime } from "../utils";
import { haptic, tg } from "../telegram";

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

  const list = items ?? [];
  const hasUnread = countUnread(list) > 0;

  return (
    <div className="screen notifications">
      <div
        className="notifications-header"
        style={{ display: "flex", alignItems: "center", gap: 12, marginBottom: 12 }}
      >
        <button
          type="button"
          className="icon-btn"
          onClick={onBack}
          aria-label="Назад"
          style={{ background: "none", border: "none", color: "inherit", padding: 4 }}
        >
          <ArrowLeft size={22} />
        </button>
        <h1 style={{ flex: 1, margin: 0, fontSize: 20 }}>Уведомления</h1>
        <button
          type="button"
          className="link-btn"
          onClick={() => void markAll()}
          disabled={!hasUnread}
          style={{
            background: "none",
            border: "none",
            color: "inherit",
            opacity: hasUnread ? 1 : 0.4,
            fontSize: 14,
          }}
        >
          Прочитать все
        </button>
      </div>

      {loading && items === null ? (
        <Spinner />
      ) : error && items === null ? (
        <ErrorBox message={error} onRetry={() => void load()} />
      ) : list.length === 0 ? (
        <Empty text="Уведомлений нет" />
      ) : (
        <div
          className="notifications-list"
          style={{ display: "flex", flexDirection: "column", gap: 10 }}
        >
          {error && <ErrorBox message={error} onRetry={() => void load()} />}
          {list.map((n) => {
            const expanded = expandedId === n.id;
            const offset = offsets[n.id] ?? 0;
            return (
              <Glass
                key={n.id}
                className={`notification-card${n.read ? "" : " unread"}`}
              >
                <div
                  onClick={() => onCardClick(n)}
                  onTouchStart={(e) => onTouchStart(n.id, e)}
                  onTouchMove={(e) => onTouchMove(n.id, e)}
                  onTouchEnd={() => onTouchEnd(n.id)}
                  onTouchCancel={() => onTouchEnd(n.id)}
                  style={{
                    position: "relative",
                    padding: "12px 40px 12px 14px",
                    transform: `translateX(${offset}px)`,
                    transition: offset === 0 ? "transform 0.2s ease" : "none",
                    opacity: 1 - Math.min(Math.abs(offset) / 300, 0.4),
                    touchAction: "pan-y",
                    cursor: "pointer",
                  }}
                >
                  <button
                    type="button"
                    aria-label="Скрыть"
                    onClick={(e) => {
                      e.stopPropagation();
                      void hide(n.id);
                    }}
                    onTouchStart={(e) => e.stopPropagation()}
                    onTouchMove={(e) => e.stopPropagation()}
                    onTouchEnd={(e) => e.stopPropagation()}
                    style={{
                      position: "absolute",
                      top: 8,
                      right: 8,
                      background: "none",
                      border: "none",
                      color: "inherit",
                      opacity: 0.6,
                      padding: 4,
                    }}
                  >
                    <X size={16} />
                  </button>

                  <div
                    className="notification-subject"
                    style={{ fontWeight: n.read ? 500 : 700, marginBottom: 4 }}
                  >
                    {!n.read && (
                      <span
                        aria-hidden="true"
                        style={{
                          display: "inline-block",
                          width: 8,
                          height: 8,
                          borderRadius: "50%",
                          background: "#4ea1ff",
                          marginRight: 8,
                        }}
                      />
                    )}
                    {n.subject}
                  </div>

                  <div
                    className="notification-message"
                    style={{
                      fontSize: 14,
                      opacity: 0.85,
                      whiteSpace: expanded ? "pre-wrap" : "normal",
                      overflow: "hidden",
                      display: expanded ? "block" : "-webkit-box",
                      WebkitLineClamp: expanded ? undefined : 2,
                      WebkitBoxOrient: "vertical",
                    }}
                  >
                    {n.message}
                  </div>

                  <div
                    className="notification-meta"
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      gap: 8,
                      fontSize: 12,
                      opacity: 0.6,
                      marginTop: 8,
                    }}
                  >
                    <span>{n.context_name}</span>
                    <span>{fmtTime(n.time_created, tz)}</span>
                  </div>

                  {expanded && n.context_url && (
                    <button
                      type="button"
                      className="btn"
                      onClick={(e) => {
                        e.stopPropagation();
                        tg().openLink(n.context_url as string);
                      }}
                      onTouchStart={(e) => e.stopPropagation()}
                      onTouchMove={(e) => e.stopPropagation()}
                      onTouchEnd={(e) => e.stopPropagation()}
                      style={{
                        display: "inline-flex",
                        alignItems: "center",
                        gap: 6,
                        marginTop: 10,
                      }}
                    >
                      <ExternalLink size={16} />
                      Перейти на сайт Moodle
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
